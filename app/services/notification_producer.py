"""Bildirim üreticisi — kuyruğa yazma API'si.

Tek fonksiyon: `enqueue_notification(...)`. Üretici (cron, olay tetikleyici, manuel
buton) bu fonksiyonu çağırır; satır `notification_logs`'a `status=QUEUED` olarak
yazılır. Asıl gönderim notification_dispatcher tarafından asenkron yapılır.

Sessiz saat / pref kontrolü:
- Veli o tür bildirimi kapattıysa → status=SUPPRESSED yazılır (göndermeden)
- Veli unsubscribed_at SET ise → status=SUPPRESSED yazılır
- Veli sessiz saatte ise → scheduled_at sessiz saat sonuna ayarlanır
- Aksi halde scheduled_at=now → dispatcher hemen alır

Producer ÖZELLİKLE GÖNDERMEZ — bu önemli. Ham API çağrıları yapan tek nokta
dispatcher; producer sadece kayıt atar. Bu sayede:
- Test edilebilir (veritabanına ne yazıldığı denetlenir)
- Crash-safe (üretici crash'lerse mesaj kaybolmaz, kuyrukta kalır)
- Multi-worker-safe (üretici her yerde çalışabilir, dispatcher tek yerde)
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, is_dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models import (
    NotificationChannel,
    NotificationKind,
    NotificationLog,
    NotificationStatus,
    ParentNotificationPref,
    ParentStudentLink,
    User,
)


logger = logging.getLogger(__name__)


# Hangi bildirim türü hangi pref alanını kontrol eder.
# E-POSTA kanalı için: mevcut `*_enabled` alanları (default=True, opt-out).
_KIND_TO_PREF_FIELD: dict[NotificationKind, str] = {
    NotificationKind.DAILY_SUMMARY: "daily_summary_enabled",
    NotificationKind.EMPTY_DAY: "empty_day_alert_enabled",
    NotificationKind.WEEKLY_REPORT: "weekly_report_enabled",
    NotificationKind.NEW_PROGRAM: "new_program_alert_enabled",
    NotificationKind.DROP_ALERT: "drop_alert_enabled",
    NotificationKind.TEACHER_NOTE: "teacher_note_enabled",
    NotificationKind.EXAM_APPROACHING: "exam_approaching_enabled",
    NotificationKind.EXAM_RESULT: "exam_result_enabled",
    # INVITATION ve OTP her zaman gönderilir — pref kontrolü yok
}

# WHATSAPP kanalı için: yeni `*_wa_enabled` alanları (default=False, opt-in / KVKK).
# Producer step 2'de kanala göre seçilir.
_KIND_TO_PREF_FIELD_WA: dict[NotificationKind, str] = {
    NotificationKind.DAILY_SUMMARY: "daily_summary_wa_enabled",
    NotificationKind.EMPTY_DAY: "empty_day_alert_wa_enabled",
    NotificationKind.WEEKLY_REPORT: "weekly_report_wa_enabled",
    NotificationKind.NEW_PROGRAM: "new_program_alert_wa_enabled",
    NotificationKind.DROP_ALERT: "drop_alert_wa_enabled",
    NotificationKind.TEACHER_NOTE: "teacher_note_wa_enabled",
    NotificationKind.EXAM_APPROACHING: "exam_approaching_wa_enabled",
    NotificationKind.EXAM_RESULT: "exam_result_wa_enabled",
}

# WhatsApp olmasa da gönderilen tip (INVITATION/OTP gibi sistem mesajları)
_BYPASS_PREF_KINDS: set[NotificationKind] = {
    NotificationKind.INVITATION,
    NotificationKind.OTP,
}


def _safe_json(payload: Any) -> str | None:
    if payload is None:
        return None
    try:
        if is_dataclass(payload):
            payload = asdict(payload)
        return json.dumps(payload, ensure_ascii=False, default=str)
    except Exception as e:
        logger.warning("payload_json serialize hatası: %s", e)
        return None


#: Veli sessiz saatleri Türkiye saatiyle seçer (TR sabit UTC+3); sunucu saati UTC'dir.
TR_OFFSET = timedelta(hours=3)


def _quiet_hours_active(pref: ParentNotificationPref, now: datetime) -> bool:
    """Veli sessiz saatte mi?

    `now` UTC; karşılaştırma TÜRKİYE saatiyle yapılır (2026-12-16: UTC ile kıyaslanınca
    22:00–07:00 fiilen 01:00–10:00 uygulanıyor, gece e-postası gidiyordu).
    Sessiz saatler aynı gün içinde (08:00-22:00) veya gün-aşırı (22:00-07:00) olabilir.
    """
    if not pref.quiet_hours_start or not pref.quiet_hours_end:
        return False
    s, e = pref.quiet_hours_start, pref.quiet_hours_end
    cur = (now + TR_OFFSET).time()
    if s == e:
        return False
    if s < e:
        # Aynı gün penceresi (örn 12:00-14:00)
        return s <= cur < e
    # Gün aşırı (örn 22:00-07:00)
    return cur >= s or cur < e


def _next_active_time(pref: ParentNotificationPref, now: datetime) -> datetime:
    """Sessiz saat içindeysek, sessiz saat bitişine kadar ertele."""
    if not _quiet_hours_active(pref, now):
        return now
    end = pref.quiet_hours_end
    local = now + TR_OFFSET
    target = local.replace(hour=end.hour, minute=end.minute, second=0, microsecond=0)
    if target <= local:
        target = target + timedelta(days=1)
    return target - TR_OFFSET


def suppression_reason(
    db: Session,
    *,
    parent_id: int,
    student_id: int | None,
    kind: NotificationKind,
    channel: NotificationChannel,
    pref: "ParentNotificationPref | None" = None,
) -> str | None:
    """Bu bildirim BASTIRILIR mı? Bastırılırsa sebebi (log.error değeri), yoksa None.

    TEK MERKEZ (2026-09-10): `enqueue_notification` bu fonksiyonu kullanır;
    gönderim ÖNCESİ önizleme uçları da (örn. deneme duyurusu) aynı fonksiyonu
    çağırır. Böylece "önizlemede gidecek dedi ama gitmedi" çelişkisi yapısal
    olarak imkânsız — kural tek yerde değişir.

    Salt okuma: hiçbir satır yazmaz.
    """
    if kind in _BYPASS_PREF_KINDS:
        return None

    if pref is None:
        pref = (
            db.query(ParentNotificationPref)
            .filter(ParentNotificationPref.parent_id == parent_id)
            .first()
        )

    # 0) Çocuk-bazlı sustur (parent_student_link.muted)
    if student_id is not None:
        link = (
            db.query(ParentStudentLink)
            .filter(
                ParentStudentLink.parent_id == parent_id,
                ParentStudentLink.student_id == student_id,
            )
            .first()
        )
        if link and link.muted:
            return "child_muted"

    # 1) Genel unsubscribe
    if pref and pref.unsubscribed_at is not None:
        return "unsubscribed"

    # 2) Tür + kanal bazlı tercih kapalı
    # E-posta için *_enabled (default=True), WhatsApp için *_wa_enabled (default=False).
    # SMS kanalı yalnız OTP'de kullanıldığı için pref kontrolünden geçmez (bypass).
    if pref:
        if channel == NotificationChannel.EMAIL:
            field = _KIND_TO_PREF_FIELD.get(kind)
            default_enabled = True
        elif channel == NotificationChannel.WHATSAPP:
            field = _KIND_TO_PREF_FIELD_WA.get(kind)
            default_enabled = False
        else:
            field = None
            default_enabled = True
        if field is not None and not getattr(pref, field, default_enabled):
            return f"pref:{field}=False"

    # 3) WhatsApp kanalı için telefon doğrulama kontrolü.
    # P1 (2026-05-30): tek doğruluk kaynağı User.phone + User.phone_verified_at.
    if channel == NotificationChannel.WHATSAPP:
        parent_user = db.query(User).filter(User.id == parent_id).first()
        if not parent_user or not parent_user.phone or not parent_user.phone_verified_at:
            return "phone_not_verified"

    return None


def enqueue_notification(
    db: Session,
    *,
    parent_id: int,
    student_id: int | None,
    kind: NotificationKind,
    channel: NotificationChannel,
    subject: str | None = None,
    payload: Any = None,
    bypass_quiet_hours: bool = False,
) -> NotificationLog:
    """Bildirim kaydını kuyruğa yaz.

    payload: dispatcher'ın email render'ı için context (dict; Jinja şablonuna verilir).

    Returns: yazılan NotificationLog satırı (status=QUEUED ya da SUPPRESSED).
    """
    pref = (
        db.query(ParentNotificationPref)
        .filter(ParentNotificationPref.parent_id == parent_id)
        .first()
    )

    now = datetime.now(timezone.utc)

    # Bastırma kuralları TEK MERKEZDE (`suppression_reason`) — önizleme uçları
    # da aynı fonksiyonu çağırır, böylece "önizleme gidecek dedi ama gitmedi"
    # çelişkisi doğamaz.
    reason = suppression_reason(
        db, parent_id=parent_id, student_id=student_id,
        kind=kind, channel=channel, pref=pref,
    )
    if reason is not None:
        log = NotificationLog(
            parent_id=parent_id, student_id=student_id, kind=kind, channel=channel,
            status=NotificationStatus.SUPPRESSED,
            subject=subject, payload_json=_safe_json(payload),
            error=reason,
        )
        db.add(log)
        db.flush()
        return log

    # 4) Sessiz saat → scheduled_at ileriye al
    scheduled = now
    if pref and not bypass_quiet_hours and kind not in _BYPASS_PREF_KINDS:
        scheduled = _next_active_time(pref, now)

    log = NotificationLog(
        parent_id=parent_id, student_id=student_id, kind=kind, channel=channel,
        status=NotificationStatus.QUEUED,
        subject=subject, payload_json=_safe_json(payload),
        scheduled_at=scheduled,
        next_attempt_at=scheduled,
    )
    db.add(log)
    db.flush()
    return log

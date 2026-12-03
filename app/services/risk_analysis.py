"""Risk altındaki öğrenci tespiti — agrega skor + neden listesi.

`generate_warnings` (analytics.py) öğrenci detayında "akıllı uyarılar"
gösteriyor; bu modül onun listeleme tarafındaki karşılığıdır:
- N öğrencinin risk skorunu hızlıca hesaplar
- Skoru en yüksekten sıralar
- Her öğrencinin "niye risk altında" göstergelerini yapılandırılmış
  olarak döner (UI panel'inde collapsible olarak gösterilir)

Tasarım kararları:
- Skor 0-100 (hesap kolaylığı + UI yorumu)
- Göstergelerin ağırlıkları sabit; ileride kurum başına özelleştirme
- "Mute" 7 gün — yanlış alarm durumunda gürültüyü kessin diye
- 0 plan'lı öğrenci de risk: "henüz programı yok" — kurum yöneticisi için
  öğretmen "uyumakta" sinyali

Performans: bulk_risk_assessment N=500'e kadar dakika altı; her öğrenci
için 2 SQL (week_stats_for + last_login). >500 öğrenci olunca tek SQL'e
optimize edilebilir.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable, Literal

from sqlalchemy.orm import Session

from app.models import Task, User, UserRole
from app.services.analytics import (
    daily_activity_flag_series,
    week_stats_for,
)


logger = logging.getLogger(__name__)


# ---------------------------- Skor sabitleri ----------------------------


# Gösterge ağırlıkları — toplamı 100. Değiştirirsen UI etiketleri de güncelle.
WEIGHTS = {
    "no_login_5d": 25,        # son giriş 5+ gün
    "low_completion": 30,     # haftalık tamamlama < %40
    "consecutive_empty": 20,  # üst üste 3+ gün boş
    "drop_30pct": 15,         # bu hafta vs geçen hafta %30+ düşüş
    "no_program": 10,         # bu hafta planlı görev yok
}

# Onboarding grace: yeni eklenen öğrenci (hesap < bu kadar gün) performans
# göstergelerine (düşük tamamlama / üst üste boş / programsız) takılmaz —
# henüz adil bir geçmişi yok (kullanıcı 2026-06-01: dün eklenen öğrenci "14 gün
# üst üste boş" alıyordu). no_login (5g) kendi eşiğiyle zaten korunuyor.
ONBOARDING_GRACE_DAYS = 3

# Skor seviye eşikleri (alt sınır dahil)
LEVEL_THRESHOLDS = [
    (80, "critical"),  # 🔴
    (60, "high"),      # 🟠
    (30, "medium"),    # 🟡
    (0, "ok"),         # 🟢
]

LEVEL_LABELS_TR = {
    "critical": "Kritik",
    "high": "Risk",
    "medium": "Dikkat",
    "ok": "Sağlıklı",
}

LEVEL_EMOJIS = {
    "critical": "🔴",
    "high": "🟠",
    "medium": "🟡",
    "ok": "🟢",
}


# ---------------------------- Veri yapıları ----------------------------


@dataclass
class RiskIndicator:
    """Tek bir risk göstergesi — sebep + ağırlık + insan-okur metin."""
    code: str
    title: str
    detail: str
    weight: int


@dataclass
class RiskAssessment:
    student: User
    score: int                # 0-100
    level: Literal["ok", "medium", "high", "critical"]
    level_label: str          # Türkçe
    level_emoji: str
    indicators: list[RiskIndicator] = field(default_factory=list)
    last_login_days: int | None = None
    weekly_completed: int = 0
    weekly_planned: int = 0
    weekly_rate_pct: int | None = None


# ---------------------------- Hesaplayıcı ----------------------------


def _level_for_score(score: int) -> str:
    for threshold, level in LEVEL_THRESHOLDS:
        if score >= threshold:
            return level
    return "ok"


def _days_since(dt: datetime | None, now: datetime) -> int | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return max(0, (now - dt).days)


def _consecutive_empty_days(db: Session, student_id: int, today: date) -> int:
    """Program verilmiş kaç gün üst üste hiç görev tiklenmedi (etkinlik dahil).

    Yalnız o gün YAYINLANMIŞ görevi olan günler sayılır — programsız gün ne
    "boş" sayılır ne de seriyi bozar (2026-09-28: yalnız bugüne bir video görevi
    verilen öğrenci "14 gün üst üste boş" görünüyordu). Bugün henüz bitmediği
    için sayılmaz; ama bugün bir görev tiklendiyse seri sıfırdır. İtemless
    etkinlik (Diğer/Video) tamamlaması da günü dolu yapar.
    """
    flags = daily_activity_flag_series(db, student_id, today, 15)
    if flags.get(today, False):
        return 0
    start = today - timedelta(days=14)
    planned_days = {
        d for (d,) in db.query(Task.date)
        .filter(Task.student_id == student_id, Task.is_draft.is_(False),
                Task.date >= start, Task.date < today)
        .distinct()
        .all()
    }
    count = 0
    d = today - timedelta(days=1)
    for _ in range(14):
        if flags.get(d, False):
            break
        if d in planned_days:
            count += 1
        d -= timedelta(days=1)
    return count


def _pool_risk(db: Session, student: User, today: date, now: datetime) -> RiskAssessment:
    """Havuz öğrencisi: risk = havuz bayrak motorunun (pool_flags) ana+ek sinyalleri.
    Kırmızı öğrenci sinyali → en az Risk (60); sarı → Dikkat (30). Rehber-aksiyonu
    (P katmanı: dönem yok / seans gecikti) risk puanını YÜKSELTMEZ ama gösterge olarak
    listelenir (K54 'seansı geciken öğrenci' kurum panosunda ayrı sayılır)."""
    from app.services.pool_flags import evaluate_pool_flags
    rep = evaluate_pool_flags(db, student, today)
    indicators: list[RiskIndicator] = []
    score = 0
    for w in rep.primary + rep.secondary:
        if w.level == "green":
            continue
        indicators.append(RiskIndicator(code=f"flag_{w.code}", title=w.title, detail=w.detail, weight=0))
        if w.layer == "P":
            continue
        if w.level == "red":
            score = max(score, 60)
        elif w.level == "amber":
            score = max(score, 30)
    la = student.last_active_at
    if la is not None and la.tzinfo is None:
        la = la.replace(tzinfo=timezone.utc)
    level = _level_for_score(score)
    return RiskAssessment(
        student=student, score=score, level=level,  # type: ignore[arg-type]
        level_label=LEVEL_LABELS_TR[level], level_emoji=LEVEL_EMOJIS[level],
        indicators=indicators,
        last_login_days=(now - la).days if la else None,
    )


def compute_risk_score(
    db: Session, *, student: User, today: date | None = None,
    now: datetime | None = None,
) -> RiskAssessment:
    """Bir öğrencinin risk skorunu hesapla + göstergeleri çıkar.

    Sadece is_active=True ve role=STUDENT öğrenciler için anlamlı.
    Pasif öğrenci çağrılırsa skor=0, level='ok' döner.
    """
    if today is None:
        today = date.today()
    if now is None:
        now = datetime.now(timezone.utc)

    indicators: list[RiskIndicator] = []
    score = 0

    # Onboarding kuralı: yeni oluşturulmuş öğrenci hemen "giriş yok / programsız"
    # ile işaretlenmemeli (false-positive). Hesap yaşı eşiğin altındaysa o sinyal
    # üretilmez. (Kullanıcı 2026-05-23 — yeni öğrenci yanlış-pozitif uyarısı.)
    account_age_days = _days_since(student.created_at, now)

    # Pasif öğrenci için skor hesaplama yok (panelden zaten filtrelenir).
    # NOT: is_paused öğrenci için risk skoru ÜRETMEYE devam ederiz — koç
    # panelde silik gözükmüş halini görmek isteyebilir. Yalnız is_active=False
    # tamamen kapalı hesaplar erken çıkış yapar.
    if not student.is_active or student.role != UserRole.STUDENT:
        return RiskAssessment(
            student=student, score=0, level="ok",
            level_label=LEVEL_LABELS_TR["ok"],
            level_emoji=LEVEL_EMOJIS["ok"],
        )
    # Havuz modu (2026-10-12): "programsız / boş gün / düşük haftalık tamamlama"
    # göstergeleri gün-gün görev tarihlerini varsayar → havuz öğrencisinde yanlış
    # alarm. Havuz risk göstergeleri pool_flags'tan (K42–K51, Adım 4) türetilir.
    # Takip biçimi (2026-12-03): yalnız denemeyle / seansla takip edilen ya da uzun süredir hiçbir
    # şey yapılmayan öğrencide "programsız / giriş yok / boş gün" göstergeleri yanlış alarmdır.
    try:
        from app.services import tracking_mode as _tm
        _mode = _tm.resolve(db, student, today).mode
        if _mode in (_tm.MODE_EXAM, _tm.MODE_SESSION) or (
                _mode == _tm.MODE_NONE and (account_age_days or 0) >= _tm.PROGRAM_FRESH_DAYS):
            return RiskAssessment(
                student=student, score=0, level="ok",
                level_label=LEVEL_LABELS_TR["ok"], level_emoji=LEVEL_EMOJIS["ok"],
            )
    except Exception:  # noqa: BLE001 — risk hesabı asla düşmez
        pass
    if getattr(student, "program_mode", "gun_gun") == "havuz":
        return _pool_risk(db, student, today, now)

    # Haftalık özet
    # TEK TANIM (completion.py): test hacmi, yayınlanmış görevler, son 7 gün.
    # tasks_total = yayınlanmış görev SAYISI ("programı var mı" bununla ölçülür).
    week = week_stats_for(db, student.id, today, tests_only=True)
    rate_pct: int | None = None
    if week.planned > 0:
        rate_pct = int(round(100 * week.completed / week.planned))

    # 1) Son giriş 5+ gün önce. Hiç giriş yapmamışsa, "kaç gündür giriş yok" =
    # hesap yaşı kadar sayılır → yeni öğrenci (hesap < 5 gün) işaretlenmez.
    last_login_days = _days_since(student.last_active_at, now)
    effective_no_login = (
        last_login_days if last_login_days is not None else account_age_days
    )
    if effective_no_login is not None and effective_no_login >= 5:
        indicators.append(RiskIndicator(
            code="no_login_5d",
            title="5+ gündür görülmedi",
            detail=(
                "Öğrenci hiç giriş yapmamış" if last_login_days is None
                else f"Son görülme: {last_login_days} gün önce"
            ),
            weight=WEIGHTS["no_login_5d"],
        ))
        score += WEIGHTS["no_login_5d"]

    # 2) Haftalık tamamlama < %40 (sadece plan varsa). Yeni öğrenci (hesap <
    # grace) henüz tamamlamaya fırsat bulmamış olabilir → onboarding grace.
    if (
        week.planned > 0 and rate_pct is not None and rate_pct < 40
        and (account_age_days is None or account_age_days >= ONBOARDING_GRACE_DAYS)
    ):
        indicators.append(RiskIndicator(
            code="low_completion",
            title="Düşük haftalık tamamlama",
            detail=f"Son 7 günde planlanan {week.planned} testin %{rate_pct}'i çözüldü",
            weight=WEIGHTS["low_completion"],
        ))
        score += WEIGHTS["low_completion"]

    # 3) Üst üste 3+ gün boş — SADECE plan varsa anlamlı.
    # (Programsız öğrenciye "boş geçti" demek false-positive üretir; bu zaten
    # 'no_program' göstergesi tarafından kapsanıyor.)
    if week.tasks_total > 0:
        empty_days = _consecutive_empty_days(db, student.id, today)
        # Hesap yaşından fazla "boş gün" olamaz — dün eklenen öğrenci için 14 gün
        # öncesini saymak yanlış-pozitif. account_age ile sınırla; bu aynı zamanda
        # ONBOARDING_GRACE_DAYS (3) eşiğiyle yeni öğrenciyi otomatik korur
        # (1-2 günlük hesap → empty_days < 3 → işaretlenmez).
        if account_age_days is not None:
            empty_days = min(empty_days, account_age_days)
        if empty_days >= 3:
            indicators.append(RiskIndicator(
                code="consecutive_empty",
                title=f"programlı {empty_days} gün üst üste boş",
                detail=f"Görev verilen son {empty_days} günün hiçbirinde görev tamamlanmadı",
                weight=WEIGHTS["consecutive_empty"],
            ))
            score += WEIGHTS["consecutive_empty"]

    # 4) Bu hafta vs geçen hafta %30+ düşüş
    prev_week_end = today - timedelta(days=7)
    prev_week = week_stats_for(db, student.id, prev_week_end, tests_only=True)
    prev_rate = (
        int(round(100 * prev_week.completed / prev_week.planned))
        if prev_week.planned > 0 else None
    )
    if (
        prev_rate is not None and rate_pct is not None
        and prev_rate >= 30  # geçen hafta anlamlı bir aktivite vardı
        and (prev_rate - rate_pct) >= 30
    ):
        drop = prev_rate - rate_pct
        indicators.append(RiskIndicator(
            code="drop_30pct",
            title=f"%{drop} performans düşüşü",
            detail=f"Geçen hafta %{prev_rate} → bu hafta %{rate_pct}",
            weight=WEIGHTS["drop_30pct"],
        ))
        score += WEIGHTS["drop_30pct"]

    # 5) Programı yok + bayrak motoruyla hizalama (2026-09-29 tek motor).
    # Eski kural "son 7 günde görev yok" idi → geçen haftanın görevleri, bu hafta
    # programı olmayan öğrenciyi (Boran) gizliyordu. Artık student_flags'ın A
    # katmanı: bugün ve sonrasında yayınlanmış görev yok.
    from app.services.student_flags import evaluate_flags
    _flags = evaluate_flags(db, student, today, None, include_goal=False)
    _codes = {w.code for w in _flags.primary}
    if "program_none" in _codes:
        _f = next(w for w in _flags.primary if w.code == "program_none")
        indicators.append(RiskIndicator(
            code="no_program", title=_f.title, detail=_f.detail,
            weight=WEIGHTS["no_program"],
        ))
        score += WEIGHTS["no_program"]
    # Ana kırmızı/sarı bayraklar seviyeyi en az Risk/Dikkat'e çeker; gerekçe
    # listesine eklenir ("En çok risk altındaki 5" doğru sebebi söylesin).
    _have = {i.title for i in indicators}
    for _f in _flags.primary:
        if _f.layer == "A" or _f.title in _have or _f.coach_only:
            continue
        if _f.level == "red":
            indicators.append(RiskIndicator(code=f"flag_{_f.code}", title=_f.title,
                                            detail=_f.detail, weight=0))
    # A katmanı (program yok/bitiyor/taslak) koçun aksiyonudur ve kendi göstergesi
    # (no_program) + eylem merkezinde "boş program" kategorisi var → seviyeyi
    # ayrıca yükseltmez (aynı olgu iki kez sayılmasın).
    _student_flags = [w for w in _flags.primary if w.layer != "A" and not w.coach_only]
    if any(w.level == "red" for w in _student_flags):
        score = max(score, 60)
    elif _student_flags:
        score = max(score, 30)

    score = min(score, 100)
    level = _level_for_score(score)

    return RiskAssessment(
        student=student,
        score=score,
        level=level,  # type: ignore[arg-type]
        level_label=LEVEL_LABELS_TR[level],
        level_emoji=LEVEL_EMOJIS[level],
        indicators=indicators,
        last_login_days=last_login_days,
        weekly_completed=week.completed,
        weekly_planned=week.planned,
        weekly_rate_pct=rate_pct,
    )


def bulk_risk_assessment(
    db: Session, *, students: Iterable[User], today: date | None = None,
    now: datetime | None = None,
) -> list[RiskAssessment]:
    """Çoklu öğrenci için risk skoru — skoru yüksekten düşüğe sıralı liste."""
    if today is None:
        today = date.today()
    if now is None:
        now = datetime.now(timezone.utc)
    out = [
        compute_risk_score(db, student=s, today=today, now=now)
        for s in students
    ]
    # Sağlıklı olanlar listenin sonuna; aynı seviyede skor desc
    out.sort(key=lambda r: (-r.score, r.student.full_name))
    return out


def filter_at_risk(assessments: list[RiskAssessment], min_level: str = "medium") -> list[RiskAssessment]:
    """Sadece belirli seviye+'sını döner. Default: medium ve üstü."""
    levels_order = ["ok", "medium", "high", "critical"]
    min_idx = levels_order.index(min_level) if min_level in levels_order else 1
    return [r for r in assessments if levels_order.index(r.level) >= min_idx]


def get_active_mutes(db: Session, teacher_id: int) -> set[int]:
    """Aktif (süresi dolmamış) mute'lardaki student_id'leri döner — panelden gizleme için."""
    from app.models import AtRiskMute
    rows = (
        db.query(AtRiskMute)
        .filter(
            AtRiskMute.teacher_id == teacher_id,
            AtRiskMute.expires_at > datetime.now(timezone.utc),
        )
        .all()
    )
    return {r.student_id for r in rows}


def get_active_mutes_for_students(db: Session, student_ids: list[int]) -> dict[int, int]:
    """student_id → teacher_id eşlemesi (institution admin görünümü için):
    bir öğrenci öğretmenin panelinde mute edilmişse kuruma bunu göster.
    """
    from app.models import AtRiskMute
    if not student_ids:
        return {}
    rows = (
        db.query(AtRiskMute)
        .filter(
            AtRiskMute.student_id.in_(student_ids),
            AtRiskMute.expires_at > datetime.now(timezone.utc),
        )
        .all()
    )
    return {r.student_id: r.teacher_id for r in rows}

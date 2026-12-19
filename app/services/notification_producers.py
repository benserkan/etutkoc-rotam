"""Yüksek seviye bildirim üreticileri — bildirim türü başına tek fonksiyon.

`notification_producer.enqueue_notification()` kuyruğa yazma katmanı (low-level);
bu modül "X olayı oldu, ilgili veliye bildirim gönder" katmanı (high-level).

Her produce_*() fonksiyonu:
1. Veriyi (öğrenci adı, sayılar, tarih...) parametre olarak alır — kendi sorgu yapmaz
   ki cron + event tetikleyici aynı yerden çağırsın.
2. Email payload + (opsiyonel) WhatsApp components dict'ini hazırlar.
3. Kanal matrisi:
   - DAILY_SUMMARY, EMPTY_DAY → sadece email
   - WEEKLY_REPORT, NEW_PROGRAM, DROP_ALERT, TEACHER_NOTE → email + WA (link)
4. Her aktif kanal için `enqueue_notification` çağırır.
5. Yazılan NotificationLog satır listesini döner (test/audit için).

Pref kontrolleri (whatsapp_enabled, kind toggle, unsubscribed) zaten low-level
producer'da uygulanıyor; burada sadece kanal listesi belirleniyor.

Tetikleyici noktalar:
- Cron job'lar → daily_summary, weekly_backstop, drop_alert (Sprint 5'te yazıldı)
- Event'ler → mark_task_completed (döngü-son weekly_report), öğretmen yayınla
  (new_program), öğretmen "veliye not" butonu (teacher_note) — Sprint 8'de
  bağlanacak; producer arayüzü zaten hazır.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models import (
    NotificationChannel,
    NotificationKind,
    NotificationLog,
    ParentNotificationPref,
    User,
)
from app.services.notification_producer import enqueue_notification


logger = logging.getLogger(__name__)


# ---------------------------- Yardımcılar ----------------------------


def _unsub_token(db: Session, parent_id: int) -> str | None:
    p = (
        db.query(ParentNotificationPref)
        .filter(ParentNotificationPref.parent_id == parent_id)
        .first()
    )
    return p.unsubscribe_token if p else None


def _wa_eligible(db: Session, parent_id: int) -> bool:
    """Bu veli WA bildirim alabilir mi? (toggle on + telefon doğrulanmış)

    Pref yoksa veya WA kapalıysa False; düşük seviye producer da bu durumda
    SUPPRESSED yazar ama burada channel listesinden çıkararak gereksiz
    SUPPRESSED satırlarını engelliyoruz (cleaner audit log).
    """
    p = (
        db.query(ParentNotificationPref)
        .filter(ParentNotificationPref.parent_id == parent_id)
        .first()
    )
    if not p:
        return False
    return bool(
        p.whatsapp_enabled
        and p.whatsapp_phone
        and p.whatsapp_phone_verified_at
    )


def _student_url_path(student_id: int) -> str:
    return f"/parent/students/{student_id}"


def _student_url_full(student_id: int) -> str:
    """WhatsApp link variable'ları için: tam URL (app_base_url + path).

    Meta WA mesajlarında body variable olarak gönderilen relative path
    tıklanamaz. Email tarafında relative OK çünkü template_renderer
    base_url ile prefix'liyor.
    """
    from app.config import settings
    base = (settings.app_base_url or "").rstrip("/")
    return f"{base}{_student_url_path(student_id)}"


# ---------------------------- DAILY_SUMMARY (email-only) ----------------------------


def produce_daily_summary(
    db: Session,
    *,
    parent: User,
    student: User,
    completed: int,
    planned: int,
    subject_breakdown: list[dict[str, Any]] | None = None,
) -> list[NotificationLog]:
    payload = {
        "__template": "parent_daily_summary",
        "student_id": student.id,
        "student_name": student.full_name,
        "completed": completed,
        "planned": planned,
        "subject_breakdown": subject_breakdown or [],
        "unsubscribe_token": _unsub_token(db, parent.id),
    }
    log = enqueue_notification(
        db,
        parent_id=parent.id,
        student_id=student.id,
        kind=NotificationKind.DAILY_SUMMARY,
        channel=NotificationChannel.EMAIL,
        subject=f"{student.full_name} bugünün özeti",
        payload=payload,
    )
    return [log]


# ---------------------------- EMPTY_DAY (email-only) ----------------------------


def produce_empty_day(
    db: Session,
    *,
    parent: User,
    student: User,
    planned: int,
    consecutive_empty_days: int,
    ref_day: date,
) -> list[NotificationLog]:
    from app.services.parent_weekly_mail import TR_MONTHS, range_label

    first_day = ref_day - timedelta(days=consecutive_empty_days - 1)
    payload = {
        "__template": "parent_empty_day_alert",
        "student_id": student.id,
        "student_name": student.full_name,
        "planned": planned,
        "consecutive_empty_days": consecutive_empty_days,
        "ref_label": f"{ref_day.day} {TR_MONTHS[ref_day.month - 1]}",
        "range_label": range_label(first_day, ref_day),
        "unsubscribe_token": _unsub_token(db, parent.id),
    }
    log = enqueue_notification(
        db,
        parent_id=parent.id,
        student_id=student.id,
        kind=NotificationKind.EMPTY_DAY,
        channel=NotificationChannel.EMAIL,
        subject=f"{student.full_name}: {consecutive_empty_days} gündür işaretlenen görev yok",
        payload=payload,
    )
    return [log]


# ---------------------------- WEEKLY_REPORT (email + WA) ----------------------------


def _build_daily_breakdown(
    db: Session, *, student_id: int, week_start: date, week_end: date,
) -> list[dict]:
    """Günlük program — DERS bazlı gruplu + kalemsiz etkinlikler ayrı.

    Birim: **test** (planned_count = atanan test sayısı; "soru" DEĞİL).

    Her gün:
      - subject_groups: [{subject, items:[{book, section, planned, completed}],
                          total_planned, total_completed}]  (Subject.order'a göre)
      - activities: [{title, type}]  (kalemsiz Video/Özet/Tekrar/Diğer görevler)
      - tasks: [...]  (eski düz yapı — weekly_report şablonu geriye uyum için kullanır)
    """
    from app.models import Book, Task, TaskBookItem
    from sqlalchemy.orm import joinedload
    from app.services import gorev_stats

    tasks = (
        db.query(Task)
        .options(
            joinedload(Task.book_items).joinedload(TaskBookItem.book).joinedload(Book.subject),
            joinedload(Task.book_items).joinedload(TaskBookItem.section),
        )
        .filter(
            Task.student_id == student_id,
            Task.date >= week_start,
            Task.date <= week_end,
        )
        .order_by(Task.date, Task.id)
        .all()
    )

    by_day_tasks: dict[date, list[dict]] = {}            # geriye uyum (düz)
    by_day_groups: dict[date, dict[int, dict]] = {}      # date -> {subject_key: group} (YALNIZ test)
    by_day_order: dict[date, dict[int, tuple]] = {}      # subject sıralaması
    by_day_denemeler: dict[date, list[dict]] = {}        # deneme görevleri (AYRI)
    by_day_activities: dict[date, list[dict]] = {}       # kalemsiz görevler
    by_day_tasklist: dict[date, list[Task]] = {}         # görev sayımı için ORM

    for t in tasks:
        task_type = (
            t.type.value if hasattr(t.type, "value") else str(t.type)
        ) if t.type else "test"
        by_day_tasklist.setdefault(t.date, []).append(t)
        cat = gorev_stats.classify_gorev(t)  # test | deneme | tam_deneme | etkinlik

        if cat == "etkinlik":
            # Kalemsiz etkinlik (Diğer/Video/Özet/Tekrar) — derssiz, sayısız
            by_day_activities.setdefault(t.date, []).append({
                "title": t.title or "",
                "type": task_type,
            })
            by_day_tasks.setdefault(t.date, []).append({
                "title": t.title or "", "type": task_type,
                "rows": [], "total_planned": 0, "total_completed": 0,
            })
            continue

        if cat in ("deneme", "tam_deneme"):
            # Deneme görevi — BÜTÜN (test'e karışmaz). Birim: deneme adedi
            # (branş/genel deneme kitabı) veya soru (tam deneme, kitapsız).
            planned = sum(int(i.planned_count or 0) for i in t.book_items)
            done = sum(int(i.completed_count or 0) for i in t.book_items)
            first = t.book_items[0] if t.book_items else None
            name = (
                t.title
                or (first.label if first and not first.book else None)
                or (first.book.name if first and first.book else "Deneme")
            )
            # exam_kind'lı kalemde 1 kalem = 1 deneme (soru sayısı başlıkta yazar); yalnız eski
            # kitapsız kayıtta planned_count soru adedidir.
            counted = bool(t.book_items) and all(i.exam_kind for i in t.book_items)
            by_day_denemeler.setdefault(t.date, []).append({
                "title": name,
                "planned": planned,
                "completed": done,
                "is_tam": cat == "tam_deneme" and not counted,   # True → birim "soru"; False → "deneme"
                "is_done": gorev_stats.gorev_done(t),
            })
            by_day_tasks.setdefault(t.date, []).append({
                "title": name, "type": task_type,
                "rows": [], "total_planned": planned, "total_completed": done,
                "is_deneme": True,
            })
            continue

        # cat == "test" — soru bankası; ders bazlı grupla
        items_list: list[dict] = []
        total_p = total_c = 0
        for it in t.book_items:
            planned = int(it.planned_count or 0)
            done = int(it.completed_count or 0)
            total_p += planned
            total_c += done
            book = it.book
            book_name = it.label if not book else (book.name if book else "")
            # Konu adı: kitap bölümünün adı (`BookSection.label`); kaynaksız görevde müfredat konusu
            topic = it.topic if not book else None
            section_name = (it.section.label if it.section else "") or (topic.name if topic else "")
            if topic and book_name == topic.name:
                book_name = ""
            subj = (book.subject if book else None) or (topic.subject if topic else None)
            subj_name = subj.name if subj else "Diğer"
            subj_key = subj.id if subj else -1
            subj_order = (subj.order, subj.id) if subj else (10**9, 10**9)

            row = {
                "book": book_name or ("" if section_name else "—"),
                "section": section_name or "",
                "planned": planned,
                "completed": done,
            }
            items_list.append(row)

            # NOT: anahtar "rows" — Jinja'da `grp.items` dict.items() metoduna
            # çözülür ("object is not iterable"); "rows" güvenli (CLAUDE.md kuralı).
            grp = by_day_groups.setdefault(t.date, {}).setdefault(subj_key, {
                "subject": subj_name, "rows": [],
                "total_planned": 0, "total_completed": 0,
            })
            grp["rows"].append(dict(row))
            grp["total_planned"] += planned
            grp["total_completed"] += done
            by_day_order.setdefault(t.date, {})[subj_key] = subj_order

        by_day_tasks.setdefault(t.date, []).append({
            "title": t.title or "", "type": task_type,
            "rows": items_list, "total_planned": total_p, "total_completed": total_c,
        })

    day_names_tr = {0: "Pzt", 1: "Sal", 2: "Çar", 3: "Per", 4: "Cum", 5: "Cmt", 6: "Paz"}
    out: list[dict] = []
    cur = week_start
    while cur <= week_end:
        flat = by_day_tasks.get(cur, [])
        groups_map = by_day_groups.get(cur, {})
        order_map = by_day_order.get(cur, {})
        subject_groups = [
            groups_map[k]
            for k in sorted(groups_map, key=lambda kk: order_map.get(kk, (10**9, kk)))
        ]
        denemeler = by_day_denemeler.get(cur, [])
        activities = by_day_activities.get(cur, [])
        # GÖREV-bazlı gün özeti (her madde 1 görev; deneme test'e karışmaz)
        _g = gorev_stats.summarize(by_day_tasklist.get(cur, []))
        out.append({
            "day_iso": cur.isoformat(),
            "day_label": cur.strftime("%d %b").replace("Jan","Oca").replace("Feb","Şub")
                .replace("Mar","Mar").replace("Apr","Nis").replace("May","May")
                .replace("Jun","Haz").replace("Jul","Tem").replace("Aug","Ağu")
                .replace("Sep","Eyl").replace("Oct","Eki").replace("Nov","Kas").replace("Dec","Ara"),
            "day_name": day_names_tr.get(cur.weekday(), ""),
            "tasks": flat,                       # geriye uyum
            "subject_groups": subject_groups,    # DERS bazlı (YALNIZ test görevleri)
            "denemeler": denemeler,              # deneme görevleri AYRI (test'e karışmaz)
            "activities": activities,            # kalemsiz etkinlikler
            # GÖREV-bazlı sayımlar
            "gorev_total": _g.gorev_total,
            "gorev_done": _g.gorev_done,
            "test_planned": _g.test_planned,     # yalnız soru bankası
            "test_completed": _g.test_completed,
            "deneme_count": _g.deneme_units,
            "etkinlik_count": _g.cat_total["etkinlik"],
            # geriye uyum (eski şablonlar)
            "total_planned": _g.test_planned,
            "total_completed": _g.test_completed,
            "has_tasks": _g.gorev_total > 0,
        })
        cur += timedelta(days=1)
    return out


def _get_latest_exam(db: Session, *, student_id: int, since_days: int = 7) -> dict | None:
    """Son deneme — yalnız son N gün içinde girilmiş olan ExamResult varsa."""
    from app.models.exam_result import ExamResult
    from sqlalchemy import desc as _desc

    cutoff = date.today() - timedelta(days=since_days)
    latest = (
        db.query(ExamResult)
        .filter(
            ExamResult.student_id == student_id,
            ExamResult.exam_date >= cutoff,
        )
        .order_by(_desc(ExamResult.exam_date), _desc(ExamResult.created_at))
        .first()
    )
    if latest is None:
        return None
    section_str = latest.section.value if hasattr(latest.section, "value") else (str(latest.section) if latest.section else None)
    return {
        "title": latest.title,
        "date_iso": latest.exam_date.isoformat() if latest.exam_date else None,
        "net": float(latest.net) if latest.net is not None else None,
        "correct": int(latest.total_correct or 0),
        "wrong": int(latest.total_wrong or 0),
        "blank": int(latest.total_blank or 0),
        "section": section_str,
    }


def _get_recent_exams(
    db: Session, *, student_id: int, since_days: int = 90, limit: int = 20,
) -> list[dict]:
    """Son N gün denemeleri — güncel tarih → geriye doğru sıralı.

    M3 için `parent_new_program` mail'ine eklenir: veli yeni programı görürken
    son 3 ayın deneme performansını da görür (bilgi amaçlı, klinik teşhis değil).
    `limit` mail boyutunu kontrol eder (default 20).
    """
    from app.models.exam_result import ExamResult
    from sqlalchemy import desc as _desc

    cutoff = date.today() - timedelta(days=since_days)
    rows = (
        db.query(ExamResult)
        .filter(
            ExamResult.student_id == student_id,
            ExamResult.exam_date >= cutoff,
        )
        .order_by(_desc(ExamResult.exam_date), _desc(ExamResult.created_at))
        .limit(limit)
        .all()
    )
    out: list[dict] = []
    for r in rows:
        section_str = (
            r.section.value if hasattr(r.section, "value")
            else (str(r.section) if r.section else None)
        )
        out.append({
            "title": r.title,
            "date_iso": r.exam_date.isoformat() if r.exam_date else None,
            "net": float(r.net) if r.net is not None else None,
            "correct": int(r.total_correct or 0),
            "wrong": int(r.total_wrong or 0),
            "blank": int(r.total_blank or 0),
            "section": section_str,
        })
    return out


def produce_weekly_report(
    db: Session,
    *,
    parent: User,
    student: User,
    week_start: date | None = None,
    week_end: date | None = None,
    completed: int | None = None,
    planned: int | None = None,
    rate_pct: int | None = None,
    today: date | None = None,
    week: Any = None,
    weeks: list | None = None,
) -> list[NotificationLog]:
    """Veli haftalık raporu: öğrencinin son biten PROGRAM haftası (`report_weeks`, 2026-12-16).
    Sayılar uygulamadaki Haftalık Rapor ekranıyla aynı servisten (`parent_weekly_mail`).
    week_start/week_end/completed/planned/rate_pct eski çağıranlar için duruyor; kullanılmaz."""
    from app.services.parent_weekly_mail import build_mail_payload

    base_payload: dict[str, Any] = build_mail_payload(
        db, parent, student, today=today, week=week, weeks=weeks)
    base_payload["unsubscribe_token"] = _unsub_token(db, parent.id)
    # Girişsiz açılan rapor bağlantısı (sesli dinleme + PDF) — koçun WhatsApp'la
    # gönderdiğiyle aynı rapor (2026-11-14). Kardeşler/iki veli aynı bağlantıyı paylaşır.
    try:
        from datetime import date as _date

        from app.services.exam_parent_report import get_or_create_link, report_url

        rep, _ = get_or_create_link(
            db, kind="weekly", student_id=student.id, actor_id=None,
            week_start=_date.fromisoformat(base_payload["week_start"]),
            week_end=_date.fromisoformat(base_payload["week_end"]))
        base_payload["report_url"] = report_url(rep.token)
    except Exception:  # bağlantı kurulamazsa mail yine gider
        base_payload["report_url"] = None
    completed = base_payload["gorev_done"]
    planned = base_payload["gorev_total"]
    rate_pct = base_payload["completion_pct"]

    logs: list[NotificationLog] = []
    logs.append(
        enqueue_notification(
            db,
            parent_id=parent.id,
            student_id=student.id,
            kind=NotificationKind.WEEKLY_REPORT,
            channel=NotificationChannel.EMAIL,
            subject=f"{student.full_name} haftalık raporu",
            payload=base_payload,
        )
    )

    if _wa_eligible(db, parent.id):
        wa_payload = dict(base_payload)
        wa_payload["__wa_template"] = "veli_haftalik_rapor"
        wa_payload["__wa_components"] = [{
            "type": "body",
            "parameters": [
                {"type": "text", "text": student.full_name},
                {"type": "text", "text": str(completed)},
                {"type": "text", "text": str(planned)},
                {"type": "text", "text": str(rate_pct if rate_pct is not None else "—")},
                {"type": "text", "text": _student_url_full(student.id)},
            ],
        }]
        logs.append(
            enqueue_notification(
                db,
                parent_id=parent.id,
                student_id=student.id,
                kind=NotificationKind.WEEKLY_REPORT,
                channel=NotificationChannel.WHATSAPP,
                subject=f"{student.full_name} haftalık (WA)",
                payload=wa_payload,
            )
        )
    return logs


# ---------------------------- DROP_ALERT (email + WA) ----------------------------


def produce_drop_alert(
    db: Session,
    *,
    parent: User,
    student: User,
    last_rate_pct: int,
    prev_rate_pct: int,
    drop_pct: int,
    last_week_label: str,
    prev_week_label: str,
) -> list[NotificationLog]:
    base_payload: dict[str, Any] = {
        "__template": "parent_drop_alert",
        "student_id": student.id,
        "student_name": student.full_name,
        "last_rate_pct": last_rate_pct,
        "prev_rate_pct": prev_rate_pct,
        "drop_pct": drop_pct,
        "last_week_label": last_week_label,
        "prev_week_label": prev_week_label,
        "unsubscribe_token": _unsub_token(db, parent.id),
    }

    logs: list[NotificationLog] = []
    logs.append(
        enqueue_notification(
            db,
            parent_id=parent.id,
            student_id=student.id,
            kind=NotificationKind.DROP_ALERT,
            channel=NotificationChannel.EMAIL,
            subject=f"{student.full_name} — geçen haftaya göre düşüş",
            payload=base_payload,
        )
    )

    if _wa_eligible(db, parent.id):
        wa_payload = dict(base_payload)
        wa_payload["__wa_template"] = "veli_dusus_alarmi"
        wa_payload["__wa_components"] = [{
            "type": "body",
            "parameters": [
                {"type": "text", "text": student.full_name},
                {"type": "text", "text": str(drop_pct)},
                {"type": "text", "text": _student_url_full(student.id)},
            ],
        }]
        logs.append(
            enqueue_notification(
                db,
                parent_id=parent.id,
                student_id=student.id,
                kind=NotificationKind.DROP_ALERT,
                channel=NotificationChannel.WHATSAPP,
                subject=f"{student.full_name} düşüş (WA)",
                payload=wa_payload,
            )
        )
    return logs


# ---------------------------- NEW_PROGRAM (email + WA) ----------------------------


def produce_new_program(
    db: Session,
    *,
    parent: User,
    student: User,
    week_start: date,
    week_end: date,
    total_tasks: int,
    daily_breakdown: list[dict[str, Any]] | None = None,
) -> list[NotificationLog]:
    """Öğretmen yeni haftalık program yayınladı.

    `daily_breakdown` parametresi `event_triggers.on_program_published`'dan
    gelir (basit "gün → task_count" özeti). Producer bunu yok sayar ve
    `_build_daily_breakdown` ile **gün × görev kalemleri detaylı** veri
    çeker (ders + konu + planlanan soru sayısı). Eski callsite imzası
    bozulmasın diye parametre kaldırılmadı, sadece kullanılmıyor.

    M3 (yeniden tasarım): mail her gün için → kitap + bölüm + planlanan soru
    sayısı listesini gösterir. Altında son 90g denemeler tablosu (veya
    "deneme yok" notu) bulunur.
    """
    from app.services.parent_weekly_mail import range_label

    # _build_daily_breakdown weekly_report ile aynı kalıbı kullanır; bu mail
    # için "completed" alanı her zaman 0 (yeni program), şablonda gizlenir.
    detailed_breakdown = _build_daily_breakdown(
        db, student_id=student.id, week_start=week_start, week_end=week_end,
    )
    # daily_breakdown parametresi (event_triggers'tan eski format) artık atıl —
    # log için sayım amaçlı kullanılabilir ama mail içeriği detailed_breakdown'dan.
    _ = daily_breakdown
    # GÖREV sayısı breakdown'dan (her madde 1 görev; deneme test'e karışmaz).
    # Çağıranın total_tasks'i yerine kanonik değer kullanılır.
    total_tasks = sum(d["gorev_total"] for d in detailed_breakdown)

    base_payload: dict[str, Any] = {
        "__template": "parent_new_program",
        "student_id": student.id,
        "student_name": student.full_name,
        "week_start": week_start.isoformat(),
        "week_end": week_end.isoformat(),
        "range_label": range_label(week_start, week_end),
        "day_count": (week_end - week_start).days + 1,
        "total_tasks": total_tasks,
        # Detaylı gün-gün liste — şablon yeniden tasarımı bu formatla çalışır
        "daily_breakdown": detailed_breakdown,
        "recent_exams": _get_recent_exams(
            db, student_id=student.id, since_days=90, limit=20,
        ),
        "unsubscribe_token": _unsub_token(db, parent.id),
    }

    logs: list[NotificationLog] = []
    logs.append(
        enqueue_notification(
            db,
            parent_id=parent.id,
            student_id=student.id,
            kind=NotificationKind.NEW_PROGRAM,
            channel=NotificationChannel.EMAIL,
            subject=f"{student.full_name} için yeni haftalık program",
            payload=base_payload,
        )
    )

    if _wa_eligible(db, parent.id):
        wa_payload = dict(base_payload)
        wa_payload["__wa_template"] = "veli_yeni_program"
        wa_payload["__wa_components"] = [{
            "type": "body",
            "parameters": [
                {"type": "text", "text": student.full_name},
                {"type": "text", "text": str(total_tasks)},
                {"type": "text", "text": _student_url_full(student.id)},
            ],
        }]
        logs.append(
            enqueue_notification(
                db,
                parent_id=parent.id,
                student_id=student.id,
                kind=NotificationKind.NEW_PROGRAM,
                channel=NotificationChannel.WHATSAPP,
                subject=f"{student.full_name} yeni program (WA)",
                payload=wa_payload,
            )
        )
    return logs


# ---------------------------- EXAM_APPROACHING (email-only, MVP) ----------------------------


def produce_exam_approaching(
    db: Session,
    *,
    parent: User,
    student: User,
    days_left: int,
    threshold: int,
    exam_label: str,
    exam_date: date,
) -> list[NotificationLog]:
    """Sınav yaklaşıyor bildirimi (email + opsiyonel WA).

    threshold: hangi eşikte tetiklendi (30/7/1) — subject'e gömülü, idempotency
    için cron tarafında "[D-{threshold}]" prefix'i ile sorgulanır.

    exam_label: 'LGS' veya 'YKS' — student.effective_exam_label'dan gelir.

    WhatsApp gönderimi yalnızca veli pref WA enabled + telefon doğrulanmışsa.
    Meta Business'ta `veli_sinav_yaklasiyor` template'i 5 parametreyle (öğrenci
    adı, hedef sınav etiketi, kalan gün, sınav tarihi, link) provision edilmiş
    olmalı; aksi halde dispatch hata verir ama email yine gider.
    """
    exam_date_label = exam_date.strftime("%d.%m.%Y")
    base_payload: dict[str, Any] = {
        "__template": "parent_exam_approaching",
        "student_id": student.id,
        "student_name": student.full_name,
        "days_left": days_left,
        "threshold": threshold,
        "exam_label": exam_label,
        "exam_date": exam_date.isoformat(),
        "exam_date_label": exam_date_label,
        "unsubscribe_token": _unsub_token(db, parent.id),
    }
    # Subject'in başındaki [D-{threshold}/Y{year}] etiketi cron idempotency
    # sorgusunda LIKE ile aranır — değiştirilirse cron sorgusu da güncellenmeli.
    # Year suffix sayesinde aynı öğrenci ardışık 2 yıl mezun YKS'ye kalırsa
    # ikinci yıl da bildirim alır (önceki yıl için kayıt prefix'i farklıdır).
    exam_year = exam_date.year
    subject_text = (
        f"[D-{threshold}/Y{exam_year}] {student.full_name} — "
        f"{exam_label} sınavına {days_left} gün"
    )

    logs: list[NotificationLog] = []
    logs.append(
        enqueue_notification(
            db,
            parent_id=parent.id,
            student_id=student.id,
            kind=NotificationKind.EXAM_APPROACHING,
            channel=NotificationChannel.EMAIL,
            subject=subject_text,
            payload=base_payload,
        )
    )

    if _wa_eligible(db, parent.id):
        wa_payload = dict(base_payload)
        wa_payload["__wa_template"] = "veli_sinav_yaklasiyor"
        wa_payload["__wa_components"] = [{
            "type": "body",
            "parameters": [
                {"type": "text", "text": student.full_name},
                {"type": "text", "text": exam_label},
                {"type": "text", "text": str(days_left)},
                {"type": "text", "text": exam_date_label},
                {"type": "text", "text": _student_url_full(student.id)},
            ],
        }]
        logs.append(
            enqueue_notification(
                db,
                parent_id=parent.id,
                student_id=student.id,
                kind=NotificationKind.EXAM_APPROACHING,
                channel=NotificationChannel.WHATSAPP,
                subject=subject_text,
                payload=wa_payload,
            )
        )
    return logs


# ---------------------------- TEACHER_NOTE (email + WA) ----------------------------


def produce_teacher_note(
    db: Session,
    *,
    parent: User,
    student: User,
    teacher: User,
    body: str,
    note_id: int | None = None,
) -> list[NotificationLog]:
    """Öğretmenin veliye gönderdiği özel not — manuel tetikleyici (Sprint 8'de buton).

    body: notun ham metni (max 2000 char). Email'de tam, WA'da kısaltılır + link.
    """
    base_payload: dict[str, Any] = {
        "__template": "parent_teacher_note",
        "student_id": student.id,
        "student_name": student.full_name,
        "teacher_name": teacher.full_name,
        "body": body,
        "note_id": note_id,
        "unsubscribe_token": _unsub_token(db, parent.id),
    }

    logs: list[NotificationLog] = []
    logs.append(
        enqueue_notification(
            db,
            parent_id=parent.id,
            student_id=student.id,
            kind=NotificationKind.TEACHER_NOTE,
            channel=NotificationChannel.EMAIL,
            subject=f"{student.full_name} — öğretmenden not",
            payload=base_payload,
        )
    )

    if _wa_eligible(db, parent.id):
        wa_payload = dict(base_payload)
        wa_payload["__wa_template"] = "veli_ogretmen_notu"
        wa_payload["__wa_components"] = [{
            "type": "body",
            "parameters": [
                {"type": "text", "text": student.full_name},
                {"type": "text", "text": _student_url_full(student.id)},
            ],
        }]
        logs.append(
            enqueue_notification(
                db,
                parent_id=parent.id,
                student_id=student.id,
                kind=NotificationKind.TEACHER_NOTE,
                channel=NotificationChannel.WHATSAPP,
                subject=f"{student.full_name} öğretmen notu (WA)",
                payload=wa_payload,
            )
        )
    return logs


def produce_exam_result(
    db: Session,
    *,
    parent: User,
    student: User,
    exam,
    narrative: list[str] | None = None,
    include_subjects: bool = True,
    include_history: bool = True,
    include_opportunities: bool = True,
    include_goal: bool = True,
) -> list[NotificationLog]:
    """Koç "Veliye duyur" düğmesine bastı — deneme sonucu e-postası.

    OTOMATİK DEĞİL (program duyurusuyla aynı desen): veliye deneme başına en
    fazla bir kez, koçun kasıtlı eylemiyle gider. İçerik kural tabanlı ve
    KREDİSİZ üretilir (`exam_parent_summary`) — koçun AI paketi gerekmez.

    Koça özel notlar ve soru-satırı detayları PAYLAŞILMAZ; yalnız net, D/Y/B,
    ders kırılımı ve konuşma dilinde kısa yorum.

    KOÇ DÜZENLEMESİ (2026-09-10): `narrative` verilirse kural motorunun
    ürettiği cümleler yerine KOÇUN düzenlediği metin gider (boş liste =
    yorumsuz, yalnız sayılar). `include_subjects=False` ders kırılımı
    tablosunu çıkarır. İkisi de verilmezse davranış eskisiyle birebir aynı —
    mobil/eski istemciler etkilenmez.
    """
    from app.services.exam_parent_summary import build_email_context

    # Mail gövdesi TEK KAYNAKTAN: koçun "PDF olarak indir" çıktısı da aynı
    # fonksiyonu kullanır → veliye giden mail ile paylaşılan PDF ayrışamaz.
    payload: dict[str, Any] = {
        **build_email_context(
            db, exam,
            narrative=narrative,
            include_subjects=include_subjects,
            include_history=include_history,
            include_opportunities=include_opportunities,
            include_goal=include_goal,
        ),
        "student_id": student.id,
        "student_name": student.full_name,
        "unsubscribe_token": _unsub_token(db, parent.id),
    }
    # Analiz raporu bağlantısı (sesli dinleme + PDF) — WhatsApp'la aynı rapor.
    try:
        from app.services.exam_parent_report import get_or_create_report, report_url

        rep, _ = get_or_create_report(db, exam, None)
        payload["report_url"] = report_url(rep.token)
    except Exception:  # bağlantı kurulamazsa mail yine gider
        payload["report_url"] = None
    summary = payload

    return [
        enqueue_notification(
            db,
            parent_id=parent.id,
            student_id=student.id,
            kind=NotificationKind.EXAM_RESULT,
            channel=NotificationChannel.EMAIL,
            subject=(
                f"{student.full_name} · {exam.title} sonucu "
                f"({summary['net_text']} net)"
            ),
            payload=payload,
        )
    ]

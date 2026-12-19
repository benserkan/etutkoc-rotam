"""Veli bildirim kuralları (2026-12-16): sessiz saat Türkiye saati · düşüş uyarısı kapalı ·
yeni program e-postası programın gerçek tarihleri · rapor metni."""
from __future__ import annotations

import os
import sys
from datetime import date, datetime, time, timezone
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import SessionLocal
from app.models import CronSchedule
from app.routes.api_v2 import weekly_plan as wp
from app.services import cron_jobs, email_service, week_agenda
from app.services.notification_producer import _next_active_time, _quiet_hours_active
from app.services.parent_weekly_mail import range_label

ok = fail = 0


def check(name: str, cond: bool, extra: object = "") -> None:
    global ok, fail
    ok, fail = ok + bool(cond), fail + (not cond)
    print(("PASS " if cond else "FAIL ") + name, "" if cond else extra)


def utc(d: int, h: int, m: int = 0) -> datetime:
    return datetime(2026, 12, d, h, m, tzinfo=timezone.utc)


night = NS(quiet_hours_start=time(22), quiet_hours_end=time(7))
check("1 TR 23:30 sessiz", _quiet_hours_active(night, utc(16, 20, 30)))
check("2 TR 21:59 sessiz değil", not _quiet_hours_active(night, utc(16, 18, 59)))
check("3 TR 08:00 sessiz değil (eskiden 10:00'a kadar bekliyordu)", not _quiet_hours_active(night, utc(16, 5)))
check("4 TR 23:30 → ertesi gün TR 07:00", _next_active_time(night, utc(16, 20, 30)) == utc(17, 4))
check("5 TR 02:00 → aynı gün TR 07:00", _next_active_time(night, utc(16, 23)) == utc(17, 4))
short = NS(quiet_hours_start=time(1), quiet_hours_end=time(5))
check("6 gün içi pencere 01–05: TR 02:00 sessiz, TR 05:30 değil",
      _quiet_hours_active(short, utc(16, 23)) and not _quiet_hours_active(short, utc(17, 2, 30)))
check("7 12:00 boş gün ve 19:00 rapor sessiz saate düşmez",
      not _quiet_hours_active(night, utc(16, 9)) and not _quiet_hours_active(night, utc(16, 16)))

db = SessionLocal()
try:
    check("8 düşüş işi hiçbir şey üretmez", "disabled" in cron_jobs.drop_alert(db, now=utc(14, 6)))
    rows = {c.job_key: c for c in db.query(CronSchedule).all()}
    check("9 cron: düşüş kapalı, boş gün 09:00 UTC, rapor her gün 16:00 UTC",
          (not rows.get("drop_alert") or rows["drop_alert"].enabled is False)
          and (rows["daily_summary"].hour, rows["daily_summary"].minute, rows["daily_summary"].enabled) == (9, 0, True)
          and (rows["parent_weekly_report"].hour, rows["parent_weekly_report"].day_of_week) == (16, None))
    win = (object(), date(2026, 12, 14), date(2026, 12, 19))
    with patch("app.services.weekly_program_service.window_for_date", return_value=win):
        check("10 program_id yoksa programın gerçek aralığı",
              wp._resolve_window(db, 258, None, "2026-12-14") == (date(2026, 12, 14), date(2026, 12, 19)))
finally:
    db.close()

rl = range_label(date(2026, 12, 14), date(2026, 12, 19))
for tpl in ("parent_new_program", "student_new_program"):
    r = email_service.render_template_safe(tpl, {
        "student_name": "Ali", "parent_name": "Veli", "week_start": "2026-12-14", "week_end": "2026-12-19",
        "range_label": rl, "day_count": 6, "total_tasks": 12, "daily_breakdown": [], "recent_exams": [],
        "unsubscribe_token": "x"})
    check(f"11 {tpl}: Türkçe tarih, ham tarih yok", bool(r) and rl in r[1] and "2026-12-14" not in r[1], r and r[1][:400])
    if tpl.startswith("parent") and r:
        check("12 gün sayısı gerçek", "6 günlük" in r[1] and "7 gün" not in r[1])

item = [{"kind": "subject", "tone": "warn", "subject": "Fizik"}]
asks = [week_agenda._ask_for(item, w)[1] for w in range(6)]
check("13 rapor dilinde 'bana' yok, yer tutucu kalmaz",
      not any("bana" in a or "{" in a for a in asks) and any("koçuna da yol gösterir" in a for a in asks), asks)
coach = [week_agenda._ask_for(item, w, True)[1] for w in range(6)]
check("14 koçun kendi WhatsApp mesajında 'bana' kalır", any("bana da ipucu verir" in a for a in coach), coach)

# ------------------------------------------------ içerik düzeltmeleri (2026-12-16, 2. tur)
from app.models import Book, BookSection, Subject, Task, TaskBookItem, Topic, User, UserRole
from app.models.book import BookType
from app.models.task import TaskType
from app.routes.api_v2.weekly_plan import _get_owned_student  # noqa: F401 — import sağlığı
from app.services import gorev_stats, parent_weekly_report as pwr
from app.services.notification_producers import _build_daily_breakdown
from app.services.weekly_progress import Week

db = SessionLocal()
try:
    coach = User(email="pnr_c@x.test", full_name="PNR Koç", role=UserRole.TEACHER, password_hash="x")
    db.add(coach); db.flush()
    stu = User(email="pnr_s@x.test", full_name="Deniz Örnek", role=UserRole.STUDENT, password_hash="x",
               teacher_id=coach.id, grade_level=10)
    subj = Subject(name="PNR Matematik", teacher_id=coach.id, order=1)
    db.add_all([stu, subj]); db.flush()
    topic = Topic(name="PNR Kümeler", subject_id=subj.id, teacher_id=coach.id, order=1)
    book = Book(name="PNR Soru Bankası", teacher_id=coach.id, subject_id=subj.id, type=BookType.SORU_BANKASI)
    db.add_all([topic, book]); db.flush()
    secs = [BookSection(book_id=book.id, label=n, test_count=9, order=i) for i, n in enumerate(("Faktöriyel", "Permütasyon"))]
    db.add_all(secs); db.flush()
    d0 = date(2026, 12, 7)

    def task(day, title, ttype=TaskType.TEST, **kw):
        t = Task(student_id=stu.id, date=day, title=title, type=ttype, is_draft=False)
        t.book_items = [TaskBookItem(**kw)]
        db.add(t); db.flush()
        return t

    ts = [task(d0, "a", book_id=book.id, book_section_id=secs[0].id, planned_count=2),
          task(d0, "b", book_id=book.id, book_section_id=secs[1].id, planned_count=1),
          task(d0, "c", topic_id=topic.id, label="PNR Kümeler", planned_count=3),
          task(d0, "Maarif Denemesi (120 soru)", TaskType.OTHER, label="Deneme", planned_count=1, exam_kind="genel", question_count=120),
          task(d0, "Eski deneme", TaskType.OTHER, label="Eski deneme", planned_count=90)]
    bd = _build_daily_breakdown(db, student_id=stu.id, week_start=d0, week_end=d0)
    html = email_service.render_template_safe("parent_new_program", {
        "student_name": "Deniz", "parent_name": "V", "week_start": "", "week_end": "", "range_label": rl, "day_count": 1,
        "total_tasks": 5, "daily_breakdown": bd, "recent_exams": [], "unsubscribe_token": "x"})[1]
    import re
    txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html))
    check("15 konu adı yazar (aynı kitabın iki satırı ayırt edilir)", "Faktöriyel · PNR Soru Bankası 2 test" in txt and "Permütasyon · PNR Soru Bankası 1 test" in txt, txt)
    check("16 kaynaksız görevde müfredat konusu ve dersi", "PNR Kümeler 3 test" in txt and "Diğer" not in txt, txt)
    check("17 120 soruluk deneme '1 deneme'; eski kayıt soru sayısıyla", "(120 soru) 1 deneme" in txt and "Eski deneme 90 soru" in txt, txt)

    wk = Week(0, d0, date(2026, 12, 13))
    rep = pwr.build_weekly_report_for_student(db, stu, today=date(2026, 12, 14), week=wk, weeks=[wk])
    ag, agc = week_agenda.build_agenda(rep), week_agenda.build_agenda(rep, from_coach=True)
    check("18 hiç işaretleme yoksa 'çalışmadı' denmez, kırmızı değil",
          rep["no_marks"] and rep["verdict_level"] == "warn" and "işaretlemeyi unutmuş" in rep["verdict_text"]
          and "0 tane" not in rep["verdict_text"] and rep["most_neglected_subject"] is None, rep["verdict_text"])
    check("19 ders ders 'yapılmadı' dökümü yok, kapanış öğrenme sorusu",
          not any("yapılmadı" in i["text"] for i in ag["items"]) and "nasıl geçtiğini" in ag["ask"], ag)
    check("20 koçun WhatsApp mesajı da aynı dilde", "işaretlemeyi unutmuş" in agc["sentence"] and "yapılmadı" not in agc["sentence"], agc)
    from app.services.parent_weekly_mail import build_mail_payload
    from app.services import exam_parent_report as epr
    pl = {**build_mail_payload(db, None, stu, today=date(2026, 12, 14), week=wk, weeks=[wk]), "unsubscribe_token": "x"}
    sub, h, _p = email_service.render_template_safe("parent_weekly_report", pl)
    body = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))
    check("21 e-posta: konu satırı ve kutular", "işaretlenen görev yok" in sub and "%0" not in sub
          and "boş geçti" not in body and " 0 tanesi" not in body and "nasıl geçtiğini" in body, (sub, body))
    page = epr.build_weekly_data(db, stu, d0, wk.end)
    ptxt = str(page)
    check("22 bağlantılı rapor sayfası + sesli metin", "yapılamadı" not in ptxt and "Eksik kal" not in ptxt and "0 tanesini çözdü" not in ptxt, ptxt[:1500])
    # bir test bile işaretlenince olağan dile döner
    ts[0].book_items[0].completed_count = 1; db.flush()
    rep2 = pwr.build_weekly_report_for_student(db, stu, today=date(2026, 12, 14), week=wk, weeks=[wk])
    check("23 kısmi çalışma 'işaretleme yok' sayılmaz", rep2["no_marks"] is False)
finally:
    db.rollback(); db.close()


def band(vals):
    """vals: [(görev %, test)] — 7 günlük haftalar."""
    weeks = [Week(i, date(2026, 10, 5 + 0), date(2026, 10, 11)) for i in range(len(vals))]
    it = iter(vals)
    with patch.object(pwr, "_week_tasks", return_value=[]), patch.object(
            pwr.gorev_stats, "summarize", side_effect=lambda _t: (lambda v: NS(gorev_total=5, gorev_pct=v[0], test_completed=v[1], gorev_done=1))(next(it))):
        return pwr._normal_band(None, 1, Week(0, date(2026, 12, 7), date(2026, 12, 13)), weeks)


b = band([(76, 0), (80, 0), (90, 33), (93, 34)])
check("24 '0–33 test' gösterilmez, görev uyumu aralığı kalır", b["tests_low"] is None and (b["pct_low"], b["pct_high"]) == (78, 92), b)
b = band([(70, 20), (80, 25), (85, 30), (90, 35)])
check("25 dar aralık aynen kalır", (b["tests_low"], b["tests_high"]) == (22, 32), b)
check("26 çok geniş görev uyumu aralığı gösterilmez", band([(0, 20), (10, 25), (85, 30), (90, 35)])["pct_low"] is None)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)

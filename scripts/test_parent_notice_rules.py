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

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)

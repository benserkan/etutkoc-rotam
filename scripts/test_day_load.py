"""Günlük yük ve kalanlar — app/services/day_load.py (DB'siz)."""
from __future__ import annotations

import os
import sys
from datetime import date, datetime, timedelta

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.models import Task, TaskBookItem  # noqa: E402
from app.models.task import TaskStatus, TaskType  # noqa: E402
from app.services.day_load import build_day_load  # noqa: E402

A = date(2026, 12, 13)  # Pazar
fails = 0
n = 0


def check(label, cond, detail=""):
    global fails
    print(f"  [{'PASS' if cond else 'FAIL'}] {label} {'' if cond else detail}")
    fails += 0 if cond else 1


def mk(day, mark=None, partial=False):
    """mark = (gün kayması, 'HH:MM') TR saatiyle."""
    global n
    n += 1
    d = A + timedelta(days=day)
    ts = None
    if mark:
        h, m = map(int, mark[1].split(":"))
        ts = datetime(d.year, d.month, d.day, h, m) + timedelta(days=mark[0]) - timedelta(hours=3)
    t = Task(id=n, date=d, title=f"G{n}", type=TaskType.VIDEO, order=n, is_draft=False, completed_at=ts,
             status=TaskStatus.COMPLETED if mark else TaskStatus.PARTIAL if partial else TaskStatus.PENDING)
    t.book_items = [TaskBookItem(label="x", planned_count=4, completed_count=2)] if partial else []
    return t


def run(ts, today, **k):
    return build_day_load(ts, A, A + timedelta(days=6), A + timedelta(days=today), **k)


ts = [mk(0, (0, "20:00")), mk(0, (1, "22:00")), mk(0), mk(1, (0, "22:00")), mk(1, (1, "00:30")),
      mk(2, partial=True), mk(3)]
r = run(ts, 3)
d = r["days"]
check("1 pazar: 3 görev, 1 aynı gün, 2 açık", (d[0]["planned"], d[0]["own_closed"], d[0]["open_end"]) == (3, 1, 2), d[0])
check("2 pzt: 2 kendi + 2 kalan; 1 kalan kapandı", (d[1]["planned"], d[1]["carried"], d[1]["carried_closed"]) == (2, 2, 1), d[1])
check("3 gece 00:30 aynı gün sayılır", d[1]["own_closed"] == 2, d[1])
check("4 sal: kısmi görev açık sayılır", (d[2]["carried"], d[2]["open_end"]) == (1, 2), d[2])
check("5 bugün cümlesi 1 + 2 = 3", "toplam 3 görev" in r["text"], r["text"])
check("6 gün sonu açık = ertesi günün kalanı", all(d[i]["open_end"] == d[i + 1]["carried"] for i in range(3)))
check("7 gelecek günde kalan yazılmaz", d[4]["carried"] == 0 and d[4]["state"] == "future")
check("8 kaynak günleri", [(s["own"], s["count"]) for s in d[1]["closed_from"]] == [(True, 2), (False, 1)], d[1])

ts = [mk(0, (1, "10:00")), mk(0, (1, "23:00"))]
check("9 alışkanlık yok → ertesi sabah da gecikme", run(ts, 2)["days"][1]["carried"] == 2)
h = run(ts, 2, nextday=True)
check("10 alışkanlık var → yalnız akşamki gecikme", h["days"][1]["carried"] == 1, h["days"][1])
check("11 ertesi sabah ayrı grup", [g["kind"] for g in h["days"][0]["own_groups"]] == ["morning", "late"])

ts = [mk(0), mk(1), mk(1), mk(2)]
w = run(ts, 2, nextday=True, awaiting=A + timedelta(days=1))
check("12 işareti beklenen dün kalan sayılmaz", w["days"][2]["carried"] == 1 and "Dünün 2" in w["text"], w["text"])
ts[1] = mk(1, (0, "21:00"))
w = run(ts, 2, nextday=True, awaiting=A + timedelta(days=1))
check("13 dün işaret varsa açık kalan sayılır", w["days"][2]["carried"] == 2 and "bekleniyor" not in w["text"], w["text"])
e = run([mk(0), mk(6, (2, "20:00"))], 9)
check("14 biten hafta + hafta sonrası işaret", "1 açık görevle" in e["text"] and e["days"][6]["own_groups"][0]["kind"] == "late", e["text"])
check("15 görev yoksa / hafta başlamadıysa yok", run([], 2) is None and run([mk(0)], -1) is None)
print("GREEN" if not fails else f"{fails} FAIL")
sys.exit(1 if fails else 0)

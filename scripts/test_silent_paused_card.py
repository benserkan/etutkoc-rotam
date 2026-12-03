"""Hareketsizlikten duraklatilan ogrenci koc ekranindan kaybolmaz (2026-12-03).

Calistir: PYTHONPATH=. python scripts/test_silent_paused_card.py
"""
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone

from scripts import test_api_v2_pool_student as base
from app.database import SessionLocal
from app.models import User
from app.services import student_flags
from app.services.rate_limit import get_login_limiter

check = base.check
TODAY = date.today()
NOW = datetime.now(timezone.utc)


def _pause(uid, reason):
    with SessionLocal() as db:
        u = db.get(User, uid)
        u.is_paused, u.pause_reason = reason is not None, reason
        u.paused_at = NOW - timedelta(days=5) if reason else None
        u.last_seen_at = NOW - timedelta(days=26)
        u.created_at = NOW - timedelta(days=90)
        db.commit()


def _rep(uid):
    with SessionLocal() as db:
        return student_flags.evaluate_flags(db, db.get(User, uid), TODAY)


def main() -> int:
    get_login_limiter().reset()
    d = base.seed()
    print(f"\n=== sessiz ogrenci karti - {base.PFX} ===\n")
    try:
        _pause(d["st"], "auto_inactivity")
        r = _rep(d["st"])
        check("1 havuz ogrencisi: tek kirmizi kart", [w.code for w in r.primary] == ["pool_inactive_paused"] and r.level == "red", str([w.code for w in r.primary]))
        check("2 baslik gun sayisini soyler", "gündür sessiz" in r.headline, r.headline)
        check("3 diger uyarilar susar + veli rengi yesil", not r.secondary and r.parent_level == "green")
        _pause(d["gg"], "auto_inactivity")
        with SessionLocal() as db:   # yakin tarihte programi vardi (yoksa mola onerisi cikar)
            from app.models import Task, TaskStatus
            db.add(Task(student_id=d["gg"], date=TODAY - timedelta(days=20), title="Eski program", type="other",
                        is_draft=False, status=TaskStatus.COMPLETED))
            db.commit()
        r = _rep(d["gg"])
        check("4 gun gun ogrenci: inactive_paused + programi yok", [w.code for w in r.primary] == ["inactive_paused"] and "programı yok" in r.headline, r.headline)
        _pause(d["st"], "summer_break")
        r = _rep(d["st"])
        check("5 yaz molasi sessiz kalir", not r.primary and r.headline == "Takip duraklatıldı", r.headline)
        _pause(d["st"], "manual")
        check("6 elle duraklatma sessiz kalir", not _rep(d["st"]).primary)

        _pause(d["st"], "auto_inactivity")
        t = base.login(f"{base.PFX}_t@test.invalid")
        r = t.get("/api/v2/teacher/dashboard/warnings-feed")
        rows = r.json().get("rows", []) if r.status_code == 200 else []
        mine = [x for x in rows if x.get("student_id") == d["st"]]
        check("7 pano uyari akisinda gorunur + havuza gider",
              len(mine) == 1 and mine[0].get("code") == "pool_inactive_paused" and mine[0].get("link", "").endswith("/pool"),
              str(mine)[:200] or r.text[:200])
        r = t.get("/api/v2/teacher/students?risk=ok")
        ids = [x["id"] for x in r.json().get("items", r.json().get("rows", []))] if r.status_code == 200 else None
        check("8 'yolunda' listesinde degil", ids is not None and d["st"] not in ids, r.text[:150])
        _pause(d["st"], "summer_break")
        r = t.get("/api/v2/teacher/dashboard/warnings-feed")
        check("9 yaz molasinda akista yok", not [x for x in r.json().get("rows", []) if x.get("student_id") == d["st"]])
    finally:
        base.cleanup()
    print(f"\n{base.passed}/{base.passed + len(base.failed)} gecti")
    if base.failed:
        print("Basarisiz:", base.failed)
    return 0 if not base.failed else 1


if __name__ == "__main__":
    sys.exit(main())

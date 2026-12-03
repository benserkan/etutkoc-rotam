"""Genel mola (2026-12-03): gerekceli mola, 'Molada' suzgeci, programla kendiliginden bitis.

Calistir: PYTHONPATH=. python scripts/test_student_break.py
"""
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone

from scripts import test_api_v2_pool_student as base
from app.database import SessionLocal
from app.models import Task, User
from app.services import pause, student_flags
from app.services.rate_limit import get_login_limiter

check = base.check
TODAY = date.today()


def _u(uid):
    with SessionLocal() as db:
        u = db.get(User, uid)
        return u.is_paused, u.pause_reason


def main() -> int:
    get_login_limiter().reset()
    d = base.seed()
    print(f"\n=== genel mola - {base.PFX} ===\n")
    try:
        t = base.login(f"{base.PFX}_t@test.invalid")
        gg, st = d["gg"], d["st"]
        r = t.post(f"/api/v2/teacher/students/{gg}/pause", json={"reason": "break"})
        prof = r.json()["data"]["student"] if r.status_code == 200 else {}
        check("1 gerekceli mola: 'Koçluğa ara verdi'", prof.get("is_paused") is True and prof.get("pause_label") == "Koçluğa ara verdi", r.text[:200])
        r = t.post(f"/api/v2/teacher/students/{gg}/pause", json={"reason": "uydurma"})
        check("2 gecersiz gerekce 422", r.status_code == 422)
        r = t.post(f"/api/v2/teacher/students/{gg}/pause", json={"reason": "not_started"})
        check("3 gerekce degistirilebilir", _u(gg) == (True, "not_started"), str(_u(gg)))

        ids = lambda q: [x["id"] for x in t.get(f"/api/v2/teacher/students?page_size=100&{q}").json()["items"]]  # noqa: E731
        check("4 'aktif' listesinde yok, 'molada' listesinde var", gg not in ids("status=aktif") and gg in ids("status=molada") and st in ids("status=aktif"))
        row = next(x for x in t.get("/api/v2/teacher/students?page_size=100&status=molada").json()["items"] if x["id"] == gg)
        check("5 satirda gerekce etiketi", row.get("pause_label") == "Henüz başlamadı", str(row.get("pause_label")))
        with SessionLocal() as db:
            rep = student_flags.evaluate_flags(db, db.get(User, gg), TODAY)
        check("6 molada uyari yok", not rep.primary and rep.headline == "Takip duraklatıldı")

        # sistem duraklatmasinin uzerine koc molasi yazilir
        with SessionLocal() as db:
            u = db.get(User, st); u.is_paused, u.pause_reason = True, "auto_inactivity"; db.commit()
        t.post(f"/api/v2/teacher/students/{st}/pause", json={"reason": "break"})
        check("7 sistem duraklatmasi -> koc molasi", _u(st) == (True, "break"), str(_u(st)))

        # giris yapan moladaki ogrenci: mola surer
        s = base.login(f"{base.PFX}_s@test.invalid")
        check("8 ogrenci giris yapinca mola bitmez", _u(st) == (True, "break") and s is not None)

        # havuz donemi acilinca mola biter
        from app.models import StudyPeriod
        with SessionLocal() as db:
            for p in db.query(StudyPeriod).filter(StudyPeriod.student_id == st, StudyPeriod.status == "acik").all():
                p.status, p.closed_on = "kapandi", TODAY
            db.commit()
        r = t.post(f"/api/v2/teacher/students/{st}/pool/periods", json={"opened_on": TODAY.isoformat()})
        check("9 havuz donemi acilinca mola kendiliginden biter", r.status_code == 200 and _u(st) == (False, None), f"{r.status_code} {_u(st)}")

        # gun gun: taslak gorev bitirmez, yayin bitirir
        fut = (TODAY + timedelta(days=2)).isoformat()
        r = t.post(f"/api/v2/teacher/students/{gg}/tasks", json={"date": fut, "type": "other", "title": "Deneme · tekrar", "items": []})
        check("10 taslak gorev molayi bitirmez", r.status_code in (200, 201) and _u(gg)[0] is True, f"{r.status_code} {r.text[:150]}")
        r = t.post(f"/api/v2/teacher/students/{gg}/publish-day", json={"task_date": fut})
        check("11 program yayinlaninca mola kendiliginden biter", r.status_code == 200 and _u(gg) == (False, None), f"{r.status_code} {_u(gg)}")

        t.post(f"/api/v2/teacher/students/{gg}/pause", json={"reason": "break"})
        r = t.post(f"/api/v2/teacher/students/{gg}/tasks", json={"date": TODAY.isoformat(), "type": "other", "title": "Bugun · tekrar", "items": []})
        check("12 bugune (yayinda) gorev verilince mola biter", r.status_code in (200, 201) and _u(gg) == (False, None), f"{r.status_code} {_u(gg)}")

        t.post(f"/api/v2/teacher/students/{gg}/pause")
        check("13 govdesiz istek = yaz molasi (eski istemci)", _u(gg) == (True, "summer_break"), str(_u(gg)))
        r = t.post(f"/api/v2/teacher/students/{gg}/resume")
        check("14 elle 'Takibe devam'", _u(gg) == (False, None))
        with SessionLocal() as db:
            db.query(Task).filter(Task.student_id == gg).delete(synchronize_session=False); db.commit()
    finally:
        base.cleanup()
    print(f"\n{base.passed}/{base.passed + len(base.failed)} gecti")
    if base.failed:
        print("Basarisiz:", base.failed)
    return 0 if not base.failed else 1


if __name__ == "__main__":
    sys.exit(main())

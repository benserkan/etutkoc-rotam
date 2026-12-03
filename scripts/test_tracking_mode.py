"""Takip bicimi kurali (2026-12-03): program / deneme / seans / hicbiri.

Calistir: PYTHONPATH=. python scripts/test_tracking_mode.py
"""
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone

from scripts import test_api_v2_pool_student as base
from app.database import SessionLocal
from app.models import StudyPeriod, Task, TaskStatus, User
from app.models.exam_result import ExamResult, ExamSection
from app.services import pause, student_flags, tracking_mode as tm
from app.services.risk_analysis import compute_risk_score
from app.services.rate_limit import get_login_limiter

check = base.check
TODAY = date.today()
NOW = datetime.now(timezone.utc)


def _reset(uid, *, age=120, paused=None):
    with SessionLocal() as db:
        u = db.get(User, uid)
        u.created_at = NOW - timedelta(days=age)
        u.last_seen_at = NOW - timedelta(days=60)
        u.is_paused, u.pause_reason = paused is not None, paused
        db.query(Task).filter(Task.student_id == uid, Task.pool_item_id.is_(None)).delete(synchronize_session=False)
        db.query(ExamResult).filter(ExamResult.student_id == uid).delete(synchronize_session=False)
        db.commit()


def _task(uid, ago, done=False):
    with SessionLocal() as db:
        db.add(Task(student_id=uid, date=TODAY - timedelta(days=ago), title="Tekrar", type="other", is_draft=False,
                    status=TaskStatus.COMPLETED if done else TaskStatus.PENDING))
        db.commit()


def _exam(uid, ago, net=50.0):
    with SessionLocal() as db:
        db.add(ExamResult(student_id=uid, title=f"Deneme {ago}", exam_date=TODAY - timedelta(days=ago),
                          section=ExamSection.TYT, total_correct=60, total_wrong=20, total_blank=40, net=net))
        db.commit()


def _eval(uid):
    with SessionLocal() as db:
        u = db.get(User, uid)
        return tm.resolve(db, u, TODAY), student_flags.evaluate_flags(db, u, TODAY), compute_risk_score(db, student=u)


def main() -> int:
    get_login_limiter().reset()
    d = base.seed()
    gg, st = d["gg"], d["st"]
    print(f"\n=== takip bicimi - {base.PFX} ===\n")
    try:
        _reset(gg); _task(gg, 5)
        t, rep, risk = _eval(gg)
        check("1 program 5 gun once bitti -> program, 'Programı yok' kirmizi", t.mode == "program" and [w.code for w in rep.primary][:1] == ["program_none"], f"{t.mode} {[w.code for w in rep.primary]}")

        _exam(gg, 2)
        t, rep, _ = _eval(gg)
        check("2 program tazeyken deneme girilse de program takibi surer", t.mode == "program" and "program_none" in [w.code for w in rep.primary], t.mode)

        _reset(gg); _task(gg, 30); _exam(gg, 3); _exam(gg, 10, net=49.0)
        t, rep, risk = _eval(gg)
        codes = [w.code for w in rep.primary + rep.secondary]
        check("3 program 30 gun once, deneme giriliyor -> deneme takibi", t.mode == "deneme", t.mode)
        check("4 program/katilim uyarisi yok, bilgi satiri var", "program_none" not in codes and "tracking_light" in codes and rep.headline == "Deneme takibi", f"{codes} {rep.headline}")
        check("5 risk 'yolunda'", risk.level == "ok", risk.level)

        _reset(gg); _task(gg, 30); _exam(gg, 3, net=30.0); _exam(gg, 10, net=50.0)
        t, rep, _ = _eval(gg)
        check("6 deneme takibinde net dususu uyarisi calisir", [w.code for w in rep.primary] == ["exam_drop"], str([w.code for w in rep.primary]))

        _reset(gg); _exam(gg, 25); _exam(gg, 32); _exam(gg, 39); _exam(gg, 46)
        t, rep, _ = _eval(gg)
        check("7 deneme ritmi kesildi (olagan 7 gun, 25 gundur yok)", [w.code for w in rep.primary] == ["exam_gap"], str([w.code for w in rep.primary]))

        _reset(gg); _task(gg, 60)
        t, rep, risk = _eval(gg)
        check("8 45 gundur hicbir sey yok -> sari mola onerisi", t.mode == "yok" and [w.code for w in rep.primary] == ["break_suggest"] and rep.level == "amber", f"{t.mode} {[w.code for w in rep.primary]}")
        check("9 mola onerisinde risk kirmizi degil", risk.level == "ok", risk.level)

        _reset(gg, age=5)
        t, rep, _ = _eval(gg)
        check("10 yeni hesapta mola onerisi cikmaz", "break_suggest" not in [w.code for w in rep.primary], str([w.code for w in rep.primary]))

        # hareketsizlikten duraklatilmis + deneme takibi -> 'sessiz' karti yok (Taha vakasi)
        with SessionLocal() as db:
            for p in db.query(StudyPeriod).filter(StudyPeriod.student_id == st).all():
                p.status, p.closed_on = "otomatik", TODAY - timedelta(days=25)
            db.commit()
        _reset(st, paused="auto_inactivity"); _exam(st, 3); _exam(st, 12)
        t, rep, _ = _eval(st)
        check("11 havuz + duraklatilmis + deneme giriliyor -> deneme takibi, kirmizi kart yok", t.mode == "deneme" and not [w for w in rep.primary if w.level == "red"], f"{t.mode} {[w.code for w in rep.primary]}")

        # program var ama ogrenci yok -> kirmizi sessiz karti kalir
        _reset(gg, paused="auto_inactivity"); _task(gg, -2)
        t, rep, _ = _eval(gg)
        check("12 programi var, ogrenci haftalardir yok -> kirmizi 'sessiz' karti", [w.code for w in rep.primary] == ["inactive_paused"] and rep.level == "red", str([w.code for w in rep.primary]))

        # deneme girisi canli sinyal
        _reset(gg); _exam(gg, 1)
        with SessionLocal() as db:
            sig = pause.get_last_activity_signal(db, db.get(User, gg))
        check("13 deneme girisi 'canli sinyal' sayilir", sig is not None and (NOW - sig).days <= 1, str(sig))

        _reset(gg); _task(gg, 60)
        tc = base.login(f"{base.PFX}_t@test.invalid")
        rows = tc.get("/api/v2/teacher/dashboard/warnings-feed").json().get("rows", [])
        mine = [x for x in rows if x.get("student_id") == gg]
        check("14 pano: mola onerisi karti molaya alma penceresine goturur", len(mine) == 1 and mine[0]["code"] == "break_suggest" and mine[0]["link"].endswith("?mola=1"), str(mine)[:200])
    finally:
        with SessionLocal() as db:
            db.query(ExamResult).filter(ExamResult.student_id.in_([gg, st])).delete(synchronize_session=False)
            db.query(Task).filter(Task.student_id.in_([gg, st])).delete(synchronize_session=False)
            db.commit()
        base.cleanup()
    print(f"\n{base.passed}/{base.passed + len(base.failed)} gecti")
    if base.failed:
        print("Basarisiz:", base.failed)
    return 0 if not base.failed else 1


if __name__ == "__main__":
    sys.exit(main())

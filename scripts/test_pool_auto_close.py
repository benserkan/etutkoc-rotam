"""Havuz donemi kendiliginden kapanis (2026-12-02).

Kural: beklenen seans gununden (ya da donemdeki son hareketten) 7 gun gecince gece isi donemi
'otomatik' kapatir; devir listesi cikmaz; tempo tabanina girmez; tek uyari 'Programi yok'.

Calistir: PYTHONPATH=. python scripts/test_pool_auto_close.py
"""
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone

from scripts import test_api_v2_pool_student as base
from app.database import SessionLocal
from app.models import PoolItem, StudyPeriod, Task, User
from app.services import pool_cron, pool_flags, pool_mode as pm
from app.services.rate_limit import get_login_limiter

check = base.check
TODAY = date.today()
NOW = datetime.now(timezone.utc)


def _set(pid, opened_ago, expected_ago, item_ago=None):
    with SessionLocal() as db:
        p = db.get(StudyPeriod, pid)
        p.status, p.closed_on, p.note = "acik", None, None
        p.opened_on = TODAY - timedelta(days=opened_ago)
        p.expected_next_on = TODAY - timedelta(days=expected_ago)
        for it in p.items:
            it.created_at = NOW - timedelta(days=item_ago if item_ago is not None else opened_ago)
        db.commit()


def main() -> int:
    get_login_limiter().reset()
    d = base.seed()
    print(f"\n=== havuz kendiliginden kapanis - {base.PFX} ===\n")
    try:
        with SessionLocal() as db:   # onceki cup gorevleri hareket sayilmasin
            ids = [i.id for i in db.query(PoolItem).filter(PoolItem.period_id == d["pid"]).all()]
            db.query(Task).filter(Task.pool_item_id.in_(ids)).delete(synchronize_session=False)
            db.commit()

        _set(d["pid"], 13, 6)
        with SessionLocal() as db:
            check("A1 beklenen seanstan 6 gun sonra kapanmaz",
                  pm.auto_close_due(db, db.get(StudyPeriod, d["pid"]), TODAY) is None)

        _set(d["pid"], 14, 7, item_ago=2)
        with SessionLocal() as db:
            check("A2 koc 2 gun once kalem eklediyse sure oradan sayilir (kapanmaz)",
                  pm.auto_close_due(db, db.get(StudyPeriod, d["pid"]), TODAY) is None)

        _set(d["pid"], 14, 7)
        with SessionLocal() as db:
            p = db.get(StudyPeriod, d["pid"])
            it = p.items[0]
            db.add(Task(student_id=d["st"], date=TODAY - timedelta(days=3), title="kap", type="test",
                        pool_item_id=it.id, is_draft=False))
            db.commit()
        with SessionLocal() as db:
            check("A3 ogrenci 3 gun once kaba aldiysa kapanmaz",
                  pm.auto_close_due(db, db.get(StudyPeriod, d["pid"]), TODAY) is None)
            db.query(Task).filter(Task.pool_item_id.in_(ids)).delete(synchronize_session=False)
            db.commit()

        with SessionLocal() as db:
            sig_before = pm.topic_pool_signals(db, d["st"])
        with SessionLocal() as db:   # uyarilari duraklatilmis ogrencide de kapanmali (Taha/Boran vakasi)
            db.get(User, d["st"]).is_paused = True
            db.commit()
        out = pool_cron.daily_close(SessionLocal(), now=NOW)
        with SessionLocal() as db:
            db.get(User, d["st"]).is_paused = False
            db.commit()
        with SessionLocal() as db:
            p = db.get(StudyPeriod, d["pid"])
            check("B1 gece isi donemi 'otomatik' kapatir", p.status == "otomatik" and out["auto_closed"] >= 1, str(out))
            check("B2 kapanis gunu = beklenen seans gunu", p.closed_on == TODAY - timedelta(days=7), str(p.closed_on))
            check("B3 kalemler silinmez (gecmiste kalir)", len([i for i in p.items if i.removed_at is None]) >= 1)
            check("B4 doneme not dusulur", bool(p.note) and "kendiliğinden" in p.note)
            src, cands = pm.carry_candidates(db, d["st"])
            check("C1 devir listesi cikmaz", cands == [])
            sig = pm.topic_pool_signals(db, d["st"])
            check("C2 mufredatta 'planlandi' sinyali duser", not sig.planned, f"once={dict(sig_before.planned)}")
            st = db.get(User, d["st"])
            st.created_at = NOW - timedelta(days=60)
            db.commit()
            rep = pool_flags.evaluate_pool_flags(db, st, TODAY)
            codes = [w.code for w in rep.primary + rep.secondary]
            check("D1 tek uyari: Programi yok", codes == ["pool_no_period"] and rep.primary[0].title == "Programı yok", str(codes))
            check("D2 tempo tabanina girmez", p.id not in [x.id for x in pool_flags._closed_periods(db, d["st"], before=None, limit=10)])

        t = base.login(f"{base.PFX}_t@test.invalid")
        r = t.get(f"/api/v2/teacher/students/{d['st']}/pool")
        j = r.json()
        check("E1 koc paketi: auto_closed_on + devir adayi yok",
              r.status_code == 200 and j.get("auto_closed_on") == (TODAY - timedelta(days=7)).isoformat()
              and j.get("carry_candidates") == [], r.text[:200])
        r = t.post(f"/api/v2/teacher/students/{d['st']}/pool/periods", json={"opened_on": TODAY.isoformat()})
        check("E2 koc yeni donemi acar", r.status_code == 200, r.text[:200])

        # normal seans kapanisinda devir SURER
        with SessionLocal() as db:
            np_ = pm.get_open_period(db, d["st"])
            st, coach = db.get(User, d["st"]), db.get(User, d["coach"])
            sub_id = db.query(PoolItem).filter(PoolItem.period_id == d["pid"]).first().subject_id
            from app.models import Subject
            pm.add_item(db, period=np_, student=st, subject=db.get(Subject, sub_id),
                        quantity=3, unit="sayfa", label="devir denemesi")
            pm.close_period(db, np_, closed_on=TODAY)
            db.commit()
            _s, cands = pm.carry_candidates(db, d["st"])
            check("F1 seansla kapanan donemde devir listesi cikar", len(cands) == 1, str(len(cands)))
    finally:
        base.cleanup()
    print(f"\n{base.passed}/{base.passed + len(base.failed)} gecti")
    if base.failed:
        print("Basarisiz:", base.failed)
    return 0 if not base.failed else 1


if __name__ == "__main__":
    sys.exit(main())

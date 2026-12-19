"""Havuz — seans günü sahipliği + erken seansta devir (2026-12-19, Taha #84 vakası).

Vaka: 11→17 Ara dönemi; seans 17 Ara (Per). Öğrenci seanstan önce aynı gün eski dönemin kalemlerinden
2 görev işaretledi; yeni dönem 17 Ara'da açıldı. Genel sekmesi bu işi YENİ döneme sayıp "2/2 · 3 test"
gösteriyor, havuz İzle "kap boş" diyordu. Ayrıca erken seansta kapta açık görev devredilip öğrenci
eski görevi sonradan bitirirse aynı iş yeni havuzda ikinci kez isteniyordu.

Kural: kap görevi, kalemini aldığı döneme sayılır (her yüzey). Devredilmiş kalemin eski görevi
sonradan işaretlenirse yeni dönemdeki devir kalemi o kadar azalır (geri alınırsa geri gelir).

Çalıştır: PYTHONPATH=. python scripts/test_pool_session_day_ownership.py
"""
from __future__ import annotations

import os
import secrets
import sys
from datetime import date, datetime, timedelta, timezone

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import delete as sa_delete  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.models import (  # noqa: E402
    CoachingSession, PoolItem, StudyPeriod, Subject, Task, TaskBookItem, TaskStatus, Topic, Track, User, UserRole,
)
from app.models.curriculum import ExamSection  # noqa: E402
from app.services import pool_mode as pm, weekly_progress as wp  # noqa: E402

PFX = f"psd_{secrets.token_hex(3)}"
NOW = datetime.now(timezone.utc)
passed = 0
failed: list[str] = []
ids: dict = {"users": [], "subjects": []}


def check(label, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  [PASS] {label}")
    else:
        failed.append(label)
        print(f"  [FAIL] {label}  ({detail})")


def _user(db, tag, role, **kw):
    u = User(email=f"{PFX}_{tag}@test.invalid", password_hash="x", full_name=tag, role=role, is_active=True,
             created_at=NOW - timedelta(days=200), **kw)
    db.add(u)
    db.flush()
    ids["users"].append(u.id)
    return u


def _cup(db, it, day, count, done: int | None):
    t = pm.put_in_cup(db, item=it, day=day, count=count)
    if done is not None:
        _mark(db, t, it, done)
    return t


def _mark(db, t, it, done):
    for bi in t.book_items:
        bi.completed_count = done
    t.status = TaskStatus.COMPLETED if done >= sum(bi.planned_count for bi in t.book_items) else (
        TaskStatus.PARTIAL if done else TaskStatus.PENDING)
    t.completed_at = NOW if done else None
    db.flush()
    pm.sync_item_progress(db, it)


def _world(db, coach, tag, session_day: date):
    s = _user(db, tag, UserRole.STUDENT, teacher_id=coach.id, grade_level=12, track=Track.SAYISAL,
              program_mode="havuz")
    sub = Subject(name=f"{PFX} {tag} TYT Kimya", teacher_id=coach.id, exam_section=ExamSection.TYT)
    db.add(sub)
    db.flush()
    ids["subjects"].append(sub.id)
    top = Topic(subject_id=sub.id, name="Asitler", order=1, teacher_id=coach.id)
    top2 = Topic(subject_id=sub.id, name="Gazlar", order=2, teacher_id=coach.id)
    db.add_all([top, top2])
    db.flush()
    p8 = pm.open_period(db, student=s, coach=coach, opened_on=date(2026, 12, 11), expected_next_on=date(2026, 12, 18))
    asit = pm.add_item(db, period=p8, student=s, subject=sub, quantity=5, unit="test", topic=top)
    gaz = pm.add_item(db, period=p8, student=s, subject=sub, quantity=4, unit="test", topic=top2)
    _cup(db, gaz, date(2026, 12, 12), 2, 2)
    return s, sub, top, p8, asit, gaz


def cleanup():
    with SessionLocal() as db:
        u = ids["users"]
        tids = [r[0] for r in db.query(Task.id).filter(Task.student_id.in_(u)).all()]
        if tids:
            db.execute(sa_delete(TaskBookItem).where(TaskBookItem.task_id.in_(tids)))
        db.execute(sa_delete(Task).where(Task.student_id.in_(u)))
        db.execute(sa_delete(PoolItem).where(PoolItem.student_id.in_(u)))
        db.execute(sa_delete(StudyPeriod).where(StudyPeriod.student_id.in_(u)))
        db.execute(sa_delete(CoachingSession).where(CoachingSession.student_id.in_(u)))
        db.execute(sa_delete(Topic).where(Topic.subject_id.in_(ids["subjects"])))
        db.execute(sa_delete(Subject).where(Subject.id.in_(ids["subjects"])))
        db.execute(sa_delete(User).where(User.id.in_(u)))
        db.commit()


def main() -> int:
    from app.routes.api_v2.pool_student import period_detail_response

    print(f"\n=== Havuz seans günü sahipliği ({PFX}) ===\n")
    try:
        with SessionLocal() as db:
            coach = _user(db, "koc", UserRole.TEACHER)

            # A) Taha: seans günü eski dönemin kalemleriyle 2 görev → yeni dönem açılır
            sday = date(2026, 12, 17)
            s, sub, top, p8, asit, gaz = _world(db, coach, "taha", sday)
            _cup(db, gaz, sday, 2, 2)
            p9, _ = pm.finish_session(db, student=s, coach=coach, period=p8, closed_on=sday,
                                      expected_next_on=sday + timedelta(days=7), carry=[(asit.id, None)],
                                      record_session=True, agenda="x", coach_note=None, next_change=None, mood=None)
            today = date(2026, 12, 19)
            w = wp.build_weekly_progress(db, s, today=today)
            d17 = next(x for x in w["days"] if x["date"] == sday.isoformat())
            check("A1 Genel: hafta = yeni dönem (17–23 Ara)", w["week"]["start"] == sday.isoformat(), w["week"])
            check("A2 seans günü yeni dönemde 0/0 (eski dönemin işi buraya sayılmaz)",
                  d17["total"] == 0 and d17["done"] == 0, d17)
            check("A3 seans günü notu: önceki dönemde 1/1 görev", d17.get("prev_period") == {
                "total": 1, "done": 1, "titles": d17["prev_period"]["titles"]} if d17.get("prev_period") else False, d17)
            check("A4 'Bu dönem' test kartı 0 test (eski dönemin 2 testi sayılmaz)",
                  w["headline"]["test_done"]["value"] in (0, None), w["headline"]["test_done"])
            old_det = period_detail_response(db, p8, audience="teacher", today=today)
            od = next(x for x in old_det.days if x.date == sday.isoformat())
            check("A5 eski dönem Gün gün: 17 Ara görevi orada", len(od.tasks) == 1 and od.other_period_tasks == 0, od)
            new_det = period_detail_response(db, p9, audience="teacher", today=today)
            nd = next(x for x in new_det.days if x.date == sday.isoformat())
            check("A6 yeni dönem Gün gün: 17 Ara 'kap boş' değil, başka dönemde 1 görev",
                  len(nd.tasks) == 0 and nd.other_period_tasks == 1 and nd.other_period_done == 1, nd)
            n18 = next(x for x in new_det.days if x.date == "2026-12-18")
            check("A7 gerçekten boş gün etkilenmez (18 Ara)", n18.other_period_tasks == 0 and not n18.tasks, n18)

            # B) Erken seans: kapta açık 5 test, devredildi; öğrenci sonradan bitiriyor
            eday = date(2026, 12, 15)
            s2, sub2, top2, q8, asit2, _gaz2 = _world(db, coach, "erken", eday)
            open_t = _cup(db, asit2, eday, 5, None)
            check("B0 seans öncesi kapta açık 5 test", pm._open_cup_units(db, asit2) == 5)
            q9, _ = pm.finish_session(db, student=s2, coach=coach, period=q8, closed_on=eday,
                                      expected_next_on=eday + timedelta(days=7), carry=[(asit2.id, None)],
                                      record_session=True, agenda="x", coach_note=None, next_change=None, mood=None)
            child = db.query(PoolItem).filter(PoolItem.parent_item_id == asit2.id).one()
            check("B1 devredilen kalem 5 test", child.quantity == 5 and child.removed_at is None, child.quantity)
            _mark(db, open_t, asit2, 3)
            db.refresh(child)
            check("B2 öğrenci eski görevde 3 test bitirdi → yeni kalem 2 teste indi", child.quantity == 2, child.quantity)
            _mark(db, open_t, asit2, 0)
            db.refresh(child)
            check("B3 geri aldı → yeni kalem yeniden 5", child.quantity == 5, child.quantity)
            _mark(db, open_t, asit2, 5)
            db.refresh(child)
            check("B4 hepsini bitirdi → yeni dönemden kendiliğinden çekildi (rehber kaldırması değil)",
                  child.removed_at is not None and child.removed_by_id is None, (child.quantity, child.removed_at))
            sm = pm.period_summary(db, q9, today)
            check("B5 yeni dönem toplamı devredilen işi içermez", sm.total_units == 0, sm.total_units)
            _mark(db, open_t, asit2, 4)
            db.refresh(child)
            check("B6 bir testi geri aldı → kalem 1 testle geri geldi", child.removed_at is None and child.quantity == 1,
                  (child.quantity, child.removed_at))

            # C) Yeni dönemde kaba alınmış devir kalemi: kaptaki açık birimin altına inmez
            _mark(db, open_t, asit2, 0)
            db.refresh(child)
            ct = _cup(db, child, date(2026, 12, 16), 4, None)
            _mark(db, open_t, asit2, 5)
            db.refresh(child)
            check("C1 devir kalemi kapta 4 test açıkken eski iş bitse de 4'ün altına inmez",
                  child.removed_at is None and child.quantity == 4, (child.quantity, child.removed_at))
            db.delete(ct.book_items[0])
            db.delete(ct)
            db.flush()

            # D) Rehberin elle kaldırdığı devir kalemine dokunulmaz
            s3, _sub3, _t3, r8, asit3, _g3 = _world(db, coach, "elle", eday)
            open3 = _cup(db, asit3, eday, 5, None)
            r9, _ = pm.finish_session(db, student=s3, coach=coach, period=r8, closed_on=eday,
                                      expected_next_on=eday + timedelta(days=7), carry=[(asit3.id, None)],
                                      record_session=True, agenda="x", coach_note=None, next_change=None, mood=None)
            ch3 = db.query(PoolItem).filter(PoolItem.parent_item_id == asit3.id).one()
            pm.remove_item(db, ch3, coach)
            _mark(db, open3, asit3, 5)
            _mark(db, open3, asit3, 0)
            db.refresh(ch3)
            check("D1 rehberin kaldırdığı kalem geri gelmez", ch3.removed_at is not None and ch3.removed_by_id == coach.id)

            # E) Açık dönemde normal işaretleme devir kalemi üretmez / etkilemez
            s4, _sub4, _t4, o8, asit4, _g4 = _world(db, coach, "acik", eday)
            _cup(db, asit4, eday, 2, 2)
            check("E1 açık dönemde kalem sayacı normal (2/5)", asit4.completed == 2 and asit4.quantity == 5)
            db.rollback()
    finally:
        cleanup()
    print(f"\n{passed} geçti, {len(failed)} kaldı")
    for f in failed:
        print("  -", f)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Havuz — aksaklık sonrası telafi (2026-12-19, Taha #84 giriş sorunu).

1) Öğrenci yanıtı: geriye yazılabilir günlerden kabı boş kalanlar (`missed_days`)
2) Geçmiş güne sonradan yazılan kayıt "toplu işaretleme" sayılmaz; koça bilgi satırı (pool_backfill)
6) Seans günü (işi önceki döneme sayılan gün) yeni dönemde boş gün sayılmaz
3) Rehber öğrenci adına açık dönemin istediği gününe kayıt yazar (2 gün sınırı yok)
4) Mazeretli gün: boş gün / düzenlilik / sessizlik uyarısına girmez; kaldırılınca geri gelir

Çalıştır: PYTHONPATH=. python scripts/test_pool_missed_day_recovery.py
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

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import delete as sa_delete  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    CoachingSession, PoolItem, StudyPeriod, Subject, Task, TaskBookItem, TaskStatus, Topic, Track, User, UserRole,
)
from app.models.curriculum import ExamSection  # noqa: E402
from app.models.pool import PoolExcusedDay  # noqa: E402
from app.models.suspicious_ip import SuspiciousIp  # noqa: E402
from app.services import pool_flags, pool_metrics, pool_mode as pm, weekly_progress as wp  # noqa: E402
from app.services.security import hash_password  # noqa: E402

PFX = f"pmd_{secrets.token_hex(3)}"
PWD = "Telafi!Test2026"
TODAY = date.today()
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
    u = User(email=f"{PFX}_{tag}@test.invalid", password_hash=hash_password(PWD), full_name=tag, role=role,
             is_active=True, created_at=NOW - timedelta(days=200), email_verified_at=NOW, **kw)
    db.add(u)
    db.flush()
    ids["users"].append(u.id)
    return u


def _done_cup(db, it, day, n, created_at: datetime, completed_at: datetime):
    t = pm.put_in_cup(db, item=it, day=day, count=n)
    for bi in t.book_items:
        bi.completed_count = bi.planned_count
    t.status = TaskStatus.COMPLETED
    t.created_at = created_at
    t.completed_at = completed_at
    db.flush()
    pm.sync_item_progress(db, it)
    return t


def seed():
    with SessionLocal() as db:
        coach = _user(db, "koc", UserRole.TEACHER)
        s = _user(db, "ogr", UserRole.STUDENT, teacher_id=coach.id, grade_level=12, track=Track.SAYISAL,
                  program_mode="havuz")
        sub = Subject(name=f"{PFX} TYT Matematik", teacher_id=coach.id, exam_section=ExamSection.TYT)
        db.add(sub)
        db.flush()
        ids["subjects"].append(sub.id)
        tops = [Topic(subject_id=sub.id, name=f"Konu {i}", order=i, teacher_id=coach.id) for i in range(1, 6)]
        db.add_all(tops)
        db.flush()
        # önceki dönem: 10 gün önce → 4 gün önce (seans), yeni dönem 4 gün önce açıldı
        d_open, d_sess = TODAY - timedelta(days=10), TODAY - timedelta(days=4)
        p1 = pm.open_period(db, student=s, coach=coach, opened_on=d_open, expected_next_on=d_sess)
        old = pm.add_item(db, period=p1, student=s, subject=sub, quantity=6, unit="test", topic=tops[0])
        _done_cup(db, old, d_open + timedelta(days=1), 3, NOW - timedelta(days=9), NOW - timedelta(days=9))
        # seans günü, seanstan önce eski dönemden 2 test
        _done_cup(db, old, d_sess, 2, NOW - timedelta(days=4), NOW - timedelta(days=4))
        p2, _ = pm.finish_session(db, student=s, coach=coach, period=p1, closed_on=d_sess,
                                  expected_next_on=TODAY + timedelta(days=3), carry=[], record_session=True,
                                  agenda="x", coach_note=None, next_change=None, mood=None)
        items = [pm.add_item(db, period=p2, student=s, subject=sub, quantity=10, unit="test", topic=t) for t in tops[1:]]
        # 3 gün önce çalıştı; dün ve 2 gün önce hiçbir şey yok (giriş sorunu)
        _done_cup(db, items[0], TODAY - timedelta(days=3), 3, NOW - timedelta(days=3), NOW - timedelta(days=3))
        s.last_seen_at = NOW - timedelta(days=3)
        db.commit()
        return {"coach": coach.id, "coach_email": coach.email, "sid": s.id, "semail": s.email,
                "p1": p1.id, "p2": p2.id, "items": [i.id for i in items], "sess": d_sess}


def cleanup():
    with SessionLocal() as db:
        u = ids["users"]
        tids = [r[0] for r in db.query(Task.id).filter(Task.student_id.in_(u)).all()]
        if tids:
            db.execute(sa_delete(TaskBookItem).where(TaskBookItem.task_id.in_(tids)))
        db.execute(sa_delete(Task).where(Task.student_id.in_(u)))
        db.execute(sa_delete(PoolExcusedDay).where(PoolExcusedDay.student_id.in_(u)))
        db.execute(sa_delete(PoolItem).where(PoolItem.student_id.in_(u)))
        db.execute(sa_delete(StudyPeriod).where(StudyPeriod.student_id.in_(u)))
        db.execute(sa_delete(CoachingSession).where(CoachingSession.student_id.in_(u)))
        db.execute(sa_delete(Topic).where(Topic.subject_id.in_(ids["subjects"])))
        db.execute(sa_delete(Subject).where(Subject.id.in_(ids["subjects"])))
        db.execute(sa_delete(SuspiciousIp).where(SuspiciousIp.ip == "testclient"))
        db.execute(sa_delete(User).where(User.id.in_(u)))
        db.commit()


def _login(c, email):
    from app.services.rate_limit import get_login_limiter
    get_login_limiter().reset()
    r = c.post("/api/v2/auth/login", json={"email": email, "password": PWD})
    assert r.status_code == 200, r.text


def _codes(db, sid, day=TODAY):
    s = db.get(User, sid)
    rep = pool_flags.evaluate_pool_flags(db, s, day)
    return {f.code: f for f in rep.primary + rep.secondary}


def main() -> int:
    print(f"\n=== Havuz aksaklık sonrası telafi ({PFX}) ===\n")
    d = seed()
    sid, y1, y2 = d["sid"], TODAY - timedelta(days=1), TODAY - timedelta(days=2)
    try:
        with TestClient(app) as c:
            # 1) öğrenci yanıtı
            _login(c, d["semail"])
            r = c.get("/api/v2/student/pool").json()
            check("1a kabı boş kalan günler: dün ve 2 gün önce", r.get("missed_days") == [y1.isoformat(), y2.isoformat()],
                  r.get("missed_days"))
            check("1b geriye yazılabilir günler aynı", r.get("earlier_days") == [y1.isoformat(), y2.isoformat()], r.get("earlier_days"))
            with SessionLocal() as db:
                codes = _codes(db, sid)
            check("1c koça '2 gündür havuza dokunmadı' uyarısı (önce)", "pool_idle_streak" in codes, list(codes))

            # 2) öğrenci dünkü işi düne yazar (4 kayıt arka arkaya → eskiden toplu işaretleme)
            for iid in d["items"][1:]:
                rr = c.post("/api/v2/student/pool/done-earlier", json={"item_id": iid, "day": y1.isoformat(), "count": 4})
                assert rr.status_code == 200, rr.text
            rr = c.post("/api/v2/student/pool/done-earlier", json={"item_id": d["items"][0], "day": y1.isoformat(), "count": 4})
            assert rr.status_code == 200, rr.text
            r = c.get("/api/v2/student/pool").json()
            check("1d düne yazınca dün listeden düşer, 2 gün önce kalır", r.get("missed_days") == [y2.isoformat()], r.get("missed_days"))
            with SessionLocal() as db:
                codes = _codes(db, sid)
                check("2a geçmiş güne 4 kayıt (16 test) toplu işaretleme SAYILMAZ", "pool_bulk_mark" not in codes, list(codes))
                bf = codes.get("pool_backfill")
                check("2b koça bilgi: 'Geçmiş güne sonradan kayıt' + gün ve sayılar",
                      bf is not None and "4 görev" in bf.detail and "16 test" in bf.detail, bf.detail if bf else list(codes))
                check("2c bilgi satırı öğrenciye/veliye gitmez (koça özel)", "pool_backfill" in pool_flags.COACH_ONLY_CODES)
                check("2d sessizlik uyarısı kalktı (dün kayıt var)", "pool_idle_streak" not in codes, list(codes))
                # aynı gün içinde (geçmişe değil) hızlı işaretleme hâlâ yakalanır
                its = [db.get(PoolItem, i) for i in d["items"]]
                base_t = NOW
                for k, it in enumerate(its):
                    if it.remaining >= 3:
                        _done_cup(db, it, TODAY, 3, base_t + timedelta(minutes=k), base_t + timedelta(minutes=k))
                db.commit()
                codes = _codes(db, sid)
                check("2e bugünün kabında 10 dakikada 12 test → toplu işaretleme yine yakalanır", "pool_bulk_mark" in codes, list(codes))

                # 6) seans günü yeni dönemde boş gün değil
                s = db.get(User, sid)
                w = wp.build_weekly_progress(db, s, today=TODAY)
                sess_day = next(x for x in w["days"] if x["date"] == d["sess"].isoformat())
                check("6a seans günü: bu dönemde 0 görev + önceki dönemde 1", sess_day["total"] == 0 and sess_day["prev_period"]["total"] == 1,
                      sess_day)
                empty_card = next((c_ for c_ in w["cards"] if c_["key"] == "empty_days"), None)
                # boş günler: yalnız 2 gün önce (seans günü sayılmaz; 3 gün önce ve dün çalıştı, bugün sürüyor)
                check("6b boş gün sayısı 1 (seans günü sayılmadı)", empty_card is not None and empty_card["value"] == 1,
                      empty_card and empty_card["value"])

            # 3) rehber öğrenci adına kayıt — 2 gün sınırı yok
            _login(c, d["coach_email"])
            far = TODAY - timedelta(days=3)
            it_id = d["items"][3]
            rr = c.post(f"/api/v2/teacher/students/{sid}/pool/items/{it_id}/done-on",
                        json={"day": far.isoformat(), "count": 2, "correct": 15, "wrong": 3, "note": "giriş sorunu, kağıttan"})
            check("3a rehber 3 gün önceye yazabilir (öğrenciye kapalı)", rr.status_code == 200, rr.text[:200])
            with SessionLocal() as db:
                t = (db.query(Task).filter(Task.student_id == sid, Task.pool_item_id == it_id, Task.date == far).first())
                check("3b görev o günde, tamamlandı, D/Y yazıldı, notta rehber kaydı",
                      t is not None and t.status == TaskStatus.COMPLETED and t.book_items[0].correct_count == 15
                      and "Rehber kaydı: giriş sorunu" in (t.notes or ""), t and (t.status, t.notes))
            rr = c.post(f"/api/v2/teacher/students/{sid}/pool/items/{it_id}/done-on",
                        json={"day": (TODAY + timedelta(days=1)).isoformat(), "count": 1})
            check("3c gelecek gün 422", rr.status_code == 422, rr.status_code)
            rr = c.post(f"/api/v2/teacher/students/{sid}/pool/items/{it_id}/done-on",
                        json={"day": (TODAY - timedelta(days=20)).isoformat(), "count": 1})
            check("3d dönem öncesi gün 422", rr.status_code == 422, rr.status_code)
            rr = c.post(f"/api/v2/teacher/students/{sid}/pool/items/{it_id}/done-on", json={"day": far.isoformat(), "count": 99})
            check("3e kalandan fazla 422", rr.status_code == 422, rr.status_code)

            # 4) mazeretli gün
            with SessionLocal() as db:
                cons_before = pool_metrics.consistency(db, sid, TODAY)
                s = db.get(User, sid)
                w = wp.build_weekly_progress(db, s, today=TODAY)
                empty_before = next(c_["value"] for c_ in w["cards"] if c_["key"] == "empty_days")
            rr = c.post(f"/api/v2/teacher/students/{sid}/pool/excused",
                        json={"day": y2.isoformat(), "reason": "teknik", "note": "giriş sayfası açılmadı"})
            check("4a mazeretli say 200", rr.status_code == 200, rr.text[:200])
            with SessionLocal() as db:
                cons_after = pool_metrics.consistency(db, sid, TODAY)
                s = db.get(User, sid)
                w = wp.build_weekly_progress(db, s, today=TODAY)
                d2 = next(x for x in w["days"] if x["date"] == y2.isoformat())
                empty_after = next(c_["value"] for c_ in w["cards"] if c_["key"] == "empty_days")
                check("4b haftalık ilerleme: gün 'Teknik sorun' etiketli", d2.get("excused", {}).get("label") == "Teknik sorun", d2)
                check("4c boş gün sayısı azaldı", empty_after == empty_before - 1, (empty_before, empty_after))
                check("4d düzenlilik yükseldi (mazeretli gün paydada değil)", cons_after is not None and cons_before is not None
                      and cons_after > cons_before, (cons_before, cons_after))
            det = c.get(f"/api/v2/teacher/students/{sid}/pool/periods/{d['p2']}").json()
            dd = next(x for x in det["days"] if x["date"] == y2.isoformat())
            check("4e dönem gün listesi: mazeret etiketi + not", dd.get("excused_label") == "Teknik sorun"
                  and dd.get("excused_note") == "giriş sayfası açılmadı", dd)
            rr = c.post(f"/api/v2/teacher/students/{sid}/pool/excused", json={"day": y2.isoformat(), "reason": "saglik"})
            with SessionLocal() as db:
                n = db.query(PoolExcusedDay).filter(PoolExcusedDay.student_id == sid).count()
                r_ = db.query(PoolExcusedDay).filter(PoolExcusedDay.student_id == sid).first()
                check("4f aynı gün ikinci kez: tek kayıt, gerekçe güncellendi", n == 1 and r_.reason == "saglik", (n, r_.reason))
            rr = c.post(f"/api/v2/teacher/students/{sid}/pool/excused", json={"day": (TODAY + timedelta(days=1)).isoformat()})
            check("4g gelecek gün mazeretli sayılamaz (422)", rr.status_code == 422, rr.status_code)
            rr = c.post(f"/api/v2/teacher/students/{sid}/pool/excused", json={"day": y1.isoformat(), "reason": "uydurma"})
            check("4h geçersiz gerekçe 422", rr.status_code == 422, rr.status_code)

            # sessizlik serisi: mazeretli gün seriyi ne artırır ne bozar
            with SessionLocal() as db:
                db.query(Task).filter(Task.student_id == sid, Task.date >= TODAY - timedelta(days=3)).update(
                    {Task.created_at: NOW - timedelta(days=5)}, synchronize_session=False)
                for t in db.query(Task).filter(Task.student_id == sid, Task.date >= TODAY - timedelta(days=3)).all():
                    for bi in list(t.book_items):
                        db.delete(bi)
                    db.delete(t)
                db.commit()
                codes = _codes(db, sid)
                f = codes.get("pool_idle_streak")
                check("4i 3 gün kayıtsız + 1'i mazeretli → '2 gündür' (kırmızı değil sarı)",
                      f is not None and f.title.startswith("2 gündür") and f.level == "amber", (f.title, f.level) if f else list(codes))
            rr = c.post(f"/api/v2/teacher/students/{sid}/pool/excused/delete", json={"day": y2.isoformat()})
            with SessionLocal() as db:
                f = _codes(db, sid).get("pool_idle_streak")
                check("4j mazeret kaldırılınca 3 gün → kırmızı", f is not None and f.level == "red", (f.title, f.level) if f else None)

            # yetki
            other = None
            with SessionLocal() as db:
                other = _user(db, "baska_koc", UserRole.TEACHER)
                db.commit()
                oemail = other.email
            _login(c, oemail)
            rr = c.post(f"/api/v2/teacher/students/{sid}/pool/excused", json={"day": y1.isoformat()})
            check("5a başka koç 404", rr.status_code == 404, rr.status_code)
            rr = c.post(f"/api/v2/teacher/students/{sid}/pool/items/{it_id}/done-on", json={"day": y1.isoformat(), "count": 1})
            check("5b başka koç kayıt yazamaz 404", rr.status_code == 404, rr.status_code)
    finally:
        cleanup()
    print(f"\n{passed} geçti, {len(failed)} kaldı")
    for f in failed:
        print("  -", f)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

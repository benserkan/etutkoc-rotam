"""Smoke — çözülen sayısı düzenleme penceresinden + tamamlama kitap sayısına takılmaz (2026-12-07).

  1  Beril: kaynaksız 1 soru tamamlandı → sayı 20 + completed_count 20 → 20/20 TAMAMLANDI
  2  completed_count gönderilmezse eski davranış (1/20 kısmi)
  3  çözüleni azalt (20 → 5) → kısmi; 0 → bekliyor
  4  kitaplı: 4 testten 4'ü tamam → sayı 6 + completed 6 → sayaç completed 6, rezerv 0
  5  kitaplı: çözüleni 6 → 2 → sayaç completed 2, rezerv 4
  6  sayı çözülenin altına + completed birlikte iner (planned 1, completed 1)
  7  Taha: bölüm 10 test, 15 planlandı → öğrenci 15'ini de işaretler (422 yok)
  8  aşım koça book_overflow bilgisi olarak görünür; veliye gitmez
"""
from __future__ import annotations

import os
import secrets
import sys
from datetime import date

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
    Book,
    BookSection,
    BookType,
    SectionProgress,
    StudentBook,
    Subject,
    SuspiciousIp,
    Task,
    TaskBookItem,
    User,
    UserRole,
)
from app.services import curriculum_progress as cp  # noqa: E402
from app.services.rate_limit import get_login_limiter  # noqa: E402
from app.services.security import hash_password  # noqa: E402

PFX = f"cdn_{secrets.token_hex(3)}"
PWD = "Koc!234567xyQwe"
passed = 0
failed: list[str] = []


def check(label, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  [PASS] {label}")
    else:
        failed.append(label)
        print(f"  [FAIL] {label}  ({detail})")


def seed() -> dict:
    with SessionLocal() as db:
        coach = User(email=f"{PFX}_t@test.invalid", password_hash=hash_password(PWD), full_name="Düzen Koç",
                     role=UserRole.TEACHER, is_active=True, must_change_password=False)
        other = User(email=f"{PFX}_o@test.invalid", password_hash=hash_password(PWD), full_name="Öbür Koç",
                     role=UserRole.TEACHER, is_active=True, must_change_password=False)
        db.add_all([coach, other])
        db.flush()
        st = User(email=f"{PFX}_s@test.invalid", password_hash=hash_password(PWD), full_name="Düzen Öğrenci",
                  role=UserRole.STUDENT, is_active=True, must_change_password=False, teacher_id=coach.id,
                  grade_level=8)
        db.add(st)
        db.flush()
        fen = (db.query(Subject).filter(Subject.name == "Fen Bilimleri", Subject.is_builtin.is_(True),
                                        Subject.curriculum_model == "lgs").first())
        topics = cp.leaf_topics_for_student(db, st, coach.id, [fen.id]).by_subject[fen.id]
        book = Book(teacher_id=coach.id, subject_id=fen.id, name=f"{PFX} Fen SB", type=BookType.SORU_BANKASI)
        db.add(book)
        db.flush()
        sec = BookSection(book_id=book.id, label="Basınç", test_count=10, order=1, topic_id=topics[0].id)
        db.add(sec)
        db.flush()
        sb = StudentBook(student_id=st.id, book_id=book.id)
        db.add(sb)
        db.commit()
        return {"coach": coach.id, "other": other.id, "st": st.id, "fen": fen.id, "book": book.id,
                "sec": sec.id, "sb": sb.id, "t1": topics[0].id, "t1name": topics[0].name,
                "t2": topics[1].id, "t2name": topics[1].name}


def cleanup(d):
    with SessionLocal() as db:
        u = [d["st"], d["coach"], d["other"]]
        tids = [r[0] for r in db.query(Task.id).filter(Task.student_id.in_(u)).all()]
        if tids:
            db.execute(sa_delete(TaskBookItem).where(TaskBookItem.task_id.in_(tids)))
        db.execute(sa_delete(Task).where(Task.student_id.in_(u)))
        db.execute(sa_delete(SectionProgress).where(SectionProgress.student_book_id == d["sb"]))
        db.execute(sa_delete(StudentBook).where(StudentBook.id == d["sb"]))
        db.execute(sa_delete(BookSection).where(BookSection.book_id == d["book"]))
        db.execute(sa_delete(Book).where(Book.id == d["book"]))
        db.execute(sa_delete(User).where(User.id.in_(u)))
        db.execute(sa_delete(SuspiciousIp).where(SuspiciousIp.ip == "testclient"))
        db.commit()


def reserved(d) -> int:
    with SessionLocal() as db:
        sp = (db.query(SectionProgress)
              .filter(SectionProgress.student_book_id == d["sb"], SectionProgress.book_section_id == d["sec"])
              .first())
        return int(sp.reserved_count) if sp else 0


def item_of(tid):
    with SessionLocal() as db:
        t = db.get(Task, tid)
        it = t.book_items[0]
        return t.title, {k: getattr(it, k) for k in (
            "book_id", "book_section_id", "topic_id", "label", "unit", "page_from", "page_to",
            "planned_count", "completed_count")}


def main() -> int:
    get_login_limiter().reset()
    d = seed()
    today = date.today().isoformat()
    print(f"\n=== çözülen düzenleme + kapasite — {PFX} ===\n")
    try:
        c = TestClient(app)
        assert c.post("/api/v2/auth/login", json={"email": f"{PFX}_t@test.invalid", "password": PWD}).status_code == 200
        base = f"/api/v2/teacher/students/{d['st']}"

        def create(item, **kw):
            body = {"date": today, "type": "test", "title": "Görev", "is_draft": False, "items": [item]}
            body.update(kw)
            r = c.post(f"{base}/tasks", json=body)
            assert r.status_code == 200, r.text
            with SessionLocal() as db:
                return db.query(Task).filter(Task.student_id == d["st"]).order_by(Task.id.desc()).first().id

        def patch(tid, **kw):
            body = {"date": today, "scheduled_hour": None, "type": "test", "period": None,
                    "planned_count": 1, "book_id": None, "section_id": None}
            body.update(kw)
            return c.patch(f"/api/v2/teacher/tasks/{tid}/single-item", json=body)

        def state(tid):
            with SessionLocal() as db:
                t = db.get(Task, tid)
                it = t.book_items[0]
                return t.status.value, it.planned_count, it.completed_count

        def sp(d):
            with SessionLocal() as db:
                p = (db.query(SectionProgress)
                     .filter(SectionProgress.student_book_id == d["sb"], SectionProgress.book_section_id == d["sec"]).first())
                return (int(p.reserved_count), int(p.completed_count)) if p else (0, 0)

        s = TestClient(app)
        assert s.post("/api/v2/auth/login", json={"email": f"{PFX}_s@test.invalid", "password": PWD}).status_code == 200

        # 1 Beril
        tid = create({"book_id": None, "section_id": None, "topic_id": d["t1"], "planned_count": 1, "unit": "soru"})
        r = s.post(f"/api/v2/student/tasks/{tid}/complete", json={})
        assert r.status_code == 200, r.text
        r = patch(tid, topic_id=d["t1"], unit="soru", planned_count=20, completed_count=20)
        check("1 sayı 1→20 + tamamını yaptı → 20/20 tamamlandı", r.status_code == 200 and state(tid) == ("completed", 20, 20),
              f"{r.status_code} {state(tid)} {r.text[:120]}")
        # 2
        t2 = create({"book_id": None, "section_id": None, "topic_id": d["t1"], "planned_count": 1, "unit": "soru"})
        s.post(f"/api/v2/student/tasks/{t2}/complete", json={})
        r = patch(t2, topic_id=d["t1"], unit="soru", planned_count=20)
        check("2 completed_count yok → 1/20 kısmi (eski davranış)", r.status_code == 200 and state(t2) == ("partial", 20, 1), str(state(t2)))
        # 3
        r = patch(tid, topic_id=d["t1"], unit="soru", planned_count=20, completed_count=5)
        a = state(tid)
        r2 = patch(tid, topic_id=d["t1"], unit="soru", planned_count=20, completed_count=0)
        check("3 çözülen 20→5 kısmi, →0 bekliyor", a == ("partial", 20, 5) and state(tid) == ("pending", 20, 0), f"{a} {state(tid)}")
        # 4 kitaplı
        bt = create({"book_id": d["book"], "section_id": d["sec"], "planned_count": 4})
        r = s.post(f"/api/v2/student/tasks/{bt}/complete", json={})
        assert r.status_code == 200, r.text
        r = patch(bt, book_id=d["book"], section_id=d["sec"], planned_count=6, completed_count=6, allow_over_capacity=True)
        check("4 kitaplı 4/4 → 6/6: sayaç çözülen 6, rezerv 0", r.status_code == 200 and state(bt) == ("completed", 6, 6) and sp(d) == (0, 6),
              f"{r.status_code} {state(bt)} {sp(d)} {r.text[:120]}")
        # 5
        r = patch(bt, book_id=d["book"], section_id=d["sec"], planned_count=6, completed_count=2, allow_over_capacity=True)
        check("5 çözülen 6→2: sayaç çözülen 2, rezerv 4, kısmi", r.status_code == 200 and state(bt) == ("partial", 6, 2) and sp(d) == (4, 2),
              f"{r.status_code} {state(bt)} {sp(d)}")
        # 6
        r = patch(bt, book_id=d["book"], section_id=d["sec"], planned_count=1, completed_count=1, allow_over_capacity=True)
        check("6 sayı 6→1 + çözülen 1: tamamlandı, sayaç 1/0", r.status_code == 200 and state(bt) == ("completed", 1, 1) and sp(d) == (0, 1),
              f"{r.status_code} {state(bt)} {sp(d)} {r.text[:120]}")
        # 7 Taha: bölüm 10 test; toplam 1 çözülmüş. 15 planla → hepsini işaretle
        big = create({"book_id": d["book"], "section_id": d["sec"], "planned_count": 15, "allow_over_capacity": True})
        with SessionLocal() as db:
            iid = db.get(Task, big).book_items[0].id
        r = s.post(f"/api/v2/student/tasks/{big}/items/{iid}/set-completed", json={"completed": 11})
        a = (r.status_code, state(big))
        r = s.post(f"/api/v2/student/tasks/{big}/complete", json={})
        check("7 bölüm 10 test, öğrenci 15 işaretler: engel yok", a == (200, ("partial", 15, 11)) and r.status_code == 200
              and state(big) == ("completed", 15, 15) and sp(d) == (0, 16), f"{a} {r.status_code} {state(big)} {sp(d)} {r.text[:150]}")
        # 8
        from app.services.student_flags import evaluate_flags
        with SessionLocal() as db:
            rep = evaluate_flags(db, db.get(User, d["st"]), date.today())
            allw = list(rep.primary) + list(rep.secondary)
            w = next((x for x in allw if x.code == "book_overflow"), None)
            check("8 book_overflow koça bilgi; veli rengi etkilenmez", w is not None and "16" in w.detail and "10" in w.detail
                  and getattr(w, "coach_only", False), f"{[x.code for x in allw]} {w.detail if w else ''}")
    finally:
        cleanup(d)
    print(f"\n{passed} geçti, {len(failed)} kaldı")
    for f in failed:
        print("  FAIL:", f)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

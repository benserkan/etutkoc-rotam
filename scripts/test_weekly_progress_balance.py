"""Ders dengesi — yakın zaman kuralı (2026-11-29, Emir #113 vakası).

Eski hesap son 4 haftayı tek havuzda topluyordu: ders iki hafta geride kalıp SON hafta toparlasa da
"en çok bırakılan ders" uyarısı sürüyor, hangi haftadan geldiği de yazmıyordu.

  A. Toparlayan ders (4/9 · 4/5 · 2/6 · 9/10): uyarı YOK, bilgi satırı VAR, hafta hafta döküm yazılı
  B. Hâlâ bırakılan ders (son hafta 2/6): uyarı VAR + hafta hafta döküm
  C. Son haftada dersin görevi az (1): karar bir önceki haftadan → uyarı sürer
  D. Pano uyarısı (student_flags) aynı kuralı uygular
"""
from __future__ import annotations

import os
import secrets
import sys
from datetime import date, datetime, time, timedelta

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import delete as sa_delete  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.models import Subject, Task, TaskBookItem, Topic, User, UserRole, WeeklyProgram  # noqa: E402
from app.models.student_period import StudentGradePeriod  # noqa: E402
from app.models.task import TaskStatus, TaskType  # noqa: E402
from app.services import student_flags, weekly_progress  # noqa: E402
from app.services.security import hash_password  # noqa: E402

PFX = f"wpb_{secrets.token_hex(3)}"
today = date.today()
last_start = today - timedelta(days=7)  # son hafta dün bitti
passed = 0
failed: list[str] = []
uids: list[int] = []


def check(label, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  [PASS] {label}")
    else:
        failed.append(label)
        print(f"  [FAIL] {label}  ({detail})")


def make_student(db, coach, tag: str, weak_weeks: list[tuple[int, int]], topics: dict) -> int:
    """weak_weeks: zayıf dersin (TYT Kimya) eskiden yeniye haftalık (yapılan, verilen) görevleri.
    Diğer iki ders her hafta 6/6."""
    st = User(email=f"{PFX}_{tag}@test.invalid", password_hash=hash_password("Denge!2345x"), full_name=f"Denge {tag}",
              role=UserRole.STUDENT, is_active=True, teacher_id=coach.id, grade_level=12,
              must_change_password=False)
    db.add(st)
    db.flush()
    st.created_at = datetime.utcnow() - timedelta(days=90)
    uids.append(st.id)
    n = len(weak_weeks)
    for i, (done, total) in enumerate(weak_weeks):
        start = last_start - timedelta(days=7 * (n - 1 - i))
        db.add(WeeklyProgram(student_id=st.id, coach_id=coach.id, start_date=start, end_date=start + timedelta(days=6)))
        plan = [("kim", j < done) for j in range(total)] + [("fiz", True)] * 6 + [("tur", True)] * 6
        for j, (sub, ok) in enumerate(plan):
            d = start + timedelta(days=j % 7)
            db.add(Task(student_id=st.id, date=d, title=f"{sub} {j}", type=TaskType.TEST, is_draft=False, order=j,
                        status=TaskStatus.COMPLETED if ok else TaskStatus.PENDING,
                        completed_at=(datetime.combine(d, time(17)) if ok else None),
                        book_items=[TaskBookItem(book_id=None, book_section_id=None, topic_id=topics[sub],
                                                 planned_count=2, completed_count=2 if ok else 0)]))
    return st.id


def cleanup():
    with SessionLocal() as db:
        tids = [r[0] for r in db.query(Task.id).filter(Task.student_id.in_(uids)).all()]
        if tids:
            db.execute(sa_delete(TaskBookItem).where(TaskBookItem.task_id.in_(tids)))
        db.execute(sa_delete(Task).where(Task.student_id.in_(uids)))
        db.execute(sa_delete(WeeklyProgram).where(WeeklyProgram.student_id.in_(uids)))
        db.execute(sa_delete(StudentGradePeriod).where(StudentGradePeriod.student_id.in_(uids)))
        db.execute(sa_delete(User).where(User.id.in_(uids)))
        db.commit()


def main() -> int:
    print(f"\n=== ders dengesi · yakın zaman kuralı — {PFX} ===\n")
    try:
        with SessionLocal() as db:
            coach = User(email=f"{PFX}_t@test.invalid", password_hash=hash_password("Denge!2345x"), full_name="Koç",
                         role=UserRole.TEACHER, is_active=True)
            db.add(coach)
            db.flush()
            uids.append(coach.id)
            topics = {}
            for key, name in (("kim", "TYT Kimya"), ("fiz", "TYT Fizik"), ("tur", "TYT Türkçe")):
                sub = db.query(Subject).filter(Subject.name == name, Subject.is_builtin.is_(True)).first()
                topics[key] = db.query(Topic.id).filter(Topic.subject_id == sub.id).order_by(Topic.id).first()[0]
            a = make_student(db, coach, "a", [(4, 9), (4, 5), (2, 6), (9, 10)], topics)
            b = make_student(db, coach, "b", [(4, 9), (4, 5), (5, 6), (2, 6)], topics)
            c = make_student(db, coach, "c", [(8, 8), (4, 5), (1, 6), (1, 1)], topics)
            db.commit()

            def run(sid):
                r = weekly_progress.build_weekly_progress(db, db.get(User, sid))
                card = next(x for x in r["cards"] if x["key"] == "balance")
                return card, {x["key"]: x for x in r["actions"]}

            card, acts = run(a)
            check("A1 toplam hâlâ %63 (19/30)", card["value"] == 63 and "TYT Kimya" in card["value_label"], str(card))
            check("A2 uyarı değil bilgi + toparladı", card["status"] == "info" and card.get("recovered") is True, str(card))
            check("A3 'avoid' önlemi YOK", "avoid" not in acts, str(list(acts)))
            info = acts.get("avoid_recovered") or {}
            check("A4 bilgi satırı var, tonu info", info.get("tone") == "info", str(info))
            check("A5 metinde son hafta 9/10 ve hafta hafta döküm",
                  "9/10" in info.get("why", "") and "2/6" in info.get("why", "") and "4/9" in info.get("why", ""),
                  info.get("why", ""))

            card, acts = run(b)
            check("B1 son hafta da geride → uyarı", card["status"] == "below" and not card.get("recovered"), str(card))
            check("B2 'avoid' önlemi var, dökümlü", "avoid" in acts and "2/6" in acts["avoid"]["why"]
                  and "4/9" in acts["avoid"]["why"], str(acts.get("avoid")))
            check("B3 bilgi satırı YOK", "avoid_recovered" not in acts)

            card, acts = run(c)
            check("C son haftada 1 görev → karar önceki haftadan (1/6), uyarı sürer",
                  card["status"] == "below" and "avoid" in acts, str(card))

            def flag(sid):
                rep = student_flags.evaluate_flags(db, db.get(User, sid), today)
                return [w.code for w in list(rep.primary) + list(rep.secondary) if w.code.startswith("subject_avoid_")]

            check("D1 pano: toparlayan derste 'kaçınıyor' YOK", flag(a) == [], str(flag(a)))
            check("D2 pano: bırakılan derste 'kaçınıyor' VAR", len(flag(b)) == 1, str(flag(b)))
    finally:
        cleanup()
    print(f"\n{passed} PASS · {len(failed)} FAIL")
    for f in failed:
        print("  -", f)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

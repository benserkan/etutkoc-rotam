"""Yakın zaman kuralları — net fırsatı · konu performansı seviyesi · branş denemesi (2026-11-29).

Canlı denetim: birkaç haftayı/denemeyi tek toplamda eriten üç hesap, düzelen durumu işaretli tutuyor
ya da yeni açılan sorunu göstermiyordu.

  N. Net fırsatı (6 deneme): kapanmış konu listeden çıkar ("closed") · yeni açılan kayıp, eşit
     toplamlı sürekli kaybın ÖNÜNE geçer · 3 denemede kural uygulanmaz (eski hesap)
  K. Konu performansı: toparlayan konu "iyi", son görevlerde düşen konu "zayıf"; eski/yeni
     ayrışmıyorsa dönem toplamı
  B. Branş denemesi: son hafta toparlayan öğrencide uyarı yok; sürende uyarı + hafta hafta döküm
"""
from __future__ import annotations

import os
import secrets
import sys
from datetime import date, datetime, timedelta

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import delete as sa_delete  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.models import (ExamResult, ExamResultQuestion, ExamSection, Subject, Task, TaskBookItem,  # noqa: E402
                        Topic, User, UserRole)
from app.models.student_period import StudentGradePeriod  # noqa: E402
from app.models.task import TaskStatus, TaskType  # noqa: E402
from app.services import development_report as dr  # noqa: E402
from app.services import exam_topic_analysis as eta  # noqa: E402
from app.services import topic_performance as tp  # noqa: E402
from app.services import weekly_progress  # noqa: E402
from app.services.security import hash_password  # noqa: E402

PFX = f"rcy_{secrets.token_hex(3)}"
today = date.today()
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


def user(db, tag, role=UserRole.STUDENT, coach_id=None):
    u = User(email=f"{PFX}_{tag}@test.invalid", password_hash=hash_password("Yakin!2345x"), full_name=f"Yakın {tag}",
             role=role, is_active=True, teacher_id=coach_id, grade_level=12 if role == UserRole.STUDENT else None,
             must_change_password=False)
    db.add(u)
    db.flush()
    u.created_at = datetime.utcnow() - timedelta(days=200)
    uids.append(u.id)
    return u


def topic(db, subject, name):
    t = (db.query(Topic).join(Subject, Subject.id == Topic.subject_id)
         .filter(Subject.is_builtin.is_(True), Subject.name == subject, Topic.name == name).first())
    assert t is not None, (subject, name)
    return t.id


def add_exam(db, sid, cid, title, d, rows):
    c = sum(1 for _, r in rows if r == "dogru")
    y = sum(1 for _, r in rows if r == "yanlis")
    e = ExamResult(student_id=sid, created_by_id=cid, title=title, exam_date=d, section=ExamSection.TYT,
                   total_correct=c, total_wrong=y, total_blank=0, net=max(c - y / 4, 0),
                   import_source="pdf_import", analysis_meta='{"scope": "genel"}')
    db.add(e)
    db.flush()
    for i, (tid, res) in enumerate(rows, 1):
        db.add(ExamResultQuestion(exam_result_id=e.id, question_no=i, subject_name_raw="X", topic_id=tid,
                                  topic_label_raw="etiket", result=res, is_suspect=False))


def cleanup():
    with SessionLocal() as db:
        eids = [r[0] for r in db.query(ExamResult.id).filter(ExamResult.student_id.in_(uids)).all()]
        if eids:
            db.execute(sa_delete(ExamResultQuestion).where(ExamResultQuestion.exam_result_id.in_(eids)))
            db.execute(sa_delete(ExamResult).where(ExamResult.id.in_(eids)))
        tids = [r[0] for r in db.query(Task.id).filter(Task.student_id.in_(uids)).all()]
        if tids:
            db.execute(sa_delete(TaskBookItem).where(TaskBookItem.task_id.in_(tids)))
        db.execute(sa_delete(Task).where(Task.student_id.in_(uids)))
        db.execute(sa_delete(StudentGradePeriod).where(StudentGradePeriod.student_id.in_(uids)))
        db.execute(sa_delete(User).where(User.id.in_(uids)))
        db.commit()


def main() -> int:
    print(f"\n=== yakın zaman kuralları — {PFX} ===\n")
    try:
        with SessionLocal() as db:
            coach = user(db, "t", UserRole.TEACHER)
            R = topic(db, "TYT Matematik", "Rasyonel Sayılar")
            P = topic(db, "TYT Türkçe", "Paragraf (Karma)")
            T = topic(db, "TYT Matematik", "Temel Kavramlar")

            # ---------------- N. net fırsatı
            s6 = user(db, "n6", coach_id=coach.id)
            s3 = user(db, "n3", coach_id=coach.id)
            for i in range(6):
                old = i < 3
                add_exam(db, s6.id, coach.id, f"TYT-{i + 1}", today - timedelta(days=70 - 10 * i),
                         [(R, "yanlis" if old else "dogru")] * 2 + [(P, "dogru" if old else "yanlis")] * 2
                         + [(T, "yanlis"), (T, "dogru")])
            for i in range(3):
                add_exam(db, s3.id, coach.id, f"TYT-{i + 1}", today - timedelta(days=40 - 10 * i),
                         [(R, "yanlis" if i == 0 else "dogru")] * 2 + [(T, "yanlis"), (T, "dogru")])
            db.commit()
            d = eta.build_exam_topic_analysis(db, s6)
            opp = {o["topic_id"]: o for o in d["opportunities"]}
            order = [o["topic_id"] for o in d["opportunities"]]
            closed = {c["topic_id"]: c for c in d["closed"]}
            check("N1 son 3 deneme penceresi", d["recent_exam_count"] == 3, str(d["recent_exam_count"]))
            check("N2 kapanmış konu fırsat listesinde YOK, 'closed'da VAR",
                  R not in opp and R in closed and closed[R]["older_lost"] == 6 and closed[R]["recent_total"] == 6,
                  f"{order} {closed}")
            check("N3 yeni açılan kayıp en üstte (1.67), sürekli kayıp altında (1.25)",
                  order == [P, T] and opp[P]["net_gain_per_exam"] == 1.67 and opp[T]["net_gain_per_exam"] == 1.25,
                  str([(o["topic_id"], o["net_gain_per_exam"]) for o in d["opportunities"]]))
            check("N4 satırda son deneme kanıtı", opp[P]["recent_total"] == 6 and opp[P]["recent_lost"] == 6
                  and opp[P]["older_lost"] == 0, str(opp[P]))
            d3 = eta.build_exam_topic_analysis(db, s3)
            o3 = {o["topic_id"]: o for o in d3["opportunities"]}
            check("N5 3 denemede kural yok: eski hesap, kapanmış listesi boş",
                  d3["recent_exam_count"] == 0 and d3["closed"] == [] and R in o3
                  and o3[R]["net_gain_per_exam"] == round(2 * 1.25 / 3, 2), str(d3["opportunities"]))

            # ---------------- K. konu performansı (saf hesap)
            def mk(rows):
                t = {"topic_id": 1, "name": "Konu", "tests": len(rows), "correct": sum(r[1] for r in rows),
                     "wrong": sum(r[2] for r in rows), "blank": 0, "with_result": len(rows), "session": 0,
                     "last": None, "rows": rows}
                return tp._make_topic(t, None, 1, "Ders")

            at = lambda n: datetime(2026, 11, 1) + timedelta(days=n)  # noqa: E731
            k1 = mk([(at(0), 5, 5), (at(1), 5, 5), (at(2), 5, 5), (at(10), 9, 1), (at(11), 9, 1)])
            check("K1 toparlayan konu: dönem %66 ama seviye 'iyi' + toparladı",
                  k1.accuracy_pct == 66 and k1.recent_accuracy_pct == 90 and k1.level == "iyi"
                  and k1.recent_trend == "toparladi" and k1.recent_tasks == 2,
                  f"{k1.accuracy_pct} {k1.recent_accuracy_pct} {k1.level} {k1.recent_trend}")
            k2 = mk([(at(0), 10, 0), (at(1), 10, 0), (at(2), 10, 0), (at(3), 10, 0), (at(10), 3, 7), (at(11), 3, 7)])
            check("K2 son görevlerde düşen konu: dönem %77 ama seviye 'zayıf' + düştü",
                  k2.accuracy_pct == 77 and k2.recent_accuracy_pct == 30 and k2.level == "zayif"
                  and k2.recent_trend == "dustu", f"{k2.accuracy_pct} {k2.recent_accuracy_pct} {k2.level}")
            k3 = mk([(at(0), 3, 7), (at(1), 3, 7)])
            check("K3 eski/yeni ayrışmıyor → dönem toplamı (zayıf), son bilgisi yok",
                  k3.level == "zayif" and k3.recent_accuracy_pct is None and k3.recent_trend is None, str(k3))
            k4 = mk([(at(0), 9, 1), (at(1), 9, 1), (at(2), 9, 1), (at(3), 8, 2)])
            check("K4 hep iyi → iyi, eğilim yok", k4.level == "iyi" and k4.recent_trend is None, str(k4))

            # ---------------- B. branş denemesi
            def brans_student(tag, weeks):
                st = user(db, tag, coach_id=coach.id)
                n = len(weeks)
                for wi, (done, given) in enumerate(weeks):
                    for j in range(given):
                        d_ = today - timedelta(days=1 + 7 * (n - 1 - wi) + (j % 7))
                        ok = j < done
                        db.add(Task(student_id=st.id, date=d_, title=f"Branş {wi}-{j}", type=TaskType.OTHER,
                                    is_draft=False, order=j,
                                    status=TaskStatus.COMPLETED if ok else TaskStatus.PENDING,
                                    completed_at=datetime.combine(d_, datetime.min.time()) if ok else None,
                                    book_items=[TaskBookItem(book_id=None, book_section_id=None, label="Deneme",
                                                             exam_kind="brans", planned_count=1,
                                                             completed_count=1 if ok else 0)]))
                return st

            ba = brans_student("ba", [(1, 4), (0, 4), (0, 3), (3, 4)])
            bb = brans_student("bb", [(3, 4), (0, 4), (0, 4), (1, 4)])
            db.commit()
            a = dr._program_deneme_stats(db, ba.id, today)["brans"]
            b = dr._program_deneme_stats(db, bb.id, today)["brans"]
            check("B1 toplamlar ve hafta dökümü", (a["solved"], a["given"]) == (4, 15)
                  and [(w["solved"], w["given"]) for w in a["weeks"]] == [(1, 4), (0, 4), (0, 3), (3, 4)], str(a))
            check("B2 son hafta toparladı → uyarı YOK", a["recovered"] and not dr.brans_avoiding(a), str(a))
            check("B3 son hafta da düşük → uyarı VAR", not b["recovered"] and dr.brans_avoiding(b), str(b))
            acts_a = {x["key"]: x for x in weekly_progress.build_weekly_progress(db, db.get(User, ba.id))["actions"]}
            acts_b = {x["key"]: x for x in weekly_progress.build_weekly_progress(db, db.get(User, bb.id))["actions"]}
            check("B4 toparlayan öğrencide 'Branş denemelerini konuş' YOK",
                  "konuş" not in acts_a.get("brans", {}).get("title", ""), str(acts_a.get("brans")))
            check("B5 sürende önlem var, hafta hafta dökümlü",
                  "Hafta hafta" in acts_b.get("brans", {}).get("why", "") and "1/4" in acts_b["brans"]["why"]
                  and "kondu, 4 tanesi çözüldü" in acts_b["brans"]["why"], str(acts_b.get("brans")))
    finally:
        cleanup()
    print(f"\n{passed} PASS · {len(failed)} FAIL")
    for f in failed:
        print("  -", f)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

# -*- coding: utf-8 -*-
"""Veli raporu = PROGRAM haftası (2026-12-16) — Ahmet Alp vakası.

Tarihler bugüne göre kurulur; `today` her yerde açıkça verilir.
  P1: 7 gün  (D-20 … D-14)  ·  P2: 4 gün (D-7 … D-4)  ·  mola D-3  ·  P3: 14 gün (D-2 … D+11)
"""
from __future__ import annotations

import json
import secrets
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.database import SessionLocal
from app.main import app
from app.models import (
    Book, BookSection, BookType, ParentRelation, ParentStudentLink, Subject, Task, TaskBookItem,
    TaskStatus, TaskType, User, UserRole, WeeklyProgram,
)
from app.models.exam_parent_report import ExamParentReport
from app.models.parent import NotificationKind, NotificationLog
from app.services import cron_jobs, email_service, message_suggestions, report_weeks
from app.services.exam_parent_report import build_link_data, get_or_create_link, render_report_pdf
from app.services.parent_commentary import build_bundle, compute_signature
from app.services.parent_weekly_mail import build_mail_payload
from app.services.parent_weekly_report import build_weekly_report_for_student as rep_for
from app.services.rate_limit import get_login_limiter
from app.services.security import hash_password

PFX, PWD = f"prpw_{secrets.token_hex(3)}", "ProgWeek!2345"
T = date.today()
passed, failed = 0, []


def D(n: int) -> date:
    return T + timedelta(days=n)


def check(label, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  [PASS] {label}")
    else:
        failed.append(label)
        print(f"  [FAIL] {label}  ({detail})")


def seed() -> dict:
    now, pwd = datetime.now(timezone.utc), hash_password(PWD)
    with SessionLocal() as db:
        def user(k, role, **kw):
            u = User(email=f"{PFX}_{k}@test.invalid", password_hash=pwd, full_name=kw.pop("name", f"{PFX} {k}"),
                     role=role, is_active=True, password_changed_at=now, must_change_password=False, **kw)
            db.add(u); db.flush()
            return u
        t, t2 = user("t", UserRole.TEACHER), user("t2", UserRole.TEACHER)
        s = user("s", UserRole.STUDENT, name="Ahmet Deneme", teacher_id=t.id, grade_level=12)
        e = user("e", UserRole.STUDENT, name="Boş Öğrenci", teacher_id=t.id, grade_level=12)
        p = user("p", UserRole.PARENT)
        db.add(ParentStudentLink(parent_id=p.id, student_id=s.id, relation=ParentRelation.ANNE, is_primary=True))
        sub = Subject(teacher_id=t.id, name="Matematik", order=1); db.add(sub); db.flush()
        b = Book(teacher_id=t.id, name="Mat", type=BookType.SORU_BANKASI, subject_id=sub.id); db.add(b); db.flush()
        sec = BookSection(book_id=b.id, label="Türev", order=1, test_count=900); db.add(sec); db.flush()

        def task(d, planned, done, draft=False):
            k = Task(student_id=s.id, date=d, type=TaskType.TEST, title="G", is_draft=draft,
                     status=TaskStatus.COMPLETED if done >= planned else TaskStatus.PENDING)
            db.add(k); db.flush()
            db.add(TaskBookItem(task_id=k.id, book_id=b.id, book_section_id=sec.id,
                                planned_count=planned, completed_count=done))
        for a, z in ((D(-20), D(-14)), (D(-7), D(-4)), (D(-2), D(11))):
            db.add(WeeklyProgram(student_id=s.id, coach_id=t.id, start_date=a, end_date=z)); db.flush()
        for i in range(-20, -13):
            task(D(i), 4, 4 if i < -16 else 0)
        for i in range(-7, -3):              # P2: 4 günün 3'ünde çalıştı
            task(D(i), 3, 3 if i < -4 else 0)
        for i in range(-2, 12):              # P3: sürüyor
            task(D(i), 2, 2 if i < 0 else 0)
        # taslak program: rapor listesine girmemeli
        db.add(WeeklyProgram(student_id=s.id, coach_id=t.id, start_date=D(12), end_date=D(18)))
        task(D(13), 3, 0, draft=True)
        db.commit()
        return {"t": t.id, "t2": t2.id, "s": s.id, "e": e.id, "p": p.id}


def cleanup(d):
    with SessionLocal() as db:
        tids = [x for (x,) in db.query(Task.id).filter(Task.student_id == d["s"])]
        db.execute(delete(TaskBookItem).where(TaskBookItem.task_id.in_(tids or [0])))
        db.execute(delete(Task).where(Task.student_id == d["s"]))
        db.execute(delete(WeeklyProgram).where(WeeklyProgram.student_id == d["s"]))
        db.execute(delete(NotificationLog).where(NotificationLog.student_id == d["s"]))
        db.execute(delete(ExamParentReport).where(ExamParentReport.student_id == d["s"]))
        db.execute(delete(ParentStudentLink).where(ParentStudentLink.student_id == d["s"]))
        for b in db.query(Book).filter(Book.teacher_id == d["t"]):
            db.execute(delete(BookSection).where(BookSection.book_id == b.id))
        db.execute(delete(Book).where(Book.teacher_id == d["t"]))
        db.execute(delete(Subject).where(Subject.teacher_id == d["t"]))
        db.execute(delete(User).where(User.id.in_(list(d.values()))))
        db.commit()


def login(k):
    get_login_limiter().reset()
    c = TestClient(app)
    r = c.post("/api/v2/auth/login", json={"email": f"{PFX}_{k}@test.invalid", "password": PWD})
    assert r.status_code == 200, r.text
    return c


def mails(db, d):
    return [json.loads(x.payload_json) for x in db.query(NotificationLog).filter(
        NotificationLog.student_id == d["s"], NotificationLog.kind == NotificationKind.WEEKLY_REPORT)
        .order_by(NotificationLog.id)]


def run_cron(db, day):
    n = datetime(day.year, day.month, day.day, 16, 0, tzinfo=timezone.utc)
    # yalnız test çifti: gerçek yerel velilere kuyruk yazılmasın
    orig = cron_jobs._all_parent_student_pairs
    cron_jobs._all_parent_student_pairs = lambda db_, **kw: [x for x in orig(db_, **kw)
                                                             if x[1].email.startswith(PFX)]
    try:
        out = cron_jobs.parent_weekly_report(db, now=n)
        db.commit()
        return out
    finally:
        cron_jobs._all_parent_student_pairs = orig


def main() -> int:
    d = seed()
    try:
        with SessionLocal() as db:
            s, p = db.get(User, d["s"]), db.get(User, d["p"])
            ws = report_weeks.list_weeks(db, s, T)
            print("== hafta listesi")
            check("1 üç program haftası; taslak program yok",
                  [(w.start, w.end) for w in ws] == [(D(-20), D(-14)), (D(-7), D(-4)), (D(-2), D(11))],
                  str([(w.start, w.end) for w in ws]))
            check("2 mola gününde varsayılan = biten 4 günlük program",
                  report_weeks.default_week(ws, D(-3)).start == D(-7))
            check("3 tarih → içinde bulunduğu program", report_weeks.resolve(ws, D(-5)).start == D(-7))
            check("3b eski Pazartesi tarihi → 6 gün içinde başlayan program",
                  report_weeks.resolve(ws, D(-9)).start == D(-7))

            print("== rapor")
            r = rep_for(db, s, D(-7), today=D(-3))
            check("4 rapor günleri = 4 gün, komşu programdan gün yok",
                  [x["date"] for x in r["daily"]] == [D(i).isoformat() for i in range(-7, -3)])
            check("4b görev 3/4 · %75", (r["gorev_done"], r["gorev_total"], r["completion_pct"]) == (3, 4, 75), str(r["gorev_total"]))
            check("4c çalışılan gün 3/4 (7'ye bölünmez)", (r["active_days"], r["planned_days"]) == (3, 4))
            c = r["comparison"]
            check("5 önceki programla yüzde kıyası var", c["last_completion_pct"] == 57 and c["completion_delta"] == 18, str(c))
            check("5b uzunluk farklı (4 ↔ 7 gün) → test farkı verilmez", c["test_delta"] is None and c["last_days"] == 7, str(c))
            check("6 metin 'bu programda' der, 'geçen hafta' demez",
                  "bu programda görev verilen 4 günün 3 tanesinde" in r["verdict_text"] and "eçen hafta" not in r["verdict_text"],
                  r["verdict_text"])
            check("7 mola günü: ileri yok, geri var", r["has_prev"] and not r["has_next"])
            r14 = rep_for(db, s, D(0), today=D(0))
            check("8 14 günlük program tek rapor", r14["days"] == 14 and len(r14["daily"]) == 14)

            print("== e-posta")
            pl = build_mail_payload(db, p, s, today=D(-3))
            check("9 e-posta haftası = program", (pl["week_start"], pl["week_end"]) == (D(-7).isoformat(), D(-4).isoformat()))
            check("9b sıradaki program tarihi", pl["next_week"] and pl["next_week"]["tasks"] == 14, str(pl["next_week"]))
            sub, html = email_service.render_template_safe("parent_weekly_report", {**pl, "unsubscribe_token": "x"})[:2]
            check("10 konu 'program haftası' + %75", "program haftası" in sub and "%75" in sub, sub)
            check("10b şablonda 3/4, 'Geçen hafta' ve 'Pazartesi' yok",
                  "3/4" in html and "Geçen hafta" not in html and "Pazartesi" not in html and "Sıradaki program" in html)

            print("== cron")
            run_cron(db, D(-4))
            check("11 programın son günü gönderilmez", all(m["week_start"] != D(-7).isoformat() for m in mails(db, d)))
            run_cron(db, D(-3))
            ms = [m for m in mails(db, d) if m["week_start"] == D(-7).isoformat()]
            check("12 ertesi akşam gönderilir (mola günü)", len(ms) == 1, str(len(mails(db, d))))
            check("12b e-postada girişsiz bağlantı", "/rapor/" in (ms[0].get("report_url") or ""))
            run_cron(db, D(-3)); run_cron(db, D(-2)); run_cron(db, D(-1))
            check("13 tekrar yok", len([m for m in mails(db, d) if m["week_start"] == D(-7).isoformat()]) == 1)
            before = len(mails(db, d))
            run_cron(db, D(5))
            check("13b program sürerken gönderilmez", len(mails(db, d)) == before)
            run_cron(db, D(14))
            check("13c iş kaçtıysa 3 güne kadar telafi", mails(db, d)[-1]["week_start"] == D(-2).isoformat())
            w2 = ws[1]
            check("14 geçiş: bitişi kapsayan eski Pzt–Paz e-postası → ikinci kez gitmez",
                  report_weeks.already_mailed(w2, [(D(-9).isoformat(), D(-3).isoformat())]))
            check("14b bitişten önce biten eski e-posta engellemez",
                  not report_weeks.already_mailed(w2, [(D(-12).isoformat(), D(-6).isoformat())]))

            print("== bağlantı · PDF · Rota · mesaj önerisi")
            new, _ = get_or_create_link(db, kind="weekly", student_id=s.id, actor_id=None, week_start=D(-7), week_end=D(-4))
            nd = build_link_data(db, new)
            days = next(x for x in nd["sections"] if x["title"] == "Gün gün")["rows"]
            check("15 bağlantı: 4 gün satırı", len(days) == 4 and any(x["label"] == "Çalışılan gün" and x["value"] == "3/4"
                                                                        for x in nd["hero"]["stats"]), str(days))
            check("15b PDF üretilir", render_report_pdf(nd)[:4] == b"%PDF")
            mon = D(-7) - timedelta(days=D(-7).weekday())
            old, _ = get_or_create_link(db, kind="weekly", student_id=s.id, actor_id=None, week_start=mon)
            od = build_link_data(db, old)
            check("16 eski bağlantı (bitiş kaydı yok) Pzt–Paz 7 gün olarak açılır",
                  len(next(x for x in od["sections"] if x["title"] == "Gün gün")["rows"]) == 7)
            bd = build_bundle(db, p, s, "program", today=D(-3))
            check("17 Rota mola gününde biten programı anlatır",
                  bd["week"]["start"] == D(-7).isoformat() and bd["week"]["ended"] and
                  compute_signature(db, s.id, "program", D(-3))["week"] == D(-7).isoformat(), str(bd["week"]))
            sg = [x for x in message_suggestions.build_for_student(db, s, D(-3)) if x.key.startswith("report_weekly:")]
            check("18 mesaj önerisi biten program için", len(sg) == 1 and "programının raporu" in sg[0].text
                  and sg[0].report["week_end"] == D(-4).isoformat(), str([x.text for x in sg]))
            db.rollback()

        print("== uçlar")
        c, c2, pc = login("t"), login("t2"), login("p")
        wk = c.get(f"/api/v2/teacher/students/{d['s']}/report-weeks")
        rows = wk.json()["weeks"]
        check("19 koç listesi: yalnız biten programlar, yeni → eski",
              [x["start"] for x in rows] == [D(-7).isoformat(), D(-20).isoformat()], wk.text[:300])
        check("19b görev sayısı", [x["task_count"] for x in rows] == [4, 7])
        check("20 verisi olmayan öğrencide boş liste",
              c.get(f"/api/v2/teacher/students/{d['e']}/report-weeks").json()["weeks"] == [])
        check("21 başka koç 404", c2.get(f"/api/v2/teacher/students/{d['s']}/report-weeks").status_code == 404)
        lk = c.post(f"/api/v2/teacher/students/{d['s']}/parent-report-link",
                    json={"kind": "weekly", "week_start": D(-7).isoformat()})
        pub = TestClient(app).get(f"/api/v2/public/exam-report/{lk.json()['token']}").json()
        check("22 WhatsApp bağlantısı program aralığını açar", str(D(-7).day) in pub["subtitle"], pub.get("subtitle"))
        pr = pc.get(f"/api/v2/parent/students/{d['s']}/weekly-report").json()
        check("23 veli ekranı varsayılan = son biten program", pr["start"] == D(-7).isoformat() and pr["has_next"], str(pr.get("start")))
        nx = pc.get(f"/api/v2/parent/students/{d['s']}/weekly-report", params={"week_start": pr["next_start"]}).json()
        check("24 ileri → sürmekte olan program; daha ileri yok", nx["start"] == D(-2).isoformat() and not nx["has_next"])
    finally:
        cleanup(d)
    print(f"\n{passed} passed · {len(failed)} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

"""WP1 — Weekly Programs smoke (10 senaryo).

1.  POST happy: 30 May–5 Haz (7 gün) → 200 + day_count=7
2.  Süre 15 gün → 422 too_long
3.  Bitiş < başlangıç → 422 invalid_range
4.  Çakışma → 409 + detail.overlaps listesi
5.  allow_overlap=true → 200 (zorla yarat)
6.  GET liste → 2 program + active_program_id (today eklenmiş aralıkta)
7.  PATCH tarih → 200, day_count güncel
8.  PATCH çakıştıran tarih (başkasıyla) → 409
9.  DELETE program → 200, listede yok
10. wrap-legacy: programa bağlı olmayan 5 görev → 200 + tek "Eski Dönem" program
11. Başka koçun öğrencisi (sahiplik) → 404 not_found
12. Anon → 401, başka rol → 403
13. task_count: boş program 0, görevli program N (UI "boş mu?" göstergesi)
14. SAHA: yanlış tarihle açılan programı 1 gün geri kaydır → 200 + tarihler düzelir
15. Boş programı sil → 200; görevli programı sil (delete_tasks=false) → görevler KORUNUR
"""
from __future__ import annotations

import sys
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import secrets
from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import delete as sa_delete

from app.database import SessionLocal
from app.main import app
from app.models import (
    SuspiciousIp,
    Task,
    TaskBookItem,
    TaskStatus,
    TaskType,
    User,
    UserRole,
    WeeklyProgram,
)
from app.services.rate_limit import get_login_limiter
from app.services.security import hash_password


PFX = f"v2wp_{secrets.token_hex(3)}"
TEACHER_EMAIL = f"{PFX}_t@test.invalid"
TEACHER2_EMAIL = f"{PFX}_t2@test.invalid"
STUDENT_EMAIL = f"{PFX}_s@test.invalid"
STUDENT2_EMAIL = f"{PFX}_s2@test.invalid"   # teacher2'nin öğrencisi (sahiplik testi)
PARENT_EMAIL = f"{PFX}_p@test.invalid"
PASSWORD = "TestPass123!@xyz"

passed = 0
failed: list[str] = []
created_program_ids: list[int] = []


def check(label: str, cond: bool, detail: str = "") -> None:
    global passed
    if cond:
        passed += 1
        print(f"  [PASS] {label}")
    else:
        failed.append(f"{label} -- {detail}")
        print(f"  [FAIL] {label}  ({detail})")


def _seed() -> dict:
    """1 koç + 1 öğrenci + 1 koç2 + 1 öğrenci2 (sahiplik için) + 5 task (programa bağlı değil)."""
    today = date.today()
    with SessionLocal() as db:
        teacher = User(
            email=TEACHER_EMAIL, password_hash=hash_password(PASSWORD),
            full_name="WP Test Koç", role=UserRole.TEACHER,
            is_active=True, plan="solo_pro",
        )
        teacher2 = User(
            email=TEACHER2_EMAIL, password_hash=hash_password(PASSWORD),
            full_name="WP Test Koç 2", role=UserRole.TEACHER,
            is_active=True, plan="solo_pro",
        )
        student = User(
            email=STUDENT_EMAIL, password_hash=hash_password(PASSWORD),
            full_name="WP Öğrenci", role=UserRole.STUDENT,
            is_active=True, grade_level=8,
        )
        student2 = User(
            email=STUDENT2_EMAIL, password_hash=hash_password(PASSWORD),
            full_name="Başka Koç Öğrencisi", role=UserRole.STUDENT,
            is_active=True, grade_level=8,
        )
        parent = User(
            email=PARENT_EMAIL, password_hash=hash_password(PASSWORD),
            full_name="WP Veli (rol guard)", role=UserRole.PARENT,
            is_active=True,
        )
        db.add_all([teacher, teacher2, student, student2, parent])
        db.flush()
        student.teacher_id = teacher.id
        student2.teacher_id = teacher2.id

        # 5 unlinked task (today-10 → today-6)
        for i in range(5):
            task_date = today - timedelta(days=10 - i)  # today-10, -9, -8, -7, -6
            t = Task(
                student_id=student.id, date=task_date, type=TaskType.OTHER,
                title=f"Legacy görev {i+1}",
                status=TaskStatus.PENDING, order=0, is_draft=False,
                published_at=datetime.now(timezone.utc),
            )
            db.add(t)
            db.flush()
            # Kitapsız etiket — basit
            db.add(TaskBookItem(
                task_id=t.id, book_id=None, book_section_id=None,
                label="Test", planned_count=5,
            ))
        db.commit()
        return {
            "teacher_id": teacher.id,
            "teacher2_id": teacher2.id,
            "student_id": student.id,
            "student2_id": student2.id,
            "parent_id": parent.id,
        }


def _cleanup(seed: dict) -> None:
    with SessionLocal() as db:
        # Programlar
        if created_program_ids:
            db.execute(sa_delete(WeeklyProgram).where(
                WeeklyProgram.id.in_(created_program_ids)))
        db.execute(sa_delete(WeeklyProgram).where(
            WeeklyProgram.student_id.in_([seed["student_id"], seed["student2_id"]])))
        # Tasks
        task_ids = [tid for (tid,) in db.query(Task.id)
                    .filter(Task.student_id == seed["student_id"]).all()]
        if task_ids:
            db.execute(sa_delete(TaskBookItem).where(
                TaskBookItem.task_id.in_(task_ids)))
            db.execute(sa_delete(Task).where(Task.id.in_(task_ids)))
        # Users
        db.execute(sa_delete(User).where(User.id.in_([
            seed["student_id"], seed["student2_id"], seed["parent_id"],
            seed["teacher_id"], seed["teacher2_id"],
        ])))
        db.execute(sa_delete(SuspiciousIp).where(SuspiciousIp.ip == "testclient"))
        db.commit()


def _login(client: TestClient, email: str) -> int:
    get_login_limiter().reset()
    r = client.post("/api/v2/auth/login", json={"email": email, "password": PASSWORD})
    return r.status_code


def main() -> int:
    print(f"\n=== WP1 weekly programs smoke — prefix: {PFX} ===\n")
    seed = _seed()
    sid = seed["student_id"]

    try:
        client = TestClient(app)
        assert _login(client, TEACHER_EMAIL) == 200

        today = date.today()
        sd1 = today.isoformat()
        ed1 = (today + timedelta(days=6)).isoformat()

        # 1. happy
        r = client.post(
            f"/api/v2/teacher/students/{sid}/programs",
            json={"start_date": sd1, "end_date": ed1, "name": "Test Hafta 1"},
        )
        body = r.json() if r.text else {}
        p1_id = body.get("data", {}).get("id")
        if p1_id:
            created_program_ids.append(p1_id)
        ok = (
            r.status_code == 200
            and body.get("data", {}).get("day_count") == 7
            and body.get("data", {}).get("is_active") is True
        )
        check("1. POST happy 7 gün → 200 + active",
              ok, f"status={r.status_code} body={r.text[:200]}")

        # 2. too_long (15 gün)
        r = client.post(
            f"/api/v2/teacher/students/{sid}/programs",
            json={
                "start_date": (today + timedelta(days=20)).isoformat(),
                "end_date": (today + timedelta(days=34)).isoformat(),
            },
        )
        body = r.json() if r.text else {}
        ok = (r.status_code == 422
              and body.get("detail", {}).get("code") == "too_long")
        check("2. 15 gün → 422 too_long",
              ok, f"status={r.status_code} body={r.text[:200]}")

        # 3. invalid_range
        r = client.post(
            f"/api/v2/teacher/students/{sid}/programs",
            json={
                "start_date": (today + timedelta(days=30)).isoformat(),
                "end_date": (today + timedelta(days=20)).isoformat(),
            },
        )
        body = r.json() if r.text else {}
        ok = (r.status_code == 422
              and body.get("detail", {}).get("code") == "invalid_range")
        check("3. end < start → 422 invalid_range",
              ok, f"status={r.status_code}")

        # 4. çakışma (today + 2gun --> today + 8gun çakışıyor P1 ile)
        r = client.post(
            f"/api/v2/teacher/students/{sid}/programs",
            json={
                "start_date": (today + timedelta(days=2)).isoformat(),
                "end_date": (today + timedelta(days=8)).isoformat(),
            },
        )
        body = r.json() if r.text else {}
        ok = (
            r.status_code == 409
            and body.get("detail", {}).get("code") == "overlap"
            and isinstance(body.get("detail", {}).get("overlaps"), list)
            and len(body["detail"]["overlaps"]) == 1
        )
        check("4. çakışma → 409 + overlaps listesi",
              ok, f"status={r.status_code} body={r.text[:200]}")

        # 5. allow_overlap=True → zorla yarat
        r = client.post(
            f"/api/v2/teacher/students/{sid}/programs",
            json={
                "start_date": (today + timedelta(days=2)).isoformat(),
                "end_date": (today + timedelta(days=8)).isoformat(),
                "allow_overlap": True,
            },
        )
        body = r.json() if r.text else {}
        p2_id = body.get("data", {}).get("id")
        if p2_id:
            created_program_ids.append(p2_id)
        ok = r.status_code == 200 and body.get("data", {}).get("day_count") == 7
        check("5. allow_overlap=True → 200",
              ok, f"status={r.status_code}")

        # 6. GET liste
        r = client.get(f"/api/v2/teacher/students/{sid}/programs")
        body = r.json() if r.text else {}
        items = body.get("items", [])
        ok = (
            r.status_code == 200
            and len(items) == 2
            and body.get("active_program_id") in (p1_id, p2_id)  # ikisi de today'i kapsıyor
            and body.get("unlinked_task_count", 0) >= 5  # legacy task'lar unlinked
        )
        check("6. GET liste → 2 program + active_id + unlinked≥5",
              ok, f"items={len(items)} active={body.get('active_program_id')} unlinked={body.get('unlinked_task_count')}")

        # 7. PATCH çakışma (P1'i P2 üstüne uzatmaya çalış — P2 hâlâ var)
        r = client.post(
            f"/api/v2/teacher/students/{sid}/programs/{p1_id}",
            json={"end_date": (today + timedelta(days=10)).isoformat()},
        )
        body = r.json() if r.text else {}
        ok = (r.status_code == 409
              and body.get("detail", {}).get("code") == "overlap")
        check("7. PATCH çakışma → 409",
              ok, f"status={r.status_code}")

        # 8. DELETE P2 → kalır sadece P1 [today..today+6]
        r = client.post(
            f"/api/v2/teacher/students/{sid}/programs/{p2_id}/delete",
            json={"delete_tasks": False},
        )
        ok = r.status_code == 200
        check("8. DELETE P2 → 200",
              ok, f"status={r.status_code}")
        if ok and p2_id in created_program_ids:
            created_program_ids.remove(p2_id)

        # 9. PATCH P1'i 5 güne kısalt → 200
        new_end = (today + timedelta(days=4)).isoformat()
        r = client.post(
            f"/api/v2/teacher/students/{sid}/programs/{p1_id}",
            json={"end_date": new_end},
        )
        body = r.json() if r.text else {}
        ok = r.status_code == 200 and body.get("data", {}).get("day_count") == 5
        check("9. PATCH bitiş → 5 gün",
              ok, f"status={r.status_code} day_count={body.get('data', {}).get('day_count')}")

        # 10. wrap-legacy: legacy (today-10..today-6) hiç bir programda değil
        r = client.post(
            f"/api/v2/teacher/students/{sid}/programs/wrap-legacy",
            json={"name": "Eski Dönem Test"},
        )
        body = r.json() if r.text else {}
        p3_id = body.get("data", {}).get("id")
        if p3_id:
            created_program_ids.append(p3_id)
        ok = (
            r.status_code == 200
            and body.get("data", {}).get("name") == "Eski Dönem Test"
            and body.get("data", {}).get("day_count") == 5  # today-10..today-6 = 5 gün
        )
        check("10. wrap-legacy → 'Eski Dönem' programı, 5 gün",
              ok, f"status={r.status_code} day_count={body.get('data', {}).get('day_count')}")

        # 10b. wrap-legacy tekrar → unlinked yok artık → 422
        r = client.post(
            f"/api/v2/teacher/students/{sid}/programs/wrap-legacy",
            json={},
        )
        body = r.json() if r.text else {}
        detail = body.get("detail")
        # detail dict olmalı; Pydantic 422'lerinde liste olur, biz manuel 422 atıyoruz dict
        code = detail.get("code") if isinstance(detail, dict) else None
        ok = r.status_code == 422 and code == "no_unlinked_tasks"
        check("10b. wrap-legacy yine → 422 no_unlinked_tasks",
              ok, f"status={r.status_code} code={code}")

        # 13. task_count — UI'daki "boş program" göstergesinin kaynağı.
        #     P3 (wrap-legacy) 5 legacy görevi kapsar; P1 [today..today+6] boş.
        r = client.get(f"/api/v2/teacher/students/{sid}/programs")
        body = r.json() if r.text else {}
        by_id = {it["id"]: it for it in body.get("items", [])}
        p3 = by_id.get(p3_id) or {}
        p1 = by_id.get(p1_id) or {}
        ok = (
            r.status_code == 200
            and p3.get("task_count") == 5
            and p1.get("task_count") == 0
        )
        check("13. task_count: görevli=5, boş=0",
              ok, f"p3={p3.get('task_count')} p1={p1.get('task_count')}")

        # 14. SAHA SENARYOSU (koç geri bildirimi): program yanlış tarihle
        #     açıldı (02-08 yerine 03-09) → tek adımda 1 gün geri kaydır.
        wrong_start = today + timedelta(days=31)
        wrong_end = today + timedelta(days=37)
        r = client.post(
            f"/api/v2/teacher/students/{sid}/programs",
            json={
                "start_date": wrong_start.isoformat(),
                "end_date": wrong_end.isoformat(),
                "name": "Yanlış Tarihli",
            },
        )
        wrong_id = (r.json().get("data") or {}).get("id") if r.text else None
        if wrong_id:
            created_program_ids.append(wrong_id)
        fixed_start = wrong_start - timedelta(days=1)
        fixed_end = wrong_end - timedelta(days=1)
        r = client.post(
            f"/api/v2/teacher/students/{sid}/programs/{wrong_id}",
            json={
                "start_date": fixed_start.isoformat(),
                "end_date": fixed_end.isoformat(),
            },
        )
        body = r.json() if r.text else {}
        d = body.get("data", {})
        ok = (
            r.status_code == 200
            and d.get("start_date") == fixed_start.isoformat()
            and d.get("end_date") == fixed_end.isoformat()
            and d.get("day_count") == 7
        )
        check("14. yanlış tarihli programı 1 gün geri kaydır → düzeldi",
              ok, f"status={r.status_code} {d.get('start_date')}→{d.get('end_date')}")

        # 15a. Boş programı sil (görev yok → uyarısız silinir)
        r = client.post(
            f"/api/v2/teacher/students/{sid}/programs/{wrong_id}/delete",
            json={"delete_tasks": False},
        )
        body = r.json() if r.text else {}
        gone = client.get(f"/api/v2/teacher/students/{sid}/programs").json()
        still = [it for it in gone.get("items", []) if it["id"] == wrong_id]
        ok = (
            r.status_code == 200
            and body.get("data", {}).get("tasks_deleted") == 0
            and not still
        )
        check("15a. boş programı sil → 200, listeden düştü",
              ok, f"status={r.status_code} kalan={len(still)}")

        # 15b. Görevli programı sil (delete_tasks=False) → GÖREVLER KORUNUR.
        #      Program yalnız bir tarih-aralığı kapısıdır; silinmesi öğrencinin
        #      görev geçmişini silmemeli.
        with SessionLocal() as db2:
            before = (
                db2.query(Task)
                .filter(Task.student_id == sid)
                .count()
            )
        r = client.post(
            f"/api/v2/teacher/students/{sid}/programs/{p3_id}/delete",
            json={"delete_tasks": False},
        )
        body = r.json() if r.text else {}
        with SessionLocal() as db2:
            after = (
                db2.query(Task)
                .filter(Task.student_id == sid)
                .count()
            )
        ok = (
            r.status_code == 200
            and body.get("data", {}).get("tasks_deleted") == 0
            and after == before
        )
        check("15b. görevli programı sil → görevler korunur",
              ok, f"status={r.status_code} önce={before} sonra={after}")

        # 16. Hafta görünümü programın GERÇEK aralığını döndürür (7 gün varsayımı yok):
        #     4 günlük program → 4 gün (sonraki programın günleri sızmaz),
        #     14 günlük program → 14 gün (ikinci hafta kesilmez).
        from datetime import date as _date, timedelta as _td
        base = _date.today() + _td(days=120)
        rng: list = []
        for n_days, lbl in ((4, "16a"), (14, "16b")):
            s = base
            e = base + _td(days=n_days - 1)
            base = e + _td(days=1)  # bir sonraki program hemen ertesi gün başlar
            r = client.post(
                f"/api/v2/teacher/students/{sid}/programs",
                json={"start_date": s.isoformat(), "end_date": e.isoformat(),
                      "name": f"Aralık testi {n_days}"},
            )
            pid = (r.json() if r.text else {}).get("data", {}).get("id")
            if pid:
                created_program_ids.append(pid)
            w = client.get(f"/api/v2/teacher/students/{sid}/week?program_id={pid}")
            wb = w.json() if w.text else {}
            ok = (
                w.status_code == 200
                and wb.get("start_date") == s.isoformat()
                and wb.get("end_date") == e.isoformat()
                and len(wb.get("days", [])) == n_days
                and wb.get("current_program_id") == pid
            )
            check(f"{lbl}. {n_days} günlük program → hafta görünümü {n_days} gün",
                  ok, f"status={w.status_code} {wb.get('start_date')}→{wb.get('end_date')} "
                      f"gün={len(wb.get('days', []))}")
            rng.append((s, e))

        # 16c-e. Tarihle gezinme (mobil önceki/sonraki + web tazeleme) program sınırına oturur.
        (s4, e4), (s14, e14) = rng
        w = client.get(f"/api/v2/teacher/students/{sid}/week?start={(s4 + _td(days=1)).isoformat()}")
        wb = w.json()
        check("16c. programın içindeki tarih → o programın aralığı (4 gün) + sonraki = yeni program",
              wb.get("start_date") == s4.isoformat() and wb.get("end_date") == e4.isoformat()
              and wb.get("next_start") == s14.isoformat(),
              f"{wb.get('start_date')}→{wb.get('end_date')} next={wb.get('next_start')}")
        w = client.get(f"/api/v2/teacher/students/{sid}/week?start={wb.get('next_start')}")
        wb = w.json()
        check("16d. sonraki → 14 günlük programın tamamı + önceki = 4 günlük programın başı",
              len(wb.get("days", [])) == 14 and wb.get("prev_start") == s4.isoformat(),
              f"gün={len(wb.get('days', []))} prev={wb.get('prev_start')}")
        gap = s4 - _td(days=3)
        w = client.get(f"/api/v2/teacher/students/{sid}/week?start={gap.isoformat()}")
        wb = w.json()
        check("16e. programsız tarih → pencere sonraki programın başında kesilir",
              wb.get("end_date") == (s4 - _td(days=1)).isoformat(),
              f"{wb.get('start_date')}→{wb.get('end_date')}")

        # 11. Başka koçun öğrencisi
        r = client.get(
            f"/api/v2/teacher/students/{seed['student2_id']}/programs"
        )
        ok = r.status_code == 404
        check("11. Başka koçun öğrencisi → 404",
              ok, f"status={r.status_code}")

        # 12. Anon + parent role
        anon = TestClient(app)
        r1 = anon.get(f"/api/v2/teacher/students/{sid}/programs")
        ok_anon = r1.status_code == 401

        pc = TestClient(app)
        assert _login(pc, PARENT_EMAIL) == 200
        r2 = pc.get(f"/api/v2/teacher/students/{sid}/programs")
        ok_parent = r2.status_code == 403
        check("12. anon→401 + parent→403",
              ok_anon and ok_parent,
              f"anon={r1.status_code} parent={r2.status_code}")

    finally:
        _cleanup(seed)

    total = passed + len(failed)
    print(f"\n=== Sonuç: {passed}/{total} geçti ===\n")
    if failed:
        print("Başarısız senaryolar:")
        for f in failed:
            print(f"  - {f}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Canlı tarayıcı — aramalı, alfabetik konu seçici (Soru satırlarını düzelt).

Geçici koç + öğrenci + LGS denemesi kurar, siler. Ön koşul: :3000 web, :8081 API.
"""
from __future__ import annotations

import os
import sys
from datetime import date

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from playwright.sync_api import sync_playwright  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.models import CurriculumModel, ExamSection, ExamTopicAlias, Subject, User  # noqa: E402
from app.models.exam_result import ExamResult, ExamResultQuestion  # noqa: E402
from app.models.user import UserRole  # noqa: E402
from app.services.curriculum_mapping import normalize  # noqa: E402
from app.services.security import hash_password  # noqa: E402

WEB = os.environ.get("LIVE_WEB", "http://localhost:3000")
COACH, STUDENT, PWD = "live_topicsel_k@test.invalid", "live_topicsel_o@test.invalid", "LiveTopic2026!x"
SHOTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".shots")
os.makedirs(SHOTS, exist_ok=True)
ok, bad = 0, []


def check(label, cond, detail=""):
    global ok
    ok += bool(cond)
    if not cond:
        bad.append(label)
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}" + ("" if cond else f"  ({str(detail)[:300]})"))


def clean(db):
    ids = [u.id for u in db.query(User).filter(User.email.in_([COACH, STUDENT]))]
    if ids:
        ex = [e.id for e in db.query(ExamResult).filter(ExamResult.student_id.in_(ids))]
        db.query(ExamResultQuestion).filter(ExamResultQuestion.exam_result_id.in_(ex)).delete()
        db.query(ExamResult).filter(ExamResult.id.in_(ex)).delete()
        db.query(ExamTopicAlias).filter(ExamTopicAlias.created_by_id.in_(ids)).delete()
        db.query(User).filter(User.id.in_(ids)).delete()
        db.commit()


def setup():
    db = SessionLocal()
    clean(db)
    k = User(email=COACH, password_hash=hash_password(PWD), full_name="Canlı Konu Koç",
             role=UserRole.TEACHER, is_active=True, must_change_password=False)
    db.add(k)
    db.flush()
    s = User(email=STUDENT, password_hash=hash_password(PWD), full_name="Canlı Konu Öğrenci",
             role=UserRole.STUDENT, is_active=True, must_change_password=False, teacher_id=k.id,
             grade_level=8)
    db.add(s)
    db.flush()
    din = next(x for x in db.query(Subject).filter(
        Subject.is_builtin.is_(True), Subject.curriculum_model == CurriculumModel.LGS)
        if normalize(x.name).startswith("din"))
    e = ExamResult(student_id=s.id, created_by_id=k.id, title="Canlı Konu Denemesi", exam_date=date.today(),
                   section=ExamSection.LGS, total_correct=2, total_wrong=2, total_blank=0, net=1.33,
                   import_source="pdf_import")
    db.add(e)
    db.flush()
    t = {x.name: x for x in din.topics}
    for no, lab, tp in ((1, "Kaza Ve Kader", t["Kader ve Kaza İnancı"]), (2, "Zekat Ve Sadaka", t["Zekât ve Sadaka"]),
                        (3, "Hac ve Kurban", t["Hac ve Kurban"]), (4, "Bir Peygamber Tanıyoru…", None)):
        db.add(ExamResultQuestion(exam_result_id=e.id, question_no=no, subject_name_raw="Din Kültürü",
                                  subject_id=din.id, topic_label_raw=lab, topic_id=tp.id if tp else None,
                                  correct_answer="A", student_answer="A" if no < 3 else "B",
                                  result="dogru" if no < 3 else "yanlis"))
    db.commit()
    out = (s.id, e.id)
    db.close()
    return out


def main() -> int:
    sid, eid = setup()
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(channel="chrome")
            page = b.new_context(viewport={"width": 1280, "height": 900}).new_page()
            errs: list[str] = []
            page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
            page.goto(f"{WEB}/login", wait_until="networkidle")
            page.fill('input[type="email"]', COACH)
            page.fill('input[type="password"]', PWD)
            page.click('button[type="submit"]')
            page.wait_for_url("**/teacher/**", timeout=60000)

            def open_editor():
                page.goto(f"{WEB}/teacher/students/{sid}?r={os.urandom(2).hex()}#exams", wait_until="networkidle")
                page.wait_for_timeout(2500)
                for txt in ("Daha sonra",):
                    x = page.get_by_role("button", name=txt)
                    if x.count() and x.first.is_visible():
                        x.first.click()
                tab = page.get_by_role("tab", name="Tüm Denemeler")
                if tab.count():
                    tab.first.click()
                    page.wait_for_timeout(600)
                try:
                    page.get_by_role("button", name="Deneme işlemleri").first.click(timeout=15000)
                except Exception:
                    page.screenshot(path=os.path.join(SHOTS, "topic_select_fail.png"))
                    print([t.inner_text() for t in page.get_by_role("tab").all()], page.url, errs[:3])
                    raise
                page.get_by_role("menuitem", name="Soru satırlarını düzelt").click()
                page.wait_for_selector('button[aria-label="Müfredat konusu"]', timeout=20000)

            open_editor()
            trig = page.locator('button[aria-label="Müfredat konusu"]')
            check("1 dört satırda seçici", trig.count() == 4, trig.count())
            check("2 boş satır 'konu seç' diyor", "konu seç" in trig.nth(3).inner_text(), trig.nth(3).inner_text())
            check("3 kesik etiket uyarısı görünür", page.get_by_text("Peygamber/sure adı karnede kesik").count() > 0)
            trig.nth(3).click()
            box = page.get_by_role("combobox", name="Konu ara")
            box.wait_for()
            check("4 arama kutusu odakta", box.evaluate("e => e === document.activeElement"))
            groups = page.locator('[role="listbox"] [role="group"]')
            first = groups.first.get_attribute("aria-label")
            check("5 kendi dersi en üstte", "Din" in (first or ""), first)
            names = groups.first.locator('[role="option"] > span:first-child').all_inner_texts()
            srt = page.evaluate("n => [...n].sort((a,b)=>a.localeCompare(b,'tr',{numeric:true}))", names)
            check("6 ders içinde alfabetik", names == srt and len(names) > 20, names[:6])
            check("7 sınıf yazılı", groups.first.get_by_text("8. sınıf").count() > 5)
            lst = page.locator('[role="listbox"]')
            lst.hover()
            page.mouse.wheel(0, 600)
            page.wait_for_timeout(300)
            check("8 tekerlekle kayar", lst.evaluate("e => e.scrollTop") > 100, lst.evaluate("e => e.scrollTop"))
            page.screenshot(path=os.path.join(SHOTS, "topic_select_open.png"))
            box.fill("musa")
            opts = page.locator('[role="option"]')
            check("9 'musa' → ilk sonuç Hz. Musa", opts.count() >= 1 and "Hz. Musa" in opts.first.inner_text(),
                  opts.all_inner_texts()[:4])
            page.screenshot(path=os.path.join(SHOTS, "topic_select_search.png"))
            box.fill("suayb")
            check("10 Türkçe harfsiz arama (suayb → Hz. Şuayb)", "Hz. Şuayb" in opts.first.inner_text())
            box.fill("ucgen")
            check("11 başka dersin konusu da bulunur", "çgen" in opts.first.inner_text(), opts.all_inner_texts()[:3])
            box.fill("zzzz")
            check("12 sonuç yoksa bilgi", page.get_by_text("Bu aramaya uyan konu yok").count() == 1)
            box.fill("suayb")
            box.press("Enter")
            page.wait_for_timeout(300)
            check("13 Enter seçer, liste kapanır", "Hz. Şuayb" in trig.nth(3).inner_text() and box.count() == 0)
            trig.nth(0).click()
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
            check("14 Esc yalnız listeyi kapatır", trig.count() == 4 and box.count() == 0, trig.count())
            cut = page.evaluate("""[...document.querySelectorAll('button[aria-label="Müfredat konusu"] span')]
                .filter(e => e.scrollWidth > e.clientWidth + 1).length""")
            check("15 konu adı kırpılmıyor", cut == 0, cut)
            page.get_by_role("button", name="Kaydet").last.click()
            page.wait_for_timeout(2500)
            db = SessionLocal()
            q4 = db.query(ExamResultQuestion).filter_by(exam_result_id=eid, question_no=4).one()
            check("16 kayıt Hz. Şuayb", q4.topic and q4.topic.name == "Hz. Şuayb", q4.topic_id)
            al = db.query(ExamTopicAlias).filter(ExamTopicAlias.label_raw.like("Bir Peygamber Tanıyoru%"),
                                                 ExamTopicAlias.source == "coach").count()
            check("17 kesik etiket sözlüğe yazılmadı", al == 0, al)
            db.close()

            page.set_viewport_size({"width": 390, "height": 800})
            open_editor()
            trig.nth(3).scroll_into_view_if_needed()
            trig.nth(3).click()
            box.wait_for()
            r = page.locator('[role="listbox"]').bounding_box()
            check("18 telefonda ekrana sığar", r and r["x"] >= 0 and r["x"] + r["width"] <= 390, r)
            page.screenshot(path=os.path.join(SHOTS, "topic_select_mobile.png"))
            real = [e for e in errs if "favicon" not in e and "404" not in e]
            check("19 konsol temiz", not real, real[:2])
            b.close()
    finally:
        db = SessionLocal()
        clean(db)
        db.close()
    print(f"\n=== {ok} passed, {len(bad)} failed ===")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())

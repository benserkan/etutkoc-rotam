# -*- coding: utf-8 -*-
"""Canlı tarayıcı — veli raporu program haftası (koç kutusu + bağlantı sayfası + veli ekranı).
Kurgu test_parent_report_program_week ile aynı. :3000 + :8081 ister."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from playwright.sync_api import sync_playwright

import scripts.test_parent_report_program_week as T

WEB, SHOTS = "http://localhost:3000", ROOT / ".shots"
SHOTS.mkdir(exist_ok=True)
MON = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]


def lab(a, b):
    return f"{a.day}–{b.day} {MON[b.month - 1]}" if a.month == b.month else f"{a.day} {MON[a.month - 1]} – {b.day} {MON[b.month - 1]}"


def login(page, k):
    page.goto(f"{WEB}/login", wait_until="networkidle")
    page.fill('input[type="email"]', f"{T.PFX}_{k}@test.invalid")
    page.fill('input[type="password"]', T.PWD)
    page.click('button[type="submit"]')
    page.wait_for_timeout(6000)


def dismiss(page):
    for txt in ("Daha sonra", "Kapat"):
        b = page.get_by_role("button", name=txt, exact=True)
        if b.count() and b.first.is_visible():
            b.first.click()
            page.wait_for_timeout(400)


def overflow(page):
    return page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")


def main() -> int:
    d, check = T.seed(), T.check
    p2, p3 = lab(T.D(-7), T.D(-4)), lab(T.D(-2), T.D(11))
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(channel="chrome")
            page = b.new_context(viewport={"width": 1366, "height": 900}).new_page()
            login(page, "t")
            page.goto(f"{WEB}/teacher/students/{d['s']}", wait_until="networkidle")
            box = page.locator('[data-section="student:parent-weekly"]')
            box.wait_for(timeout=60000); page.wait_for_timeout(2500); dismiss(page)
            opts = box.locator("option").all_inner_texts()
            check("1 liste yalnız biten iki program, ilki son biten", len(opts) == 2 and p2 in opts[0] and "son biten" in opts[0], opts)
            check("1b kutuda 'Pazartesi' yok", "Pazartesi" not in box.inner_text())
            box.scroll_into_view_if_needed(); box.screenshot(path=str(SHOTS / "program_report_coach.png"))
            box.get_by_test_id("weekly-share-parent").click()
            dlg = page.get_by_role("dialog")
            dlg.get_by_text("/rapor/").wait_for(timeout=20000)
            msg = dlg.locator("textarea").input_value()
            check("2 mesaj program tarihini söyler", f"{p2} programının raporunu" in msg, msg)
            url = dlg.get_by_text("/rapor/").first.inner_text()
            page.keyboard.press("Escape")

            page.goto(f"{WEB}/rapor/{url.rsplit('/rapor/', 1)[1]}", wait_until="networkidle"); page.wait_for_timeout(1500)
            body = page.inner_text("body")
            check("3 bağlantı sayfası: program aralığı + 3/4 gün", p2 in body and "3/4" in body, body[:400])
            page.screenshot(path=str(SHOTS / "program_report_link.png"), full_page=True)

            page.goto(f"{WEB}/teacher/students/{d['e']}", wait_until="networkidle"); page.wait_for_timeout(2500)
            emp = page.get_by_test_id("weekly-share-empty")
            check("4 verisi olmayan öğrenci: liste yerine açıklama",
                  emp.count() == 1 or page.locator('[data-section="student:parent-weekly"]').count() == 0)

            for w, name in ((1366, "desktop"), (390, "mobile")):
                pg = b.new_context(viewport={"width": w, "height": 860}).new_page()
                errs: list[str] = []
                pg.on("pageerror", lambda e: errs.append(str(e)))
                login(pg, "p")
                pg.goto(f"{WEB}/parent/students/{d['s']}/report", wait_until="networkidle"); pg.wait_for_timeout(2000); dismiss(pg)
                t = pg.inner_text("main") if pg.locator("main").count() else pg.inner_text("body")
                check(f"5 veli {name}: son biten program (4 gün)", p2 in t and "(4 gün)" in t and "3/4" in t, t[:300])
                check(f"5b {name}: 'Önceki programa göre', test farkı açıklaması", "Önceki programa göre" in t and "7 günde" in t)
                check(f"5c {name}: taşma ve sayfa hatası yok", overflow(pg) <= 0 and not errs, f"{overflow(pg)} {errs}")
                pg.screenshot(path=str(SHOTS / f"program_report_parent_{name}.png"), full_page=True)
                pg.get_by_role("button", name="Sonraki").click(); pg.wait_for_timeout(2500)
                t = pg.inner_text("body")
                check(f"6 {name}: ileri → sürmekte olan 14 günlük program, sonrası kapalı",
                      p3 in t and "(14 gün)" in t and pg.get_by_role("button", name="Sonraki").is_disabled())
                check(f"6b {name}: 14 günde de taşma yok", overflow(pg) <= 0)
            b.close()
    finally:
        T.cleanup(d)
    print(f"\n{T.passed} passed · {len(T.failed)} failed")
    return 1 if T.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

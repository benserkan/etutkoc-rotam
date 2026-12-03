"""Gorusme modu canli tarayici testi (2026-12-03).

Calistir (dev: backend :8081 + next): python scripts/live_focus_mode.py [BASE]
"""
from __future__ import annotations

import sys

sys.path.insert(0, ".")
from playwright.sync_api import sync_playwright  # noqa: E402

from scripts import test_api_v2_pool_student as base  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.models import User  # noqa: E402

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000"
check = base.check


def main() -> int:
    d = base.seed()
    with SessionLocal() as db:
        db.get(User, d["st"]).full_name = "Deniz Ornek"
        db.get(User, d["gg"]).full_name = "Kerem Diger"
        db.commit()
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(channel="chrome", headless=True)
            page = b.new_page(viewport={"width": 1440, "height": 900})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"{BASE}/login", wait_until="networkidle")
            page.fill('input[name="email"]', f"{base.PFX}_t@test.invalid")
            page.fill('input[name="password"]', base.PWD)
            page.click('button[type="submit"]')
            page.wait_for_timeout(4000)
            url = f"{BASE}/teacher/students/{d['st']}"
            page.goto(url, wait_until="networkidle")
            later = page.locator('button:has-text("Daha sonra")')
            if later.count():
                later.first.click()
            page.wait_for_selector('[data-testid="enter-focus"]')
            check("1 normalde menu ve koca ozel sekmeler var",
                  page.locator('nav[aria-label="Öğretmen paneli"]').count() >= 1 and page.locator('#tab-sessions').count() == 1)
            page.screenshot(path=".shots/focus_before.png")
            page.click('[data-testid="enter-focus"]')
            page.wait_for_selector('[data-section="focus-mode-bar"]')
            body = page.inner_text("body")
            check("2 ust cubuk: ogrenci adi + gorusme modu", "Deniz Ornek" in page.inner_text('[data-section="focus-mode-bar"]') and "görüşme modu" in body)
            check("3 sol menu yok", page.locator('nav[aria-label="Öğretmen paneli"]').count() == 0)
            check("4 Seanslar / Anketler / Veliler sekmeleri gizli",
                  page.locator('#tab-sessions').count() == 0 and page.locator('#tab-surveys').count() == 0 and page.locator('#tab-parents').count() == 0)
            check("5 Denemeler / Kitaplar / Genel sekmeleri duruyor",
                  page.locator('#tab-exams').count() == 1 and page.locator('#tab-books').count() == 1 and page.locator('#tab-summary').count() == 1)
            check("6 'Ogrenciler' baglantisi, Islemler, WhatsApp, durum rozeti yok",
                  page.locator('a:has-text("← Öğrenciler")').count() == 0 and page.locator('button:has-text("İşlemler")').count() == 0
                  and "WhatsApp" not in page.inner_text("body") and "yalnız sen görürsün" not in page.inner_text("body"))
            check("7 'Diger sinyaller' kutusu gorunmuyor", not page.locator('summary:has-text("Diğer sinyaller")').is_visible())
            page.screenshot(path=".shots/focus_on.png")

            page.goto(f"{BASE}/teacher/students", wait_until="networkidle")
            page.wait_for_timeout(1500)
            check("8 ogrenci listesine gidilemez (ogrenciye geri doner)", page.url.rstrip("/").endswith(f"/teacher/students/{d['st']}"), page.url)
            page.goto(f"{BASE}/teacher/dashboard", wait_until="networkidle")
            page.wait_for_timeout(1500)
            check("9 panoya gidilemez", page.url.rstrip("/").endswith(f"/teacher/students/{d['st']}"), page.url)
            check("10 pano icerigi hic gorunmedi", "Uyarı Akışı" not in page.inner_text("body"))
            page.goto(f"{url}/pool", wait_until="networkidle")
            page.wait_for_timeout(1200)
            check("11 ogrencinin havuz sayfasi acilir, cubuk durur", page.url.endswith("/pool") and page.locator('[data-section="focus-mode-bar"]').count() == 1, page.url)
            page.reload(wait_until="networkidle")
            check("12 yenilemede mod surer", page.locator('[data-section="focus-mode-bar"]').count() == 1)

            page.keyboard.press("Control+k")
            page.wait_for_selector('[data-section="focus-switch"]')
            dlg = page.locator('[data-section="focus-switch"]')
            check("13 ogrenci degistir: yazmadan hic isim gorunmez", "Kerem" not in dlg.inner_text())
            page.fill('input[aria-label="Öğrenci adı"]', "Ker")
            page.wait_for_selector('[data-section="focus-switch"] button:has-text("Kerem Diger")')
            check("14 yalniz yazilan ada uyan ogrenci cikar", "Deniz" not in dlg.inner_text())
            page.screenshot(path=".shots/focus_switch.png")
            page.click('[data-section="focus-switch"] button:has-text("Kerem Diger")')
            page.wait_for_url(f"**/teacher/students/{d['gg']}")
            page.wait_for_timeout(800)
            check("15 diger ogrenciye gecildi, mod onda", "Kerem Diger" in page.inner_text('[data-section="focus-mode-bar"]'))

            page.click('[data-section="focus-mode-bar"] button:has-text("Çık")')
            page.wait_for_selector('nav[aria-label="Öğretmen paneli"]')
            check("16 Cik: menu ve sekmeler geri gelir", page.locator('#tab-sessions').count() == 1 and page.locator('[data-section="focus-mode-bar"]').count() == 0)

            page.set_viewport_size({"width": 390, "height": 800})
            page.click('[data-testid="enter-focus"]')
            page.wait_for_selector('[data-section="focus-mode-bar"]')
            ow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            check("17 390px: yatay tasma yok", ow <= 1, str(ow))
            page.screenshot(path=".shots/focus_mobile.png")
            check("18 sayfa hatasi yok", not errors, str(errors)[:200])
            b.close()
    finally:
        base.cleanup()
    print(f"\n{base.passed}/{base.passed + len(base.failed)} gecti")
    if base.failed:
        print("Basarisiz:", base.failed)
    return 0 if not base.failed else 1


if __name__ == "__main__":
    sys.exit(main())

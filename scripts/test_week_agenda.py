"""Haftanın gündemi — saf fonksiyon testleri (2026-12-07)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.services.week_agenda import build_agenda

ok = fail = 0
def check(name, cond):
    global ok, fail
    print(("  [PASS] " if cond else "  [FAIL] ") + name); ok += bool(cond); fail += (not cond)

def rep(subjects, *, pct=80, total=20, days=5, exams=(), delta=None, normal=None, start="2026-11-30", end="2026-12-06"):
    return {"start": start, "end": end, "gorev_total": total, "completion_pct": pct,
            "active_days": days, "subjects": [dict(subject_name=n, planned=p, completed=c, pct=round(100 * c / p) if p else 0) for n, p, c in subjects],
            "exams": list(exams), "exam_trend_delta": delta, "exam_trend_section": "TYT" if delta is not None else None,
            "normal": normal or {}}

a = build_agenda(rep([("Matematik", 10, 10), ("Fizik", 6, 2)]))
check("1 geride kalan ders gündemde", any("Fizik" in i["text"] and "4 tanesi yapılmadı" in i["text"] for i in a["items"]))
check("1b tamamı yapılan ders gündemde", any("Matematik" in i["text"] for i in a["items"]))
check("1c en çok 3 madde + cümle", len(a["items"]) <= 3 and a["sentence"].startswith("Bu hafta öne çıkanlar:"))

prev = rep([("Matematik", 10, 10), ("Fizik", 6, 1)])
b = build_agenda(rep([("Matematik", 10, 10), ("Fizik", 6, 2)]), prev)
check("2 iki haftadır geride → devam cümlesi", any("iki haftadır geride" in i["text"] for i in b["items"]))
c = build_agenda(rep([("Matematik", 10, 10), ("Fizik", 6, 6)]), prev)
check("3 açık kapandı", any("toparlandı" in i["text"] and "%17 → %100" in i["text"] for i in c["items"]))

e = build_agenda(rep([("Matematik", 10, 9)], exams=[{"exam_date": "2026-12-05", "section_label": "TYT", "net": 99.25}], delta=19.0))
check("4 deneme ilk sırada, farkıyla", e["items"][0]["kind"] == "exam" and "+19" in e["items"][0]["text"] and "99,25" in e["items"][0]["text"])
check("4b kapanış denemeye göre", e["ask_key"] in ("exam_talk", "exam_calm"))
e2 = build_agenda(rep([("Matematik", 10, 9)], exams=[{"exam_date": "2026-11-20", "section_label": "TYT", "net": 80}], delta=5))
check("5 eski deneme gündeme girmez", all(i["kind"] != "exam" for i in e2["items"]))

n = build_agenda(rep([("Matematik", 10, 3)], pct=35, normal={"pct_low": 60, "pct_high": 85}))
check("6 olağanın altı", any("olağanının (%60–85) altında" in i["text"] for i in n["items"]))

k1 = build_agenda(rep([("Fizik", 6, 2)]))
k2 = build_agenda(rep([("Fizik", 6, 2)], start="2026-12-07", end="2026-12-13"))
check("7 kapanış cümlesi üst üste aynı gitmez", k1["ask_key"] and k2["ask_key"] and k1["ask_key"] != k2["ask_key"])
br = build_agenda(rep([("Matematik", 10, 9)], exams=[{"exam_date": "2026-12-05", "series_label": "TYT · Matematik branş", "is_general": False, "net": 22},
                                                    {"exam_date": "2026-12-03", "series_label": "TYT · Fizik branş", "is_general": False, "net": 4}], delta=19.0))
check("7b branş denemesi genel gibi sunulmaz, fark yazılmaz", "2 branş denemesi" in br["items"][0]["text"] and "+19" not in br["sentence"])
check("8 programsız hafta → boş gündem", build_agenda(rep([], total=0))["items"] == [])
allg = build_agenda(rep([("Matematik", 10, 10), ("Fizik", 6, 6)], days=7))
check("9 hepsi yapıldı → tebrik kapanışı", any(i["kind"] == "all_done" for i in allg["items"]) and allg["ask_key"].startswith("praise"))
check("10 aynı veri aynı gündem", build_agenda(rep([("Fizik", 6, 2)])) == build_agenda(rep([("Fizik", 6, 2)])))
print(f"=== {ok} passed, {fail} failed ==="); sys.exit(1 if fail else 0)

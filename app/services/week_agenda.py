"""Haftanın gündemi — veli mesajı ve e-postası her hafta AYNI kalıpla gitmesin (2026-12-07).

Sorun: haftalık rapor mesajı her hafta birebir aynıydı ("…raporu hazır: görev uyumu, ders
ders durum, denemeler ve gelecek hafta"); e-postanın özet cümlesi yalnız sayıları değiştiriyordu;
sistem geçen hafta ne dediğini hatırlamıyordu.

Çözüm: o haftanın raporundan (ve bir önceki haftanınkinden) "öne çıkan en çok 3 şey" seçilir.
Ölçüm YENİ DEĞİL — `parent_weekly_report` çıktısı okunur; yalnız cümlenin kuruluşu değişir.
Yapay zekâ yok, kredi yok. Saf fonksiyon: aynı veri → aynı gündem.

  · deneme (o hafta girildiyse; aynı serideki öncekine göre fark)
  · geçen haftaki açığın kapanması / aynı dersin iki haftadır geride olması (devam cümlesi)
  · geride kalan ders · tamamı yapılan dersler
  · görev uyumunun öğrencinin olağan aralığına göre yeri
  · çalışılan gün sayısı
Kapanış cümlesi (veliden istenen) gündemin ilk maddesine göre seçilir ve hafta numarasına
göre döner: aynı durum sürse de üst üste iki hafta aynı cümle gitmez.
"""
from __future__ import annotations

import math
from datetime import date
from typing import Any

MAX_ITEMS = 3
LAG_PCT = 60      # bu oranın altı "geride"
RECOVER_PCT = 80  # geçen hafta gerideyken bu oranın üstü "açık kapandı"


def _num(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def _signed(v: float) -> str:
    return ("+" if v > 0 else "−" if v < 0 else "") + _num(abs(v))


def _lagging(rep: dict | None) -> dict[str, dict]:
    if not rep:
        return {}
    return {s["subject_name"]: s for s in rep.get("subjects") or []
            if s.get("planned", 0) >= 2 and s.get("pct", 0) < LAG_PCT}


def _candidates(rep: dict, prev: dict | None) -> list[dict]:
    from app.services.report_weeks import terms as _terms

    tr = rep.get("terms") or _terms("takvim")  # "bu programda" / "geçen hafta" …
    out: list[dict] = []
    if rep.get("no_marks"):
        # Hiç işaretleme yok: ders ders "0/12 yapılmadı" dökümü çalışmadığını varsayar → yalnız deneme kalır
        rep = {**rep, "subjects": [], "active_days": None, "normal": {}}
    start, end = rep.get("start"), rep.get("end")
    subs = {s["subject_name"]: s for s in rep.get("subjects") or []}
    prev_lag = _lagging(prev)
    now_lag = _lagging(rep)

    # 1) Bu hafta girilen deneme — genel deneme önde; branş denemeleri genel gibi sunulmaz
    week_exams = [e for e in rep.get("exams") or [] if e.get("exam_date") and start <= e["exam_date"] <= end]
    general = [e for e in week_exams if e.get("is_general", True)]
    if general:
        e = general[0]
        lab = (e.get("series_label") or e.get("section_label") or "").replace(" (genel deneme)", "").strip()
        t = f"{lab} genel denemesinde {_num(e['net'])} net" if lab else f"genel denemede {_num(e['net'])} net"
        d = rep.get("exam_trend_delta")
        if d is not None and abs(d) >= 0.5:
            t += f" (aynı türdeki bir öncekine göre {_signed(d)})"
        else:
            d = None
        tone = "good" if (d or 0) >= 1 else "warn" if (d or 0) <= -3 else "info"
        out.append({"kind": "exam", "tone": tone, "score": 90, "text": t})
    elif week_exams:
        e = week_exams[0]
        name = e.get("series_label") or e.get("title") or "branş denemesi"
        t = (f"{len(week_exams)} branş denemesi girildi (sonuncusu {name}: {_num(e['net'])} net)"
             if len(week_exams) > 1 else f"{name} denemesinde {_num(e['net'])} net")
        out.append({"kind": "exam", "tone": "info", "score": 72, "text": t})

    # 2) Geçen haftaki açık kapandı
    for name, p in prev_lag.items():
        s = subs.get(name)
        if s and s.get("planned", 0) >= 2 and s["pct"] >= RECOVER_PCT:
            out.append({"kind": "recovered", "tone": "good", "score": 85, "subject": name,
                        "text": f"{tr['prev']} geride kalan {name} toparlandı (%{p['pct']} → %{s['pct']})"})

    # 3) Geride kalan ders (iki haftadır sürüyorsa devam cümlesi)
    for name, s in sorted(now_lag.items(), key=lambda kv: kv[1]["pct"]):
        left = s["planned"] - s["completed"]
        if name in prev_lag:
            p = prev_lag[name]
            out.append({"kind": "lag_again", "tone": "warn", "score": 88, "subject": name,
                        "text": f"{name} {tr['streak']} geride: {tr['prev']} %{p['pct']}, {tr['this']} %{s['pct']} "
                                f"({s['planned']} testin {s['completed']} tanesi)"})
        else:
            out.append({"kind": "lag", "tone": "warn", "score": 70 + min(15, left), "subject": name,
                        "text": f"{name} testlerinin {left} tanesi yapılmadı ({s['completed']}/{s['planned']})"})

    # 4) Tamamı yapılan dersler
    full = [n for n, s in subs.items() if s.get("planned", 0) >= 2 and s["completed"] >= s["planned"]]
    if full and rep.get("gorev_total"):
        if len(full) == len([s for s in subs.values() if s.get("planned", 0) > 0]) and len(full) >= 2:
            out.append({"kind": "all_done", "tone": "good", "score": 80, "text": "bütün derslerin testleri eksiksiz yapıldı"})
        else:
            names = ", ".join(full[:3]) + (f" ve {len(full) - 3} ders daha" if len(full) > 3 else "")
            out.append({"kind": "full", "tone": "good", "score": 55 + min(10, len(full) * 3),
                        "text": f"{names} testlerinin tamamı yapıldı"})

    # 5) Görev uyumu — kendi olağanına göre
    nr = rep.get("normal") or {}
    pct = rep.get("completion_pct")
    if pct is not None and nr.get("pct_low") is not None and rep.get("gorev_total"):
        if pct > nr["pct_high"]:
            out.append({"kind": "above", "tone": "good", "score": 75,
                        "text": f"görev uyumu %{pct} ile olağanının (%{nr['pct_low']}–{nr['pct_high']}) üstünde"})
        elif pct < nr["pct_low"]:
            out.append({"kind": "below", "tone": "warn", "score": 82,
                        "text": f"görev uyumu %{pct} ile olağanının (%{nr['pct_low']}–{nr['pct_high']}) altında"})

    # 6) Çalışılan gün — programlı günlere göre (mola günü sayılmaz; 1–2 günlük programda söylenmez)
    ad = rep.get("active_days")
    pd = rep.get("planned_days") or 7
    if rep.get("gorev_total") and ad is not None and pd >= 3:
        if ad >= math.ceil(pd * 0.85):
            out.append({"kind": "days_high", "tone": "good", "score": 50,
                        "text": f"programlı {pd} günün {ad} tanesinde çalıştı"})
        elif ad <= max(1, round(pd * 0.3)):
            out.append({"kind": "days_low", "tone": "warn", "score": 78,
                        "text": f"programlı {pd} günün yalnız {ad} tanesinde çalıştı"})
    return out


#: Hiç işaretleme yokken kapanış — suçlama değil, öğrenme sorusu
_NO_MARKS_ASK = "Önce haftasının nasıl geçtiğini sormanız iyi bir başlangıç olur."

_ASKS: dict[str, list[tuple[str, str]]] = {
    "exam": [
        ("exam_talk", "Denemenin nasıl geçtiğini kendisinden dinlemeniz ona iyi gelir."),
        ("exam_calm", "Sonuçtan çok nerede zorlandığını konuşmanız daha faydalı olur."),
    ],
    "warn": [
        ("ask_program", "Evde günlük programını sormanız çok destek olur."),
        ("ask_time", "Çalışma saatinin sabit kalmasına yardımcı olabilirseniz kalanlar daha kolay toparlanır."),
        ("ask_subject", "{subject} için ne zorlaştırıyor diye sormanız, {to_coach}."),
    ],
    "good": [
        ("praise", "Onu tebrik ederseniz çok sevinir."),
        ("praise_effort", "Sonucu değil emeğini fark ettiğinizi söylemeniz bu düzeni korumasına yardım eder."),
    ],
    "info": [
        ("ask_week", "Haftasının nasıl geçtiğini sormanız yeterli."),
        ("ask_program", "Evde günlük programını sormanız çok destek olur."),
    ],
}


#: Mesajı koç kendi ağzından gönderiyorsa "bana"; e-posta/rapor sistemden gider → "koçuna"
_TO_COACH = {True: "bana da ipucu verir", False: "koçuna da yol gösterir"}


def _ask_for(items: list[dict], week_no: int, from_coach: bool = False) -> tuple[str | None, str]:
    """Kapanış cümlesi hafta numarasına göre döner → aynı durumda üst üste iki hafta aynı cümle gitmez."""
    if not items:
        return None, ""
    top = items[0]
    group = "exam" if top["kind"] == "exam" else top["tone"]
    opts = [o for o in _ASKS.get(group, _ASKS["info"]) if "{subject}" not in o[1] or top.get("subject")]
    pick = opts[week_no % len(opts)]
    return pick[0], pick[1].format(subject=top.get("subject") or "", to_coach=_TO_COACH[from_coach])


def build_agenda(rep: dict, prev: dict | None = None, *, from_coach: bool = False) -> dict[str, Any]:
    """rep/prev: `parent_weekly_report` çıktıları. Döner: items (≤3), sentence, ask_key, ask."""
    if not rep.get("gorev_total"):
        return {"items": [], "sentence": "", "ask_key": None, "ask": ""}
    cands = sorted(_candidates(rep, prev), key=lambda c: -c["score"])
    if rep.get("no_marks") and from_coach:  # raporda bu cümle zaten özetin kendisi
        cands.insert(0, {"kind": "no_marks", "tone": "info", "score": 100,
                         "text": f"verilen {rep['gorev_total']} görevden tamamlandı olarak işaretlenen yok, "
                                 "çalışıp işaretlemeyi unutmuş da olabilir"})
    items: list[dict] = []
    seen_subjects: set[str] = set()
    for c in cands:
        subj = c.get("subject")
        if subj and subj in seen_subjects:
            continue
        if c["kind"] == "full" and any(i["kind"] == "all_done" for i in items):
            continue
        items.append(c)
        if subj:
            seen_subjects.add(subj)
        if len(items) >= MAX_ITEMS:
            break
    try:
        week_no = date.fromisoformat(rep["start"]).isocalendar()[1]
    except Exception:  # noqa: BLE001
        week_no = 0
    ask_key, ask = (("no_marks", _NO_MARKS_ASK) if rep.get("no_marks") else _ask_for(items, week_no, from_coach))
    texts = [i["text"] for i in items]
    sentence = ("Öne çıkanlar: " + "; ".join(texts) + ".") if texts else ""
    return {"items": [{"kind": i["kind"], "tone": i["tone"], "text": i["text"][0].upper() + i["text"][1:]} for i in items],
            "sentence": sentence, "ask_key": ask_key, "ask": ask}


def prev_report(db, student, week, weeks: list, *, today: date | None = None) -> dict | None:
    """Önceki programın raporu — yalnız bitişikse (≤7 gün ara); yoksa bağ kurulmaz."""
    from app.services import report_weeks
    from app.services.parent_weekly_report import build_weekly_report_for_student as _rep

    pw = report_weeks.before(weeks, week)
    if pw is None or (week.start - pw.end).days > 7:
        return None
    rep = _rep(db, student, today=today, week=pw, weeks=weeks)
    return rep if rep.get("gorev_total") else None


def for_week(db, student, week, weeks: list, *, today: date | None = None) -> dict[str, Any]:
    """Koçun WhatsApp mesajı için gündem (önceki programla bağ kurarak; koçun ağzından)."""
    from app.services.parent_weekly_report import build_weekly_report_for_student as _rep

    rep = _rep(db, student, today=today, week=week, weeks=weeks)
    return build_agenda(rep, prev_report(db, student, week, weeks, today=today), from_coach=True)

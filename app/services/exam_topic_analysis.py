"""Deneme konu analizi (Faz 2) — içe aktarılan denemelerden konu birikimi.

Girdi: öğrencinin soru-satırlı (PDF'ten aktarılmış) ExamResult kayıtları.
Çıktı (tek türe filtreli — türler karışmaz, net ölçekleri farklı):
  - konu × deneme ISI HARİTASI (hücre = o denemedeki doğruluk)
  - NET FIRSAT analizi: sıklık × hata → "bu konu kapanırsa deneme başına
    +X net" (yanlış→doğru dönüşümü ceza iadesi de kazandırır: 1 + 1/ceza)
  - UNUTULAN / GELİŞEN konular (ilk yarı ↔ son yarı doğruluk kıyası)

Salt-okuma; AI çağrısı YOK (deterministik agregasyon, kredi düşmez).
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.orm import Session, selectinload

from app.models import (
    EXAM_SECTION_LABELS,
    EQ_RESULT_BOS,
    EQ_RESULT_DOGRU,
    EQ_RESULT_YANLIS,
    ExamResult,
    ExamResultQuestion,
    ExamSection,
    Subject,
    Topic,
    User,
    section_penalty,
)
from app.services import exam_import_service

# analiz penceresi: son N deneme (tür bazında) — ısı haritası okunur kalsın
ANALYSIS_EXAM_LIMIT = 12
# fırsat listesi: gürültü filtresi (tek sorudan "fırsat" üretme)
_MIN_TOPIC_QUESTIONS = 2
# unutulan/gelişen eşiği: iki yarı arasındaki doğruluk farkı
_TREND_DELTA = 0.34
_TREND_MIN_SIDE = 2  # her yarıda en az bu kadar soru
# Net fırsatında YAKIN ZAMAN ağırlığı (2026-11-29 denetimi): 12 denemeyi tek toplamda eritmek
# kapanmış konuyu listede tutuyor, yeni açılan kaybı listeye sokmuyordu.
RECENT_EXAMS = 3          # "son denemeler" penceresi
RECENT_WEIGHT = 2         # son denemelerdeki kayıp bu kat ağırlıkla sayılır
RECENCY_MIN_EXAMS = 4     # bundan az denemede ağırlık/kapanma kuralı uygulanmaz (düz ortalama)
_CLOSED_MIN_QUESTIONS = 2  # son denemelerde en az bu kadar soru gelip hiç kayıp yoksa "kapanmış"


def _acc(c: int, n: int) -> float:
    return round(c / n, 3) if n else 0.0


def _evidence_level(n: int) -> str:
    """Kıyasın dayandığı soru sayısına göre kanıt gücü."""
    if n <= 4:
        return "zayif"
    if n <= 8:
        return "orta"
    return "guclu"


def _trend_evidence(exams: list, a: dict, first: tuple[int, int],
                    last: tuple[int, int]) -> dict:
    """Unutulan/gelişen kararının KANITI (2026-10-03).

    Koç "%100 → %0 nasıl oldu?" sorusunun cevabını tıklayınca görür:
    kıyas hangi denemeler arasında yapıldı (ilk yarı / son yarı), her
    denemede bu konudan hangi soru geldi, öğrencinin cevabı ve doğru cevap.
    Konunun sorulmadığı denemeler de listede (asked=False) — yarı sınırı
    görünür kalsın.
    """
    half_at = len(exams) / 2
    rows = []
    for ei, e in enumerate(exams):
        qs = sorted(a["qs"].get(e.id, []), key=lambda q: (q.question_no or 0, q.id))
        rows.append({
            "exam_id": e.id,
            "title": e.title,
            "exam_date": e.exam_date.isoformat(),
            "half": "first" if ei < half_at else "last",
            "asked": bool(qs),
            "correct": sum(1 for q in qs if q.result == EQ_RESULT_DOGRU),
            "wrong": sum(1 for q in qs if q.result == EQ_RESULT_YANLIS),
            "blank": sum(1 for q in qs if q.result == EQ_RESULT_BOS),
            "total": len(qs),
            "questions": [
                {
                    "question_id": q.id,
                    "question_no": q.question_no,
                    "result": q.result,
                    "student_answer": q.student_answer,
                    "correct_answer": q.correct_answer,
                    "label_raw": q.topic_label_raw,
                    "subject_raw": q.subject_name_raw,
                }
                for q in qs
            ],
        })
    last_rows = [r for r in rows if r["half"] == "last" and r["asked"]]
    last_wrong = sum(r["wrong"] for r in last_rows)
    last_blank = sum(r["blank"] for r in last_rows)
    seen = [r for r in rows if r["asked"]]
    latest = seen[-1] if seen else None
    return {
        "first_correct": first[0], "first_total": first[1],
        "last_correct": last[0], "last_total": last[1],
        "last_wrong": last_wrong, "last_blank": last_blank,
        "first_exam_count": sum(1 for r in rows if r["half"] == "first"),
        "last_exam_count": sum(1 for r in rows if r["half"] == "last"),
        "evidence_level": _evidence_level(first[1] + last[1]),
        "latest_exam_date": latest["exam_date"] if latest else None,
        "latest_correct": latest["correct"] if latest else 0,
        "latest_total": latest["total"] if latest else 0,
        "evidence": rows,
    }


def build_exam_topic_analysis(
    db: Session, student: User, *, section: str | None = None,
    period: str | None = None,
) -> dict:
    """Konu bazlı deneme analizi — tek sınav türüne filtreli.

    section None → en çok soru-satırlı denemesi olan tür seçilir (varsayılan).
    Soru satırı olmayan (elle girilmiş) denemeler analize girmez.

    P3: varsayılan GÜNCEL SINIF DÖNEMİ — geçen yılın ısı haritası bu yılın
    analizine karışmaz (`period="all"` tüm geçmiş).
    """
    from app.services import grade_period_service

    win = grade_period_service.resolve_window(db, student.id, period)
    q = (
        db.query(ExamResult)
        .options(selectinload(ExamResult.questions))
        .filter(ExamResult.student_id == student.id)
    )
    if win.start is not None:
        q = q.filter(ExamResult.exam_date >= win.start)
    if win.end is not None:
        q = q.filter(ExamResult.exam_date <= win.end)
    exams_all = q.order_by(ExamResult.exam_date.asc(), ExamResult.id.asc()).all()
    exams_all = [e for e in exams_all if e.questions]

    # seri seçenekleri (soru-satırlı deneme sayısıyla) — 2026-10-06: genel deneme ile
    # branş denemesi ayrı seri (exam_scope); "kapanırsa +X net/deneme" aynı kapsamda anlamlı.
    from app.services import exam_scope
    section_options = exam_scope.series_options(exams_all)
    # İstenen seride soru-satırlı deneme yoksa BAŞKA seriye sessizce geçilmez (canlı denetim
    # 2026-10-20: panel serisi elle girilen TYT genel iken analiz TYT Matematik branşını
    # "TYT" başlığıyla gösterebiliyordu) → boş sonuç + `series_missing`.
    series_missing = bool(section) and section not in {o["value"] for o in section_options}
    skey = None if series_missing else exam_scope.resolve_series(section, section_options)
    sec: ExamSection | None = ExamSection(exam_scope.section_of_key(skey)) if skey else None
    _opt = next((o for o in section_options if o["value"] == skey), None)

    exams = [e for e in exams_all if exam_scope.in_series(e, skey)]
    exams = exams[-ANALYSIS_EXAM_LIMIT:]

    empty = {
        "section": skey,
        "section_label": (_opt["label"] if _opt else (EXAM_SECTION_LABELS[sec] if sec else None)),
        "section_options": section_options,
        "exams": [], "topics": [], "opportunities": [],
        "forgotten": [], "improved": [], "closed": [], "recent_exam_count": 0,
        "unmatched_questions": 0, "analyzed_question_count": 0,
        "series_missing": series_missing,
        # Boş sonuçta da dönem bilgisi gitmeli — UI seçiciyi çizebilsin.
        "period": grade_period_service.build_filter_meta(db, student.id, win),
    }
    if not exams:
        return empty

    penalty = section_penalty(sec)

    # konu agregasyonu + deneme hücreleri
    topic_ids = {q.topic_id for e in exams for q in e.questions if q.topic_id}
    topics_db = (
        db.query(Topic).filter(Topic.id.in_(topic_ids)).all() if topic_ids else []
    )
    subj_names = {
        s.id: s.name
        for s in db.query(Subject).filter(
            Subject.id.in_({t.subject_id for t in topics_db})
        ).all()
    } if topics_db else {}
    topic_meta = {t.id: t for t in topics_db}
    # AYT denemesinde AYT listesinde olmayan konu (Ekosistem, Basınç…) TYT taksonomisinden
    # eşleşir; ders adı denemenin ders kırılımıyla aynı kural: AYT karşılığıyla gösterilir
    # ("TYT Biyoloji" → "AYT Biyoloji"; 2026-11-10, Emir AYT-1). Konu kimliği değişmez.
    if sec is not None and sec.value.startswith("ayt") and subj_names:
        from app.models.exam_result import EXAM_UNIVERSE_AYT

        ayt_disp = {exam_import_service._subject_key(s.name): s.name
                    for s in exam_import_service.universe_subjects(db, EXAM_UNIVERSE_AYT, student)}
        subj_names = {sid: ayt_disp.get(exam_import_service._subject_key(n), n)
                      for sid, n in subj_names.items()}

    agg: dict[int, dict] = {}
    unmatched = 0
    analyzed = 0
    for ei, e in enumerate(exams):
        # Girilmeyen seçmeli blok (TYT Din Kültürü ↔ Seçmeli Felsefe'den boş
        # bırakılan taraf) analize girmez — 5 bilinçli boş "fırsat" değildir.
        skip_ids = exam_import_service.untaken_optional_block_ids(
            e.questions, section=e.section, track=student.track)
        for q in e.questions:
            if q.id in skip_ids:
                continue
            analyzed += 1
            if q.topic_id is None or q.topic_id not in topic_meta:
                unmatched += 1
                continue
            a = agg.setdefault(q.topic_id, {
                "total": 0, "correct": 0, "wrong": 0, "blank": 0,
                "cells": {},  # exam_id → sayaçlar
                "halves": [[0, 0], [0, 0]],  # [ilk yarı, son yarı] → [doğru, toplam]
                "exam_idx": set(),
                "qs": {},  # exam_id → soru satırları (kanıt)
            })
            cell = a["cells"].setdefault(e.id, {"total": 0, "correct": 0,
                                                "wrong": 0, "blank": 0})
            a["total"] += 1
            cell["total"] += 1
            half = 0 if ei < len(exams) / 2 else 1
            a["halves"][half][1] += 1
            a["exam_idx"].add(ei)
            a["qs"].setdefault(e.id, []).append(q)
            if q.result == EQ_RESULT_DOGRU:
                a["correct"] += 1
                cell["correct"] += 1
                a["halves"][half][0] += 1
            elif q.result == EQ_RESULT_YANLIS:
                a["wrong"] += 1
                cell["wrong"] += 1
            elif q.result == EQ_RESULT_BOS:
                a["blank"] += 1
                cell["blank"] += 1

    exams_out = [
        {"id": e.id, "title": e.title, "exam_date": e.exam_date.isoformat(),
         "net": e.net}
        for e in exams
    ]

    topics_out: list[dict] = []
    opportunities: list[dict] = []
    forgotten: list[dict] = []
    improved: list[dict] = []
    closed: list[dict] = []
    use_recency = len(exams) >= RECENCY_MIN_EXAMS
    recent_ids = {e.id for e in exams[-RECENT_EXAMS:]} if use_recency else set()
    w_sum = (RECENT_WEIGHT * len(recent_ids) + (len(exams) - len(recent_ids))) if use_recency else len(exams)
    for tid, a in agg.items():
        tp = topic_meta[tid]
        base = {
            "topic_id": tid,
            "topic_name": tp.name,
            "subject_name": subj_names.get(tp.subject_id, "?"),
        }
        cells = [
            {"exam_id": eid, **c, "accuracy": _acc(c["correct"], c["total"])}
            for eid, c in a["cells"].items()
        ]
        topics_out.append({
            **base,
            "total": a["total"], "correct": a["correct"],
            "wrong": a["wrong"], "blank": a["blank"],
            "accuracy": _acc(a["correct"], a["total"]),
            "exams_seen": len(a["exam_idx"]),
            "cells": cells,
        })

        # NET FIRSAT: yanlış→doğru = +1 + ceza iadesi (1/penalty); boş→doğru = +1.
        # Deneme başına normalize edilir → "bu konu kapanırsa deneme başına +X net".
        # 4+ denemede son RECENT_EXAMS deneme RECENT_WEIGHT kat ağırlıklı; son denemelerde soru gelip
        # hiç kayıp verilmeyen konu fırsat listesinden çıkar, "kapanmış görünüyor" listesine iner.
        if a["total"] >= _MIN_TOPIC_QUESTIONS and (a["wrong"] or a["blank"]):
            r_cells = [c for eid, c in a["cells"].items() if eid in recent_ids]
            r_total = sum(c["total"] for c in r_cells)
            r_wrong = sum(c["wrong"] for c in r_cells)
            r_blank = sum(c["blank"] for c in r_cells)
            o_wrong, o_blank = a["wrong"] - r_wrong, a["blank"] - r_blank
            recency = {"recent_total": r_total, "recent_lost": r_wrong + r_blank,
                       "older_total": a["total"] - r_total, "older_lost": o_wrong + o_blank}
            if use_recency and r_total >= _CLOSED_MIN_QUESTIONS and r_wrong + r_blank == 0:
                closed.append({**base, **recency})
            else:
                loss_recent = r_wrong * (1 + 1 / penalty) + r_blank
                loss_older = o_wrong * (1 + 1 / penalty) + o_blank
                gain = ((RECENT_WEIGHT * loss_recent + loss_older) / w_sum if use_recency
                        else (loss_recent + loss_older) / len(exams))
                opportunities.append({
                    **base,
                    "total": a["total"], "wrong": a["wrong"], "blank": a["blank"],
                    "accuracy": _acc(a["correct"], a["total"]),
                    "net_gain_per_exam": round(gain, 2),
                    **(recency if use_recency else {}),
                })

        # UNUTULAN / GELİŞEN: iki yarı kıyası (her yarıda yeterli örnek şart)
        (c1, n1), (c2, n2) = a["halves"]
        if len(exams) >= 2 and n1 >= _TREND_MIN_SIDE and n2 >= _TREND_MIN_SIDE:
            a1, a2 = _acc(c1, n1), _acc(c2, n2)
            is_forgot = a1 - a2 >= _TREND_DELTA and a1 >= 0.5
            is_impr = (not is_forgot) and a2 - a1 >= _TREND_DELTA and a2 >= 0.5
            if is_forgot or is_impr:
                item = {**base, "first_accuracy": a1, "last_accuracy": a2,
                        **_trend_evidence(exams, a, (c1, n1), (c2, n2))}
                (forgotten if is_forgot else improved).append(item)

    topics_out.sort(key=lambda t: (-t["total"], t["subject_name"], t["topic_name"]))
    # Eşit kazançta sıra belirli olsun (ders, konu) — aksi hâlde sözlük sırasına bağlıydı.
    opportunities.sort(key=lambda o: (-o["net_gain_per_exam"], o["subject_name"], o["topic_name"]))
    forgotten.sort(key=lambda t: t["last_accuracy"] - t["first_accuracy"])
    improved.sort(key=lambda t: (t["first_accuracy"] - t["last_accuracy"]))
    closed.sort(key=lambda c: (-c["older_lost"], c["subject_name"], c["topic_name"]))

    return {
        "section": skey,
        "section_label": (_opt["label"] if _opt else EXAM_SECTION_LABELS[sec]),
        "section_options": section_options,
        "exams": exams_out,
        "topics": topics_out,
        # TAMAMI (sıralı) — ekran ders süzgecini SONRA uygular; burada 10'a
        # kesmek, küçük kazançlı derslerin (ör. 6 soruluk Biyoloji) fırsatlarını
        # süzgeçte hiç göstermiyordu (2026-10-03). Tüketiciler kendi keser.
        "opportunities": opportunities,
        "forgotten": forgotten,
        "improved": improved,
        "closed": closed,
        "recent_exam_count": len(recent_ids),
        "unmatched_questions": unmatched,
        "analyzed_question_count": analyzed,
        "series_missing": False,
        "period": grade_period_service.build_filter_meta(db, student.id, win),
    }


# ============================================================================
# Faz 3 — sinyal köprüleri (öneri motoru + KS4 içgörü)
# ============================================================================

EXAM_WEAK_WINDOW_DAYS = 90
EXAM_WEAK_FULL_MISSES = 4  # bu kadar yanlış = tam sinyal (1.0)


def exam_weak_topic_map(db: Session, student_id: int) -> dict[int, float]:
    """Deneme zayıflık haritası (Faz 3 → öneri motoru): topic_id → 0..1.

    Son 90 günün soru-satırlı denemelerinde YANLIŞ çözülen konular. Boş
    SAYILMAZ — cevaplanmayan oturum/bölüm zayıflık kanıtı değildir (Elif AYT
    vakasında 80 boş sözel satır tüm sözel konuları "zayıf" gösterirdi).
    2 yanlış = 0.5 · 4+ yanlış = 1.0; genel doğruluğu ≥ 0.6 olan konu sinyal
    üretmez (yanlışlar telafi edilmiş). Sözleşme `open_wrong_topic_map` ile
    aynı — suggestions zayıflık bileşeni olarak tüketir.
    """
    cutoff = date.today() - timedelta(days=EXAM_WEAK_WINDOW_DAYS)
    qrows = (
        db.query(ExamResultQuestion.topic_id, ExamResultQuestion.result)
        .join(ExamResult, ExamResult.id == ExamResultQuestion.exam_result_id)
        .filter(
            ExamResult.student_id == student_id,
            ExamResult.exam_date >= cutoff,
            ExamResultQuestion.topic_id.isnot(None),
        )
        .all()
    )
    agg: dict[int, dict[str, int]] = {}
    for tid, res in qrows:
        a = agg.setdefault(int(tid), {"w": 0, "c": 0, "n": 0})
        a["n"] += 1
        if res == EQ_RESULT_YANLIS:
            a["w"] += 1
        elif res == EQ_RESULT_DOGRU:
            a["c"] += 1
    out: dict[int, float] = {}
    for tid, a in agg.items():
        if a["w"] < 2:
            continue
        if a["n"] and a["c"] / a["n"] >= 0.6:
            continue
        out[tid] = min(1.0, a["w"] / EXAM_WEAK_FULL_MISSES)
    return out


def exam_insight_summary(db: Session, student: User) -> dict | None:
    """KS4 koçluk içgörüsü prompt girdisi — kompakt konu×deneme özeti.

    Varsayılan (en çok denemesi olan) tür üzerinden: en büyük 5 net fırsatı +
    unutulan konular. Deneme yoksa None (içgörü denemesiz de üretilir).
    """
    d = build_exam_topic_analysis(db, student)
    if not d["exams"]:
        return None
    return {
        "section_label": d["section_label"],
        "exams": len(d["exams"]),
        "opportunities": [
            {"subject": o["subject_name"], "topic": o["topic_name"],
             "gain": o["net_gain_per_exam"]}
            for o in d["opportunities"][:5]
        ],
        "forgotten": [
            {"subject": t["subject_name"], "topic": t["topic_name"]}
            for t in d["forgotten"][:5]
        ],
    }

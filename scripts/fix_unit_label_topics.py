"""Yalın ünite adlı karne etiketleri ("Çarpanlar ve Katlar") → "(Karma)" (2026-12-16).

Bir koçun tek soruluk düzeltmesi ortak sözlüğe yazılıp bütün karnelere yayılıyordu
(öğrenme kuralı `_learn_aliases`te düzeltildi). Bu betik eski izleri temizler:
  - sözlük: etiketi ünite adı olup alt konuya bağlı kayıt SİLİNİR (birebir eşleşme Karma'yı bulur),
  - sorular: alt konuya otomatik bağlanmış yalın etiket Karma'ya alınır (+ arşivdeki karşılığı).
Koçun aynı etiketi elle farklı konulara dağıttığı denemeye DOKUNULMAZ. Ders değişmez → net değişmez.

    python -m scripts.fix_unit_label_topics [--apply]
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict

from app.database import SessionLocal
from app.models import ExamTopicAlias, Topic
from app.models.exam_result import ExamResultQuestion
from app.models.wrong_question import WrongQuestion
from app.services.curriculum_mapping import _label_key, _topic_key


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    db = SessionLocal()
    karma = {(t.subject_id, _topic_key(t.name)): t for t in db.query(Topic).filter(
        Topic.is_builtin.is_(True), Topic.name.like("%(Karma)"))}
    names = {t.id: t.name for t in db.query(Topic)}
    n_alias = 0
    for a in db.query(ExamTopicAlias).all():
        k = karma.get((a.subject_id, a.label_key))
        if k is not None and a.topic_id != k.id:
            print(f"[sozluk-sil] {a.scope} {a.label_raw} -> {names.get(a.topic_id)}")
            db.delete(a)
            n_alias += 1

    rows: dict[int, list] = defaultdict(list)
    for x in db.query(ExamResultQuestion).filter(ExamResultQuestion.topic_id.isnot(None)):
        k = karma.get((x.subject_id, _label_key(x.topic_label_raw)))
        if k is not None:
            rows[x.exam_result_id].append((x, k))
    report: Counter = Counter()
    n_wq = 0
    for eid, items in sorted(rows.items()):
        targets = defaultdict(set)
        for x, k in items:
            targets[k.id].add(x.topic_id)
        if any(len(v) > 1 for v in targets.values()) or any(x.manually_edited for x, _ in items):
            print(f"[atlandi] deneme {eid}: koç elle dağıtmış")
            continue
        for x, k in items:
            if x.topic_id == k.id:
                continue
            report[(eid, names[x.topic_id], k.name)] += 1
            for w in db.query(WrongQuestion).filter(
                    WrongQuestion.exam_result_id == eid, WrongQuestion.topic_id == x.topic_id):
                if (w.note or "").endswith(f"Soru {x.question_no} — {x.topic_label_raw}"):
                    w.topic_id = k.id
                    n_wq += 1
            x.topic_id = k.id
    for (eid, old, new), n in sorted(report.items()):
        print(f"[soru] deneme {eid}: {old} -> {new} (x{n})")
    print(f"ÖZET: sözlük {n_alias} · soru {sum(report.values())} · arşiv {n_wq}")
    if args.apply:
        db.commit()
        print("UYGULANDI.")
    else:
        db.rollback()
        print("(kuru çalışma — yazmak için --apply)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

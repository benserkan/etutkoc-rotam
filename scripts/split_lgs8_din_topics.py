"""LGS 8 Din: peygamber/sure/ayet alt konuları + 4. ünitenin ayrılması — eski kayıtlar (2026-12-16).

Önce seed koşmuş olmalı (yeni konular). Kurallar `app/services/lgs_din_topics`ten gelir
(karne okuma ile aynı). Taşınanlar:
  - LGS deneme soruları (elle düzeltilmemiş): adı açık etiket → konusu; kesik etiket →
    karnenin ünitesinden; çözülemeyen kesik etiket yanlış ünitede BIRAKILMAZ, boşa alınır
    (koç "Satırları düzelt"te seçer). Netler değişmez.
  - bu sorulardan arşive atılmış yanlış sorular,
  - 8. sınıf Din kitap + katalog bölümleri,
  - ortak sözlük: yanlış hedefler düzelir; kesik etiket ve yalın "KADER İNANCI" kaydı silinir.

    python -m scripts.split_lgs8_din_topics            # rapor
    python -m scripts.split_lgs8_din_topics --apply    # uygula (idempotent)
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict

from app.database import SessionLocal
from app.models import (
    BookSection, BookTemplateSection, CurriculumModel, ExamSection, ExamTopicAlias, Subject,
    Topic, User,
)
from app.models.exam_result import ExamResult, ExamResultQuestion
from app.models.wrong_question import WrongQuestion
from app.services import lgs_din_topics as din
from app.services.curriculum_mapping import _label_key, _topic_key, normalize
from app.services.exam_import_service import rebuild_subject_nets

_GENERAL = ("tarama", "tekrar", "deneme", "degerlendirme", "unite sonu")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    db = SessionLocal()
    subj = next(s for s in db.query(Subject).filter(
        Subject.is_builtin.is_(True), Subject.curriculum_model == CurriculumModel.LGS)
        if normalize(s.name).startswith("din"))
    topics = db.query(Topic).filter(Topic.subject_id == subj.id, Topic.is_builtin.is_(True)).all()
    by_id = {t.id: t for t in topics}
    names = [n for _, n, _ in din._RULES] + list(din.KARMA.values())
    missing = [n for n in names if din.topic_by_name(topics, n) is None]
    if missing:
        print("Önce seed (scripts.seed) koşmalı; eksik konular:", missing)
        return 1

    def named(label: str | None) -> Topic | None:
        hit = din.classify(label)
        return din.topic_by_name(topics, hit.name) if hit is not None and hit.name else None

    report: Counter[tuple[str, str, str, str]] = Counter()

    def log(kind: str, label: str | None, old: int | None, new: Topic | None) -> None:
        o = by_id[old].name if old in by_id else "—"
        report[(kind, (label or "")[:70], o, new.name if new else "(boş: koç seçecek)")] += 1

    # --- deneme soruları + arşiv
    by_exam: dict[int, list[ExamResultQuestion]] = defaultdict(list)
    for x in (db.query(ExamResultQuestion).join(ExamResult)
              .filter(ExamResult.section == ExamSection.LGS,
                      ExamResultQuestion.subject_id == subj.id)):
        by_exam[x.exam_result_id].append(x)
    touched: set[int] = set()
    for eid, qs in sorted(by_exam.items()):
        final: dict[int, Topic | None] = {}
        kinds: dict[int, str] = {}
        for x in qs:
            hit = din.classify(x.topic_label_raw)
            if x.manually_edited:
                final[x.id] = by_id.get(x.topic_id)
            elif hit is not None and hit.kind:
                kinds[x.id] = hit.kind
            else:
                final[x.id] = named(x.topic_label_raw) or by_id.get(x.topic_id)
        units = {din.unit_of(t) for t in final.values()} - {None}
        for x in qs:
            if x.id in kinds:
                cur = by_id.get(x.topic_id)
                if not units or (cur is not None and din.unit_of(cur) is None):
                    final[x.id] = cur  # 8. sınıf Din karnesi değil → dokunma
                else:
                    nm = din.resolve_kind(kinds[x.id], units)
                    final[x.id] = din.topic_by_name(topics, nm) if nm else None
            new = final[x.id]
            new_id = new.id if new else None
            if new_id == x.topic_id:
                continue
            # kesik etiketi koç sonradan seçmişse (Karma dışı konu) korunur
            if x.id in kinds and new is None and by_id[x.topic_id].name not in din.KARMA.values():
                continue
            log("soru", x.topic_label_raw, x.topic_id, new)
            touched.add(eid)
            for w in db.query(WrongQuestion).filter(
                    WrongQuestion.exam_result_id == eid, WrongQuestion.topic_id == x.topic_id):
                if x.topic_label_raw and (w.note or "").endswith(
                        f"Soru {x.question_no} — {x.topic_label_raw}"):
                    log("arsiv", x.topic_label_raw, w.topic_id, new)
                    w.topic_id = new_id
            x.topic_id = new_id

    # --- kitap + katalog bölümleri
    for model, owner, kind in ((BookSection, "book_id", "kitap"),
                               (BookTemplateSection, "template_id", "katalog")):
        groups = defaultdict(list)
        for sec in db.query(model).filter(model.topic_id.in_(list(by_id))):
            groups[getattr(sec, owner)].append(sec)
        for secs in groups.values():
            g8 = sum(1 for s in secs if by_id[s.topic_id].grade_level == din.GRADE)
            if g8 * 2 < len(secs):
                continue  # 5-7. sınıf kitabı
            for sec in secs:
                if any(w in normalize(sec.label) for w in _GENERAL):
                    continue
                tgt = named(sec.label)
                if tgt is not None and tgt.id != sec.topic_id:
                    log(kind, sec.label, sec.topic_id, tgt)
                    sec.topic_id = tgt.id

    # --- ortak sözlük
    karma_keys = {_topic_key(n): n for n in din.KARMA.values()}
    yanlis = din.topic_by_name(topics, din.KARMA[1])
    for a in db.query(ExamTopicAlias).filter(
            ExamTopicAlias.scope == "lgs", ExamTopicAlias.subject_id == subj.id).all():
        label = a.label_raw or a.label_key
        unit_name = karma_keys.get(_label_key(label))
        if din.is_truncated(label) or (
                unit_name and by_id.get(a.topic_id) is not din.topic_by_name(topics, unit_name)):
            log("sozluk-sil", label, a.topic_id, None)
            db.delete(a)
            continue
        tgt = named(label)
        if tgt is None and "yanlis anla" in normalize(label) and "kader" in normalize(label):
            tgt = yanlis
        if tgt is not None and tgt.id != a.topic_id:
            log("sozluk", label, a.topic_id, tgt)
            a.topic_id = tgt.id

    for (kind, label, old, new), n in sorted(report.items()):
        print(f"[{kind}] {label}  |  {old}  ->  {new}  (x{n})")
    totals: Counter[str] = Counter()
    for (kind, *_), n in report.items():
        totals[kind] += n
    print("\nÖZET:", dict(totals), "| deneme:", len(touched))

    db.flush()
    drift = []
    for ex in db.query(ExamResult).filter(ExamResult.id.in_(touched)).all():
        before = (ex.net, ex.total_correct, ex.total_wrong, ex.total_blank)
        st = db.get(User, ex.student_id)
        if st is not None:
            rebuild_subject_nets(db, ex, st)
        after = (ex.net, ex.total_correct, ex.total_wrong, ex.total_blank)
        if before != after:
            drift.append((ex.id, before, after))
    print("Net/toplam değişen deneme:", drift or "yok")
    if drift:
        db.rollback()
        print("DURDURULDU: net değişmemeliydi; hiçbir şey yazılmadı.")
        return 1
    if args.apply:
        db.commit()
        print("UYGULANDI.")
    else:
        db.rollback()
        print("(kuru çalışma — yazmak için --apply)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

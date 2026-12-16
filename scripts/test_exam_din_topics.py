"""LGS 8 Din alt konuları: kurallar · kesik etiket · sözlük koruması · kitap eşleştirme.

Veri yazmaz (rollback). Önce `python -m scripts.seed`.
"""
from __future__ import annotations

import sys
from types import SimpleNamespace

from app.database import SessionLocal
from app.models import CurriculumModel, ExamTopicAlias, Subject, Topic, User
from app.services import exam_import_service as S
from app.services import lgs_din_topics as din
from app.services.curriculum_mapping import _label_key, _topics_by_norm, normalize, resolve_label

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ok = bad = 0


def check(name, cond, detail=""):
    global ok, bad
    ok, bad = ok + bool(cond), bad + (not cond)
    print(f"  [{'PASS' if cond else 'FAIL'}] {name}" + ("" if cond else f"  → {detail}"))


NAMED = {
    "Hz. Musa’nın (a.s.) hayatını ana hatlarıyla tanır.": "Hz. Musa",
    "- Hz. Musa'nın (a.s.) hayatını ana hatlarıyla tanır.": "Hz. Musa",
    "8.1.5. Hz. Musa'nın (a.s.) hayatını ana hatlarıyla tanır.": "Hz. Musa",
    "Ayet el-Kürsi'yi okur, anlamını söyler.": "Ayet el-Kürsi",
    "Bir Ayet Tanıyorum: Ayet …": "Ayet el-Kürsi",
    "Bir Ayet Tanıyorum: Aye…": "Ayet el-Kürsi",
    "BİR AYET TANIYORUM: AYETE'L KÜRSİ VE ANLAMI": "Ayet el-Kürsi",
    "Bir Sure Tanıyorum: Asr Suresi ve Anl...": "Asr Suresi",
    "[1] Asr suresini okur, anlamını söyler.": "Asr Suresi",
    "BİR PEYGAMBER TANIYORUM: HZ. ŞUAYB (A.S.)": "Hz. Şuayb",
    "Bir Sure Tanıyorum: Maûn Suresi": "Maun Suresi",
    "Bir Peygamber Tanıyorum: Hz. Y…": "Hz. Yusuf",
    "Hz. Nuh'un (a.s.) tevhide davetini özetler.": "Hz. Nuh",
    "Bir Sure Tanıyorum: Kureyş Suresi": "Kureyş Suresi",
    "Zekât, infak ve sadakanın bireysel ve toplumsal önemini fark eder.":
        "Zekât ve Sadakanın Bireysel ve Toplumsal Faydaları",
    "Kaza ve kader ile ilgili kavramları analiz eder.": "Kaderle İlgili Kavramlar",
    "Hz. Muhammed'in (s.a.v.) merhametli ve affedici oluşunu davranışlarında yansıtır.":
        "Hz. Muhammed'in Merhametli ve Affedici Oluşu",
    "Hz. Muhammed'in (sav) Hakkı Gözetmedeki Hassasiyeti":
        "Hz. Muhammed'in Hakkı Gözetmedeki Hassasiyeti",
    "Hz. Muhammed'in (sav) İnsanlara Değer Vermesi": "Hz. Muhammed'in İnsanlara Değer Vermesi",
    # iki alt konu → ünite geneli
    "HZ. MUSA VE AYET EL-KÜRSİ": "Kader İnancı (Karma)",
    "Kur'an-ı Kerim'in Temel Özellikleri / Hz. Nuh (as)": "Kur'an-ı Kerim ve Özellikleri (Karma)",
}


def main() -> int:
    db = SessionLocal()
    din_s = next(s for s in db.query(Subject).filter(
        Subject.is_builtin.is_(True), Subject.curriculum_model == CurriculumModel.LGS)
        if normalize(s.name).startswith("din"))
    tr_s = next(s for s in db.query(Subject).filter(
        Subject.is_builtin.is_(True), Subject.curriculum_model == CurriculumModel.LGS)
        if normalize(s.name) == "turkce")
    all_t = db.query(Topic).filter(Topic.subject_id.in_([din_s.id, tr_s.id]),
                                   Topic.is_builtin.is_(True)).all()
    parents = {t.parent_id for t in all_t if t.parent_id}
    topics = [t for t in all_t if t.id not in parents]
    names8 = {t.name for t in topics if t.subject_id == din_s.id and t.grade_level == 8}
    check("1. müfredat: kurallardaki her ad listede",
          not ({n for _, n, _ in din._RULES} | set(din.KARMA.values())) - names8,
          {n for _, n, _ in din._RULES} - names8)
    check("2. 8. sınıf Din 26 alt konu + 5 Karma; birleşik eski ad kalmadı",
          len(names8) == 31 and not any("Merhameti ve Affediciliği" in n for n in names8),
          len(names8))
    tops = {t.name for t in all_t if t.subject_id == din_s.id and t.grade_level == 8
            and t.parent_id is None}
    check("3. ünite adları değişmedi", tops == {
        "1. Ünite: Kader İnancı", "2. Ünite: Zekât, Hac ve Kurban İbadeti",
        "3. Ünite: Din ve Hayat", "4. Ünite: Hz. Muhammed'in Örnekliği",
        "5. Ünite: Kur'an-ı Kerim ve Özellikleri"}, tops)
    orders = [t.order for t in topics if t.subject_id == din_s.id and t.grade_level == 8]
    check("4. sıra tekil", len(orders) == len(set(orders)))
    for i, (lab, want) in enumerate(NAMED.items(), 1):
        hit = din.classify(lab)
        check(f"5.{i} {lab[:48]} → {want}", hit and hit.name == want, hit)
    for lab in ("KADER İNANCI", "Kaza Ve Kader", "Kader ve kaza inancını ayet ve hadislerle açıklar.",
                "Zekat Ve Sadaka", "Hz. İbrahim'in (a.s.) hayatı", "Hz. Muhammed'in (S.A.V.) İnsani Yönü"):
        check(f"6. kural dışı: {lab[:40]}", din.classify(lab) is None, din.classify(lab))

    def run(labels, subject="Din Kültürü", tops_=None):
        rows = [{"subject_raw": s, "topic_raw": l, "question_no": i}
                for i, (s, l) in enumerate(((subject, x) if isinstance(x, str) else x
                                            for x in labels), 1)]
        st = S.normalize_topics(db, rows, universe="lgs", subjects=[din_s, tr_s],
                                topics=tops_ or topics, use_ai=False)
        return rows, st

    # sözlükte eski yanlış kayıt olsa bile kesin kural öne geçer
    wrong = next(t for t in topics if t.name == din.KARMA[4])
    lab = "Hz. Musa’nın (a.s.) hayatını ana hatlarıyla tanır."
    old = S._alias_lookup(db, "lgs", din_s.id, _label_key(lab))
    if old is None:
        db.add(ExamTopicAlias(scope="lgs", subject_id=din_s.id, label_key=_label_key(lab),
                              label_raw=lab, topic_id=wrong.id, source="ai", hit_count=1))
    else:
        old.topic_id = wrong.id
    db.flush()
    rows, _ = run([lab])
    check("7. sözlükteki yanlış kayda rağmen Hz. Musa", rows[0]["topic_name"] == "Hz. Musa", rows[0])
    rows, st = run(["Kaderle İlgili Kavramlar", "İnsan İradesi ve Kader", "Bir Peygamber Tanıyoru…"])
    check("8. tek ünite (1) → kesik etiket Hz. Musa", rows[2]["topic_name"] == "Hz. Musa", rows[2])
    check("8b. sayaç", st["none"] == 0 and st["auto"] + st["alias"] == 3, st)
    check("8c. uyarı yok", S._din_truncated_check(rows) is None)
    rows, st = run(["Kaderle İlgili Kavramlar", "Zekat Ve Sadaka", "Bir Peygamber Tanıyoru…"])
    check("9. iki ünite → tahmin yok", rows[2]["topic_id"] is None and st["none"] == 1, rows[2])
    chk = S._din_truncated_check(rows)
    check("9b. önizleme uyarısı", chk and not chk["ok"] and "kesik" in chk["label"], chk)
    rows, _ = run(["Zekat Ve Sadaka", "Hac ve Kurban", "Bir Peygamber Tanıyoru…", "Bir Sure Tanıyoru…"])
    check("10. 2. ünite → Hz. Şuayb + Maun", [r["topic_name"] for r in rows[2:]]
          == ["Hz. Şuayb", "Maun Suresi"], rows[2:])
    rows, _ = run([("Türkçe", "Kuyucaklı Yusuf"), ("Türkçe", "Musa ile Nuh'un konuşması")])
    check("11. Türkçe sorusu Din'e kaymaz", all(r["subject_id"] != din_s.id or r["topic_id"] is None
                                              for r in rows), rows)
    t7 = [t for t in topics if (t.grade_level or 0) <= 7]
    rows, _ = run(["Bir Peygamber Tanıyoru…"], tops_=t7)
    check("12. 7. sınıf karnesinde kural devrede değil", not rows[0].get("_din_kind"), rows[0])
    part = [{"subject_raw": "Din Kültürü", "topic_raw": "Bir Peygamber Tanıyoru…", "question_no": 3}]
    ctx = [{"topic_id": din.topic_by_name(topics, "Dinin Temel Gayesi").id}] + part
    S.normalize_topics(db, part, universe="lgs", subjects=[din_s, tr_s], topics=topics,
                       use_ai=False, context_rows=ctx)
    check("13. düzeltme ekranı: bağlam kayıtlı satırlardan (Hz. Yusuf)",
          part[0]["topic_name"] == "Hz. Yusuf", part[0])

    # --- sözlük öğrenmesi
    actor = db.query(User).first() or SimpleNamespace(id=None)

    def learn(pairs):
        S._learn_aliases(db, "lgs", [
            {"topic_raw": l, "_home_subject_id": din_s.id, "manually_edited": True,
             "_final_topic": din.topic_by_name(topics, n)} for l, n in pairs], actor=actor)
        db.flush()
        return lambda l: S._alias_lookup(db, "lgs", din_s.id, _label_key(l))

    db.query(ExamTopicAlias).filter(ExamTopicAlias.subject_id == din_s.id).delete()
    get = learn([("KADER İNANCI", "Hz. Musa")])
    check("14. yalın ünite etiketi alt konuya öğrenilmez", get("KADER İNANCI") is None)
    get = learn([("Örnek Etiket", "Hz. Musa"), ("Örnek Etiket", "Ayet el-Kürsi")])
    check("15. iki konuya dağıtılan etiket öğrenilmez", get("Örnek Etiket") is None)
    get = learn([("Bir Peygamber Tanıyoru…", "Hz. Musa")])
    check("16. kesik etiket öğrenilmez", get("Bir Peygamber Tanıyoru…") is None)
    get = learn([("Özel Etiket", "Hz. Musa")])
    check("17. tek karşılıklı koç düzeltmesi öğrenilir", get("Özel Etiket") is not None)

    # --- kitap bölümü
    idx = _topics_by_norm([t for t in topics if t.subject_id == din_s.id])
    for lab, want in (("Bir Peygamber Tanıyorum: Hz. Musa (a.s.)", "Hz. Musa"),
                      ("HZ. ŞUAYB VE MÂÛN SURESİ", din.KARMA[2]),
                      ("Zekât ve Sadaka", "Zekât ve Sadaka"),
                      ("Hz. Muhammed'in (sav) İstişareye Önem Vermesi",
                       "Hz. Muhammed'in İstişareye Önem Vermesi")):
        m = resolve_label(lab, idx)
        check(f"18. kitap: {lab[:40]}", m and m.topic.name == want, m and m.topic.name)
    m = resolve_label("Hz. İbrahim (a.s.)", idx)
    check("19. listede olmayan peygamber başkasına bağlanmaz",
          m is None or m.topic.name not in din.PROPHETS.values(), m and m.topic.name)
    db.rollback()
    db.close()
    print(f"\n=== {ok} passed, {bad} failed ===")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Deneme kapsamı — GENEL deneme mi, BRANŞ denemesi mi? (TEK MERKEZ, 2026-10-06)

Sorun: aynı sınav türünde (ör. LGS) 90 soruluk genel deneme ile 20 soruluk
Matematik branş denemesi aynı seride kıyaslanıyordu → net grafiği "61 → 11"
düşüş gösteriyor, gelişim raporu / puan tahmini / veli e-postası yanlış yorum
üretiyordu. Netler ancak AYNI KAPSAMDAKİ denemeler arasında kıyaslanabilir.

Kural (veri gerektirmez, migration YOK):
  1. Koçun açık işareti varsa o esas (analysis_meta["scope"] = genel|brans).
  2. Başlıkta "branş" geçiyorsa branş.
  3. Türün standart soru sayısı biliniyorsa: soru < %60 → branş.
     (LGS 90 · TYT 120 · AYT 80 · YDT 80 · Maarif 1. Basamak 125)
  4. Standart bilinmiyorsa (okul sınavları): tek derslik deneme branş, aksi halde genel.
  0. Gelişim İzleme sınavları (9/10/11/12. sınıf GİS, 2026-10-27) HER ZAMAN tek seri:
     soru sayısı ve kapsadığı dersler sınavdan sınava değişir (yalnız Matematik ya da
     yalnız Fen olabilir), bu yüzden genel/branş ayrımı anlamsızdır; kıyas net
     yüzdesiyle yapılır (gelişim raporu). Koç işareti de yok sayılır.

Seri anahtarı: genel → tür değeri ("lgs"); branş → "lgs~matematik".
Hedef net (exam_targets) tür anahtarıyla tutulduğu için yalnız GENEL seriye uygulanır.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from app.models.curriculum import EXAM_SECTION_LABELS, GIS_SECTIONS, ExamSection
from app.models.exam_result import ExamResult

SEP = "~"
BRANCH_RATIO = 0.6

STANDARD_QUESTIONS: dict[str, int] = {
    "lgs": 90,
    "tyt": 120,
    "ayt_say": 80, "ayt_ea": 80, "ayt_soz": 80, "ayt_dil": 80,
    "maarif_1": 125,
}

# Kapsam etiketi için ders adları (en uzun eşleşme önce; geometri matematiğe katılır)
_SUBJECT_WORDS: list[tuple[str, str]] = [
    ("inkilap", "İnkılap Tarihi"), ("inkılap", "İnkılap Tarihi"),
    ("din kültürü", "Din Kültürü"), ("din kulturu", "Din Kültürü"),
    ("ingilizce", "İngilizce"), ("yabancı dil", "Yabancı Dil"),
    ("fen bilimleri", "Fen Bilimleri"), ("sosyal bilimler", "Sosyal Bilimler"),
    ("sosyal bilgiler", "Sosyal Bilgiler"),
    ("paragraf", "Türkçe"), ("türkçe", "Türkçe"), ("turkce", "Türkçe"),
    ("edebiyat", "Edebiyat"), ("matematik", "Matematik"), ("geometri", "Matematik"),
    ("problem", "Matematik"),
    ("fizik", "Fizik"), ("kimya", "Kimya"), ("biyoloji", "Biyoloji"),
    ("tarih", "Tarih"), ("coğrafya", "Coğrafya"), ("cografya", "Coğrafya"),
    ("felsefe", "Felsefe"), ("fen", "Fen Bilimleri"),
]

_PREFIX_RE = re.compile(r"^(tyt|ayt|lgs)\s+", re.I)


def _low(s: str) -> str:
    return (s or "").replace("İ", "i").replace("I", "ı").lower()


def _canon_subject(name: str) -> str:
    """'AYT Geometri' → 'Matematik', 'TYT Türkçe' → 'Türkçe'; bilinmeyen ad olduğu gibi."""
    low = _low(_PREFIX_RE.sub("", (name or "").strip()))
    for word, label in _SUBJECT_WORDS:
        if word in low:
            return label
    return _PREFIX_RE.sub("", (name or "").strip()) or "Bilinmeyen ders"


def _subject_rows(exam: ExamResult) -> list[dict]:
    try:
        data = json.loads(exam.subject_nets) if exam.subject_nets else []
    except ValueError:
        return []
    out = []
    for d in data if isinstance(data, list) else []:
        if not isinstance(d, dict) or not d.get("name"):
            continue
        q = int(d.get("correct") or 0) + int(d.get("wrong") or 0) + int(d.get("blank") or 0)
        if q > 0:
            out.append({"name": str(d["name"]), "q": q})
    return out


def _meta_scope(exam: ExamResult) -> str | None:
    try:
        meta = json.loads(exam.analysis_meta) if exam.analysis_meta else {}
    except ValueError:
        return None
    if not isinstance(meta, dict):
        return None
    v = meta.get("scope")
    if v not in ("genel", "brans"):
        return None
    # PDF içe aktarma 2026-11-10'a kadar kapsam TAHMİNİNİ ("full"/"brans") bu anahtara yazıyordu;
    # o değer koç kararı değildir. İçe aktarılmış kayıtta yalnız koçun işareti (scope_by) geçerli.
    if meta.get("imported_at") and meta.get("scope_by") != "coach":
        return None
    return v


# ---------------------------------------------------------------- LGS oturumu (2026-11-11)
# LGS iki oturumdur: SÖZEL (Türkçe 20 · İnkılap 10 · Din 10 · İngilizce 10 = 50) ve SAYISAL
# (Matematik 20 · Fen 20 = 40). Okullar/yayınevleri bazen tek oturumluk karne verir. Bu
# denemeler branş DEĞİL, kendi serisi olan oturumdur ("LGS Sözel" / "LGS Sayısal"). Tam LGS
# (genel) serisine KARIŞMAZ: net gidişatı, puan tahmini, hedef yalnız tam denemeden.
LGS_SOZEL = frozenset({"turkce", "inkilap", "din", "ingilizce"})
LGS_SAYISAL = frozenset({"matematik", "fen"})
SESSION_LABELS = {"sozel": "LGS Sözel", "sayisal": "LGS Sayısal"}

# Ders adı varyasyonları (yayınevi/okul farklı yazar): ASCII-katlanmış küçük metinde aranır,
# ilk eşleşen kazanır. "tarih" LGS'de İnkılap Tarihi'dir; "sosyal" LGS'de İnkılap'ın eski adı.
_LGS_SUBJECT_PATTERNS: list[tuple[str, str]] = [
    (r"turkce|\btur\b|\btrk\b|turk dili|paragraf", "turkce"),
    (r"inkilap|ataturkculuk|\btarih|\btar\b|\bink\b|sosyal bilgi|\bsosyal\b|\bsos\b", "inkilap"),
    (r"\bdin\b|din kultur|\bdkab\b|\bdk\b|ahlak", "din"),
    (r"ingilizce|\bing\b|yabanci dil|english|\bydl?\b", "ingilizce"),
    (r"matematik|\bmat\b|geometri", "matematik"),
    (r"\bfen\b|fen bilim|\bfb\b", "fen"),
]


def _ascii(s: str) -> str:
    tr = str.maketrans("ÇĞİIÖŞÜçğıöşüÂâÎîÛû", "CGIIOSUcgiosuAaIiUu")
    return re.sub(r"[^a-z0-9]+", " ", (s or "").translate(tr).lower()).strip()


def lgs_subject_key(name: str | None) -> str | None:
    """LGS ders adını kanonik anahtara çevir; tanınmazsa None.
    "Din K.ve A.B." / "DKAB" / "Din" → din · "T.C. İnkılap Tarihi…" / "Tarih" / "TAR" → inkilap."""
    low = _ascii(name or "")
    if not low:
        return None
    for pat, key in _LGS_SUBJECT_PATTERNS:
        if re.search(pat, low):
            return key
    return None


def lgs_session_of_subjects(names, qcounts=None) -> str | None:
    """Ders adları kümesi tek oturumu mu gösteriyor? 'sozel' | 'sayisal' | None.

    Sözel: Türkçe dahil en az 3 sözel ders, sayısal ders YOK (bazı okullar İngilizceyi ayrı yapar).
    Sayısal: Matematik VE Fen, sözel ders YOK. Tanınmayan ders adı varsa karar verilmez (None).
    """
    keys = set()
    for n in names:
        k = lgs_subject_key(n)
        if k is None:
            return None
        keys.add(k)
    if not keys:
        return None
    if keys <= LGS_SOZEL and "turkce" in keys and len(keys) >= 3:
        return "sozel"
    if keys == LGS_SAYISAL:
        return "sayisal"
    return None


def lgs_session(exam: ExamResult) -> str | None:
    """Kayıtlı LGS denemesi tek oturum mu? Ders kırılımından; yoksa başlık/tek satır adından
    ("LGS Sayısal Bölüm" program denemesi, "Sözel bölüm" satırı)."""
    if _section_value(exam.section) != "lgs":
        return None
    rows = _subject_rows(exam)
    if rows:
        if len(rows) == 1:
            low1 = _ascii(rows[0]["name"])
            if "sozel" in low1:
                return "sozel"
            if "sayisal" in low1:
                return "sayisal"
        s = lgs_session_of_subjects([r["name"] for r in rows])
        if s:
            return s
    low = _ascii(exam.title or "")
    qn = exam.total_correct + exam.total_wrong + exam.total_blank
    if re.search(r"\bsozel\b", low) and (not qn or qn <= 60):
        return "sozel"
    if re.search(r"\bsayisal\b", low) and (not qn or qn <= 50):
        return "sayisal"
    return None


# ---------------------------------------------------------------- AYT oturumu (2026-12-03)
# AYT dört testtir (her biri 40 soru): Matematik · Fen Bilimleri · Türk Dili ve Edebiyatı-Sosyal
# Bilimler 1 · Sosyal Bilimler 2. Öğrenci alanına göre ikisini çözer (SAY: Mat + Fen · EA: Mat +
# Ed-Sos1 · SÖZ: Ed-Sos1 + Sos2). Okullar çoğu kez AYT'yi OTURUM OTURUM yapar (yalnız matematik,
# yalnız fen); yayınevi tek kitapçıkta verir. Tek oturumluk deneme branş değil, kendi serisi olan
# oturumdur ve tür etiketinden (AYT Sayısal / 12. Sınıf Gelişim İzleme) BAĞIMSIZ aynı seride buluşur.
# Tam AYT (genel) serisine KARIŞMAZ: hedef net ve puan tahmini yalnız tam denemeden.
AYT_FAMILY = frozenset({"ayt_say", "ayt_ea", "ayt_soz", "gis_12"})
AYT_PREFIX = "ayt"
AYT_ALL_KEY = f"{AYT_PREFIX}{SEP}tum"       # birleşik görünüm: tüm AYT denemeleri, ders ders
AYT_SESSION_LABELS = {
    "mat": "AYT Matematik oturumu",
    "fen": "AYT Fen Bilimleri oturumu",
    "edsos1": "AYT Edebiyat-Sosyal Bilimler 1 oturumu",
    "sos2": "AYT Sosyal Bilimler 2 oturumu",
}
AYT_SESSION_MAX_QUESTIONS = 50
_AYT_SUBJECT_PATTERNS: list[tuple[str, str]] = [
    (r"matematik|\bmat\b|geometri|\bgeo\b", "mat"),
    (r"fizik|\bfiz\b", "fizik"), (r"kimya|\bkim\b", "kimya"), (r"biyoloji|\bbiy", "biyoloji"),
    (r"edebiyat|turk dili|\btde\b", "edb"),
    (r"cografya|\bcog", "cografya"),
    (r"felsefe|psikoloji|sosyoloji|mantik", "fel"),
    (r"\bdin\b|din kultur|\bdkab\b", "din"),
    (r"tarih|\btar\b|inkilap", "tarih"),
]
_AYT_FEN = frozenset({"fizik", "kimya", "biyoloji"})
_AYT_EDSOS1 = frozenset({"edb", "tarih", "cografya"})
_AYT_SOS2 = frozenset({"tarih", "cografya", "fel", "din"})


def ayt_subject_key(name: str | None) -> str | None:
    low = _ascii(name or "")
    for pat, key in _AYT_SUBJECT_PATTERNS:
        if re.search(pat, low):
            return key
    return None


def is_ayt_family(exam: ExamResult) -> bool:
    return _section_value(exam.section) in AYT_FAMILY


def ayt_session(exam: ExamResult) -> str | None:
    """AYT ailesindeki deneme tek oturum mu? 'mat' | 'fen' | 'edsos1' | 'sos2' | None.
    Ders kırılımından; tanınmayan ders varsa ya da 50 sorudan büyükse karar verilmez.
    Programdaki deneme görevinden gelen kayıtlar (kendi branş serileri var) kapsam dışı."""
    if not is_ayt_family(exam):
        return None
    from app.models.exam_result import is_program_exam
    if is_program_exam(exam):
        return None
    rows = _subject_rows(exam)
    if not rows or sum(r["q"] for r in rows) > AYT_SESSION_MAX_QUESTIONS:
        return None
    keys = set()
    for r in rows:
        k = ayt_subject_key(r["name"])
        if k is None:
            return None
        keys.add(k)
    if keys == {"mat"}:
        return "mat"
    if keys <= _AYT_FEN and len(keys) >= 2:
        return "fen"
    if "edb" in keys and keys <= _AYT_EDSOS1 and len(keys) >= 2:
        return "edsos1"
    if keys <= _AYT_SOS2 and len(keys) >= 2:
        return "sos2"
    return None


def is_mixed_key(key: str | None) -> bool:
    """Birleşik görünüm: farklı soru sayılı denemeler bir arada — toplam net kıyaslanmaz, ders ders okunur."""
    return key == AYT_ALL_KEY


def _skey(label: str) -> str:
    return re.sub(r"[^a-z0-9çğıöşü]+", "-", _low(label)).strip("-") or "ders"


@dataclass(frozen=True)
class ExamScope:
    kind: str               # "genel" | "brans"
    subject: str | None     # branşta ders etiketi ("Matematik")
    series_key: str         # "lgs" | "lgs~matematik"
    series_label: str       # "LGS (genel)" | "LGS · Matematik branş"
    session: str | None = None  # LGS oturumu: "sozel" | "sayisal" (kind "brans" — genel seriye girmez)

    @property
    def is_branch(self) -> bool:
        return self.kind == "brans"


def _section_value(section) -> str:
    return section.value if isinstance(section, ExamSection) else str(section)


def _section_label(section) -> str:
    try:
        return EXAM_SECTION_LABELS[ExamSection(_section_value(section))]
    except (ValueError, KeyError):
        return _section_value(section).upper()


def branch_subject(exam: ExamResult) -> str:
    """Branş denemesinin ders etiketi: ders kırılımından, yoksa başlıktan."""
    rows = _subject_rows(exam)
    if rows:
        totals: dict[str, int] = {}
        for r in rows:
            c = _canon_subject(r["name"])
            totals[c] = totals.get(c, 0) + r["q"]
        ordered = sorted(totals.items(), key=lambda x: -x[1])
        return " + ".join(n for n, _ in ordered[:2])
    low = _low(exam.title or "")
    for word, label in _SUBJECT_WORDS:
        if word in low:
            return label
    return "Karma"


_GIS_VALUES = frozenset(s.value for s in GIS_SECTIONS)


def is_varying_section(section) -> bool:
    """Gelişim izleme türü mü (soru sayısı/dersleri değişken, tek seri)."""
    return _section_value(section) in _GIS_VALUES


def classify(exam: ExamResult) -> str:
    """'genel' | 'brans'."""
    if _meta_scope(exam) != "genel" and ayt_session(exam):
        return "brans"          # AYT oturumu: tam AYT serisine karışmaz
    if is_varying_section(exam.section):
        return "genel"
    forced = _meta_scope(exam)
    if forced:
        return forced
    if lgs_session(exam):
        return "brans"          # oturum: genel seriye karışmaz (etiketi/serisi exam_scope'ta)
    if "branş" in _low(exam.title or "") or "brans" in _low(exam.title or ""):
        return "brans"
    sec = _section_value(exam.section)
    std = STANDARD_QUESTIONS.get(sec)
    qn = exam.total_correct + exam.total_wrong + exam.total_blank
    if std:
        if qn and qn < std * BRANCH_RATIO:
            return "brans"
        return "genel"
    subjects = {_canon_subject(r["name"]) for r in _subject_rows(exam)}
    return "brans" if len(subjects) == 1 else "genel"


def exam_scope(exam: ExamResult) -> ExamScope:
    sec = _section_value(exam.section)
    label = _section_label(exam.section)
    ases = ayt_session(exam) if _meta_scope(exam) != "genel" else None
    if ases:
        lab = AYT_SESSION_LABELS[ases]
        # subject = oturum adı ("AYT Fen Bilimleri"); arayüz "… oturumu" ekini kendi koyar
        return ExamScope("brans", lab.removesuffix(" oturumu"), f"{AYT_PREFIX}{SEP}{ases}", lab, ases)
    if is_varying_section(exam.section):
        return ExamScope("genel", None, sec, label)
    if classify(exam) == "genel":
        # "AYT (Sayısal)" + " (genel deneme)" çift parantez olmasın → "AYT Sayısal (genel deneme)"
        flat = re.sub(r"\s*\(([^()]+)\)$", r" \1", label)
        return ExamScope("genel", None, sec, f"{flat} (genel deneme)")
    ses = lgs_session(exam) if _meta_scope(exam) != "brans" else None
    if ses:
        return ExamScope("brans", SESSION_LABELS[ses], f"{sec}{SEP}{ses}", SESSION_LABELS[ses], ses)
    subj = branch_subject(exam)
    return ExamScope("brans", subj, f"{sec}{SEP}{_skey(subj)}",
                     f"{_branch_level_label(sec, label)} · {subj} branş")


def _branch_level_label(sec: str, section_label: str) -> str:
    """Branşta düzey adı: AYT'de alan yazılmaz (AYT Matematik EA öğrencisinde de aynı
    denemedir), okul türü "Sınıf düzeyi" olur. 2026-11-08."""
    if sec.startswith("ayt_dil"):
        return "YDT"
    if sec.startswith("ayt"):
        return "AYT"
    if sec == "tyt":
        return "TYT"
    if sec == "okul":
        return "Sınıf düzeyi"
    return section_label


def series_key(exam: ExamResult) -> str:
    return exam_scope(exam).series_key


def section_of_key(key: str) -> str:
    """'lgs~matematik' → 'lgs'. AYT oturum/birleşik anahtarları ('ayt~fen') tür değeri olarak
    'ayt_say' döner: çağıranlar bunu yalnız ceza katsayısı ve AYT ailesi kontrolü için kullanır
    (tüm AYT türlerinde aynı); etiket seri seçeneğinden gelir."""
    head = (key or "").split(SEP, 1)[0]
    return "ayt_say" if head == AYT_PREFIX else head


def is_general_key(key: str | None) -> bool:
    return bool(key) and SEP not in key


def series_options(exams: list[ExamResult]) -> list[dict]:
    """Seçici seçenekleri: genel seriler önce (deneme sayısına göre; okul yazılısı sınav
    serilerinin arkasında — varsayılan seri TYT/AYT/LGS olsun), sonra branşlar."""
    counts: dict[str, int] = {}
    labels: dict[str, str] = {}
    kinds: dict[str, str] = {}
    for e in exams:
        s = exam_scope(e)
        counts[s.series_key] = counts.get(s.series_key, 0) + 1
        labels[s.series_key] = s.series_label
        kinds[s.series_key] = s.kind
    ordered = sorted(counts.items(), key=lambda x: (kinds[x[0]] != "genel",
                                                    section_of_key(x[0]) == "okul", -x[1]))
    out = [{"value": k, "label": labels[k], "count": n, "kind": kinds[k],
            "section": section_of_key(k)} for k, n in ordered]
    # AYT denemeleri birden çok seriye dağıldıysa (tam + oturumlar + branş) ders ders birleşik görünüm
    fam = [e for e in exams if is_ayt_family(e)]
    if len({exam_scope(e).series_key for e in fam}) >= 2:
        pos = sum(1 for o in out if o["kind"] == "genel")
        out.insert(pos, {"value": AYT_ALL_KEY, "label": "AYT · tüm denemeler (ders ders)", "count": len(fam),
                         "kind": "birlesik", "section": "ayt_say"})
    return out


def primary_general_key(exams: list[ExamResult]) -> str | None:
    """Öğrencinin ana genel deneme serisi — seçicinin varsayılanıyla AYNI kural
    (en çok denemesi olan genel seri; okul yazılısı sonda). Tek bir AYT denemesi
    10 TYT denemesini gölgelemesin (Emir #113, 2026-11-10)."""
    opts = [o for o in series_options(exams) if o["kind"] == "genel"]
    return opts[0]["value"] if opts else None


def resolve_series(requested: str | None, options: list[dict]) -> str | None:
    """İstenen seri; yoksa / yalnız tür verildiyse uyumlu ilk seri.

    Eski istemciler `section=lgs` gönderir → 'lgs' genel serisi varsa o, yoksa
    o türün ilk serisi (ör. yalnız branş denemesi olan öğrenci).
    """
    if requested in [o["value"] for o in options]:
        return requested
    # varsayılan seçimde birleşik görünüm (ayt~tum) gerçek serilerin arkasında kalır
    values = [o["value"] for o in sorted(options, key=lambda o: o.get("kind") == "birlesik")]
    if requested:
        sec = section_of_key(requested)
        for v in values:
            if section_of_key(v) == sec:
                return v
    return values[0] if values else None


def in_series(exam: ExamResult, key: str | None) -> bool:
    if key == AYT_ALL_KEY:
        return is_ayt_family(exam)
    return key is not None and series_key(exam) == key

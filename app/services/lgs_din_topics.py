"""LGS 8 Din Kültürü — peygamber / sure / ayet alt konularının kesin kuralları (TEK MERKEZ).

Saha (Neslihan Hoca, 2026-12-16): karnelerdeki "Hz. Musa'nın hayatını tanır" ve
"Ayet el-Kürsi'yi okur" soruları ünite geneline, karnenin kesik bastığı
"Bir Peygamber Tanıyoru…" ise yanlış üniteye (Hz. Muhammed'in Örnekliği) yazılıyordu.

Üç kullanıcı: karne içe aktarma (normalize_topics), kitap bölümü eşleştirme
(curriculum_mapping.resolve_label) ve geriye dönük betik (split_lgs8_din_topics).

Kesik etiket ilkesi: "Bir Ayet Tanıyorum" 8. sınıfta tektir → Ayet el-Kürsi.
"Bir Peygamber / Sure Tanıyorum" ünitesi bilinmeden çözülemez → karnenin diğer Din
sorularının ünitelerine bakılır; tek aday kalmazsa TAHMİN EDİLMEZ, koç seçer.
Aynı kesik etiket her karnede başka konuyu gösterebildiği için sözlüğe de yazılmaz.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.curriculum_mapping import normalize

GRADE = 8

KARMA = {
    1: "Kader İnancı (Karma)",
    2: "Zekât, Hac ve Kurban İbadeti (Karma)",
    3: "Din ve Hayat (Karma)",
    4: "Hz. Muhammed'in Örnekliği (Karma)",
    5: "Kur'an-ı Kerim ve Özellikleri (Karma)",
}
PROPHETS = {1: "Hz. Musa", 2: "Hz. Şuayb", 3: "Hz. Yusuf", 5: "Hz. Nuh"}
SURAHS = {2: "Maun Suresi", 3: "Asr Suresi", 4: "Kureyş Suresi"}
_BY_KIND = {"peygamber": PROPHETS, "sure": SURAHS}
_STEMS = {
    "peygamber": {"musa": 1, "suayb": 2, "suayip": 2, "yusuf": 3, "nuh": 5},
    "sure": {"maun": 2, "ma un": 2, "asr": 3, "kureys": 4},
}

_M = r"\bmuhammed"
# (ünite, konu adı, birlikte aranan desenler) — normalize() çıktısında aranır.
_RULES: list[tuple[int, str, tuple[str, ...]]] = [
    (1, "Hz. Musa", (r"\bmusa\b",)),
    (1, "Ayet el-Kürsi", (r"\bkursi",)),
    (1, "Kaderle İlgili Kavramlar", (r"\bkade?r", r"\bkavram")),
    (2, "Hz. Şuayb", (r"\bsuay(b|ip)",)),
    (2, "Maun Suresi", (r"\bma ?un\b",)),
    (2, "Zekât ve Sadakanın Bireysel ve Toplumsal Faydaları",
     (r"\b(zekat|sadaka)", r"\b(bireysel|toplumsal)", r"\b(fayda|onem)")),
    (3, "Hz. Yusuf", (r"\byusuf\b",)),
    (3, "Asr Suresi", (r"\basr sure",)),
    (4, "Hz. Muhammed'in Doğruluğu ve Güvenilir Kişiliği", (_M, r"\b(dogrulu|guvenilir)")),
    (4, "Hz. Muhammed'in Merhametli ve Affedici Oluşu", (_M, r"\b(merhamet|affedici)")),
    (4, "Hz. Muhammed'in İstişareye Önem Vermesi", (_M, r"\bistisare")),
    (4, "Hz. Muhammed'in Cesaret ve Kararlılığı", (_M, r"\b(cesaret|kararlili)")),
    (4, "Hz. Muhammed'in Hakkı Gözetmedeki Hassasiyeti", (_M, r"\bhakki? (n )?goze?t")),
    (4, "Hz. Muhammed'in İnsanlara Değer Vermesi", (_M, r"\binsan", r"\bdeger")),
    (4, "Kureyş Suresi", (r"\bkureys sure",)),
    (5, "Hz. Nuh", (r"\bnuh\b",)),
    (5, "Kur'an-ı Kerim'in Temel Özellikleri", (r"\bkuran|\bkur an", r"\btemel ozellik")),
    (5, "Kur'an-ı Kerim'in Ana Konuları", (r"\bkuran|\bkur an", r"\bana konu")),
]
_INTRO_RE = re.compile(r"\bbir (peygamber|sure|ayet) tan[a-z]*(?: (.*))?$")


@dataclass(frozen=True)
class DinHit:
    """name dolu → kesin konu; kind dolu → ad kesik, ünite bağlamı gerekir."""
    name: str | None = None
    unit: int | None = None
    kind: str | None = None


def classify(label: str | None) -> DinHit | None:
    low = normalize(label)
    if not low:
        return None
    hits = [(u, n) for u, n, pats in _RULES if all(re.search(p, low) for p in pats)]
    if len(hits) == 1:
        return DinHit(name=hits[0][1], unit=hits[0][0])
    if hits:
        units = {u for u, _ in hits}
        if len(units) == 1:  # "Hz. Musa ve Ayet el-Kürsi" → ünite geneli
            unit = units.pop()
            return DinHit(name=KARMA[unit], unit=unit)
        return None
    m = _INTRO_RE.search(low)
    if m is None:
        return None
    kind, rest = m.group(1), (m.group(2) or "").strip()
    if kind == "ayet":
        return DinHit(name="Ayet el-Kürsi", unit=1)
    rest = re.sub(r"^hz?\b ?", "", rest)
    if rest:
        cands = {u for stem, u in _STEMS[kind].items() if stem.startswith(rest)}
        if len(cands) != 1:
            # "…: S" gibi birden çok adaya açık ya da listede olmayan ad
            return DinHit(kind=kind) if cands else None
        unit = cands.pop()
        return DinHit(name=_BY_KIND[kind][unit], unit=unit)
    return DinHit(kind=kind)


def is_truncated(label: str | None) -> bool:
    hit = classify(label)
    return hit is not None and hit.kind is not None


def resolve_kind(kind: str, units: set[int]) -> str | None:
    """Karnenin kapsadığı ünitelerden yalnız BİRİNDE bu türden konu varsa adı."""
    cands = [u for u in units if u in _BY_KIND[kind]]
    return _BY_KIND[kind][cands[0]] if len(cands) == 1 else None


def topic_by_name(topics, name: str, subject_id: int | None = None):
    for t in topics:
        if (t.name == name and t.grade_level == GRADE
                and (subject_id is None or t.subject_id == subject_id)):
            return t
    return None


def has_topics(topics, subject_id: int | None) -> bool:
    """Aday listesinde 8. sınıf Din alt konuları (bu ders için) var mı?"""
    return subject_id is not None and topic_by_name(topics, "Hz. Musa", subject_id) is not None


def unit_of(topic) -> int | None:
    """8. sınıf ünitelerinin sırası seed'de 8xx00 (ünite no × 100) ile kurulur."""
    if topic is None or topic.grade_level != GRADE or topic.parent_id is None:
        return None
    unit = ((topic.order or 0) - GRADE * 10000) // 100
    return unit if unit in KARMA else None

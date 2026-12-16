"""Deneme PDF içe aktarma — orkestrasyon (TEK MERKEZ).

Akış: PDF → Gemini ÇİFT okuma (ai_exam_import) → satır birleştirme (uyuşmayan
hücre = şüpheli) → deterministik iç tutarlılık kontrolleri → sınav evreni
tespiti (tyt|ayt|lgs|okul) → ders çözümü → KONU NORMALİZASYONU (4 katman) →
önizleme taslağı. Koç/öğrenci taslağı düzeltir → confirm → ExamResult +
soru satırları + öğrenen sözlük güncellenir.

KONU NORMALİZASYONU (sistemin kalbi — yayınevi etiketi ≠ müfredat konusu):
  0. Öğrenen sözlük (ExamTopicAlias): (evren+ders+etiket) daha önce çözüldüyse
     deterministik aynı sonuç — birikim tutarlı kalır, AI maliyeti düşer.
  1. Deterministik: curriculum_mapping normalize/alias + ÖN-EK eşleşmesi
     (PDF'ler uzun konu adını kısaltır: "Paragrafta Yardımcı Düşü…").
     Belirsiz (birden çok aday) ASLA otomatik bağlanmaz.
  2. Kapalı-küme Gemini: yalnız evrenin GERÇEK konu listesinden id seçebilir;
     liste dışı id düşürülür (uydurma konu giremez). Konu adları kişisel veri
     değil → ücretsiz anahtar kullanılabilir (personal_data=False).
  3. Eşleşmeyen: ham etiketiyle saklanır; konu-bazlı birikime GİRMEZ
     (kirletmez), koç önizlemede/sonradan bağlar → sözlüğe yazılır.

Ders çözümü konudan ÜSTÜN değildir: "TYT-MATEMATİK" bölümündeki geometri
sorusu ("Üçgende Alan") konu eşleşmesiyle TYT Geometri dersine atanır —
PDF'in bölüm başlığı değil bizim taksonomi kazanır.
"""
from __future__ import annotations

import base64
import json
import logging
import re
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models import (
    ALIAS_SOURCE_AI,
    ALIAS_SOURCE_COACH,
    EQ_RESULT_BOS,
    EQ_RESULT_DOGRU,
    EQ_RESULT_YANLIS,
    EQ_RESULTS,
    EXAM_SECTION_LABELS,
    EXAM_UNIVERSE_AYT,
    EXAM_UNIVERSE_LGS,
    EXAM_UNIVERSE_MAARIF,
    EXAM_UNIVERSE_OKUL,
    EXAM_UNIVERSE_TYT,
    EXAM_UNIVERSES,
    MAARIF_SECTION_GRADE_CAP,
    CurriculumModel,
    ExamResult,
    ExamResultQuestion,
    ExamSection,
    ExamTopicAlias,
    Subject,
    Topic,
    Track,
    User,
    compute_net,
    section_penalty,
)
from app.services import ai_exam_import, exam_duplicate, gemini, lgs_din_topics
from app.services.curriculum_mapping import _label_key, _topic_key, fuzzy_match, normalize

logger = logging.getLogger(__name__)

MAX_PDF_BYTES = 10 * 1024 * 1024  # 10 MB (Gemini inline sınırına base64 payıyla uyar)

_TRACK_TO_AYT_SECTION: dict[Track, ExamSection] = {
    Track.SAYISAL: ExamSection.AYT_SAY,
    Track.EA: ExamSection.AYT_EA,
    Track.SOZEL: ExamSection.AYT_SOZ,
    Track.DIL: ExamSection.AYT_DIL,
}

# Ham ders adı çözümünde ek eşanlamlar — KANONİK anahtara indirger (idempotent;
# hem sistem ders adı hem belge ham adı aynı fonksiyondan geçer → simetrik).
# NOT: anahtar/değerler normalize+bağlaç-atma SONRASI hallerdir.
_SUBJECT_ALIASES: dict[str, str] = {
    "din kulturu ahlak bilgisi": "din kulturu",
    "din k a b": "din kulturu",          # K12 kısaltması "Din K.ve A.B."
    "turk dili edebiyati": "edebiyat",
    "sosyal bilgiler": "sosyal bilimler",
    "yabanci dil": "ingilizce",
    "matematik geometri": "matematik",
    # Paraf TYT karnesi bölüm adı (canlı denetim 2026-10-20, Emir #161): eşleşmeyen tek soru
    # "Temel Matematik" adıyla ayrı ders satırı oluyordu → TYT Matematik'e katılır.
    "temel matematik": "matematik",
    "fen": "fen bilimleri",
    # AYT sınav dersi "AYT Felsefe Grubu"; belgeler kısaca "Felsefe" der.
    # TYT'de de simetrik güvenli: "TYT Felsefe" adı da aynı kanona iner.
    "felsefe": "felsefe grubu",
    # LGS belgeleri "Tarih" der; sistem dersi "T.C. İnkılap Tarihi ve Atatürkçülük".
    # TYT evreninde de güvenli: "TYT Tarih" adı da bu kanona iner (simetrik).
    "tarih": "t c inkilap tarihi ataturkculuk",
    # Lise bağlamında "Türkçe" ile "Türk Dili ve Edebiyatı" AYNI derstir —
    # iki bağımsız Gemini okuması aynı dersi FARKLI adla yazınca merge kovaları
    # ayrışıp bölüm İKİ KEZ sayılıyordu (Elif 4K GİS-1: Türkçe 25 soru → 50,
    # net 53 → 68; 2026-07-18). Simetrik güvenli: TYT/LGS "Türkçe" dersleri de
    # aynı kanona iner, her evrende bu kanona düşen tek sistem dersi bulunur
    # (karma havuzda okul dersi küçük id ile öncelik alır — istenen).
    "turkce": "edebiyat",
    # CADDEM 12. sınıf TYT karnesi (Yağmur #224, 2026-10-11): bir okuma dersi
    # belgedeki gibi bitişik/kısaltılmış yazdı ("TYT_DinKültürü", "TYT_Seç.
    # Felsefe"), diğeri açtı ("Din Kültürü ve Ahlak Bilgisi", "Seçmeli
    # Felsefe") → kovalar ayrışıp 10 soru İKİ KEZ sayıldı (86D → 91D, 19B → 24B).
    "dinkulturu": "din kulturu",
    "sec felsefe": "secmeli felsefe",
    "secmeli fel": "secmeli felsefe",
}

# ÖSYM TYT'de Din Kültürü (5) ile Seçmeli Felsefe (5) BİRBİRİNİN YERİNE
# çözülür: öğrenci birini işaretler, diğerini boş bırakır. (a) Seçmeli Felsefe
# ders kırılımında KENDİ adıyla ayrı satır olur — konuları TYT Felsefe'ye
# bağlansa da zorunlu Felsefe bölümüne karıştırılıp "Felsefe 11 boş" yazılmaz
# (belge de ayrı basar). (b) Girilmeyen taraf (tamamı boş) konu analizine
# girmez — "Bilgi Felsefesi 5 boş → +1,25 net fırsatı" gibi sahte sinyal
# üretmesin (öğrenci o bloğu bilerek çözmedi).
OPTIONAL_PAIR_KEYS: tuple[str, str] = ("din kulturu", "secmeli felsefe")
_SEPARATE_DISPLAY: dict[str, str] = {"secmeli felsefe": "Seçmeli Felsefe"}

# BİRLEŞİK (grup) ders adları → kapsadıkları sistem derslerinin kanonik
# anahtarları. Maarif Model karneleri (ve K12 belgeleri) dersleri sınav
# bölümüne göre birleştirir: "Fen Bilimleri 20 soru" tek satırdır, oysa
# müfredatta Fizik/Kimya/Biyoloji AYRI derstir → ham ad hiçbir derse
# çözülemiyor, konu havuzu bulunamıyor, sorular eşleşmeden kalıyordu
# (ÇAP Maarif 1. Basamak, öğrenci #34 — 45/125 soru evsizdi).
# Grup çözülünce konu adayları O GRUBUN derslerinden gelir; nihai ders yine
# KONUdan türer ("konu dersi belirler" ilkesi bozulmaz).
_SUBJECT_GROUPS: dict[str, tuple[str, ...]] = {
    "fen bilimleri": ("fizik", "kimya", "biyoloji"),
    "sosyal bilimler": (
        "t c inkilap tarihi ataturkculuk",  # "Tarih" alias'ının kanonu
        "cografya", "felsefe grubu", "din kulturu",
    ),
}


class ExamImportError(Exception):
    """Servis hatası — router HTTP koduna çevirir."""

    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details


# ============================================================================
# Evren → aday ders/konu kümeleri
# ============================================================================


def universe_subjects(db: Session, universe: str, student: User) -> list[Subject]:
    """Evrenin normalize hedefi olan builtin dersler.

    TYT/AYT için ek ayraç `curriculum_model IS NULL` ŞART: sınav taksonomisi
    model-bağımsızdır; eski okul dersleri de (Klasik/Maarif "Matematik")
    exam_section taşıyabilir — onlar TYT evreninin hedefi DEĞİL (karışırsa
    ders çözümü okul dersine gider, konu eşleşmesi çöker).
    """
    q = db.query(Subject).filter(Subject.is_builtin.is_(True))
    if universe == EXAM_UNIVERSE_TYT:
        return q.filter(
            Subject.exam_section == ExamSection.TYT,
            Subject.curriculum_model.is_(None),
        ).all()
    if universe == EXAM_UNIVERSE_AYT:
        return q.filter(
            Subject.exam_section.in_([
                ExamSection.AYT_SAY, ExamSection.AYT_EA,
                ExamSection.AYT_SOZ, ExamSection.AYT_DIL,
            ]),
            Subject.curriculum_model.is_(None),
        ).all()
    if universe == EXAM_UNIVERSE_LGS:
        return q.filter(Subject.curriculum_model == CurriculumModel.LGS).all()
    if universe == EXAM_UNIVERSE_MAARIF:
        # Maarif denemesinin omurgası DAİMA Maarif müfredatıdır (öğrencinin
        # kendi modeline bakılmaz: koç Maarif türü beyan ettiyse hedef budur).
        # Ders bazında sınıf filtresi UYGULANMAZ — kapsamı konu grade_cap'i
        # belirler; ders elenirse o dersin konuları da havuzdan düşerdi.
        return q.filter(
            Subject.curriculum_model == CurriculumModel.MAARIF_LISE).all()
    # OKUL — öğrencinin okul müfredatı (Maarif/Klasik), sınıfını kapsayan dersler
    model = student.effective_curriculum_model
    subs = q.filter(Subject.curriculum_model == model).all()
    return [s for s in subs
            if s.covers_grade(student.grade_level, is_graduate=student.is_graduate)]


def universe_topics(
    db: Session, subjects: list[Subject], *, universe: str, grade_cap: int | None,
) -> list[Topic]:
    """Evrenin LEAF konuları (tema/parent başlıkları aday DEĞİL).

    grade_cap (okul/lgs kazanım testleri): konunun grade_level'ı verilmişse
    öğrencinin sınıfını aşan konular aday olmaz. TYT/AYT'de cap uygulanmaz
    (sınav taksonomisi kümülatiftir).
    """
    if not subjects:
        return []
    sids = [s.id for s in subjects]
    topics = db.query(Topic).filter(Topic.subject_id.in_(sids)).all()
    parent_ids = {t.parent_id for t in topics if t.parent_id is not None}
    leafs = [t for t in topics if t.id not in parent_ids]
    if universe in (EXAM_UNIVERSE_OKUL, EXAM_UNIVERSE_LGS,
                    EXAM_UNIVERSE_MAARIF) and grade_cap:
        leafs = [t for t in leafs
                 if t.grade_level is None or t.grade_level <= grade_cap]
    return sorted(leafs, key=lambda t: (t.subject_id, t.order, t.id))


_GRADE_TITLE_RE = re.compile(r"\b([5-9]|1[0-2])\.?\s*sinif\b")


def _school_grade_signal(
    exam_title: str | None, grade_hint: int | None, student: User,
) -> int | None:
    """Okul-müfredat sınavı sinyali (sınıfa uyarlanmış "TYT formatlı" sınavlar).

    TYT'nin gerçek hedef kitlesi 11-12/mezundur; 9-10. sınıf öğrencisinin
    girdiği TYT formatlı sınav (Özdebir GİS gibi izleme sınavları) neredeyse
    her zaman SINIF MÜFREDATINA paraleldir — örn. "TYT-TÜRKÇE" testi 10. sınıf
    edebiyat konuları sorar (Elif GİS-3 vakası, 2026-07). Sinyal önceliği:
    belge sınıf ipucu → başlıkta "N. SINIF" → öğrencinin sınıfı. Dönen: sınıf
    (5-10) veya None (gerçek TYT/AYT hazırlık kitlesi).
    """
    if grade_hint and 5 <= grade_hint <= 10:
        return grade_hint
    m = _GRADE_TITLE_RE.search(normalize(exam_title or ""))
    if m:
        g = int(m.group(1))
        if g <= 10:
            return g
    if (not student.is_graduate and student.grade_level
            and 5 <= student.grade_level <= 10):
        return student.grade_level
    return None


def _group_display_entries(raw_keys: set[str] | None) -> dict[str, str]:
    """Belgede BİRLEŞİK ders adı geçiyorsa alt dersleri o ada topla (SUNUM).

    "Fen Bilimleri 20" basan karnede kırılımı "Fizik 8 / Kimya 6 / Biyoloji 6"
    diye bölmek belgeyle çelişir (2026-07-18 sunum-birleştirme kararının aynısı).
    Grup adı belgede GEÇMİYORSA (dersleri ayrı basan Maarif sınıf denemeleri)
    hiçbir şey eklenmez — dersler kendi adlarıyla kalır.
    """
    out: dict[str, str] = {}
    if not raw_keys:
        return out
    for gkey, members in _SUBJECT_GROUPS.items():
        if gkey not in raw_keys:
            continue
        label = " ".join(w.capitalize() for w in gkey.split())
        for m in members:
            out[m] = label
    return out


def _display_subject_map(school_subjects: list[Subject]) -> dict[str, str]:
    """Karma havuzda SUNUM köprüsü: kanonik ders anahtarı → OKUL dersi adı.

    Okul-müfredat sınavında ders kırılımı/önizleme grupları sınıf seviyesinin
    ders adlarıyla sunulur ("Türk Dili ve Edebiyatı 30" — "TDE 21 + TYT Türkçe
    9" diye bölünmez; kullanıcı 2026-07-18). YALNIZ görünüm — konu ataması ve
    birikim değişmez. Lise köprüleri: sınav "Türkçe" ↔ okul "Türk Dili ve
    Edebiyatı"; sınav "Geometri" okulda ayrı ders değil → Matematik.
    """
    m: dict[str, str] = {}
    for s in school_subjects:
        m.setdefault(_subject_key(s.name), s.name)
    if "edebiyat" in m:
        m.setdefault("turkce", m["edebiyat"])
    if "matematik" in m:
        m.setdefault("geometri", m["matematik"])
    return m


def _display_name(base: str, display_map: dict[str, str] | None) -> str:
    if not display_map or not base:
        return base
    return display_map.get(_subject_key(base), base)


def _group_label(subject_raw: str | None, base: str,
                 display_map: dict[str, str] | None) -> tuple[str, bool]:
    """Ders kırılımı grup adı → (ad, ayrı-gösterim mi).

    Belgenin ham adı ayrı gösterilen bir bloksa ("Seç. Felsefe") grup o adı
    taşır — konu dersi (TYT Felsefe) ne derse desin. Aksi hâlde eski kural:
    çözülen ders adı + okul sınavında sunum köprüsü.
    """
    sep = _SEPARATE_DISPLAY.get(_subject_key(subject_raw))
    if sep:
        return sep, True
    return _display_name(base, display_map), False


def untaken_optional_block_ids(
    questions: list, *, section: ExamSection | None = None, track=None,
) -> set[int]:
    """GİRİLMEYEN bölümlerin soru id'leri — konu analizi bunları dışlar.

    (1) TYT seçmeli çifti (Din Kültürü ↔ Seçmeli Felsefe): İKİ blok da belgede
        varsa ve biri TAMAMEN boş, diğerinde en az bir cevap varsa boş olan
        "girilmedi" sayılır. Tek başına boş Din Kültürü (LGS/okul) gerçek
        eksiktir, dokunulmaz.
    (2) AYT alan dışı oturum: AYT kitapçığı tektir, öğrenci alanının
        bölümlerini çözer. Alanı bilinen öğrencide (track) alan DIŞI ders
        bölümü TAMAMEN boşsa girilmemiştir (Yağmur #224 SAYISAL, AYT-2: 86
        sözel boş "Felsefeyi Tanıma +18 net fırsatı" üretiyordu, 2026-10-11).
        Alan içi ders tamamen boşsa (zaman yetmedi) gerçek eksiktir, kalır.
    Nesnelerde `id`, `subject_name_raw`, `result` beklenir (ExamResultQuestion).
    """
    groups: dict[str, list] = {}
    for q in questions:
        groups.setdefault(_subject_key(getattr(q, "subject_name_raw", None)), []).append(q)

    def _answered(qs: list) -> bool:
        return any(getattr(q, "result", None) != EQ_RESULT_BOS for q in qs)

    out: set[int] = set()
    blocks = {k: v for k, v in groups.items() if k in OPTIONAL_PAIR_KEYS}
    if len(blocks) >= 2:
        for k, qs in blocks.items():
            others = [o for ok, o in blocks.items() if ok != k]
            if not _answered(qs) and any(_answered(o) for o in others):
                out.update(q.id for q in qs)

    from app.services.exam_subjects import untaken_track_keys
    track_keys = untaken_track_keys(section, track)
    if track_keys:
        for k, qs in groups.items():
            if k not in track_keys and not _answered(qs):
                out.update(q.id for q in qs)
    return out


def _maarif_pool(
    db: Session, student: User, *, section: ExamSection | None,
    raw_keys: set[str] | None,
) -> tuple[list[Subject], list[Topic], dict[str, str] | None]:
    """Maarif denemesi havuzu: Maarif müfredatı (ÖNCELİKLİ) + sınav taksonomisi.

    Kapsam türden gelir (MAARIF_SECTION_GRADE_CAP): 1. Basamak 9-10 konularını
    ölçer, 11. Sınıf denemesi 9-11, 2. Basamak 9-12. Tamamlayıcı taksonomi
    1./9./10. için TYT, 11./2. için AYT — Maarif ders listesinde karşılığı
    olmayan sorular (paragraf/dil bilgisi gibi) evsiz kalmasın diye. Öncelik
    liste sırasıdır → eşleşme Maarif konusuna gider, birikim öğrencinin gerçek
    müfredat takibine akar.
    """
    cap = MAARIF_SECTION_GRADE_CAP.get(section) if section else None
    school = universe_subjects(db, EXAM_UNIVERSE_MAARIF, student)
    school_topics = universe_topics(
        db, school, universe=EXAM_UNIVERSE_MAARIF, grade_cap=cap)
    comp_universe = (
        EXAM_UNIVERSE_AYT
        if section in (ExamSection.MAARIF_11, ExamSection.MAARIF_2)
        else EXAM_UNIVERSE_TYT
    )
    comp_subjects = universe_subjects(db, comp_universe, student)
    comp_topics = universe_topics(
        db, comp_subjects, universe=comp_universe, grade_cap=None)
    seen = {s.id for s in school}
    display = _display_subject_map(school)
    display.update(_group_display_entries(raw_keys))
    return (
        school + [s for s in comp_subjects if s.id not in seen],
        school_topics + comp_topics,
        display,
    )


def _ayt_pool_with_tyt(
    db: Session, student: User, subjects: list[Subject], topics: list[Topic],
) -> tuple[list[Subject], list[Topic], dict[str, str]]:
    """AYT havuzu + TYT TAMAMLAYICI (yalnız AYT'de adı olmayan konular).

    Sınıf izleme (CİS) AYT kitapçıkları 9-10. sınıf konusu da sorar: Basınç,
    Kaldırma Kuvveti, Hücre, Canlıların Temel Bileşenleri… Bunlar AYT
    taksonomisinde yok → Yağmur #224 AYT-2'de 13 cevaplı Fizik/Biyoloji sorusu
    eşleşmeden kaldı (2026-10-11). TYT konuları AYT'nin ARKASINA eklenir
    (öncelik AYT); AYT'de aynı anahtarla bulunan konu TYT'den ALINMAZ (evren-
    tekil birebir eşleşme belirsizleşmesin). Sunum: TYT dersine çözülen satır
    AYT ders adıyla gruplanır ("TYT Fizik → AYT Fizik"); konu birikimi TYT
    konusuna yazılır — 12. sınıf/mezunun TYT omurgası için doğru hedef.
    """
    tyt_subjects = universe_subjects(db, EXAM_UNIVERSE_TYT, student)
    tyt_topics = universe_topics(db, tyt_subjects, universe=EXAM_UNIVERSE_TYT,
                                 grade_cap=None)
    ayt_keys = {_topic_key(t.name) for t in topics}
    extra = [t for t in tyt_topics if _topic_key(t.name) not in ayt_keys]
    display = {_subject_key(s.name): s.name for s in subjects}
    return subjects + tyt_subjects, topics + extra, display


def _normalization_pool(
    db: Session, universe: str, student: User, *,
    grade_cap: int | None, school_grade: int | None,
    section: ExamSection | None = None, raw_keys: set[str] | None = None,
) -> tuple[list[Subject], list[Topic], dict[str, str] | None]:
    """Evren aday havuzu; okul-müfredat sınavında KARMA havuz.

    TYT formatlı sınıf izleme sınavlarında (school_grade sinyali) adaylar =
    öğrencinin OKUL müfredatı (ÖNCELİKLİ, sınıf-capli — Maarif/Klasik) + TYT
    taksonomisi (tamamlayıcı). Edebiyat/kazanım-dili konular okul müfredatına,
    okul listesinde karşılığı olmayanlar (dil bilgisi gibi) TYT'ye bağlanır —
    hiçbir soru evsiz kalmaz; birikim öğrencinin GERÇEK müfredat takibine akar
    (kitap eşleşmeleri + öneri motoru + müfredat paneli aynı konuları kullanır).
    Öncelik = liste sırası (deterministik evren-tekil ve AI aday sırası okul
    lehine). Kayıt türü (section) DEĞİŞMEZ — yalnız eşleştirme hedefi genişler.
    """
    if universe == EXAM_UNIVERSE_MAARIF:
        return _maarif_pool(db, student, section=section, raw_keys=raw_keys)
    subjects = universe_subjects(db, universe, student)
    topics = universe_topics(db, subjects, universe=universe, grade_cap=grade_cap)
    if universe == EXAM_UNIVERSE_AYT:
        return _ayt_pool_with_tyt(db, student, subjects, topics)
    if universe != EXAM_UNIVERSE_TYT or not school_grade:
        return subjects, topics, None
    school_subjects = universe_subjects(db, EXAM_UNIVERSE_OKUL, student)
    if not school_subjects:
        return subjects, topics, None
    school_topics = universe_topics(
        db, school_subjects, universe=EXAM_UNIVERSE_OKUL, grade_cap=school_grade)
    seen = {s.id for s in school_subjects}
    display = _display_subject_map(school_subjects)
    display.update(_group_display_entries(raw_keys))
    return (
        school_subjects + [s for s in subjects if s.id not in seen],
        school_topics + topics,
        display,
    )


# ============================================================================
# Ders çözümü (ham ders adı → sistem dersi)
# ============================================================================


# Belge ders adlarına yapışan bölüm-kodu gürültüsü ("Edebiyat (EDE-SOS)",
# "Tarih SOS-2", "Matematik AYT-MAT" — ÖZDEBİR AYT belgesinde iki okuma AYNI
# dersi FARKLI ekle yazınca satırlar eşleşemiyordu). Yalnız başka token
# kalıyorsa ayıklanır ("Fen Bilimleri" gibi gerçek adlar bozulmaz).
_SUBJECT_NOISE = {"ede", "sos", "say", "soz", "ea", "ayt", "tyt", "mat",
                  "test", "testi", "dersi"}


def _subject_key(name: str | None) -> str:
    """Ders adı → eşleştirme anahtarı (önek + bağlaç + bölüm-kodu eki atılır)."""
    key = _label_key(name)
    toks = [t for t in key.split() if t not in _SUBJECT_NOISE and not t.isdigit()]
    if toks:
        key = " ".join(toks)
    return _SUBJECT_ALIASES.get(key, key)



def _merge_unmatched_groups(groups: list[dict]) -> list[dict]:
    """Konusu müfredata bağlanamayan sorular belgenin ham ders adıyla AYRI grup oluyordu
    ("Temel Matematik" 0D 1Y) — aynı kanonik derse çözülen EŞLEŞMİŞ grup varsa onun içine
    katılır (sahte ders satırı olmaz; toplam değişmez). Karşılığı yoksa (ör. "Sosyal
    Bilimler") `unmatched` grup olduğu gibi kalır."""
    matched = {}
    for g in groups:
        if not g.get("unmatched"):
            matched.setdefault(_subject_key(g["name"]), g)
    out = []
    for g in groups:
        tgt = matched.get(_subject_key(g["name"])) if g.get("unmatched") else None
        if tgt is not None and tgt is not g:
            for k in ("correct", "wrong", "blank", "questions"):
                if k in g:
                    tgt[k] = tgt.get(k, 0) + g[k]
            continue
        out.append(g)
    return out

def _subjects_by_key(subjects: list[Subject]) -> dict[str, Subject]:
    # LİSTE SIRASI öncelik: havuzlar omurgayı başa koyar (okul → sınav; AYT →
    # TYT tamamlayıcı). id sırası AYT havuzunda TYT dersini (küçük id) öne
    # alıp "Fizik" bölümünü TYT Fizik'e çözüyordu (2026-10-11).
    out: dict[str, Subject] = {}
    for s in subjects:
        k = _subject_key(s.name)
        if k and k not in out:
            out[k] = s
        # alias iki yönlü çalışsın: sistem adının alias karşılığı da anahtar olsun
        ak = _SUBJECT_ALIASES.get(k)
        if ak and ak not in out:
            out[ak] = s
    return out


def resolve_subject(raw_name: str | None, by_key: dict[str, Subject]) -> Subject | None:
    if not raw_name:
        return None
    return by_key.get(_subject_key(raw_name))


def group_member_keys(raw_name: str | None) -> set[str]:
    """Birleşik ders adının kapsadığı KANONİK ders anahtarları (yoksa boş).

    Kimlik (subject.id) değil ANAHTAR kullanılır: aynı ders hem Maarif hem
    TYT/AYT taksonomisinde bulunabilir ("Biyoloji" ↔ "TYT Biyoloji") ve ikisi de
    "Fen Bilimleri" grubunun meşru üyesidir. Kimlik bazlı kısıt, AI sınav
    taksonomisindeki karşılığı seçtiğinde geçerli eşleşmeleri düşürüyordu
    (prod ölçümü 2026-09-09).
    """
    if not raw_name:
        return set()
    return set(_SUBJECT_GROUPS.get(_subject_key(raw_name)) or ())


def resolve_subject_group(
    raw_name: str | None, by_key: dict[str, Subject],
) -> list[int]:
    """Birleşik ders adının kapsadığı sistem derslerinin id'leri (yoksa boş).

    "Fen Bilimleri" → [Fizik.id, Kimya.id, Biyoloji.id]. Konu adayları bu
    derslerin konularından kurulur; hangisine ait olduğunu KONU söyler.
    """
    if not raw_name:
        return []
    members = _SUBJECT_GROUPS.get(_subject_key(raw_name))
    if not members:
        return []
    out: list[int] = []
    for m in members:
        s = by_key.get(m)
        if s is not None and s.id not in out:
            out.append(s.id)
    return out


# ============================================================================
# Konu normalizasyonu — 4 katman
# ============================================================================


def _alias_lookup(
    db: Session, universe: str, subject_id: int | None, label_key: str,
) -> ExamTopicAlias | None:
    if not label_key:
        return None
    return (
        db.query(ExamTopicAlias)
        .filter(
            ExamTopicAlias.scope == universe,
            ExamTopicAlias.subject_id == subject_id,
            ExamTopicAlias.label_key == label_key,
        )
        .first()
    )


def _deterministic_match(
    label_key: str,
    home_map: dict[str, Topic],
    universe_map: dict[str, list[Topic]],
) -> Topic | None:
    """Katman 1 — birebir + ÖN-EK (kesik etiket). Belirsizlik → None (asla tahmin)."""
    if not label_key:
        return None
    hit = home_map.get(label_key)
    if hit is not None:
        return hit
    # Kesik etiket ("paragrafta yardimci dusu"): home dersinde TEK ön-ek adayı.
    # Tek kelimelik GENEL etiket ("Enerji") ön-ekle bağlanmaz — o kelimeyle
    # başlayan tek alt konuya ("Enerji Kaynakları") yanlışlıkla düşerdi.
    if len(label_key) >= 6 and " " in label_key:
        pref = [t for k, t in home_map.items() if k.startswith(label_key)]
        if len(pref) == 1:
            return pref[0]
    # Evren genelinde TEKİL birebir eşleşme (ders başlığı yanlış/eksikse —
    # örn. geometri konusu "Matematik" bölümünde): yalnız tek derste varsa güvenli.
    uni = universe_map.get(label_key)
    if uni and len(uni) == 1:
        return uni[0]
    # Esnek katman (2026-10-28): fazladan tek sözcük / eş anlam / ek farkı
    # ("Sözel Mantık ve Muhakeme" → "Sözel Mantık"). Belirsizlikte None.
    m = fuzzy_match(label_key, home_map)
    return m.topic if m is not None else None


def _label_parts(raw: str | None) -> tuple[str, str]:
    """"Ünite / Konu" biçimli etiketin (baş, kuyruk) eşleştirme anahtarları.

    Deneme analiz sistemleri konuyu üst başlıkla birlikte yazar ("Denklemler ve
    Eşitsizlikler / Oran - Orantı"). Etiket BÜTÜN olarak aranınca resmi listede
    bulunamıyor, AI önekteki sözcüğe kanıp yanlış konu seçiyordu (Emir #113:
    Oran-Orantı → Basit Eşitsizlikler). Asıl konu KUYRUKTA; baş yalnız kuyruk
    eşleşmezse ünite adı resmi konuyla birebir aynıysa kullanılır.
    Ayraç yoksa ("", "").
    """
    text = str(raw or "")
    if "/" not in text:
        return "", ""
    head, _, tail = text.rpartition("/")
    head = head.split("/")[-1]
    return _label_key(head), _label_key(tail)


# Parti başına etiket sayısı. 40: 125 soruluk karnede parti sayısını 5'ten 3'e
# indirir (aday konu listesi zaten her partide tekrar gönderiliyor — az parti =
# az tekrar = hızlı). Partiler ayrıca PARALEL çalışır.
_AI_LABEL_BATCH = 40


_AI_MATCH_TIMEOUT = 120.0


def _ai_match_labels(
    labels: list[dict], candidates: list[Topic], subj_names: dict[int, str],
) -> dict[int, int]:
    """Katman 2 — kapalı-küme Gemini. labels: [{key(int idx), subject, label}].

    Dönen {idx: topic_id} — yalnız aday listesindeki id'ler (uydurma düşürülür).
    Best-effort: hata → boş (satırlar 'eşleşmedi' kalır, akış ölmez).
    """
    if not labels or not candidates:
        return {}
    topic_lines = "\n".join(
        f"{t.id}: {t.name} [{subj_names.get(t.subject_id, '?')}]" for t in candidates
    )
    out: dict[int, int] = {}
    valid_ids = {t.id for t in candidates}
    batches = [labels[i:i + _AI_LABEL_BATCH]
               for i in range(0, len(labels), _AI_LABEL_BATCH)]

    def _run_batch(batch: list[dict]) -> dict[int, int]:
        res: dict[int, int] = {}
        lab_lines = "\n".join(
            f"{r['key']}: {r['label']} (dersi: {r['subject'] or '?'})" for r in batch
        )
        prompt = (
            "Deneme sınavındaki YAYINEVİ konu etiketlerini resmi müfredat "
            "konularına eşle. Etiketler kısaltılmış/farklı adlandırılmış olabilir "
            "(örn. 'İşlem Yeteneği' → 'Temel Kavramlar'); ANLAM olarak eşleştir. "
            "Konu, etiketin dersinden farklı bir derse ait olabilir (örn. geometri "
            "konusu Matematik bölümünde). Aynı anlama gelen birden fazla aday "
            "varsa listede ÖNCE geleni tercih et (liste öncelik sırasıyladır). "
            "Emin değilsen topic_id=null bırak — "
            "ASLA zorlama eşleştirme yapma. Yalnız listedeki topic_id'leri kullan.\n\n"
            f"RESMİ KONULAR (topic_id: ad [ders]):\n{topic_lines}\n\n"
            f"ETİKETLER (key: etiket):\n{lab_lines}\n\n"
            'Yalnız JSON dön: {"mappings":[{"key":N,"topic_id":N|null}]}'
        )
        try:
            # 45 sn varsayılan süre 30+ etiketli LGS partilerinde kesiliyor,
            # yedek modele düşüyor ya da etiketler boş kalıyordu (2026-10-06
            # ölçümü). 120 sn + bir yeniden deneme.
            raw = None
            for attempt in range(2):
                try:
                    raw = gemini.generate(
                        [gemini.text_part(prompt)],
                        personal_data=False, json_mode=True, max_output_tokens=16384,
                        timeout=_AI_MATCH_TIMEOUT,
                    )
                    break
                except Exception as e:  # noqa: BLE001
                    if attempt == 1:
                        raise
                    logger.info("exam_import AI konu eşleme yeniden deneniyor: %s", e)
            try:
                mappings = gemini.extract_json(raw).get("mappings") or []
            except Exception:  # noqa: BLE001 — Gemini bazen düz dizi döndürür
                parsed = json.loads(raw.strip().strip("`").removeprefix("json"))
                mappings = parsed if isinstance(parsed, list) else []
            keys = {r["key"] for r in batch}
            for m in mappings:
                if not isinstance(m, dict):
                    continue
                # Gemini anahtarı bazen METİN döndürür ("key": "40") — eskiden
                # tüm parti sessizce düşüyordu (LGS karnelerinde 40 satır eşleşmesiz
                # kalıyordu; 2026-10-07 teşhisi). Sayıya çevrilir.
                try:
                    k = int(m.get("key"))
                    tid = int(m["topic_id"]) if m.get("topic_id") is not None else None
                except (TypeError, ValueError):
                    continue
                if k in keys and tid in valid_ids:
                    res[k] = tid
        except Exception as e:  # noqa: BLE001 — best-effort katman
            logger.warning("exam_import AI konu eşleme parti hatası: %s", e)
        return res

    # Partiler PARALEL: 125 soruluk karnede ~5 parti sıralı çalışınca eşleme tek
    # başına ~180 sn sürüyordu (prod ölçümü 2026-09-09; toplam istek 309 sn).
    # Her parti bağımsız → paralelde duvar süresi tek partiye iner.
    if len(batches) == 1:
        return _run_batch(batches[0])
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=min(4, len(batches))) as pool:
        for part in pool.map(_run_batch, batches):
            out.update(part)
    return out


_COUNT_MARK_RE = re.compile(r"\s*\[\s*\d+\s*\]\s*")
# İngilizce genel beceri kazanımları ("Students will be able to …") tema
# (Friendship, Tourism…) söylemez → AI eşleyemezse dersin "(Karma)" konusuna.
_GENERIC_SKILL_RE = re.compile(r"^\s*students? (will|can) be able to\b", re.I)


def _generic_skill_topic(row: dict, topics: list[Topic]) -> Topic | None:
    """Tema söylemeyen genel beceri kazanımı → aynı dersin '(Karma)' konusu."""
    if not _GENERIC_SKILL_RE.search(row.get("topic_raw") or ""):
        return None
    sid = row.get("_home_subject_id")
    return next((t for t in topics if t.subject_id == sid and "(karma)" in t.name.lower()), None)


_FILENAME_DATE_RES = (
    re.compile(r"(?<!\d)(\d{1,2})[.\-_](\d{1,2})[.\-_](20\d{2})(?!\d)"),   # 13.03.2026
    re.compile(r"(?<!\d)(20\d{2})[.\-_](\d{1,2})[.\-_](\d{1,2})(?!\d)"),   # 2026-03-13
)


def date_from_filename(name: str | None):
    """Dosya adındaki tarih (13.03.2026 / 2026-03-13); geçersiz/gelecek → None."""
    if not name:
        return None
    for i, rx in enumerate(_FILENAME_DATE_RES):
        m = rx.search(name)
        if not m:
            continue
        a, b, c = (int(x) for x in m.groups())
        y, mo, d = (c, b, a) if i == 0 else (a, b, c)
        try:
            dt = date(y, mo, d)
        except ValueError:
            continue
        if dt > date.today() or dt.year < 2020:
            continue
        return dt
    return None


def _clean_kazanim_label(label: str) -> str:
    """'[1] A.[1] B.' → 'A.; B.'  (yalnız soru sayısı işaretleri atılır)."""
    parts = [p.strip() for p in _COUNT_MARK_RE.split(label or "") if p.strip()]
    return "; ".join(parts) if parts else (label or "").strip()


def normalize_topics(
    db: Session,
    rows: list[dict],
    *,
    universe: str,
    subjects: list[Subject],
    topics: list[Topic],
    use_ai: bool = True,
    context_rows: list[dict] | None = None,
) -> dict[str, int]:
    """Satırların konularını normalize et (yerinde). Dönen: katman istatistikleri.

    context_rows: karnenin TÜM satırları (yalnız bir kısmı normalize edilirken) —
    kesik "Bir Peygamber Tanıyoru…" etiketi diğer Din sorularının ünitesinden çözülür.

    Her satıra yazılır: subject_id/subject_name (konudan türetilmiş nihai ders),
    topic_id/topic_name, topic_source (alias|auto|ai|none).
    """
    by_key = _subjects_by_key(subjects)
    subj_by_id = {s.id: s for s in subjects}
    subj_names = {s.id: s.name for s in subjects}

    # ders bazlı + evren geneli konu anahtar haritaları
    home_maps: dict[int, dict[str, Topic]] = {}
    universe_map: dict[str, list[Topic]] = {}
    for t in topics:
        k = _topic_key(t.name)
        if not k:
            continue
        home_maps.setdefault(t.subject_id, {}).setdefault(k, t)
        bucket = universe_map.setdefault(k, [])
        if all(x.subject_id != t.subject_id for x in bucket):
            bucket.append(t)

    stats = {"alias": 0, "auto": 0, "ai": 0, "none": 0}
    ai_pending: dict[tuple[int | None, str], list[int]] = {}  # (home_sid, lkey) → satır idx'leri

    for idx, row in enumerate(rows):
        # Karneler kazanımın başına soru sayısı işareti koyar ("[1] Metinle ilgili
        # soruları cevaplar."): işaret anahtara girince sözlük/birebir eşleşme hiç
        # tutmuyordu (LGS benchmark 2026-10-06). İşaret atılır; birden çok
        # kazanım "; " ile ayrılır.
        if row.get("topic_raw"):
            row["topic_raw"] = _clean_kazanim_label(row["topic_raw"])
        home = resolve_subject(row.get("subject_raw"), by_key)
        home_sid = home.id if home else None
        row["subject_id"] = home_sid
        row["subject_name"] = home.name if home else None
        lkey = _label_key(row.get("topic_raw"))
        row["_label_key"] = lkey
        row["_home_subject_id"] = home_sid
        if not lkey:
            row["topic_id"] = None
            row["topic_name"] = None
            row["topic_source"] = "none"
            stats["none"] += 1
            continue

        # LGS 8 Din: peygamber/sure/ayet adı açıkça yazıyorsa kesin kural sözlükten
        # önce gelir; ad karnede kesikse satır sona bırakılır (_resolve_din_truncated).
        if lgs_din_topics.has_topics(topics, home_sid):
            dhit = lgs_din_topics.classify(row.get("topic_raw"))
            if dhit is not None and dhit.kind:
                row["_din_kind"] = dhit.kind
                row["topic_id"] = None
                row["topic_name"] = None
                row["topic_source"] = "none"
                stats["none"] += 1
                continue
            dtp = (lgs_din_topics.topic_by_name(topics, dhit.name, home_sid)
                   if dhit is not None else None)
            if dtp is not None:
                _assign_topic(row, dtp, subj_by_id, source="auto")
                stats["auto"] += 1
                continue

        head_key, tail_key = _label_parts(row.get("topic_raw"))
        if tail_key == lkey:
            tail_key = ""
        topic_ids = {t.id for t in topics}

        def _alias_hit(key: str, *, coach_only: bool = False):
            if not key:
                return None
            a = _alias_lookup(db, universe, home_sid, key)
            if a is None or a.topic_id not in topic_ids:
                return None
            if coach_only and a.source != ALIAS_SOURCE_COACH:
                return None
            return a

        def _use_alias(a) -> None:
            tp = next(t for t in topics if t.id == a.topic_id)
            _assign_topic(row, tp, subj_by_id, source="alias")
            a.hit_count = (a.hit_count or 0) + 1
            stats["alias"] += 1

        # Katman 0 — koçun elle düzelttiği sözlük kaydı her şeyi ezer.
        alias = _alias_hit(lkey, coach_only=True)
        if alias is not None:
            _use_alias(alias)
            continue
        # Katman 0b — kesin kazanım kuralı ("ana fikir", "yardımcı fikir", "söz sanatı"…).
        # Öğrenilmiş YZ kaydından ÖNCE: o kayıtlar konu listesi genişlemeden önce öğrenildiyse
        # genel başlığa ("Paragrafta Anlam") yapışık kalır (Beril #86 viraj.pdf, 2026-11-10).
        rule_tp = _kazanim_rule(row.get("topic_raw"), topics, home_sid)
        if rule_tp is not None:
            _assign_topic(row, rule_tp, subj_by_id, source="auto")
            stats["auto"] += 1
            stale = _alias_hit(lkey)
            if stale is not None and stale.source != ALIAS_SOURCE_COACH and stale.topic_id != rule_tp.id:
                stale.topic_id = rule_tp.id   # sözlük de düzelsin
            continue
        alias = _alias_hit(lkey, coach_only=bool(tail_key))
        if alias is not None:
            _use_alias(alias)
            continue

        # Katman 1 — deterministik (birebir + ön-ek + evren-tekil)
        if home_sid:
            home_map = home_maps.get(home_sid, {})
        else:
            # ham ad birleşik ders olabilir ("Fen Bilimleri") → grubun
            # derslerinin konuları tek havuzda aday olur
            home_map = {}
            for gsid in resolve_subject_group(row.get("subject_raw"), by_key):
                for gk, gt in home_maps.get(gsid, {}).items():
                    home_map.setdefault(gk, gt)
        # "Ünite / Konu": önce KUYRUK (asıl konu) — sözlük, sonra birebir.
        # Bütün etiket için AI'ın öğrendiği kayıt ancak kuyruk sonuçsuzsa
        # kullanılır; yoksa geçmişte yanlış öğrenilmiş bir eşleme kuyruğun
        # kesin karşılığını ezerdi.
        if tail_key:
            alias = _alias_hit(tail_key)
            if alias is not None:
                _use_alias(alias)
                continue
            det = _deterministic_match(tail_key, home_map, universe_map)
            if det is not None:
                _assign_topic(row, det, subj_by_id, source="auto")
                stats["auto"] += 1
                continue
            alias = _alias_hit(lkey)
            if alias is not None:
                _use_alias(alias)
                continue
        det = _deterministic_match(lkey, home_map, universe_map)
        if det is not None:
            _assign_topic(row, det, subj_by_id, source="auto")
            stats["auto"] += 1
            continue

        # Katman 2'ye aday (etiket düzeyinde tekilleştirilir). Ünite başı SON
        # ÇARE olarak saklanır — AI'dan önce kullanılırsa "Üçgenler / Doğruda
        # Açılar" gibi özel eşlemeleri üst başlığa ezerdi.
        if head_key:
            row["_head_topic"] = home_map.get(head_key) or (
                (universe_map.get(head_key) or [None])[0]
                if len(universe_map.get(head_key) or []) == 1 else None)
        ai_pending.setdefault((home_sid, lkey), []).append(idx)

    if use_ai and ai_pending:
        items = list(ai_pending.items())
        label_items = [
            {"key": i, "subject": (subj_names.get(sid) if sid else rows[idxs[0]].get("subject_raw")),
             "label": rows[idxs[0]].get("topic_raw") or ""}
            for i, ((sid, _lk), idxs) in enumerate(items)
        ]
        # ADAY DARALTMA: ham ders BİRLEŞİKSE ("Fen Bilimleri") o etiketin
        # adayları yalnız grubun dersleridir. İki kazanç: (1) prompt küçülür —
        # tüm havuz ~750 konu, grup ~200 → eşleme belirgin hızlanır (prod:
        # eşleme tek başına ~180 sn sürüyordu); (2) AI grup dışına ÇIKAMAZ,
        # ders kırılımı belgeyle tutarlı kalır.
        by_group: dict[str, list[dict]] = {}
        rest: list[dict] = []
        for li, ((sid, _lk), idxs) in zip(label_items, items):
            gkeys = group_member_keys(rows[idxs[0]].get("subject_raw")) if sid is None else set()
            if gkeys:
                by_group.setdefault(_subject_key(rows[idxs[0]].get("subject_raw")), []).append(li)
            else:
                rest.append(li)
        ai_hits: dict[int, int] = {}
        if rest:
            ai_hits.update(_ai_match_labels(rest, topics, subj_names))
        for gkey, gitems in by_group.items():
            members = set(_SUBJECT_GROUPS.get(gkey) or ())
            gsids = {s.id for s in subjects if _subject_key(s.name) in members}
            gtopics = [t for t in topics if t.subject_id in gsids]
            ai_hits.update(_ai_match_labels(gitems, gtopics or topics, subj_names))
        topic_by_id = {t.id: t for t in topics}
        for i, ((_sid, _lk), idxs) in enumerate(items):
            tid = ai_hits.get(i)
            tp = topic_by_id.get(tid) if tid else None
            # GRUP KISITI: ham ders birleşikse ("Fen Bilimleri") eşleşme O
            # GRUBUN derslerinden olmalı. Prod ölçümünde AI bir Fen sorusunu
            # Coğrafya konusuna bağlayınca ders kırılımı belgeden kaydı
            # (Fen 19/Sosyal 26 — belgede 20/25). Grup dışı eşleşme REDDEDİLİR;
            # satır 'eşleşmedi' kalır, koç önizlemede bağlar (yanlış derse
            # yazmaktansa boş bırakmak dürüst).
            if tp is not None and _sid is None:
                gkeys = group_member_keys(rows[idxs[0]].get("subject_raw"))
                tp_subj = subj_by_id.get(tp.subject_id)
                if gkeys and (tp_subj is None
                              or _subject_key(tp_subj.name) not in gkeys):
                    logger.info(
                        "exam_import: grup dışı AI eşleşmesi reddedildi "
                        "(%s → %s)", rows[idxs[0]].get("subject_raw"), tp.name)
                    tp = None
            for ridx in idxs:
                head_tp = rows[ridx].get("_head_topic") if tp is None else None
                if head_tp is not None:
                    _assign_topic(rows[ridx], head_tp, subj_by_id, source="auto")
                    stats["auto"] += 1
                elif tp is not None:
                    _assign_topic(rows[ridx], tp, subj_by_id, source="ai")
                    stats["ai"] += 1
                elif (karma := _generic_skill_topic(rows[ridx], topics)) is not None:
                    _assign_topic(rows[ridx], karma, subj_by_id, source="auto")
                    stats["auto"] += 1
                else:
                    rows[ridx]["topic_id"] = None
                    rows[ridx]["topic_name"] = None
                    rows[ridx]["topic_source"] = "none"
                    stats["none"] += 1
    else:
        for (_sid, _lk), idxs in ai_pending.items():
            for ridx in idxs:
                head_tp = rows[ridx].get("_head_topic")
                if head_tp is not None:
                    _assign_topic(rows[ridx], head_tp, subj_by_id, source="auto")
                    stats["auto"] += 1
                    continue
                rows[ridx]["topic_id"] = None
                rows[ridx]["topic_name"] = None
                rows[ridx]["topic_source"] = "none"
                stats["none"] += 1
    _prefer_school_topics(rows, topics, subj_by_id)
    _resolve_din_truncated(rows, context_rows or rows, topics, subj_by_id, stats)
    return stats


def _resolve_din_truncated(rows: list[dict], context: list[dict], topics: list[Topic],
                           subj_by_id: dict[int, Subject], stats: dict[str, int]) -> None:
    """Adı kesik basılmış peygamber/sure satırlarını karnenin ünitesinden çöz.

    Diğer Din sorularının üniteleri içinde bu türden tek konu varsa o bağlanır;
    yoksa satır eşleşmemiş kalır (tahmin yok) ve koç seçer.
    """
    pending = [r for r in rows if r.get("_din_kind")]
    if not pending:
        return
    by_id = {t.id: t for t in topics}
    home = pending[0].get("_home_subject_id")
    units = set()
    for r in context:
        tp = by_id.get(r.get("topic_id"))
        if tp is not None and tp.subject_id == home:
            units.add(lgs_din_topics.unit_of(tp))
    units.discard(None)
    for r in pending:
        name = lgs_din_topics.resolve_kind(r["_din_kind"], units)
        tp = lgs_din_topics.topic_by_name(topics, name, home) if name else None
        if tp is not None:
            _assign_topic(r, tp, subj_by_id, source="auto")
            r["_din_kind"] = None
            stats["none"] -= 1
            stats["auto"] += 1


def _din_truncated_check(rows: list[dict]) -> dict | None:
    """Çözülemeyen kesik etiketler için önizleme uyarısı."""
    left = [r for r in rows if r.get("_din_kind")]
    if not left:
        return None
    return {
        "code": "din_truncated_label",
        "label": "Peygamber/sure adı karnede kesik",
        "ok": False,
        "detail": f"{_fmt_refs(left)}: karnede yalnız \"Bir Peygamber Tanıyorum\" ya da "
                  "\"Bir Sure Tanıyorum\" yazıyor, adı görünmüyor. Karne birden çok üniteyi "
                  "kapsadığı için konu seçilmedi; soru kitapçığına bakıp konuyu seç.",
    }


def _prefer_school_topics(rows: list[dict], topics: list[Topic],
                          subj_by_id: dict[int, Subject]) -> int:
    """KARMA havuzda aynı adlı konu hem okul müfredatında hem sınav
    taksonomisinde varsa OKUL konusunu seç (2026-10-02).

    Okul-müfredat sınavında (Maarif / sınıf izleme) öncelik okul listesidir;
    AI istemi "listede önce geleni seç" dese de aynı adlı iki adaydan bazen
    TYT/AYT karşılığını seçiyordu (gerçek Maarif karnesinde 2 "Fonksiyonlar"
    TYT Matematik'e gitti). Bu son adım deterministik: yalnız AYNI ADLI ve
    AYNI DERSTEKİ (kanonik ders anahtarı) okul konusuna çevirir — farklı
    derslerdeki eş adlı konular ("Enerji": Fizik ↔ Biyoloji) dokunulmaz.
    Sözlük (alias) eşleşmeleri koç kararı olabileceğinden çevrilmez.
    Saf sınav havuzunda (okul dersi yok) ve saf okul havuzunda no-op.
    """
    school_sids = {sid for sid, s in subj_by_id.items() if s.curriculum_model is not None}
    if not school_sids or len(school_sids) == len(subj_by_id):
        return 0
    school_by_key: dict[tuple[str, str], Topic] = {}
    for t in topics:
        if t.subject_id not in school_sids:
            continue
        subj = subj_by_id.get(t.subject_id)
        k = (_subject_key(subj.name) if subj else "", _topic_key(t.name))
        school_by_key.setdefault(k, t)
    topic_by_id = {t.id: t for t in topics}
    changed = 0
    for row in rows:
        if row.get("topic_source") not in ("auto", "ai"):
            continue
        tp = topic_by_id.get(row.get("topic_id"))
        if tp is None or tp.subject_id in school_sids:
            continue
        subj = subj_by_id.get(tp.subject_id)
        alt = school_by_key.get((_subject_key(subj.name) if subj else "", _topic_key(tp.name)))
        if alt is not None:
            _assign_topic(row, alt, subj_by_id, source=row["topic_source"])
            changed += 1
    return changed



# Kazanım cümlesi → alt konu (kesin kurallar). Desen ASCII-katlanmış küçük metinde aranır;
# hedef konu adayların içinde (öğrencinin evreni + aynı ders) yoksa kural atlanır.
_KAZANIM_RULES: list[tuple[str, tuple[str, ...]]] = [
    (r"\bana (fikr|fikir|duygu|dusunce)", ("Paragrafta Ana Düşünce",)),
    (r"yardimci (fikir|fikr|dusunce)", ("Paragrafta Yardımcı Düşünce",)),
    (r"soz sanat", ("Söz Sanatları",)),
    (r"hikaye unsur|hikaye(nin)? unsurlar|anlatici", ("Hikâye Unsurları ve Anlatıcı",)),
    (r"dusunceyi gelistirme|anlatim bicim",
     ("Anlatım Biçimleri ve Düşünceyi Geliştirme Yolları",)),
    (r"metinler? arasi(nda)? karsilastir|metin karsilastir", ("Metin Karşılaştırma",)),
    (r"\bdeyim|atasoz", ("Söz Varlığı (Deyim ve Atasözleri)",)),
]


def _kazanim_rule(label: str | None, topics: list, home_sid: int | None):
    import re as _re
    from app.services.curriculum_mapping import normalize as _norm

    low = _norm(label or "")
    if not low:
        return None
    # "Paragrafta (Konu / Ana Fikir / Yapı)" gibi birden çok konu sayan etiket bağlanmaz (Karma kalır)
    if _re.search(r"\([^)]*/[^)]*\)", label or ""):
        return None
    hits = [names for pat, names in _KAZANIM_RULES if _re.search(pat, low)]
    if len(hits) > 1:
        return None
    for pat, names in _KAZANIM_RULES:
        if not _re.search(pat, low):
            continue
        for name in names:
            cands = [t for t in topics if t.name == name]
            if home_sid is not None:
                same = [t for t in cands if t.subject_id == home_sid]
                cands = same or cands
            if len(cands) == 1:
                return cands[0]
        return None
    return None


def _assign_topic(row: dict, tp: Topic, subj_by_id: dict[int, Subject], *, source: str) -> None:
    row["topic_id"] = tp.id
    row["topic_name"] = tp.name
    row["topic_source"] = source
    # Nihai ders = konunun dersi (geometri sorusu Matematik bölümünde olsa da)
    row["subject_id"] = tp.subject_id
    s = subj_by_id.get(tp.subject_id)
    if s is not None:
        row["subject_name"] = s.name


# ============================================================================
# Çift okuma birleştirme + deterministik kontroller
# ============================================================================


def _sanitize_parts(read: dict) -> None:
    """Gemini'nin oturum (part) etiketlerini deterministik doğrula; inandırıcı
    değilse SİL (in-place).

    Gerçek birleşik TYT+AYT belgesinde TYT oturumunun alameti farikası TÜRKÇE
    dersidir (TYT'nin 40 soruluk ana dersi; her TYT'de vardır) — Edebiyat ise
    YALNIZ AYT'de olur. Sınav ADINDA iki sınavın anılması ("Sınav Adı: AYT:
    ÖZDEBİR TG AYT-4 TYT: TYT-19" — okul aynı hafta sonu iki sınav yapmış,
    belge yalnız AYT'nin sonucu) belgeyi birleşik YAPMAZ; Gemini bu tuzağa
    düşüp tek AYT belgesini hayali iki oturuma bölebiliyor (Berra ÖZDEBİR AYT
    vakası: sayısal 80 satır "tyt" etiketi aldı → netler TYT diye kaydediliyordu).
    Etiketler inandırıcı değilse tümü silinir → tek oturum + genel tespit
    (Edebiyat sinyali doğru şekilde AYT der). MERGE'DEN ÖNCE uygulanır ki iki
    okuma farklı hayal kurduysa satır hizalama da bozulmasın.
    """
    qs = read.get("questions") or []
    # DİKKAT: HAM ad (normalize) kullanılır, kanonik _subject_key DEĞİL —
    # "turkce"→"edebiyat" eşanlamı kanonda Türkçe/Edebiyat ayrımını siler,
    # oysa bu guard tam da belgenin KENDİ adlandırmasına bakmak zorunda.
    tyt_keys = {normalize(q["subject"] or "") for q in qs if q.get("part") == "tyt"}
    ayt_keys = {normalize(q["subject"] or "") for q in qs if q.get("part") == "ayt"}
    if not tyt_keys and not ayt_keys:
        return  # etiketsiz — birleşik iddiası yok, dokunma
    if not tyt_keys or not ayt_keys:
        # TEK TİP etiket ("her satır ayt" gibi): oturum bölmesi için bilgi
        # taşımaz (multi iki türü de ister) ama merge kova anahtarını
        # (part, ders) ayrıştırır — bir okuma etiketli, diğeri etiketsizse
        # AYNI belge hizalanamayıp ÇİFT sayılır (GERÇEK vaka: ÖZDEBİR AYT
        # 16-02, 160 satır → 311 satır + tüm satırlar şüpheli + netler iki
        # katı). Tek-tip etiketler ve özet part'ları silinir.
        for q in qs:
            q["part"] = None
        for s in read.get("subjects") or []:
            s["part"] = None
        return

    def _has(keys: set[str], *needles: str) -> bool:
        return any(n in k for k in keys for n in needles)

    plausible = (
        _has(tyt_keys, "turkce")            # TYT oturumu Türkçe içermek zorunda
        and not _has(tyt_keys, "edebiyat")  # Edebiyat TYT'de olmaz
        and not _has(ayt_keys, "turkce")    # Türkçe AYT'de olmaz
    )
    if plausible:
        return
    for q in qs:
        q["part"] = None
    for s in read.get("subjects") or []:
        s["part"] = None


def _same_letters(t1: str, t2: str) -> bool:
    """İki (normalize) etiket sözcük sözcük AYNI harflerden mi oluşuyor?
    (Bir okumanın bitişik harf çiftini ters yazması: 'poliitka' ↔ 'politika'.)"""
    w1, w2 = t1.split(), t2.split()
    return (
        len(w1) == len(w2)
        and all(len(a) == len(b) and sorted(a) == sorted(b) for a, b in zip(w1, w2))
    )


def merge_reads(r1: dict, r2: dict) -> tuple[dict, int]:
    """İki bağımsız okumayı birleştir; uyuşmayan hücre → satır 'şüpheli'.

    Hizalama ders bazında: soru numaraları iki okumada BÜYÜK ölçüde kesişiyorsa
    numarayla; kesişmiyorsa (örn. Fen bölümü 1-20 sürekli numaralı — bir okuma
    Kimya'yı 8-14, diğeri 1-7 numaralandırmış; GERÇEK Apotemi PDF'inde görüldü)
    DERS İÇİ SIRA ile eşlenir — aksi halde aynı sorular iki kez sayılır.
    Dönen: (birleşik okuma, şüpheli satır sayısı).
    """
    def _buckets(read: dict) -> dict[tuple[str | None, str], list[dict]]:
        # anahtar (oturum, KANONİK ders) — birleşik TG belgelerinde TYT/AYT
        # Matematik AYRI kovalara düşer; kanonik anahtar (_subject_key) iki
        # okumanın aynı dersi farklı bölüm-koduyla yazmasına da dayanıklı
        # ("Edebiyat (EDE-SOS)" ↔ "AYT Edebiyat" — ÖZDEBİR AYT'de yaşandı).
        out: dict[tuple[str | None, str], list[dict]] = {}
        for q in read["questions"]:
            out.setdefault((q.get("part"), _subject_key(q["subject"])), []).append(q)
        return out

    b1, b2 = _buckets(r1), _buckets(r2)
    order = list(b1)
    order += [s for s in b2 if s not in b1]

    merged_rows: list[dict] = []
    suspects = 0
    for sk in order:
        l1, l2 = b1.get(sk, []), b2.get(sk, [])
        nos1 = [q["no"] for q in l1 if q.get("no") is not None]
        nos2 = [q["no"] for q in l2 if q.get("no") is not None]
        inter = set(nos1) & set(nos2)
        by_no = (
            len(nos1) == len(set(nos1)) and len(nos2) == len(set(nos2))
            and bool(inter)
            and len(inter) >= max(1, min(len(nos1), len(nos2)) // 2)
        )
        if by_no:
            i1 = {int(q["no"]): q for q in l1 if q.get("no") is not None}
            i2 = {int(q["no"]): q for q in l2 if q.get("no") is not None}
            keys: list[tuple[dict | None, dict | None]] = [
                (i1.get(n), i2.get(n)) for n in sorted(set(i1) | set(i2))
            ]
        else:
            # sıra-bazlı hizalama (numaralar güvenilmez/kesişmiyor)
            n = max(len(l1), len(l2))
            keys = [(l1[i] if i < len(l1) else None,
                     l2[i] if i < len(l2) else None) for i in range(n)]

        for q1, q2 in keys:
            base = dict(q1 or q2)  # type: ignore[arg-type]
            suspect = False
            if q1 is None or q2 is None:
                suspect = True  # yalnız bir okumada var
            else:
                # "[1]" soru sayısı işaretini bir okuma kopyalar, diğeri atlar →
                # işaretle kıyaslanınca 90 satırın HEPSİ şüpheli boyanıyordu (Mozaik
                # LGS karnesi, 2026-10-07). Kıyas işaret temizlenmiş metinle.
                q1["topic"] = _clean_kazanim_label(q1.get("topic") or "")
                q2["topic"] = _clean_kazanim_label(q2.get("topic") or "")
                base["topic"] = q1["topic"]
                t1, t2 = normalize(q1["topic"]), normalize(q2["topic"])
                if t1 != t2:
                    if t1.startswith(t2) or t2.startswith(t1):
                        # iki okuma kısaltılmış etiketi FARKLI yerden kesmiş
                        # ("İlk ve Orta Çağlarda Türk D…" vs "…Tü…") — çelişki
                        # değil; UZUN olanı tut (normalizasyon şansı artar).
                        if len(q2["topic"]) > len(q1["topic"]):
                            base["topic"] = q2["topic"]
                    elif _same_letters(t1, t2):
                        # bir okuma bitişik harf çiftini ters yazmış ("Poliitka",
                        # "Analiitk", "Harekeit" — Özdebir AYT, 2026-12-09) —
                        # çelişki değil; metin katmanıyla tutan yazım esas.
                        if (q2.get("_layer_hits") or 0) > (q1.get("_layer_hits") or 0):
                            base["topic"] = q2["topic"]
                    else:
                        suspect = True
                guard_fired = False
                # DC ve ÖC iki okumada da aynıysa sonuç zaten onlardan türetilir;
                # yalnız SEMBOL okumasının ayrışması (boş sorularda bir okuma
                # "boş", diğeri "yanlış" yazıyor) satırı şüpheli yapmaz — 80 boş
                # sözel sorunun hepsi sarıya kesiyordu (Özdebir AYT, 2026-12-09).
                answers_agree = (
                    q1.get("correct_answer") is not None
                    and q1.get("correct_answer") == q2.get("correct_answer")
                    and q1.get("student_answer") == q2.get("student_answer")
                )
                for f in ("correct_answer", "student_answer", "result"):
                    v1, v2 = q1.get(f), q2.get(f)
                    if v1 == v2:
                        continue
                    if f == "result" and answers_agree:
                        derived, _ = _derive_result(dict(base, result=None))
                        if derived in (v1, v2):
                            base[f] = derived
                            continue
                    filled = v1 if v1 is not None else v2
                    # HALÜSİNASYON KORUMASI: bir okuma ÖC'yi boş görmüş, diğeri
                    # DC'nin AYNISINI yazmışsa → vision DC sütununu ÖC sanmış
                    # olabilir; BOŞ kabul edilir (boş soru "doğru" sayılıp neti
                    # şişirmesin). Sistematik ve kendi kendini düzelten bir
                    # durum olduğundan satır ŞÜPHELİ boyanmaz (80 sözel satırın
                    # hepsi sarıya kesiyordu → alarm körlüğü); bunun yerine
                    # analyze toplu bir kontrol uyarısı üretir.
                    if (f == "student_answer" and (v1 is None or v2 is None)
                            and filled == base.get("correct_answer")):
                        base[f] = None
                        guard_fired = True
                        base["_guard_fix"] = True
                        # diğer okumanın değeri — karne özeti bu sorunun doğru
                        # olduğunu söylerse geri yüklenir (reconcile_with_summary)
                        base["_guard_alt"] = filled
                        continue
                    if f == "result" and guard_fired:
                        continue  # sonuç zaten DC/ÖC'den türetilecek — gürültü yapma
                    suspect = True
                    base[f] = filled  # boş-olmayan değeri tercih et
            base["_suspect"] = suspect
            if suspect:
                suspects += 1
            merged_rows.append(base)

    # HİZALAMA ÇÖKÜŞÜ GÜVENLİK AĞI: kovalar hiç kesişmediyse (iki okuma ders/
    # oturum adlandırmasında bambaşka davrandı) birleşim = ÇİFT SAYIM olur ve
    # netler ikiye katlanır — en tehlikeli hata sınıfı. Belirti: satırların
    # yarıdan fazlası tek-kaynaklı VE birleşim her iki okumadan belirgin büyük.
    # Bu durumda belge özetiyle daha tutarlı TEK okuma esas alınır; analyze
    # önizlemeye 'reads_misaligned' uyarısı basar.
    n1, n2 = len(r1["questions"]), len(r2["questions"])
    if (merged_rows and n1 and n2
            and suspects * 2 > len(merged_rows)
            and len(merged_rows) * 10 > max(n1, n2) * 14):
        best = max((r1, r2), key=lambda r: (_summary_agreement(r),
                                            len(r["questions"])))
        merged = dict(best)
        merged["questions"] = [dict(q, _suspect=False)
                               for q in best["questions"]]
        merged["_merge_collapsed"] = True
        return merged, 0

    merged = dict(r1)
    merged["questions"] = merged_rows
    # özet tablo: uyuşmuyorsa r1 esas + kontrol katmanı yakalar
    return merged, suspects


def _summary_agreement(read: dict) -> int:
    """Okumanın kendi içi tutarlılığı: belge özet tablosundaki ders başına soru
    sayısı, satır kovalarıyla kaç derste birebir tutuyor? (Çöküş güvenlik
    ağında 'hangi okuma esas alınacak' seçimi için.)"""
    counts: dict[str, int] = {}
    for q in read.get("questions") or []:
        k = _subject_key(q.get("subject"))
        counts[k] = counts.get(k, 0) + 1
    skeys = {_subject_key(s.get("name")) for s in read.get("subjects") or []}
    dup = {k for k in skeys
           if sum(1 for s in read.get("subjects") or [] if _subject_key(s.get("name")) == k) > 1}
    score = 0
    for s in read.get("subjects") or []:
        qn = s.get("questions")
        if qn is None:
            continue
        sk = _subject_key(s.get("name"))
        n = counts.get(sk, 0)
        if n != qn:  # şemsiye ders (Matematik = Matematik + Geometri)
            n += sum(counts.get(ck, 0) for ck in _SUMMARY_UMBRELLAS.get(sk, ())
                     if ck not in skeys or sk in dup)
        if n == qn:
            score += 1
    return score


from app.services.name_format import format_person_name  # noqa: E402

IPTAL_KEYS = {"X", "İPTAL", "IPTAL"}


def _derive_result(row: dict) -> tuple[str | None, bool]:
    """DC/ÖC'den sonucu türet — sembol okumasından DAHA güvenilir.

    Dönen: (nihai sonuç, sembol-türetme çelişkisi var mı).
    """
    dc, oc, res = row.get("correct_answer"), row.get("student_answer"), row.get("result")
    # iptal edilen soru (anahtar "X"/"İPTAL") herkese doğru sayılır — ÖSYM
    # uygulaması; yayınevi karneleri de özet tablosunda böyle sayar (Özdebir)
    if dc is not None and dc.upper() in IPTAL_KEYS:
        return EQ_RESULT_DOGRU, False
    if dc is not None:
        derived = EQ_RESULT_BOS if oc is None else (
            EQ_RESULT_DOGRU if oc == dc else EQ_RESULT_YANLIS
        )
        return derived, (res is not None and res != derived)
    if oc is None and res is None:
        return EQ_RESULT_BOS, False
    return res, False


_CAT_LABEL = {"d": "doğru", "y": "yanlış", "b": "boş"}


def _row_cat(r: dict) -> str | None:
    res = r.get("result")
    if res == EQ_RESULT_DOGRU:
        return "d"
    if res == EQ_RESULT_YANLIS:
        return "y"
    if res == EQ_RESULT_BOS:
        return "b"
    return None


def _subject_label(r: dict) -> str:
    return (r.get("display_subject") or r.get("subject_raw") or "").strip()


def _fmt_refs(rows: list[dict]) -> str:
    """'Fizik 7, 9 · Kimya 3' — ders başlığıyla gruplanmış soru numaraları."""
    groups: dict[str, list[str]] = {}
    for r in rows:
        raw = _subject_label(r)
        name = (format_person_name(raw) or raw) if raw.isupper() else raw
        groups.setdefault(name or "Soru", []).append(
            str(r.get("question_no")) if r.get("question_no") is not None else "?")
    return " · ".join(f"{k} {', '.join(v)}" for k, v in groups.items())


# Özet tablosunda ŞEMSİYE ders: "Matematik 40" satırı soru listesinde Matematik 30
# + Geometri 10 diye ayrışır (TOPRAK TYT, 2026-10-11 — "Matematik: soru sayısı
# tutmuyor, 40 var 30 okundu" yanlış uyarısı). Özette alt dersin KENDİ satırı
# yoksa ve şemsiye + alt ders satır toplamı özetle tutuyorsa birlikte sayılır.
_SUMMARY_UMBRELLAS: dict[str, tuple[str, ...]] = {"matematik": ("geometri",)}


def _umbrella_merge(
    key: tuple[str | None, str], rs: list[dict], questions: int | None,
    buckets: dict[tuple[str | None, str], list[dict]],
    summary_keys: set[tuple[str | None, str]],
    aggregate: bool = False,
) -> list[dict]:
    """Şemsiye özet satırı için alt ders kovalarını kat (koşullu).

    `aggregate`: özette aynı anahtarlı İKİ satır var (toplu "TYT-MATEMATİK 40" + alt
    "MATEMATİK"/"GEOMETRİ" satırları — ELİT KARMA, 2026-10-18). Toplu satır alt dersin
    kendi özeti olsa da alt dersi kapsar."""
    part, sk = key
    children = _SUMMARY_UMBRELLAS.get(sk)
    if not children or questions is None or len(rs) == questions:
        return rs
    extra: list[dict] = []
    for ck in children:
        if (part, ck) in summary_keys and not aggregate:
            continue  # alt dersin kendi özeti var → ayrı sayılır
        extra += buckets.get((part, ck), [])
    if extra and len(rs) + len(extra) == questions:
        return rs + extra
    return rs


def _summary_groups(read: dict, rows: list[dict]):
    """Belge özetindeki her ders için (özet, o dersin satırları) çiftleri.

    Satırlar (oturum, KANONİK ders) anahtarıyla eşlenir — birleşik belgede
    TYT/AYT ayrışır; kanonik anahtar bölüm-kodu eklerine dayanıklı.
    """
    buckets: dict[tuple[str | None, str], list[dict]] = {}
    for r in rows:
        buckets.setdefault((r.get("exam_part"), _subject_key(r.get("subject_raw"))), []).append(r)
    summary_keys = {(s.get("part"), _subject_key(s["name"]))
                    for s in read.get("subjects") or []}
    key_count: dict[tuple[str | None, str], int] = {}
    for s in read.get("subjects") or []:
        k = (s.get("part"), _subject_key(s["name"]))
        key_count[k] = key_count.get(k, 0) + 1
    for s in read.get("subjects") or []:
        key = (s.get("part"), _subject_key(s["name"]))
        rs = buckets.get(key)
        if rs is None and s.get("part") is None:
            cands = [(k2, v) for k2, v in buckets.items() if k2[1] == key[1]]
            if len(cands) == 1:
                key, rs = cands[0]
        if rs is None:
            continue  # özetteki üst bölüm başlığı (örn. "TYT-SOSYAL") — satırlar alt derste
        orig = (s.get("part"), _subject_key(s["name"]))
        yield s, _umbrella_merge(key, rs, s.get("questions"), buckets, summary_keys,
                                 aggregate=key_count.get(orig, 0) > 1)


def _tally(rs: list[dict]) -> dict[str, int]:
    t = {"n": len(rs), "d": 0, "y": 0, "b": 0}
    for r in rs:
        c = _row_cat(r)
        if c:
            t[c] += 1
    return t


def reconcile_with_summary(read: dict, rows: list[dict]) -> list[dict]:
    """Boş-cevap korumasının BOŞ saydığı soruları karne özetiyle çözer.

    Koruma, bir okuma ÖC'yi boş, diğeri DC'nin aynısı görünce soruyu boş sayar.
    Belgenin kendi özet tablosu o derste tam olarak bu kadar FAZLA doğru ve
    EKSİK boş gösteriyorsa korumanın yanıldığı kesindir → ÖC geri yüklenir.
    Fark koruma satır sayısından küçükse hangisinin doğru olduğu bilinemez →
    dokunulmaz (satırlar şüpheli kalır). Geri yüklenen satırları döner.
    """
    restored: list[dict] = []
    for s, rs in _summary_groups(read, rows):
        guarded = [r for r in rs if r.get("_guard_alt") is not None]
        if not guarded or s.get("correct") is None or s.get("blank") is None:
            continue
        t = _tally(rs)
        k = s["correct"] - t["d"]
        if k <= 0 or k != t["b"] - s["blank"] or k != len(guarded):
            continue
        if s.get("wrong") is not None and s["wrong"] != t["y"]:
            continue
        for r in guarded:
            r["student_answer"] = r.pop("_guard_alt")
            r["_guard_alt"] = None
            r["result"] = EQ_RESULT_DOGRU
            restored.append(r)
    return restored


def run_checks(read: dict, rows: list[dict]) -> list[dict]:
    """Deterministik iç tutarlılık — format-bağımsız, KOŞULLU katmanlar.

    Belge özet tablosu içeriyorsa satır sayımlarıyla çapraz sağlanır (bonus);
    içermiyorsa yalnız satır-içi kontroller çalışır. Başarısız kontrol akışı
    DURDURMAZ — önizlemede uyarı bandı olur. Uyuşmazlıkta mesaj sade dille
    ne olduğunu ve BAKILACAK soru numaralarını söyler. Satırlar şüpheli
    İŞARETLENMEZ — "şüpheli" yalnız çift okuma çelişkisidir (sarı boyama
    alarm körlüğü yaratıyordu: 80 boş sözel satır vakası).
    """
    checks: list[dict] = []
    for s, rs in _summary_groups(read, rows):
        t = _tally(rs)
        name = (format_person_name(s["name"]) or s["name"]) if s["name"].isupper() else s["name"]
        part_tag = f"{s.get('part')}:" if s.get("part") else ""
        code = f"subject_counts:{part_tag}{normalize(s['name'])}"
        sess = f" ({s['part'].upper()})" if s.get("part") else ""
        if s.get("questions") is not None and t["n"] != s["questions"]:
            checks.append({
                "code": code,
                "label": f"{name}{sess}: soru sayısı tutmuyor",
                "ok": False,
                "detail": (
                    f"Karnede bu derste {s['questions']} soru var, okunan {t['n']} soru. "
                    + ("Bazı sorular okunamamış olabilir — eksik soruları elle ekle ya da PDF'i kontrol et."
                       if t["n"] < s["questions"] else
                       "Fazla okunan satırlar olabilir — tekrar eden soru numaralarını kontrol et.")
                ),
            })
            continue
        diffs = {c: (s.get(k), t[c]) for c, k in (("d", "correct"), ("y", "wrong"), ("b", "blank"))
                 if s.get(k) is not None and s.get(k) != t[c]}
        if not diffs:
            checks.append({"code": code, "label": f"{name}{sess}: karneyle uyumlu", "ok": True,
                           "detail": f"{t['n']} soru · {t['d']} doğru · {t['y']} yanlış · {t['b']} boş"})
            continue
        doc_txt = " · ".join(f"{s.get(k)} {_CAT_LABEL[c]}" for c, k in
                             (("d", "correct"), ("y", "wrong"), ("b", "blank")) if s.get(k) is not None)
        read_txt = f"{t['d']} doğru · {t['y']} yanlış · {t['b']} boş"
        # fazla okunan kategoride bir satır yanlış sınıflanmıştır → onlar adaydır
        surplus = [c for c, (doc, got) in diffs.items() if got > doc]
        missing = [c for c, (doc, got) in diffs.items() if got < doc]
        cands = [r for r in rs if _row_cat(r) in surplus]
        if 0 < len(cands) <= 8:
            look = (f" Bakılacak sorular: {', '.join(str(r.get('question_no')) for r in cands)} "
                    "— öğrencinin cevabını karneyle karşılaştır.")
        else:
            look = f" Bu dersin {', '.join(_CAT_LABEL[c] for c in surplus)} satırlarında öğrencinin cevabını karneyle karşılaştır."
        what = ""
        if surplus and missing:
            what = (f" Muhtemelen {sum(diffs[c][1] - diffs[c][0] for c in surplus)} soru "
                    f"{'/'.join(_CAT_LABEL[c] for c in missing)} olması gerekirken "
                    f"{'/'.join(_CAT_LABEL[c] for c in surplus)} okundu.")
        checks.append({
            "code": code,
            "label": f"{name}{sess}: karnedeki özetle uyuşmuyor",
            "ok": False,
            "detail": f"Karnenin özetinde {doc_txt} yazıyor; okunan sorularda {read_txt} var.{what}{look}",
        })
    return checks


# ============================================================================
# Evren / tür tespiti
# ============================================================================


def detect_universe(read: dict, student: User) -> dict:
    """Üç kaynak (başlık anahtar kelimeleri + yapı + öğrenci bağlamı) oylar.

    Dönen: {universe, section, scope, confidence}. Emin olunamazsa en olası
    seçilir + confidence düşük — önizlemede tür seçici gösterilir, koç düzeltir.
    """
    hints = " ".join(read.get("type_hints") or []) + " " + (read.get("exam_title") or "")
    h = normalize(hints)
    n_q = len(read["questions"])
    subj_keys = {normalize(q["subject"]) for q in read["questions"]}
    n_subj = len(subj_keys)
    grade = read.get("grade_hint") or student.grade_level
    # okul-müfredat sınavı sinyali (sınıf ipucu / başlık / öğrenci 5-10):
    # 9-10 belgeleri Türkçe testini "Türk Dili ve Edebiyatı" diye yazabilir —
    # bu durumda Edebiyat-varlığı AYT kanıtı DEĞİLDİR (4K GİS-1 vakası:
    # belge AYT sanılıp karma havuz devreye girmiyordu, 2026-07-18).
    school_grade = _school_grade_signal(
        read.get("exam_title"), read.get("grade_hint"), student)

    votes: dict[str, int] = {u: 0 for u in EXAM_UNIVERSES}
    # 1) anahtar kelime — başlıkta HEM TYT HEM AYT geçiyorsa ("ÖZDEBİR TG AYT-4
    #    TYT: TYT-19" gibi birleşik kitapçık adları) kelime oyu YANILTICI →
    #    ikisi de nötrlenir, karar İÇERİĞE (yapı + edebiyat sinyali) kalır.
    kw_tyt = bool(re.search(r"\btyt\b|\bmsu\b", h))
    kw_ayt = bool(re.search(r"\bayt\b", h))
    if kw_tyt and not kw_ayt:
        votes[EXAM_UNIVERSE_TYT] += 2
    if kw_ayt and not kw_tyt:
        votes[EXAM_UNIVERSE_AYT] += 2
    if re.search(r"\blgs\b", h):
        votes[EXAM_UNIVERSE_LGS] += 2
    if re.search(r"\bkazanim\b|\byazili\b|\bokul\b", h):
        votes[EXAM_UNIVERSE_OKUL] += 2
    # Maarif Modeli denemeleri (2026-09-09): başlık "ÇAP Maarif Model Birinci
    # Basamak Sınavı" gibi; "maarif" tek başına güçlü sinyal, "basamak" onu
    # pekiştirir. Kelime tanınmadığı için bu belgeler tek oyla TYT'ye düşüp
    # "emin olamadım" bandına takılıyordu (ÇAP karnesi, öğrenci #34).
    if re.search(r"\bmaarif\b", h):
        votes[EXAM_UNIVERSE_MAARIF] += 2
    if re.search(r"\bbasamak\b|\basama\b", h):
        votes[EXAM_UNIVERSE_MAARIF] += 1
    # 2) yapı + İÇERİK (AYT belirteci: Edebiyat dersi TYT'de yoktur —
    #    okul-müfredat sınavı sinyali varken bu belirteç GEÇERSİZ)
    has_edb = any("edebiyat" in k or "turk dili" in k for k in subj_keys)
    # Maarif 1. Basamak YAPI İMZASI: Türk Dili ve Edebiyatı + BİRLEŞİK ders
    # adları (Fen Bilimleri / Sosyal Bilimler) + ~125 soru. TYT'de ders
    # "Türkçe"dir, LGS'de Edebiyat yoktur → bu üçlü Maarif'e özgüdür.
    has_group_subj = any(k in _SUBJECT_GROUPS for k in subj_keys)
    if has_edb and has_group_subj and 100 <= n_q <= 140:
        votes[EXAM_UNIVERSE_MAARIF] += 2
    # Edebiyat AYT belirtecidir AMA birleşik ders adı ("Fen Bilimleri" /
    # "Sosyal Bilimler") varsa belge AYT OLAMAZ: AYT kitapçığı dersleri ayrı
    # basar (AYT-FEN yerine Fizik/Kimya/Biyoloji satırları). Bu durumda
    # Edebiyat sinyali Maarif 1. Basamak'a aittir (okul sinyalinin AYT oyunu
    # geçersiz kılmasının aynısı — 4K GİS-1 dersi, 2026-07-18).
    if has_edb and not school_grade and not has_group_subj:
        votes[EXAM_UNIVERSE_AYT] += 2
    if 100 <= n_q <= 130 and n_subj >= 6 and (not has_edb or school_grade):
        votes[EXAM_UNIVERSE_TYT] += 1
        if school_grade:
            # sınıfa uyarlanmış TYT izleme sınavı (GİS vb.) — yüksek güven
            votes[EXAM_UNIVERSE_TYT] += 1
    elif 140 <= n_q <= 170 and has_edb:
        # tam AYT kitapçığı: 4 test × 40 soru = 160 satır (EDE-SOS/SOS-2/
        # AYT-MAT/AYT-FEN) — başlık iki anahtar kelimeyle nötrlense de yapı
        # + Edebiyat birlikte AYT'yi yüksek güvene taşır
        votes[EXAM_UNIVERSE_AYT] += 1
    elif 70 <= n_q <= 95 and n_subj >= 5 and grade is not None and grade <= 8:
        votes[EXAM_UNIVERSE_LGS] += 1
    # LGS TEK OTURUM karnesi (2026-11-11): sözel 50 (Türkçe/İnkılap/Din/İngilizce) ya da sayısal
    # 40 (Matematik/Fen). Ders adı varyasyonları exam_scope.lgs_subject_key'de ("Din K.ve A.B.", "TAR"…).
    from app.services.exam_scope import lgs_session_of_subjects
    _ses = lgs_session_of_subjects({q["subject"] for q in read["questions"]})
    if _ses and 25 <= n_q <= 60 and not (student.is_graduate or (grade or 0) >= 9):
        votes[EXAM_UNIVERSE_LGS] += 2
    elif 60 <= n_q <= 90 and n_subj >= 2:
        votes[EXAM_UNIVERSE_AYT] += 1
    # 3) öğrenci bağlamı
    if student.is_graduate or (student.grade_level or 0) >= 9:
        votes[EXAM_UNIVERSE_TYT] += 1
        votes[EXAM_UNIVERSE_AYT] += 0  # nötr — TYT daha yaygın
    elif student.grade_level is not None and student.grade_level <= 8:
        votes[EXAM_UNIVERSE_LGS] += 1

    universe = max(votes, key=lambda u: votes[u])
    top = votes[universe]
    confidence = "high" if top >= 3 else ("medium" if top == 2 else "low")
    scope = "brans" if n_subj <= 2 else "full"
    if universe == EXAM_UNIVERSE_LGS and _ses:
        scope = "session"          # bilgi: tek oturum (sınıflama kayıtta exam_scope'tan)

    section = _section_for(universe, read, student)
    gis = _gis_section_for(h, read, student)
    if gis is not None:
        section = gis
        universe = universe_for_section(gis)
        confidence = "high"
    return {"universe": universe, "section": section.value,
            "scope": scope, "confidence": confidence,
            "session": _ses if universe == EXAM_UNIVERSE_LGS else None}


def _gis_section_for(h: str, read: dict, student: User) -> ExamSection | None:
    """Başlıkta "Gelişim İzleme" / "GİS" → sınıf düzeyi gelişim izleme türü (2026-10-27).

    Yayınevleri (Özdebir "9. SINIF GİS-1", "12. SINIF GİS-1-TYT") sınıfa göre adlandırır:
    9/10/11 → o sınıfın gelişim izleme türü (Maarif müfredatı), 12 / mezun → işlenen AYT
    konularına kadar (GIS_12). Başlıkta TYT de geçiyorsa belge TYT'dir (12. sınıf GİS-TYT).
    """
    if not re.search(r"\bgelisim izleme\b|\bgis\b", h):
        return None
    if re.search(r"\btyt\b", h):
        return ExamSection.TYT
    m = _MAARIF_GRADE_TITLE_RE.search(h)
    grade = int(m.group(1)) if m else (read.get("grade_hint") or student.grade_level)
    if student.is_graduate or (grade or 0) >= 12:
        return ExamSection.GIS_12
    return {9: ExamSection.MAARIF_9, 10: ExamSection.MAARIF_10,
            11: ExamSection.MAARIF_11}.get(grade or 0)


def _ayt_section_from_answers(questions: list[dict]) -> ExamSection | None:
    """AYT alt-türünü ÖĞRENCİNİN CEVAPLADIĞI bölümlerden çıkar (içerik analizi).

    AYT kitapçığında TÜM bölümler basılıdır; öğrenci yalnız alanının bölümlerini
    cevaplar. Sayısal öğrenci sözel bölümü boş bırakır → hangi bölümler
    cevaplanmışsa alan odur. Ders listesine bakmak yanıltıcıydı (birleşik
    kitapçıkta tüm dersler görünür → yanlışlıkla SÖZEL seçiliyordu).
    """
    def answered_ratio(pred) -> float | None:
        rows = [q for q in questions if pred(normalize(q["subject"]))]
        if len(rows) < 3:
            return None
        return sum(1 for q in rows if q.get("student_answer") is not None) / len(rows)

    mat = answered_ratio(lambda s: "matematik" in s or "geometri" in s)
    fen = answered_ratio(lambda s: any(x in s for x in ("fizik", "kimya", "biyoloji")))
    edb = answered_ratio(lambda s: "edebiyat" in s or "turk dili" in s)
    sos = answered_ratio(lambda s: any(x in s for x in ("tarih", "cografya",
                                                        "felsefe", "din")))

    def on(v: float | None) -> bool:
        return v is not None and v >= 0.4

    def off(v: float | None) -> bool:
        return v is not None and v < 0.4

    if on(mat) and on(fen) and (edb is None or off(edb)):
        return ExamSection.AYT_SAY
    if on(mat) and on(edb) and (fen is None or off(fen)):
        return ExamSection.AYT_EA
    if on(edb) and on(sos) and (mat is None or off(mat)) and (fen is None or off(fen)):
        return ExamSection.AYT_SOZ
    return None


_MAARIF_GRADE_TITLE_RE = re.compile(r"\b(9|10|11|12)\.?\s*sinif\b")


def _maarif_section_for(read: dict, student: User) -> ExamSection:
    """Maarif alt-türü: başlık → yapı → öğrencinin sınıfı.

    Kullanıcı kuralı (2026-09-09): 1. Basamak ancak 10. sınıf müfredatı
    tamamlanınca anlamlıdır (TYT mantığı) — 9. sınıf öğrencisinin "1. Basamak"
    sınavı olmaz; belirsizlikte sınıf denemesine düşülür.
    """
    h = normalize(read.get("exam_title") or "")
    if re.search(r"\bikinci (basamak|asama)\b|\b2\s*(basamak|asama)\b", h):
        return ExamSection.MAARIF_2
    if re.search(r"\b(birinci|ilk) (basamak|asama)\b|\b1\s*(basamak|asama)\b", h):
        return ExamSection.MAARIF_1
    m = _MAARIF_GRADE_TITLE_RE.search(h)
    if m:
        return {9: ExamSection.MAARIF_9, 10: ExamSection.MAARIF_10,
                11: ExamSection.MAARIF_11, 12: ExamSection.MAARIF_2}[int(m.group(1))]
    subj_keys = {normalize(q.get("subject") or "") for q in read.get("questions") or []}
    has_edb = any("edebiyat" in k or "turk dili" in k for k in subj_keys)
    has_group = any(k in _SUBJECT_GROUPS for k in subj_keys)
    if has_edb and has_group and 100 <= len(read.get("questions") or []) <= 140:
        return ExamSection.MAARIF_1  # tam basamak formatı
    grade = read.get("grade_hint") or student.grade_level
    if student.is_graduate or (grade or 0) >= 12:
        return ExamSection.MAARIF_2
    return {9: ExamSection.MAARIF_9, 10: ExamSection.MAARIF_10}.get(
        grade or 0, ExamSection.MAARIF_11)


def _section_for(universe: str, read: dict, student: User) -> ExamSection:
    if universe == EXAM_UNIVERSE_TYT:
        return ExamSection.TYT
    if universe == EXAM_UNIVERSE_LGS:
        return ExamSection.LGS
    if universe == EXAM_UNIVERSE_OKUL:
        return ExamSection.OKUL
    if universe == EXAM_UNIVERSE_MAARIF:
        return _maarif_section_for(read, student)
    # AYT alt-türü: 1) CEVAPLANAN bölümler (en güvenilir — içerik analizi)
    by_answers = _ayt_section_from_answers(read["questions"])
    if by_answers is not None:
        return by_answers
    # 2) öğrencinin sistemdeki alanı
    if student.track is not None:
        return _TRACK_TO_AYT_SECTION.get(student.track, ExamSection.AYT_SAY)
    # 3) ders listesi (tek-alan basılmış branş kitapçıkları)
    subj = " ".join(normalize(q["subject"]) for q in read["questions"])
    has_edb = "edebiyat" in subj or "turk dili" in subj
    has_fen = any(x in subj for x in ("fizik", "kimya", "biyoloji"))
    has_sos2 = any(x in subj for x in ("felsefe", "din"))
    if has_edb and has_sos2 and not has_fen:
        return ExamSection.AYT_SOZ
    if has_edb and not has_fen:
        return ExamSection.AYT_EA
    return ExamSection.AYT_SAY


_SECTION_TO_UNIVERSE = {
    ExamSection.TYT: EXAM_UNIVERSE_TYT,
    ExamSection.AYT_SAY: EXAM_UNIVERSE_AYT,
    ExamSection.AYT_EA: EXAM_UNIVERSE_AYT,
    ExamSection.AYT_SOZ: EXAM_UNIVERSE_AYT,
    ExamSection.AYT_DIL: EXAM_UNIVERSE_AYT,
    ExamSection.LGS: EXAM_UNIVERSE_LGS,
    ExamSection.OKUL: EXAM_UNIVERSE_OKUL,
    ExamSection.MAARIF_1: EXAM_UNIVERSE_MAARIF,
    ExamSection.MAARIF_2: EXAM_UNIVERSE_MAARIF,
    ExamSection.MAARIF_9: EXAM_UNIVERSE_MAARIF,
    ExamSection.MAARIF_10: EXAM_UNIVERSE_MAARIF,
    ExamSection.MAARIF_11: EXAM_UNIVERSE_MAARIF,
    # 12. sınıf (Klasik) / mezun gelişim izleme: işlenen AYT konuları → AYT evreni
    ExamSection.GIS_12: EXAM_UNIVERSE_AYT,
}


def universe_for_section(section: ExamSection) -> str:
    return _SECTION_TO_UNIVERSE[section]


# ============================================================================
# ANALYZE — PDF → önizleme taslağı
# ============================================================================


def analyze(
    db: Session,
    student: User,
    pdf_bytes: bytes,
    *,
    force_section: str | None = None,
    declared_section: str | None = None,
    declared_grade: int | None = None,
) -> dict:
    """Çift Gemini okuma + birleştirme + kontroller + tespit + normalizasyon.

    Kredi tüketimi ROUTER'dadır (consume_credits bu çağrıyı sarar).
    force_section: koç önizlemede türü değiştirdiyse yeniden normalize etmek
    için (yeni Gemini OKUMASI yapılmaz — okunanlar yeni evrenle eşlenir) —
    Faz 1'de yalnız ilk analiz kullanılır.
    """
    b64 = base64.b64encode(pdf_bytes).decode("ascii")
    r1, r2 = ai_exam_import.read_exam_pdf_double(b64)
    _sanitize_parts(r1)
    _sanitize_parts(r2)
    merged, _ = merge_reads(r1, r2)

    # BEYAN ESAS (2026-07-19 kullanıcı kararı): koç/öğrenci yüklerken sınıf +
    # tür seçtiyse tespit yerine beyan kullanılır; tespit BEKÇİYE döner
    # (belgeyle çelişirse uyarı). Sınıf beyanı grade_hint'i ezer → grade_cap +
    # okul sinyali + confirm/edit akışları da otomatik beyanla hizalanır.
    if declared_grade is not None and 5 <= declared_grade <= 12:
        merged["grade_hint"] = declared_grade

    # --- BİRLEŞİK BELGE (TG kitapçığı): sorular oturumlara bölünür -----------
    # Aynı PDF'te hem TYT hem AYT varsa her oturum KENDİ evreninde normalize
    # edilir; koç önizlemede hangi oturumu kaydedeceğini seçer (ikisi için iki
    # kayıt). Tek sınavlı belgede davranış eskisiyle aynı.
    all_q = merged["questions"]

    # SONUÇ-BELGESİ KAPISI: soru kitapçığı/optik form taramalarında Gemini
    # satır "uydurabiliyor" ama soru başına KONU analizi yok (GERÇEK vaka:
    # töder kitapçığı — 135 satır, hepsi konusuz, %0 eşleşme). Zorunlu çekirdek
    # ders→konu→sonuç olduğundan konusuz belge temiz retle döner (kredi
    # düşmez — consume_credits istisnada geri alır).
    topic_filled = sum(1 for q in all_q if (q.get("topic") or "").strip())
    if not all_q or topic_filled * 10 < len(all_q) * 3:
        raise ExamImportError(
            422, "not_result_document",
            "Bu PDF bir deneme SONUÇ belgesine benzemiyor (soru başına konu "
            "analizi bulunamadı). Soru kitapçığı veya optik form yerine "
            "yayınevinin/okulun soru-konu analizli sonuç karnesini yükle.")
    n_tyt = sum(1 for q in all_q if q.get("part") == "tyt")
    n_ayt = sum(1 for q in all_q if q.get("part") == "ayt")
    multi = n_tyt >= 5 and n_ayt >= 5

    part_defs: list[tuple[str | None, list[dict]]]
    if multi:
        tyt_q = [q for q in all_q if q.get("part") == "tyt"]
        ayt_q = [q for q in all_q if q.get("part") == "ayt"]
        tyt_subj = {normalize(q["subject"]) for q in tyt_q}
        ayt_subj = {normalize(q["subject"]) for q in ayt_q}
        for q in all_q:  # etiketsiz kalanlar ders adına göre oturumuna gider
            if q.get("part") is not None:
                continue
            sk = normalize(q["subject"])
            if sk in tyt_subj and sk not in ayt_subj:
                tyt_q.append(q)
            elif sk in ayt_subj and sk not in tyt_subj:
                ayt_q.append(q)
            else:
                (tyt_q if len(tyt_q) >= len(ayt_q) else ayt_q).append(q)
        part_defs = [("tyt", tyt_q), ("ayt", ayt_q)]
    else:
        part_defs = [(None, all_q)]

    grade_cap = merged.get("grade_hint") or student.grade_level
    # kanonik ders anahtarıyla — belge "AYT-MATEMATİK" / "Türkçe" adları grup
    # adlarıyla ("AYT Matematik" / okul dersi) köprülenebilsin
    doc_nets: dict[tuple[str | None, str], float | None] = {
        (s.get("part"), _subject_key(s["name"])): s.get("net")
        for s in merged.get("subjects") or []
    }
    # özet satırının soru sayısı — şemsiye özet ("Matematik 40" = Mat 30 + Geo
    # 10) grubun neti değildir; sayı tutmuyorsa belge neti gruba yazılmaz
    doc_qns: dict[tuple[str | None, str], int | None] = {
        (s.get("part"), _subject_key(s["name"])): s.get("questions")
        for s in merged.get("subjects") or []
    }

    all_rows: list[dict] = []
    subjects_out: list[dict] = []
    parts_out: list[dict] = []
    topic_choices: list[dict] = []
    seen_topics: set[int] = set()
    stats_total = {"alias": 0, "auto": 0, "ai": 0, "none": 0}
    checks: list[dict] = []
    first_det: dict | None = None
    if merged.get("_merge_collapsed"):
        checks.append({
            "code": "reads_misaligned",
            "label": "Çift okuma hizalaması",
            "ok": False,
            "detail": "İki yapay zekâ okuması satır bazında birbiriyle "
                      "eşleşemedi; çift sayımı önlemek için belge özetiyle "
                      "daha tutarlı TEK okuma kullanıldı. Kaydetmeden önce "
                      "ders netlerini belgeyle karşılaştır.",
        })
    if declared_section and len(part_defs) > 1:
        checks.append({
            "code": "declared_multi",
            "label": "Beyan ↔ birleşik belge",
            "ok": False,
            "detail": "Belge iki sınav oturumu içeriyor — tür beyanı yerine "
                      "oturum seçici kullanılır (her oturum kendi türünde).",
        })

    for part, qlist in part_defs:
        # oturum tespiti: part etiketi varsa evren KESİN; AYT alt-türü cevaplanan
        # bölümlerden. Tek sınavlı belgede genel tespit + force_section geçerli.
        if part == "tyt":
            det = {"universe": EXAM_UNIVERSE_TYT, "section": "tyt",
                   "scope": "full", "confidence": "high"}
        elif part == "ayt":
            sec = _section_for(EXAM_UNIVERSE_AYT, {"questions": qlist}, student)
            det = {"universe": EXAM_UNIVERSE_AYT, "section": sec.value,
                   "scope": "full", "confidence": "high"}
        else:
            det = detect_universe({**merged, "questions": qlist}, student)
            detected_section = det["section"]
            if force_section or declared_section:
                try:
                    sec = ExamSection(declared_section or force_section)
                except ValueError:
                    raise ExamImportError(422, "invalid_section", "Geçersiz sınav türü.")
                det["universe"] = universe_for_section(sec)
                det["section"] = sec.value
                det["confidence"] = "high"
                # BEKÇİ: beyan esas ama tespit belgeden farklı görüyorsa uyar
                if declared_section and detected_section != sec.value:
                    checks.append({
                        "code": "declared_mismatch",
                        "label": "Beyan ↔ belge içeriği",
                        "ok": False,
                        "detail": (
                            f"Belge içeriği {EXAM_SECTION_LABELS[ExamSection(detected_section)]} "
                            f"türüne benziyor; sen {EXAM_SECTION_LABELS[sec]} seçtin — "
                            "emin değilsen üstteki tür seçiciden kontrol et."
                        ),
                    })
        if first_det is None:
            first_det = det

        universe = det["universe"]
        section = ExamSection(det["section"])
        if declared_grade is not None:
            # sınıf beyanı okul sinyalini de belirler (başlık/ipucu heuristiği
            # devre dışı — 11-12/mezun beyanında karma havuz açılmaz)
            school_grade = declared_grade if 5 <= declared_grade <= 10 else None
        else:
            school_grade = _school_grade_signal(
                merged.get("exam_title"), merged.get("grade_hint"), student)
        raw_keys = {_subject_key(q.get("subject")) for q in qlist}
        subjects, topics, display_map = _normalization_pool(
            db, universe, student, grade_cap=grade_cap, school_grade=school_grade,
            section=section, raw_keys=raw_keys)

        rows: list[dict] = []
        for q in qlist:
            res, res_conflict = _derive_result(q)
            # guard'lı satırda sonuç zaten DC/ÖC türetmesiyle düzeltildi —
            # sembol çelişkisi şüpheli saymaz (toplu uyarı ayrıca verilir)
            suspect = bool(q.get("_suspect")) or res is None
            if res_conflict and not q.get("_guard_fix"):
                suspect = True
            rows.append({
                "exam_part": part,
                "subject_raw": q["subject"],
                "question_no": q.get("no"),
                "topic_raw": q["topic"],
                "correct_answer": q.get("correct_answer"),
                "student_answer": q.get("student_answer"),
                "result": res,
                "is_suspect": suspect,
                "_guard_alt": q.get("_guard_alt") if q.get("_guard_fix") else None,
            })

        stats = normalize_topics(db, rows, universe=universe,
                                 subjects=subjects, topics=topics)
        for k in stats_total:
            stats_total[k] += stats[k]
        din_check = _din_truncated_check(rows)
        if din_check:
            checks.append(din_check)

        # tür-evren çapraz kontrolü (oturum bazında)
        matched = stats["alias"] + stats["auto"] + stats["ai"]
        if rows:
            tag = f" ({part.upper()})" if part else ""
            checks.append({
                "code": f"universe_match{':' + part if part else ''}",
                "label": f"Tür ↔ müfredat uyumu{tag}",
                "ok": matched >= max(1, len(rows) // 3),
                "detail": f"{matched}/{len(rows)} soru müfredat konusuna eşlendi"
                          + ("" if matched >= max(1, len(rows) // 3)
                             else " — sınav türü yanlış seçilmiş olabilir, üstten değiştirip yeniden deneyin"),
            })

        # ders özet grupları (oturum etiketli; okul sınavında SINIF dersi adıyla)
        penalty = section_penalty(section)
        groups: dict[str, dict] = {}
        for r in rows:
            base = r.get("subject_name") or r.get("subject_raw") or "Diğer"
            gname, sep = _group_label(r.get("subject_raw"), base, display_map)
            r["display_subject"] = gname if (display_map or sep) else None
            g = groups.setdefault(gname, {
                "name": gname, "part": part, "questions": 0,
                "correct": 0, "wrong": 0, "blank": 0,
            })
            g["questions"] += 1
            if r["result"] == EQ_RESULT_DOGRU:
                g["correct"] += 1
            elif r["result"] == EQ_RESULT_YANLIS:
                g["wrong"] += 1
            elif r["result"] == EQ_RESULT_BOS:
                g["blank"] += 1
        for g in groups.values():
            g["net"] = round(g["correct"] - g["wrong"] / penalty, 2)  # ders neti negatif olabilir
            keys = {_subject_key(g["name"])}
            if display_map:
                keys |= {k for k, v in display_map.items() if v == g["name"]}
            doc_net = None
            for p in (part, None):
                for k in keys:
                    v = doc_nets.get((p, k))
                    qn = doc_qns.get((p, k))
                    if v is not None and (qn is None or qn == g["questions"]):
                        doc_net = v
                        break
                if doc_net is not None:
                    break
            g["doc_net"] = doc_net
            subjects_out.append(g)

        for t in topics:
            if t.id not in seen_topics:
                seen_topics.add(t.id)
                sname = next((s.name for s in subjects if s.id == t.subject_id), "?")
                topic_choices.append({"id": t.id, "name": t.name,
                                      "subject_name": sname,
                                      "grade_level": t.grade_level})

        parts_out.append({
            "part": part,
            "section": det["section"],
            "section_label": EXAM_SECTION_LABELS[section],
            "question_count": len(rows),
        })
        all_rows.extend(rows)

    restored = reconcile_with_summary(merged, all_rows)
    checks = run_checks(merged, all_rows) + checks
    if restored:
        checks.append({
            "code": "blank_answer_restored",
            "label": "Karnenin özetiyle düzeltildi",
            "ok": True,
            "detail": (
                f"{_fmt_refs(restored)}: okumalardan biri cevabı boş görmüştü; "
                "karnenin özet tablosu bu soruları doğru gösterdiği için doğru sayıldı."
            ),
        })
    unresolved = [r for r in all_rows if r.get("_guard_alt") is not None]
    if unresolved:
        checks.append({
            "code": "blank_answer_guard",
            "label": f"{len(unresolved)} soru boş sayıldı — kontrol et",
            "ok": False,
            "detail": (
                f"{_fmt_refs(unresolved)}: belge iki kez okundu; birinde öğrencinin "
                "cevabı boş, diğerinde doğru cevapla aynı göründü. Emin olunamadığı "
                "için boş sayıldı. Öğrenci bu soruları işaretlediyse "
                "Sonuç'u “Doğru” yap."
            ),
        })

    # mükerrer tespiti — üç katman (belge parmak izi ROUTER'da, Gemini'den
    # önce; burada içerik + ad/tarih). Önizleme koça durumu baştan söyler.
    exam_date = _parse_date(merged.get("exam_date"))
    dup_match = exam_duplicate.find_duplicate(
        db, student.id,
        section=first_det["section"],
        rows=all_rows,
        title=(merged.get("exam_title") or "")[:200] or None,
        exam_date=exam_date,
    )
    dup_id = dup_match.exam_id if dup_match else None

    # NOT: burada commit YOK — router, kredi bağlamıyla (consume_credits)
    # birlikte commit eder (alias hit_count artışları da onunla kalıcılaşır).
    suspect_count = sum(1 for r in all_rows if r["is_suspect"])
    assert first_det is not None

    return {
        "title": merged.get("exam_title"),
        "exam_date": exam_date.isoformat() if exam_date else None,
        "grade_hint": merged.get("grade_hint"),
        "universe": first_det["universe"],
        "section": first_det["section"],
        "section_label": EXAM_SECTION_LABELS[ExamSection(first_det["section"])],
        "scope": first_det["scope"],
        "session": first_det.get("session"),
        "confidence": first_det["confidence"],
        "parts": parts_out,
        "subjects": subjects_out,
        "rows": [
            {k: v for k, v in r.items() if not k.startswith("_")}
            for r in all_rows
        ],
        "checks": checks,
        "suspect_count": suspect_count,
        "match_stats": stats_total,
        "duplicate_exam_id": dup_id,
        "duplicate": dup_match.as_details() if dup_match else None,
        "score_info": _check_score(_score_info_with_averages(merged), subjects_out,
                                   first_det["section"], checks),
        "topic_choices": topic_choices,
    }


# Karne puanı aralıkları (ham puan): LGS 100–500, YKS 100–560. Okul/izleme sınavlarında
# puan ölçeği değişken → yalnız "nete eşit" kontrolü yapılır.
_SCORE_RANGES = {"lgs": (100.0, 500.0), "tyt": (100.0, 560.0), "ayt_say": (100.0, 560.0),
                 "ayt_ea": (100.0, 560.0), "ayt_soz": (100.0, 560.0), "ayt_dil": (100.0, 560.0)}


def _check_score(info: dict | None, subjects: list[dict], section: str, checks: list) -> dict | None:
    """Okunan karne puanını doğrula — REDDETMEZ, işaretler (2026-11-11 koç kararı).

    Oturum karnesinde LGS puanı yoktur; okuma netin kendisini puan sanabiliyor (Beril testi:
    sözel 44,67 net → "puan 44,67"). Şüpheli puan `score_issue` ile işaretlenir, kontrol listesine
    düşer; önizleme puan alanını boş + kırmızı çerçeveli açar, koç düzeltir ya da boş bırakır.
    """
    if not info or info.get("score") in (None, ""):
        return info
    try:
        score = float(str(info["score"]).replace(",", "."))
    except (TypeError, ValueError):
        score = None
    net = round(sum(float(x.get("net") or 0) for x in subjects or []), 2)
    issue = None
    if score is None:
        issue = "Karnedeki puan sayı olarak okunamadı."
    elif subjects and abs(score - net) < 0.02:
        issue = (f"Okunan puan ({_tr_num(score)}) denemenin netiyle aynı — büyük ihtimalle puan değil "
                 "net okundu. Tek oturumluk karnelerde puan yazmaz.")
    elif section in _SCORE_RANGES:
        lo, hi = _SCORE_RANGES[section]
        if not (lo <= score <= hi):
            issue = (f"Okunan puan ({_tr_num(score)}) {int(lo)}–{int(hi)} aralığının dışında; "
                     "karnede puan farklı yazıyor olabilir.")
    if issue:
        info = dict(info)
        info["score_issue"] = issue
        info["score_read"] = info.get("score")
        checks.append({"code": "score_suspect", "label": "Karne puanı", "ok": False,
                       "detail": issue + " Önizlemedeki puan alanından düzelt ya da boş bırak."})
    return info


def _tr_num(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return s.replace(".", ",")


def _score_info_with_averages(merged: dict) -> dict | None:
    """Karnedeki GENEL ortalama netleri score_info.averages'a taşı.

    Anahtar belgedeki HAM ders adıdır (öğrencinin ders adlarıyla eşlemesi
    gösterimde soru satırlarından yapılır — exam_averages.averages_for_exam).
    score_info önizlemeden onaya aynen geri gelir; ayrı alan gerekmez.
    """
    info = dict(merged.get("score_info") or {})
    subs = {s["name"]: s["avg_net"] for s in merged.get("subjects") or []
            if s.get("name") and s.get("avg_net") is not None}
    total = info.pop("avg_net", None)
    try:
        total = round(float(str(total).replace(",", ".")), 2) if total is not None else None
    except (TypeError, ValueError):
        total = None
    if subs or total is not None:
        info["averages"] = {"label": "Genel ortalama", "subjects": subs, "total": total,
                            "source": "auto"}
    return info or None


def _parse_date(v: str | None) -> date | None:
    if not v:
        return None
    try:
        return date.fromisoformat(v.strip()[:10])
    except ValueError:
        return None


# ============================================================================
# CONFIRM — düzeltilmiş taslak → ExamResult + soru satırları + sözlük
# ============================================================================


def _prepare_confirm(db: Session, student: User, payload: dict) -> dict:
    """confirm + update_imported ORTAK çekirdeği: doğrulama + satır işleme.

    Dönen: title/exam_date/section/universe/totals/net/subject_payload/q_rows
    (henüz exam'e bağlanmamış ExamResultQuestion listesi) + rows_in (üzerinde
    sözlük-öğrenme izleri _final_topic/_home_subject_id bırakılmış).
    """
    title = (payload.get("title") or "").strip()[:200]
    if not title:
        raise ExamImportError(422, "title_required", "Deneme adı zorunlu.")
    exam_date = _parse_date(payload.get("exam_date"))
    if exam_date is None:
        raise ExamImportError(422, "invalid_date", "Geçersiz tarih (YYYY-AA-GG).")
    try:
        section = ExamSection(str(payload.get("section") or ""))
    except ValueError:
        raise ExamImportError(422, "invalid_section", "Geçersiz sınav türü.")
    universe = universe_for_section(section)

    rows_in = payload.get("rows") or []
    if not rows_in:
        raise ExamImportError(422, "no_rows", "En az bir soru satırı gerekir.")
    if len(rows_in) > 400:
        raise ExamImportError(422, "too_many_rows", "Soru sayısı sınırı aşıldı (400).")

    grade_cap = payload.get("grade_hint") or student.grade_level
    school_grade = _school_grade_signal(
        payload.get("title"), payload.get("grade_hint"), student)
    subjects, topics, display_map = _normalization_pool(
        db, universe, student, grade_cap=grade_cap, school_grade=school_grade,
        section=section,
        raw_keys={_subject_key(r.get("subject_raw")) for r in rows_in})
    topic_by_id = {t.id: t for t in topics}
    subj_by_id = {s.id: s for s in subjects}
    by_key = _subjects_by_key(subjects)

    penalty = section_penalty(section)
    totals = {"correct": 0, "wrong": 0, "blank": 0}
    groups: dict[str, dict] = {}
    q_rows: list[ExamResultQuestion] = []

    for r in rows_in:
        res = str(r.get("result") or "").strip().lower()
        if res not in EQ_RESULTS:
            raise ExamImportError(422, "invalid_result",
                                  "Soru sonucu dogru/yanlis/bos olmalı.")
        tid = r.get("topic_id")
        tp = topic_by_id.get(int(tid)) if tid is not None else None
        # nihai ders: konu varsa konunun dersi; yoksa ham addan çözülen
        home = resolve_subject(r.get("subject_raw"), by_key)
        sid = tp.subject_id if tp is not None else (home.id if home else None)

        raw_label = (str(r.get("topic_raw") or "").strip()[:200]) or None
        q_rows.append(ExamResultQuestion(
            question_no=r.get("question_no"),
            subject_name_raw=(str(r.get("subject_raw") or "").strip()[:120]) or None,
            subject_id=sid,
            topic_label_raw=raw_label,
            topic_id=tp.id if tp is not None else None,
            correct_answer=(str(r.get("correct_answer") or "").strip()[:8].upper()) or None,
            student_answer=(str(r.get("student_answer") or "").strip()[:8].upper()) or None,
            result=res,
            is_suspect=bool(r.get("is_suspect")),
            manually_edited=bool(r.get("manually_edited")),
        ))

        key = ("dogru", "yanlis", "bos").index(res)
        totals[("correct", "wrong", "blank")[key]] += 1
        # Konu müfredata bağlandıysa ders Rotam taksonomisinden gelir; yoksa
        # BELGENİN ham ders adı kullanılır ("Sosyal Bilimler" gibi Rotam'da
        # KARŞILIĞI OLMAYAN bir ad olabilir). Böyle bir satırı gerçek bir
        # dersmiş gibi göstermek yanıltıcı (saha 2026-09-05: koç "böyle bir ders
        # yok" dedi) → `unmatched` bayrağıyla işaretlenir, UI ayırt eder.
        matched = sid in subj_by_id
        gname = (subj_by_id[sid].name if matched else None) \
            or (str(r.get("subject_raw") or "").strip() or "Diğer")
        gname, _sep = _group_label(r.get("subject_raw"), gname, display_map)
        g = groups.setdefault(
            gname,
            {"name": gname, "correct": 0, "wrong": 0, "blank": 0,
             "unmatched": True},
        )
        if matched:
            g["unmatched"] = False
        g[("correct", "wrong", "blank")[key]] += 1

        # sözlük öğrenmesi için izler
        r["_final_topic"] = tp
        r["_home_subject_id"] = home.id if home else None

    # AYT alan ayrımı: alan dışı + hiç cevaplanmamış ders grupları kırılıma
    # girmez, boşları toplamdan düşer (exam_subjects TEK MERKEZ; net değişmez)
    from app.services.exam_subjects import split_untaken_groups
    kept_groups, dropped_groups = split_untaken_groups(
        _merge_unmatched_groups(list(groups.values())), section, student.track)
    totals["blank"] -= sum(g["blank"] for g in dropped_groups)
    subject_payload = []
    for g in kept_groups:
        g["net"] = round(g["correct"] - g["wrong"] / penalty, 2)  # ders neti negatif olabilir
        subject_payload.append(g)

    net = compute_net(totals["correct"], totals["wrong"], section)
    return {
        "title": title, "exam_date": exam_date, "section": section,
        "universe": universe, "totals": totals, "net": net,
        "subject_payload": subject_payload, "q_rows": q_rows, "rows_in": rows_in,
    }


def confirm(
    db: Session,
    student: User,
    payload: dict,
    *,
    pdf_bytes: bytes | None,
    content_type: str | None,
    actor: User,
) -> ExamResult:
    """Önizlemede onaylanan taslağı kaydet.

    - Toplamlar + net, DÜZELTİLMİŞ satırlardan yeniden hesaplanır (satırlar esas).
    - topic_id'ler evren aday kümesine karşı yeniden doğrulanır (dışarıdan
      rastgele id enjekte edilemez).
    - Öğrenen sözlük güncellenir: koç düzeltmesi AI eşleşmesini ezer; tersi ezemez.
    """
    # --- "Yerine yaz": koç bilinçli olarak mevcut kaydı bu okumayla GÜNCELLER
    # (yeni kayıt açılmaz → analiz iki kez saymaz). Kayıt öğrencinin olmalı.
    replace_id = payload.get("replace_exam_id")
    if replace_id:
        target = (
            db.query(ExamResult)
            .filter(ExamResult.id == int(replace_id), ExamResult.student_id == student.id)
            .first()
        )
        if target is None:
            raise ExamImportError(404, "replace_target_not_found",
                                  "Yerine yazılacak deneme bulunamadı.")
        return update_imported(
            db, student, target, payload, actor=actor,
            pdf_bytes=pdf_bytes, content_type=content_type,
        )

    prep = _prepare_confirm(db, student, payload)

    # --- mükerrer koruması (üç katman; exam_duplicate TEK MERKEZ)
    #   exact  → kayıt AÇILMAZ, zorlama yok (yol: yerine yaz / listedeki kaydı düzelt)
    #   likely → uyarı; koç force ile "ayrı kaydet" diyebilir
    pdf_sha = exam_duplicate.pdf_sha256(pdf_bytes)
    dup = exam_duplicate.find_duplicate(
        db, student.id,
        section=prep["section"], rows=prep["rows_in"],
        title=prep["title"], exam_date=prep["exam_date"], pdf_sha=pdf_sha,
    )
    if dup is not None and (dup.level == exam_duplicate.LEVEL_EXACT or not payload.get("force")):
        raise ExamImportError(409, "duplicate_exam", dup.message(), dup.as_details())

    rows_in = prep["rows_in"]
    meta = {
        "universe": prep["universe"],
        # İçe aktarmanın kapsam TAHMİNİ (full|brans). "scope" anahtarı koçun genel/branş kararıdır
        # (exam_scope) — aynı anahtara yazılınca tahmin koç kararı sanılıyordu (2026-11-10, Emir
        # AYT-1 tam deneme "Matematik + Fizik branş" görünüyordu).
        "import_scope": payload.get("scope") or "full",
        "grade_hint": payload.get("grade_hint"),
        "score_info": payload.get("score_info"),
        "suspect_count": sum(1 for r in rows_in if r.get("is_suspect")),
        "edited_count": sum(1 for r in rows_in if r.get("manually_edited")),
        "imported_at": datetime.now(timezone.utc).isoformat(),
    }

    exam = ExamResult(
        student_id=student.id,
        created_by_id=actor.id,
        title=prep["title"],
        exam_date=prep["exam_date"],
        section=prep["section"],
        total_correct=prep["totals"]["correct"],
        total_wrong=prep["totals"]["wrong"],
        total_blank=prep["totals"]["blank"],
        net=prep["net"],
        subject_nets=json.dumps(prep["subject_payload"], ensure_ascii=False),
        note=(str(payload.get("note") or "").strip()[:500]) or None,
        import_source="pdf_import",
        import_pdf_content_type=content_type if pdf_bytes else None,
        import_pdf_size=len(pdf_bytes) if pdf_bytes else None,
        import_pdf_sha256=pdf_sha,
        import_pdf_data=pdf_bytes,
        analysis_meta=json.dumps(meta, ensure_ascii=False),
    )
    db.add(exam)
    db.flush()
    for q in prep["q_rows"]:
        q.exam_result_id = exam.id
        db.add(q)

    _learn_aliases(db, prep["universe"], rows_in, actor=actor)
    db.commit()
    db.refresh(exam)
    return exam


def _saved_row_key(q: ExamResultQuestion) -> tuple:
    """Satırın kimliği + koçun düzeltebildiği alanlar: hepsi aynıysa satır değişmemiştir."""
    return (q.subject_name_raw, q.question_no, q.topic_label_raw, q.topic_id,
            q.correct_answer, q.student_answer, q.result)


def update_imported(
    db: Session,
    student: User,
    exam: ExamResult,
    payload: dict,
    *,
    actor: User,
    pdf_bytes: bytes | None = None,
    content_type: str | None = None,
) -> ExamResult:
    """İçe aktarılmış denemenin satırlarını GÜNCELLE (düzelt + yeniden kaydet).

    Koç düzeltme akışı: kayıtlı satırlar build_edit_draft ile önizleme olarak
    açılır → düzeltilir → buraya gelir. Toplamlar/net/ders kırılımı satırlardan
    yeniden hesaplanır; soru satırları YERİNE yazılır; sözlük öğrenir. Kredi
    düşmez; mükerrer kontrolü yok (aynı kayıt). PDF kanıtı yalnız "yerine yaz"
    yolunda (pdf_bytes verilince) yenilenir — düzeltme akışında dokunulmaz.
    """
    if exam.import_source != "pdf_import":
        raise ExamImportError(
            422, "not_imported",
            "Satır düzenleme yalnız PDF'ten aktarılan denemelerde kullanılabilir.")
    prep = _prepare_confirm(db, student, payload)
    rows_in = prep["rows_in"]
    # "Elle düzeltildi" işareti kalıcıdır (2026-12-16): düzeltme ekranı yalnız O
    # oturumda dokunulan satırı işaretler; önceki oturumda düzeltilmiş ve şimdi
    # değişmemiş satırın işareti kayboluyordu. Yalnız kayda yazılır — sözlük
    # öğrenmesi rows_in'e bakar, dokunulmamış satır yeni karar sayılmaz.
    manual_before = {_saved_row_key(q) for q in db.query(ExamResultQuestion).filter(
        ExamResultQuestion.exam_result_id == exam.id,
        ExamResultQuestion.manually_edited.is_(True)).all()}
    for q in prep["q_rows"]:
        if not q.manually_edited and _saved_row_key(q) in manual_before:
            q.manually_edited = True
    if pdf_bytes:
        exam.import_pdf_data = pdf_bytes
        exam.import_pdf_size = len(pdf_bytes)
        exam.import_pdf_content_type = content_type
        exam.import_pdf_sha256 = exam_duplicate.pdf_sha256(pdf_bytes)

    try:
        meta = json.loads(exam.analysis_meta) if exam.analysis_meta else {}
    except ValueError:
        meta = {}
    if meta.get("scope") in ("full", "brans") and meta.get("scope_by") != "coach":
        meta.pop("scope", None)  # eski içe aktarma tahmini; koç kararı değil
    meta.update({
        "universe": prep["universe"],
        "import_scope": payload.get("scope") or meta.get("import_scope") or "full",
        "grade_hint": payload.get("grade_hint") or meta.get("grade_hint"),
        "suspect_count": sum(1 for r in rows_in if r.get("is_suspect")),
        "edited_count": sum(1 for q in prep["q_rows"] if q.manually_edited),
        "rows_edited_at": datetime.now(timezone.utc).isoformat(),
    })
    if payload.get("score_info") is not None:
        meta["score_info"] = payload.get("score_info")

    exam.title = prep["title"]
    exam.exam_date = prep["exam_date"]
    exam.section = prep["section"]
    exam.total_correct = prep["totals"]["correct"]
    exam.total_wrong = prep["totals"]["wrong"]
    exam.total_blank = prep["totals"]["blank"]
    exam.net = prep["net"]
    exam.subject_nets = json.dumps(prep["subject_payload"], ensure_ascii=False)
    if payload.get("note") is not None:
        exam.note = (str(payload.get("note") or "").strip()[:500]) or None
    exam.analysis_meta = json.dumps(meta, ensure_ascii=False)

    db.query(ExamResultQuestion).filter(
        ExamResultQuestion.exam_result_id == exam.id
    ).delete(synchronize_session=False)
    db.flush()
    for q in prep["q_rows"]:
        q.exam_result_id = exam.id
        db.add(q)

    _learn_aliases(db, prep["universe"], rows_in, actor=actor)
    db.commit()
    db.refresh(exam)
    return exam


def rebuild_subject_nets(db: Session, exam: ExamResult, student: User) -> bool:
    """Kayıtlı içe-aktarımın ders kırılımını (subject_nets) soru satırlarından
    GÜNCEL sunum kurallarıyla yeniden kur.

    Sunum birleştirme (okul sınavında sınıf dersi adı — 2026-07-18) yalnız
    yeni kayıtlarda uygulanır; ondan ÖNCE kaydedilen içe-aktarımların kırılımı
    karma kalmıştı (Elif GİS-3 vakası). Toplamlar/net DEĞİŞMEZ — yalnız
    kırılım. Backfill scripti kullanır; değişiklik olduysa True döner
    (commit ÇAĞIRANIN işi).
    """
    if exam.import_source != "pdf_import" or not exam.questions:
        return False
    section = exam.section
    universe = universe_for_section(section)
    try:
        meta = json.loads(exam.analysis_meta) if exam.analysis_meta else {}
    except ValueError:
        meta = {}
    grade_cap = meta.get("grade_hint") or student.grade_level
    school_grade = _school_grade_signal(
        exam.title, meta.get("grade_hint"), student)
    subjects, topics, display_map = _normalization_pool(
        db, universe, student, grade_cap=grade_cap, school_grade=school_grade,
        section=section,
        raw_keys={_subject_key(q.subject_name_raw) for q in exam.questions})
    topic_by_id = {t.id: t for t in topics}
    subj_by_id = {s.id: s for s in subjects}
    penalty = section_penalty(section)
    groups: dict[str, dict] = {}
    for q in sorted(exam.questions, key=lambda x: x.id):
        tp = topic_by_id.get(q.topic_id) if q.topic_id else None
        sid = tp.subject_id if tp is not None else q.subject_id
        matched = sid in subj_by_id
        gname = (subj_by_id[sid].name if matched else None) \
            or ((q.subject_name_raw or "").strip() or "Diğer")
        gname, _sep = _group_label(q.subject_name_raw, gname, display_map)
        # `unmatched` bayrağı kayıt (_prepare_confirm) ile AYNI kural — yoksa
        # yeniden kurulum "müfredata bağlanmadı" rozetini sessizce düşürürdü.
        g = groups.setdefault(gname, {"name": gname, "correct": 0,
                                      "wrong": 0, "blank": 0,
                                      "unmatched": True})
        if matched:
            g["unmatched"] = False
        if q.result == EQ_RESULT_DOGRU:
            g["correct"] += 1
        elif q.result == EQ_RESULT_YANLIS:
            g["wrong"] += 1
        elif q.result == EQ_RESULT_BOS:
            g["blank"] += 1
    # AYT alan ayrımı (exam_subjects) — confirm ile AYNI kural; toplamlar da
    # satırlardan yeniden kurulur ki eski kayıtların "103 boş"u düzelsin
    from app.services.exam_subjects import split_untaken_groups
    kept_groups, _dropped = split_untaken_groups(
        _merge_unmatched_groups(list(groups.values())), section, student.track)
    payload: list[dict] = []
    for g in kept_groups:
        g["net"] = round(g["correct"] - g["wrong"] / penalty, 2)  # ders neti negatif olabilir
        payload.append(g)
    tc = sum(g["correct"] for g in kept_groups)
    tw = sum(g["wrong"] for g in kept_groups)
    tb = sum(g["blank"] for g in kept_groups)
    changed = False
    if (tc, tw, tb) != (exam.total_correct, exam.total_wrong, exam.total_blank) and tc + tw + tb > 0:
        exam.total_correct, exam.total_wrong, exam.total_blank = tc, tw, tb
        exam.net = compute_net(tc, tw, section)
        changed = True
    new_json = json.dumps(payload, ensure_ascii=False)
    if new_json != (exam.subject_nets or ""):
        exam.subject_nets = new_json
        changed = True
    return changed


def build_edit_draft(db: Session, student: User, exam: ExamResult) -> dict:
    """Kayıtlı (PDF'ten aktarılmış) denemeyi önizleme-taslağı biçiminde aç.

    Yeni Gemini OKUMASI yapılmaz (kredi düşmez). Kayıtlı konu eşleşmeleri
    KORUNUR (elle seçim ezilmez ilkesi); eşleşMEMİŞ satırlar güncel taksonomi +
    öğrenen sözlük + kapalı-küme AI (ücretsiz anahtar, best-effort) ile YENİDEN
    denenir — taksonomiye sonradan eklenen konular (örn. AYT Matematik'in
    TYT-tabanlı temel konuları) geriye dönük bağlanabilir.
    """
    if exam.import_source != "pdf_import":
        raise ExamImportError(
            422, "not_imported",
            "Satır düzenleme yalnız PDF'ten aktarılan denemelerde kullanılabilir.")
    section = exam.section
    universe = universe_for_section(section)
    try:
        meta = json.loads(exam.analysis_meta) if exam.analysis_meta else {}
    except ValueError:
        meta = {}
    grade_cap = meta.get("grade_hint") or student.grade_level
    school_grade = _school_grade_signal(
        exam.title, meta.get("grade_hint"), student)
    subjects, topics, display_map = _normalization_pool(
        db, universe, student, grade_cap=grade_cap, school_grade=school_grade,
        section=section,
        raw_keys={_subject_key(q.subject_name_raw) for q in exam.questions})
    topic_by_id = {t.id: t for t in topics}
    subj_by_id = {s.id: s for s in subjects}

    rows: list[dict] = []
    for q in sorted(exam.questions, key=lambda x: x.id):
        rows.append({
            "exam_part": None,
            "subject_raw": q.subject_name_raw,
            "question_no": q.question_no,
            "topic_raw": q.topic_label_raw,
            "topic_id": q.topic_id,
            "correct_answer": q.correct_answer,
            "student_answer": q.student_answer,
            "result": q.result,
            "is_suspect": bool(q.is_suspect),
        })
    if not rows:
        raise ExamImportError(422, "no_rows",
                              "Bu denemede düzenlenecek soru satırı yok.")

    saved_matched = 0
    for r in rows:
        tid = r.get("topic_id")
        if tid is None:
            continue
        tp = topic_by_id.get(tid)
        if tp is None:
            r["topic_id"] = None  # konu artık evren adaylarında yok
            continue
        _assign_topic(r, tp, subj_by_id, source="kayitli")
        saved_matched += 1

    unmatched = [r for r in rows if r.get("topic_id") is None]
    stats = {"alias": 0, "auto": 0, "ai": 0, "none": 0}
    if unmatched:
        try:
            stats = normalize_topics(db, unmatched, universe=universe,
                                     subjects=subjects, topics=topics,
                                     context_rows=rows)
        except Exception as e:  # AI best-effort — düzenleme ekranı bloklanmasın
            logger.warning("exam_import edit-draft yeniden eşleme hatası: %s", e)
            for r in unmatched:
                if r.get("topic_id") is None:
                    r.setdefault("topic_source", "none")

    penalty = section_penalty(section)
    groups: dict[str, dict] = {}
    for r in rows:
        base = r.get("subject_name") or r.get("subject_raw") or "Diğer"
        gname, sep = _group_label(r.get("subject_raw"), base, display_map)
        r["display_subject"] = gname if (display_map or sep) else None
        g = groups.setdefault(gname, {
            "name": gname, "part": None, "questions": 0,
            "correct": 0, "wrong": 0, "blank": 0,
        })
        g["questions"] += 1
        if r["result"] == EQ_RESULT_DOGRU:
            g["correct"] += 1
        elif r["result"] == EQ_RESULT_YANLIS:
            g["wrong"] += 1
        elif r["result"] == EQ_RESULT_BOS:
            g["blank"] += 1
    subjects_out: list[dict] = []
    for g in groups.values():
        g["net"] = round(g["correct"] - g["wrong"] / penalty, 2)  # ders neti negatif olabilir
        g["doc_net"] = None
        subjects_out.append(g)

    topic_choices: list[dict] = []
    seen: set[int] = set()
    for t in topics:
        if t.id in seen:
            continue
        seen.add(t.id)
        sname = next((s.name for s in subjects if s.id == t.subject_id), "?")
        topic_choices.append({"id": t.id, "name": t.name, "subject_name": sname,
                              "grade_level": t.grade_level})

    matched = saved_matched + stats["alias"] + stats["auto"] + stats["ai"]
    checks = [{
        "code": "universe_match",
        "label": "Tür ↔ müfredat uyumu",
        "ok": matched >= max(1, len(rows) // 3),
        "detail": f"{matched}/{len(rows)} soru müfredat konusuna eşlendi",
    }]
    din_check = _din_truncated_check(rows)
    if din_check:
        checks.append(din_check)

    return {
        "title": exam.title,
        "exam_date": exam.exam_date.isoformat(),
        "grade_hint": meta.get("grade_hint"),
        "universe": universe,
        "section": section.value,
        "section_label": EXAM_SECTION_LABELS[section],
        "scope": meta.get("import_scope") or "full",
        "confidence": "high",
        "parts": [{"part": None, "section": section.value,
                   "section_label": EXAM_SECTION_LABELS[section],
                   "question_count": len(rows)}],
        "subjects": subjects_out,
        "rows": [
            {k: v for k, v in r.items() if not k.startswith("_")}
            for r in rows
        ],
        "checks": checks,
        "suspect_count": sum(1 for r in rows if r.get("is_suspect")),
        "match_stats": {"alias": stats["alias"],
                        "auto": stats["auto"] + saved_matched,
                        "ai": stats["ai"], "none": stats["none"]},
        "duplicate_exam_id": None,
        "score_info": meta.get("score_info"),
        "topic_choices": topic_choices,
    }


def _learn_aliases(db: Session, universe: str, rows_in: list[dict], *, actor: User) -> None:
    """Onaylanan eşlemeleri sözlüğe yaz — koç düzeltmesi AI'ı ezer, tersi ezemez."""
    seen: set[tuple[int | None, str]] = set()
    # Sözlük bütün koçlara ortaktır; etiketin TEK karşılığı yoksa öğrenilmez
    # (2026-12-16): (a) koç aynı etiketli soruları farklı konulara dağıttıysa,
    # (b) etiket yalın ünite adıysa ("KADER İNANCI") — bir sorunun alt konusu
    # sonraki bütün karnelere yayılıyordu, (c) ad karnede kesikse.
    targets: dict[tuple[int | None, str], set[int]] = {}
    for r in rows_in:
        if r.get("_final_topic") is not None:
            targets.setdefault(
                (r.get("_home_subject_id"), _label_key(r.get("topic_raw"))), set(),
            ).add(r["_final_topic"].id)
    home_ids = {sid for sid, _ in targets if sid is not None}
    unit_keys = {
        (t.subject_id, _topic_key(t.name)): t.id
        for t in db.query(Topic).filter(
            Topic.subject_id.in_(home_ids), Topic.is_builtin.is_(True),
            Topic.name.like("%(Karma)")).all()
    } if home_ids else {}
    for r in rows_in:
        tp: Topic | None = r.get("_final_topic")
        if tp is None:
            continue
        lkey = _label_key(r.get("topic_raw"))
        if not lkey:
            continue
        tkey = (r.get("_home_subject_id"), lkey)
        if len(targets.get(tkey) or ()) > 1:
            continue
        if unit_keys.get(tkey, tp.id) != tp.id:
            continue
        if lgs_din_topics.is_truncated(r.get("topic_raw")):
            continue
        home_sid = r.get("_home_subject_id")
        k = (home_sid, lkey)
        if k in seen:
            continue
        seen.add(k)
        source = ALIAS_SOURCE_COACH if r.get("manually_edited") else ALIAS_SOURCE_AI
        alias = _alias_lookup(db, universe, home_sid, lkey)
        if alias is None:
            db.add(ExamTopicAlias(
                scope=universe, subject_id=home_sid, label_key=lkey,
                label_raw=(str(r.get("topic_raw") or "").strip()[:200]) or None,
                topic_id=tp.id, source=source, hit_count=1,
                created_by_id=actor.id,
            ))
        elif alias.topic_id != tp.id:
            # farklı hedef: yalnız koç düzeltmesi mevcut kaydı değiştirebilir;
            # koç kaydını AI değiştiremez.
            if source == ALIAS_SOURCE_COACH or alias.source != ALIAS_SOURCE_COACH:
                alias.topic_id = tp.id
                alias.source = source
                alias.created_by_id = actor.id
        else:
            alias.hit_count = (alias.hit_count or 0) + 1

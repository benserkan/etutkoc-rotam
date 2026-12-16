"""Deneme PDF içe aktarma — API v2 şemaları (önizleme taslağı + onay)."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field
from app.routes.api_v2.schemas.period import PeriodFilterMeta


class ImportDraftRow(BaseModel):
    """Önizleme tablosunun bir soru satırı — her alan düzenlenebilir."""
    exam_part: str | None = None          # birleşik belgede oturum: tyt|ayt
    subject_raw: str | None = None
    subject_id: int | None = None
    subject_name: str | None = None
    # okul-müfredat sınavında SUNUM grubu (sınıf dersinin adı — "TDE 21 +
    # TYT Türkçe 9" bölünmesi yerine tek "Türk Dili ve Edebiyatı"); None = yok
    display_subject: str | None = None
    question_no: int | None = None
    topic_raw: str | None = None
    topic_id: int | None = None
    topic_name: str | None = None
    topic_source: str | None = None       # alias|auto|ai|none
    correct_answer: str | None = None
    student_answer: str | None = None
    result: str | None = None             # dogru|yanlis|bos (None → şüpheli)
    is_suspect: bool = False


class ImportDraftSubject(BaseModel):
    name: str
    part: str | None = None               # birleşik belgede oturum: tyt|ayt
    questions: int
    correct: int
    wrong: int
    blank: int
    net: float
    doc_net: float | None = None          # belge kendi neti (çapraz kıyas)


class ImportPart(BaseModel):
    """Birleşik belgede (TG kitapçığı) bir sınav oturumu — koç birini seçip
    kaydeder; ikisini isterse iki ayrı içe aktarma yapar (kredi 1 kez düşer,
    çünkü analiz tek)."""
    part: str | None = None               # tyt|ayt (tek sınavlı belgede None)
    section: str
    section_label: str
    question_count: int


class ImportCheck(BaseModel):
    code: str
    label: str
    ok: bool
    detail: str | None = None


class ImportMatchStats(BaseModel):
    alias: int
    auto: int
    ai: int
    none: int


class SectionChoice(BaseModel):
    value: str
    label: str


class TopicChoice(BaseModel):
    """Önizlemede konu düzeltme seçicisinin adayları (evrenin resmi konuları)."""
    id: int
    name: str
    subject_name: str
    grade_level: int | None = None


class ImportDuplicate(BaseModel):
    """Mükerrer tespiti (exam_duplicate TEK MERKEZ). level: exact → kayıt
    açılmaz (zorlama yok; yol: yerine yaz / listedeki kaydı düzelt);
    likely → uyarı, koç yerine yazar ya da ayrı kaydeder (force)."""
    exam_id: int
    level: str                             # exact | likely
    reason: str                            # same_file|same_answers|near_answers|same_title_date|near_title_date
    reason_label: str
    title: str
    exam_date: str
    similarity: float


class ExamImportDraft(BaseModel):
    """analyze çıktısı — önizleme ekranının tamamı."""
    title: str | None
    exam_date: str | None
    grade_hint: int | None
    universe: str                          # tyt|ayt|lgs|okul
    section: str
    section_label: str
    scope: str                             # full|brans|session
    session: str | None = None             # LGS tek oturum: sozel|sayisal
    confidence: str                        # high|medium|low
    parts: list[ImportPart]                # >1 ise birleşik belge (oturum seçici)
    subjects: list[ImportDraftSubject]
    rows: list[ImportDraftRow]
    checks: list[ImportCheck]
    suspect_count: int
    match_stats: ImportMatchStats
    duplicate_exam_id: int | None          # geriye uyum — duplicate.exam_id ile aynı
    duplicate: ImportDuplicate | None = None
    score_info: dict[str, Any] | None
    topic_choices: list[TopicChoice]       # konu düzeltme seçicisi adayları
    section_choices: list[SectionChoice]   # tür seçici (düşük güvende öne çıkar)
    credits_charged: int
    free_quota_left: int | None = None     # ücretsiz paket hakkı kaldıysa kalan sayı


class ExamImportQuotaResponse(BaseModel):
    """PDF analizi hakkı — ücretsiz pakette tek seferlik sayılı hak."""
    available: bool        # şu an analiz yapılabilir mi (hak/paket açısından)
    free_mode: bool        # ücretsiz paket hakkıyla mı çalışıyor
    quota: int
    used: int
    left: int
    credits_per_import: int


class ConfirmRow(BaseModel):
    """Onay gövdesindeki satır — önizlemede düzeltilmiş hali."""
    subject_raw: str | None = None
    question_no: int | None = None
    topic_raw: str | None = None
    topic_id: int | None = None
    correct_answer: str | None = Field(default=None, max_length=8)
    student_answer: str | None = Field(default=None, max_length=8)
    result: str                            # dogru|yanlis|bos
    is_suspect: bool = False
    manually_edited: bool = False


class ExamImportConfirmBody(BaseModel):
    title: str
    exam_date: str                         # ISO YYYY-MM-DD
    section: str
    scope: str | None = None
    grade_hint: int | None = None
    note: str | None = Field(default=None, max_length=500)
    force: bool = False                    # "likely" mükerrere rağmen AYRI kaydet (exact'te geçersiz)
    replace_exam_id: int | None = None     # mevcut kaydın YERİNE yaz (yeni kayıt açılmaz)
    score_info: dict[str, Any] | None = None
    rows: list[ConfirmRow]


class AnalysisSectionOption(BaseModel):
    value: str
    label: str
    count: int                             # soru-satırlı deneme sayısı
    kind: str = "genel"                    # "genel" | "brans" (2026-10-06)
    section: str | None = None             # gerçek sınav türü


class AnalysisExamMeta(BaseModel):
    id: int
    title: str
    exam_date: str
    net: float


class AnalysisCell(BaseModel):
    """Isı haritası hücresi — bir konunun BİR denemedeki performansı."""
    exam_id: int
    total: int
    correct: int
    wrong: int
    blank: int
    accuracy: float                        # 0..1


class AnalysisTopicRow(BaseModel):
    topic_id: int
    topic_name: str
    subject_name: str
    total: int
    correct: int
    wrong: int
    blank: int
    accuracy: float
    exams_seen: int
    cells: list[AnalysisCell]


class AnalysisOpportunity(BaseModel):
    """Net fırsatı: bu konu kapanırsa deneme başına kazanılabilecek net."""
    topic_id: int
    topic_name: str
    subject_name: str
    total: int
    wrong: int
    blank: int
    accuracy: float
    net_gain_per_exam: float       # 4+ denemede son 3 deneme iki kat ağırlıklı
    recent_total: int | None = None   # son denemelerde bu konudan gelen soru
    recent_lost: int | None = None    # son denemelerde yanlış + boş
    older_total: int | None = None
    older_lost: int | None = None


class AnalysisClosedTopic(BaseModel):
    """Önceki denemelerde kayıp vardı; son denemelerde soru geldi, kayıp yok."""
    topic_id: int
    topic_name: str
    subject_name: str
    recent_total: int
    recent_lost: int
    older_total: int
    older_lost: int


class AnalysisEvidenceQuestion(BaseModel):
    question_id: int
    question_no: int | None = None
    result: str                            # dogru | yanlis | bos
    student_answer: str | None = None
    correct_answer: str | None = None
    label_raw: str | None = None           # karnedeki konu etiketi
    subject_raw: str | None = None


class AnalysisEvidenceExam(BaseModel):
    """Kanıt: bir denemede bu konudan gelen sorular (sorulmadıysa asked=False)."""
    exam_id: int
    title: str
    exam_date: str
    half: str                              # first | last
    asked: bool
    correct: int
    wrong: int
    blank: int
    total: int
    questions: list[AnalysisEvidenceQuestion]


class AnalysisTrendTopic(BaseModel):
    """Unutulan/gelişen konu — ilk yarı ↔ son yarı doğruluk kıyası + kanıtı."""
    topic_id: int
    topic_name: str
    subject_name: str
    first_accuracy: float
    last_accuracy: float
    first_correct: int = 0
    first_total: int = 0
    last_correct: int = 0
    last_total: int = 0
    last_wrong: int = 0
    last_blank: int = 0
    first_exam_count: int = 0
    last_exam_count: int = 0
    evidence_level: str = "zayif"          # zayif | orta | guclu
    latest_exam_date: str | None = None
    latest_correct: int = 0
    latest_total: int = 0
    evidence: list[AnalysisEvidenceExam] = []


class ExamTopicAnalysisResponse(BaseModel):
    section: str | None
    section_label: str | None
    section_options: list[AnalysisSectionOption]
    exams: list[AnalysisExamMeta]
    topics: list[AnalysisTopicRow]         # ısı haritası satırları (soru sayısı DESC)
    opportunities: list[AnalysisOpportunity]
    forgotten: list[AnalysisTrendTopic]
    improved: list[AnalysisTrendTopic]
    closed: list[AnalysisClosedTopic] = []
    recent_exam_count: int = 0             # >0 ise net fırsatı son N denemeye ağırlık verir
    unmatched_questions: int
    analyzed_question_count: int
    # İstenen seride soru-satırlı (karneden okunmuş) deneme yok — başka seriye geçilmedi
    series_missing: bool = False
    # P3: hangi sınıf dönemine göre süzüldü
    period: "PeriodFilterMeta | None" = None


class ExamWrongRow(BaseModel):
    """Seçici köprü: denemenin bir YANLIŞ sorusu (arşiv durumu işaretli)."""
    question_id: int
    question_no: int | None
    subject: str | None
    topic_id: int | None
    topic_name: str | None
    topic_label_raw: str | None
    correct_answer: str | None
    student_answer: str | None
    archived: bool


class ErrorTypeOption(BaseModel):
    value: str
    label: str


class ExamWrongRowsResponse(BaseModel):
    exam_id: int
    title: str
    rows: list[ExamWrongRow]
    error_types: list[ErrorTypeOption]


class WrongBridgeItem(BaseModel):
    question_id: int
    error_type: str | None = None          # bilgi|islem|dikkat|sure|yorum|diger


class WrongBridgeBody(BaseModel):
    """Seçici aktarım gövdesi — items None ise TÜM yanlışlar (geriye uyum)."""
    items: list[WrongBridgeItem] | None = None


class WrongBridgeResult(BaseModel):
    """Deneme → Yanlış Soru Arşivi köprüsü sonucu (Faz 3, idempotent)."""
    created: int
    skipped_existing: int                  # daha önce aktarılmış (mükerrer değil)
    skipped_no_topic: int                  # konusuz satır (önce 'Satırları düzelt')
    total_wrong: int


class ExamImportConfirmResult(BaseModel):
    exam_id: int
    title: str
    exam_date: str
    section: str
    section_label: str
    net: float
    total_correct: int
    total_wrong: int
    total_blank: int
    question_count: int
    matched_topic_count: int               # konuya bağlanan soru (birikime girer)
    wrong_topic_ids: list[int]             # Faz 3 YSA köprüsü için hazır veri


# ---------------------------------------------------------------------------
# Arka plan okuma işi (2026-10-29)
# ---------------------------------------------------------------------------


class AiJobBrief(BaseModel):
    id: int
    kind: str
    status: str                 # queued|running|done|failed|consumed|dismissed
    status_label: str
    stage: str | None = None
    student_id: int | None = None
    student_name: str | None = None
    own_upload: bool = False    # öğrenci kendi karnesini yükledi
    filename: str | None = None
    created_at: str | None = None
    finished_at: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    error_details: dict | None = None
    retryable: bool = False
    credits_charged: int | None = None
    acknowledged: bool = False


class AiJobDetail(BaseModel):
    job: AiJobBrief
    draft: ExamImportDraft | None = None
    # Kitap sihirbazı taraması bittiğinde: BookScanResult / StructureReadResult
    result: dict | None = None


class AiJobListResponse(BaseModel):
    items: list[AiJobBrief]
    active_count: int
    ready_count: int

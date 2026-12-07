"""API v2 — Öğretmen paneli Pydantic şemaları (Dalga 3 Paket 1).

İlk paket okuma sözleşmesi:
  - Dashboard (filo özeti + risk + bekleyen talep + hafta KPI)
  - Öğrenci listesi (search + filter + pagination)
  - Öğrenci detayı (360 paneli)
  - Polling rozeti
  - Öğretmenin kendi özeti

Mutation (program CRUD, request approve/reject, students CRUD) Paket 2-4'te gelir.
Bu dosya yalnız okuma şemalarını içerir.

Referans:
  - app/services/analytics.py (StudentSnapshot)
  - app/services/risk_analysis.py (RiskAssessment, warning levels)
  - app/services/request_service.py (pending_count_for_teacher)
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.routes.api_v2.schemas.period import PeriodFilterMeta
from app.routes.api_v2.schemas.common import TaskVideoRef  # noqa: F401


# =============================================================================
# Ortak tipler
# =============================================================================

# Warning seviyeleri — risk_analysis.py / analytics.py ile birebir
WarningLevelLiteral = Literal["green", "amber", "red"]

# Risk seviyeleri — risk_analysis.py: RiskAssessment.level
RiskLevelLiteral = Literal["ok", "medium", "high", "critical"]


class RiskRow(BaseModel):
    """Risk panosunda tek öğrenci satırı."""
    student_id: int
    full_name: str
    level: RiskLevelLiteral
    reasons: list[str]               # kısa Türkçe açıklamalar (en fazla 3)


class DashboardRequest(BaseModel):
    """Dashboard'da öğrencinin son bekleyen talebi (özet)."""
    id: int
    student_id: int
    student_name: str
    type: Literal["change", "replace", "remove", "question", "add"]
    task_id: int | None
    task_title: str | None
    created_at: datetime


# =============================================================================
# Dashboard
# =============================================================================


class TeacherDashboardResponse(BaseModel):
    """GET /api/v2/teacher/dashboard"""
    student_count: int
    active_student_count: int
    at_risk_count: int                  # medium+ risk
    at_risk_critical: int

    pending_requests_count: int
    open_question_count: int = 0          # görülmemiş soru/not (onay beklemez)

    today_planned: int
    today_completed: int
    week_planned: int
    week_completed: int
    week_completion_rate: float         # 0..1

    # GÖREV-bazlı (görev/test/deneme AYRI; deneme soruları test'e karışmaz)
    gorev_today_total: int = 0
    gorev_today_done: int = 0
    gorev_week_total: int = 0
    gorev_week_done: int = 0
    gorev_week_rate: float = 0.0        # 0..1 görev tamamlama
    test_week_planned: int = 0          # yalnız soru bankası (deneme HARİÇ)
    test_week_completed: int = 0

    fleet_red: int                      # worst_warning_level sayım
    fleet_amber: int
    fleet_green: int

    top_5_at_risk: list[RiskRow]
    recent_requests: list[DashboardRequest]


# =============================================================================
# Öğrenci listesi
# =============================================================================


class TeacherStudentListItem(BaseModel):
    """Liste satırı — filtrelenebilir."""
    id: int
    full_name: str
    email: str
    grade_level: int | None
    is_active: bool
    is_paused: bool = False             # mola modu (takip duraklatıldı — uyarı susar)
    pause_label: str | None = None      # mola gerekçesi ("Koçluğa ara verdi" · "Yaz molası"…)
    is_graduate: bool = False
    last_login_at: datetime | None
    class_group: str | None = None      # şube ("10-A") — süzme + toplu işlem anahtarı

    # Hızlı durum göstergeleri (StudentSnapshot'tan üretilir)
    worst_warning_level: WarningLevelLiteral
    worst_warning_title: str | None = None   # satırın NEDEN kırmızı/sarı olduğu
    worst_warning_detail: str | None = None
    today_planned: int                  # soru (test) hacmi — geriye uyum
    today_completed: int
    today_gorev_total: int = 0          # bugünkü GÖREV sayısı (etkinlik dahil)
    today_gorev_done: int = 0
    week_pct: float                     # 0..1 (TEST hacmi — geriye uyum)
    # Son 7 gün (bugün dahil) GÖREV tamamlama — etkinlik görevleri dahil.
    week_gorev_total: int = 0
    week_gorev_done: int = 0
    # Havuz öğrencisi: dönem durumu (doluysa "Son 7 gün" sütunu dönem yüzdesini gösterir)
    pool: "PoolStatusOut | None" = None
    # KVKK (2026-11-01): öğrencinin verilerinin silineceği an + kaynağı
    # ("request" = silme talebi 30 gün · "retention" = koçluk bittikten 3 ay sonra)
    deletion_scheduled_at: datetime | None = None
    deletion_source: str | None = None
    deletion_request_pending: bool = False   # açık silme talebi var mı (iptal edilebilir)

    has_pending_request: bool
    # risk_analysis seviyesi — özet kutuları + risk filtresi + koç panosundaki
    # "Öğrencilerin durumu" kartıyla AYNI sistem (critical | warning | ok).
    # Pasif öğrencide None. Mola/sessize alınmış → ok.
    risk_level: str | None = None


class StudentListSummary(BaseModel):
    """Liste üstü durum özeti — risk filtresi HARİÇ diğer süzgeçlere uyar
    (kutuya tıklayınca açılan liste = kutudaki sayı)."""
    critical: int = 0          # risk=critical
    warning: int = 0           # risk=medium+high
    ok: int = 0                # risk=ok (mola dahil)
    paused: int = 0            # mola modundaki aktif öğrenci
    inactive: int = 0          # koçluğu sonlandırılmış
    pending_requests: int = 0  # bekleyen görev talebi olan öğrenci


class ClassGroupCount(BaseModel):
    class_group: str | None             # None = şubesiz
    count: int


class TeacherStudentListResponse(BaseModel):
    """GET /api/v2/teacher/students"""
    items: list[TeacherStudentListItem]
    total: int
    page: int
    page_size: int
    has_next: bool
    # Şube seçicisi: durum süzgecine uyan öğrencilerde şubeler + sayılar
    # (şube/sınıf/arama süzgecinden BAĞIMSIZ — seçici daralmasın).
    class_groups: list[ClassGroupCount] = []
    summary: StudentListSummary = StudentListSummary()


class StudentClassGroupBody(BaseModel):
    """POST /teacher/students/class-group — seçili öğrencileri şubeye ata.
    Boş string şubeyi kaldırır."""
    student_ids: list[int]
    class_group: str
    # Şube adındaki sınıf öğrencinin sınıfıyla uyuşmazsa 409 grade_mismatch;
    # koç bilerek karma grup kuruyorsa force=True ile geçer.
    force: bool = False


class StudentClassGroupResult(BaseModel):
    updated_count: int
    class_group: str | None
    skipped_invalid_ids: list[int]


# =============================================================================
# Öğrenci detayı (360 paneli)
# =============================================================================


class StudentBriefProfile(BaseModel):
    id: int
    full_name: str
    email: str
    grade_level: int | None
    is_active: bool
    is_paused: bool = False             # mola modu (takip duraklatıldı — uyarı susar)
    pause_label: str | None = None      # mola gerekçesi
    pause_reason: str | None = None
    paused_at: datetime | None = None
    is_graduate: bool
    class_group: str | None = None
    institution_id: int | None
    teacher_id: int | None
    last_login_at: datetime | None
    created_at: datetime | None
    # Paket 3.5b — öğrenci detay header'ı için zenginleştirme
    # (Jinja student_detail.html:5-75 parite)
    display_grade_label: str | None = None  # "8. sınıf" / "Mezun" / vb.
    track: str | None = None                 # "sayisal" | "ea" | "sozel" | "dil"
    track_label: str | None = None           # "Sayısal" / "Eşit Ağırlık" / vb.
    track_required: bool = False
    track_missing: bool = False
    curriculum_model: str | None = None      # "lgs" | "klasik_lise" | "maarif_lise"
    curriculum_label: str | None = None      # "LGS Müfredatı" / vb.
    exam_target: str | None = None
    exam_label: str | None = None
    exam_date: str | None = None             # "YYYY-MM-DD"
    graduate_mode: str | None = None         # "full_time" | "dershane"
    academic_year_name: str | None = None
    # Havuz modu (2026-10-12): 'gun_gun' (varsayılan) | 'havuz' — başlıktaki
    # "Haftalık Program" düğmesi havuz öğrencisinde havuz editörüne gider.
    program_mode: str = "gun_gun"


class StudentPauseBody(BaseModel):
    """Mola gerekçesi; gövdesiz istek = yaz molası (eski istemci)."""
    reason: str = Field(default="summer_break", pattern="^(break|summer_break|not_started|other_break)$")


class StudentPauseResult(BaseModel):
    """POST /students/{id}/pause | /resume — mola modu (yaz molası) sonucu."""
    student: StudentBriefProfile
    released_tests: int = 0       # mola açılışında serbest kalan ölü rezerv (test)
    released_items: int = 0


class PoolStatusOut(BaseModel):
    """Havuz öğrencisinin dönem durumu (pool_metrics.PoolStatus). Görev bazlı ölçüler havuzda
    %100'e yapışır (yapılmayan kap gece silinir) → yüzeyler havuzda bunu gösterir."""
    period_id: int
    is_open: bool
    status: str
    opened_on: str
    expected_next_on: str | None = None
    closed_on: str | None = None
    total_units: int
    done_units: int
    pct: int                      # dönem tamamlama (birim)
    day_no: int                   # açık dönemde bugün kaçıncı gün
    days_planned: int             # açılış → beklenen seans
    pool_days_7: int              # son 7 gündeki havuz günü (bugün işaretsizse sayılmaz)
    active_days_7: int            # bunların kaçında işaret var
    idle_streak: int              # dünden geriye işaretsiz havuz günü
    last_active: str | None = None


def pool_status_out(st) -> "PoolStatusOut | None":
    if st is None:
        return None
    iso = lambda d: d.isoformat() if d else None  # noqa: E731
    return PoolStatusOut(
        period_id=st.period_id, is_open=st.is_open, status=st.status, opened_on=st.opened_on.isoformat(),
        expected_next_on=iso(st.expected_next_on), closed_on=iso(st.closed_on),
        total_units=st.total_units, done_units=st.done_units, pct=st.pct, day_no=st.day_no,
        days_planned=st.days_planned, pool_days_7=st.pool_days_7, active_days_7=st.active_days_7,
        idle_streak=st.idle_streak, last_active=iso(st.last_active),
    )


class StudentProgramSummary(BaseModel):
    """360 paneli için hızlı plan özeti."""
    today_planned: int
    today_completed: int
    today_pct: float
    week_planned: int
    week_completed: int
    week_pct: float
    consistency_7d: float               # 0..1
    hit_rate_7d: float                  # 0..1
    rate_7d: float = 0.0                # test/gün (7 günlük ortalama hız)
    # Görev-bazlı (etkinlik/"Diğer" dahil) — Durum Özeti "X/Y görev" + manşet %
    today_tasks_total: int = 0
    today_tasks_done: int = 0
    today_task_pct: float = 0.0         # 0..1 (görev tamamlama, etkinlik dahil)
    week_tasks_total: int = 0
    week_tasks_done: int = 0
    week_task_pct: float = 0.0
    # Havuz öğrencisi: dönem durumu (doluysa "Son 7 gün görev" yerine bu gösterilir)
    pool: PoolStatusOut | None = None


class GorevSubjectItem(BaseModel):
    """Ders bazında TEST görevleri (denemeler ayrı listede)."""
    subject_name: str
    gorev_total: int
    gorev_done: int
    pct: int                 # görev tamamlama %
    test_planned: int        # o derste planlanan test (soru) hacmi
    test_completed: int


class GorevDenemeItem(BaseModel):
    """Tek deneme/tam-deneme görevi (ayrı başlık)."""
    title: str
    subject: str | None = None
    category: str            # "deneme" | "tam_deneme"
    planned: int             # soru sayısı
    completed: int
    done: bool


class GorevBreakdown(BaseModel):
    """Görev/test/deneme ayrımlı özet — gorev_stats çekirdeğinden.

    Manşet = görev (etkinlik dahil). Test hacmi DENEME'den AYRI. Çıktılarda
    "X görev (%Z) · A test · B deneme" deseni; "224/365 test" karışıklığı yok.
    """
    gorev_total: int
    gorev_done: int
    gorev_pct: int           # 0..100
    test_planned: int        # soru bankası test hacmi (deneme HARİÇ)
    test_completed: int
    deneme_planned: int      # branş + tam deneme soru hacmi (AYRI)
    deneme_completed: int
    deneme_count: int        # deneme görev adedi (branş + tam)
    deneme_done: int
    etkinlik_count: int      # video/özet/tekrar görev adedi
    etkinlik_done: int
    subjects: list[GorevSubjectItem] = []
    denemeler: list[GorevDenemeItem] = []


class StudentActivePhase(BaseModel):
    """Öğrencinin academic_year'ında bugüne denk gelen aktif dönem.

    Jinja student_detail.html:59-73 parite — winter_break/summer_camp/exam_prep
    için renkli rozet.
    """
    kind: str                           # "regular" | "winter_break" | "summer_camp" | "exam_prep"
    kind_label: str
    kind_badge: str                     # Jinja'daki kısa görsel rozet metni
    name: str                           # öğretmen tarafından adlandırılmış faz
    start_date: str                     # "YYYY-MM-DD"
    end_date: str


class WarningEvidence(BaseModel):
    """Uyarının kanıt satırı: 'Verilen görev' → '21 görev · 7 gün'."""
    label: str
    value: str


class WarningItem(BaseModel):
    """Durum özeti uyarısı — yapısal + kanıt sayfasına link."""
    level: str                          # red | amber | green
    code: str
    title: str
    detail: str
    link: str                           # /teacher/students/{id}/<sayfa>
    link_label: str                     # "Haftalık planı incele" vb.
    evidence: list[WarningEvidence] = []


class TeacherStudentDetailResponse(BaseModel):
    """GET /api/v2/teacher/students/{id}"""
    student: StudentBriefProfile
    program_summary: StudentProgramSummary
    worst_warning_level: WarningLevelLiteral
    warnings: list[str]                 # (geriye uyum) detail/title metinleri
    warning_items: list[WarningItem] = []   # yapısal + linkli durum özeti (ana kartlar)
    extra_items: list[WarningItem] = []     # ek sinyaller (bastırılan belirtiler + bilgi)
    good_items: list[WarningItem] = []      # iyi gidenler
    headline: str = ""                      # tek cümle durum özeti
    pending_request_count: int          # bu öğrencinin bekleyen talepleri
    # Paket 3.5b — header için aktif dönem rozeti
    active_phase: StudentActivePhase | None = None
    # Paket 3.5b — anchor edit kartı için
    week_anchor: str | None = None      # "YYYY-MM-DD" | None
    anchor_is_manual: bool = False
    # Aktif (explicit) program varsa anchor fallback atıl → UI kartı gizler.
    has_active_program: bool = False
    # Görev/test/deneme ayrımlı özet (gorev_stats) — bugün + bu hafta
    gorev_today: GorevBreakdown | None = None
    gorev_week: GorevBreakdown | None = None


class SetWeekAnchorBody(BaseModel):
    """POST /api/v2/teacher/students/{id}/set-week-anchor"""
    # "clear" stringi gönderilirse manuel anchor silinir; ISO date stringi
    # gönderilirse program_anchor_date set edilir.
    anchor: str


# =============================================================================
# Polling badge + öğretmenin kendi özeti
# =============================================================================


class TeacherBadgesResponse(BaseModel):
    """GET /api/v2/teacher/badges — 60s polling.

    Rozetler 'işleyince azalır' (alarm körlüğü önleme):
      - at_risk_count: aktif (ERTELENMEMİŞ) uyarısı olan öğrenci sayısı →
        Gördüm/Ertele yapınca düşer.
      - pending_request_count: bekleyen öğrenci talebi → cevaplayınca düşer.
      - support_answered_count: süper adminin cevapladığı, koçu bekleyen destek
        talebi → koç yanıtlayınca/çözülünce düşer.
      - support_inbox_pending: kurum yöneticisinin koça ilettiği, koçun henüz
        cevaplamadığı talep (riskli öğrenci vb.) → cevaplayınca/çözünce düşer.
    """
    pending_request_count: int
    at_risk_count: int
    support_answered_count: int = 0
    support_inbox_pending: int = 0
    # 2026-10-16: test sayısı yazılmış ama konuya/kaynağa bağlanmamış görev sayısı
    unlinked_test_tasks: int = 0
    checked_at: datetime


class TeacherMeResponse(BaseModel):
    """GET /api/v2/teacher/me — hızlı kimlik + öğrenci sayısı kestirme."""
    id: int
    full_name: str
    email: str
    institution_id: int | None
    plan: str | None
    student_count: int
    active_student_count: int


# =============================================================================
# Paket 2 — Program CRUD (öğretmen perspektifi)
# =============================================================================

TaskTypeLiteral = Literal["test", "video", "ozet", "tekrar", "other"]
TaskStatusLiteral = Literal["pending", "partial", "completed", "cancelled"]


class TeacherTaskItem(BaseModel):
    """Öğretmen perspektifi — kalem detayı + rezerv/tamam exposure'ı.
    Kitapsız deneme kaleminde book_id/section_id None; book_name = deneme adı."""
    id: int
    book_id: int | None = None
    book_name: str
    book_type: str | None = None     # BookType.value — birim (test/deneme/soru) için
    subject_id: int | None
    subject_name: str | None
    section_id: int | None = None
    section_label: str | None
    topic_name: str | None
    # Kaynaksız konu kalemi (kitap yok, müfredat konusu var) — TEST birimidir,
    # deneme değil (2026-10-16: arayüz kitapsız her kalemi deneme sanıyordu).
    topic_id: int | None = None
    curriculum_topic_id: int | None = None  # kitaplı: bölüm konusu · kaynaksız: kalem konusu
    planned_count: int
    completed_count: int
    # Section'daki anlık rezerv/tamam durumu (öğretmen kapasiteyi anında görsün)
    section_total_tests: int
    section_reserved_count: int
    section_completed_count: int
    section_remaining: int
    # Sonuç (opsiyonel) — koç hem görüntüler hem düzenler.
    correct_count: int | None = None
    wrong_count: int | None = None
    blank_count: int | None = None
    # Deneme kalemi (D1): 'brans'|'genel' + sınav türü + deneme başına soru.
    exam_kind: str | None = None
    exam_section: str | None = None
    question_count: int | None = None
    # Birim (2026-10-22): test | soru | sayfa + sayfa aralığı (kaynaksız konulu kalem).
    unit: str = "test"
    page_from: int | None = None
    page_to: int | None = None
    # D2: süre · net · sonuç bekliyor
    duration_minutes: int | None = None
    net: float | None = None
    result_pending: bool = False
    # Toplu sonuç: sonucu başka satırda (o satırın id'si) · bu satır kaç denemeyi kapsıyor
    combined_into_id: int | None = None
    combined_count: int | None = None
    # Birleşik branş denemesi grubu ("TYT Fen Bilimleri") — tek derse bağlı değil, kendi grubu
    exam_group: str | None = None


class TeacherTask(BaseModel):
    """Öğretmen perspektifi — bir görev tam görünüm."""
    id: int
    student_id: int
    date: str                       # "YYYY-MM-DD"
    type: TaskTypeLiteral
    status: TaskStatusLiteral
    title: str
    scheduled_hour: str | None      # "HH:00" veya None
    period: str | None = None       # "morning"|"noon"|"evening"|None (M6)
    order: int
    is_draft: bool
    notes: str | None
    # Etkin bağlantı: kolon > notes içindeki URL (task_links.effective_link_url).
    # Video görevinde "Videoyu izle" düğmesi bundan beslenir.
    link_url: str | None = None
    # Video Sepeti'nden konan videolar (çoklu link). Boşsa link_url tek bağlantıdır.
    videos: list["TaskVideoRef"] = []
    items: list[TeacherTaskItem]
    planned_count: int              # sum(items.planned_count)
    completed_count: int            # sum(items.completed_count)
    pct: float                      # 0..1
    solved_count: int | None = None  # kalemsiz (etkinlik) görevde öğrencinin girdiği çözülen soru
    has_pending_request: bool
    # Serbest iş bloğu bağı (Katman 3) — görev bir bloğa aitse blok adı + birim.
    work_block_id: int | None = None
    work_block_title: str | None = None
    work_block_unit: str | None = None
    # Etkinlik görevinin müfredat konusu (2026-10-22)
    activity_topic_id: int | None = None
    activity_topic_name: str | None = None
    # Bloğu silinmiş görev → DENEME değil 'Diğer' olarak gösterilir.
    block_detached: bool = False


class TeacherWeekNote(BaseModel):
    id: int
    body: str
    order: int
    is_done: bool


class TeacherStudentDayResponse(BaseModel):
    """GET /api/v2/teacher/students/{id}/day"""
    student_id: int
    date: str
    is_today: bool
    is_future: bool
    is_past: bool
    prev_date: str
    next_date: str
    tasks: list[TeacherTask]
    today_planned: int
    today_completed: int
    today_pct: float
    # Görev/test/deneme ayrımlı özet (gorev_stats) — manşet GÖREV-bazlı
    gorev: GorevBreakdown | None = None
    # Öğrencinin o güne dair serbest düşünce notu (salt-okuma; öğrenci yazar)
    day_note: str = ""


class TeacherDaySubjectSummary(BaseModel):
    """Bir günün ders bazında özet rozeti — UI'da renk şeridi için."""
    subject_id: int
    subject_name: str
    task_count: int
    tests: int                       # type=test sayısı
    denemeler: int                   # type in {brans_denemesi, genel_deneme}
    is_group: bool = False           # birleşik branş denemesi grubu (TYT Fen Bilimleri) — ders değil


class TeacherSuggestionInline(BaseModel):
    """Haftalık plan içinde inline öneri — student_insights ile aynı kontrat."""
    book_id: int
    book_name: str
    book_type: str
    section_id: int
    section_label: str
    subject_id: int
    subject_name: str
    topic_name: str | None
    planned_count: int
    remaining: int
    confidence: float
    confidence_label: str
    score: float
    reasons: list[str]


class TeacherActivePhase(BaseModel):
    """Aktif akademik faz — kapasite çarpanı UI'da gösterilir."""
    kind: str                        # regular|winter_break|summer_camp|exam_prep
    kind_label: str
    kind_badge: str
    capacity_multiplier: float
    is_no_school: bool


class TeacherStudentWeekDay(BaseModel):
    date: str
    dow_label: str
    is_today: bool
    is_future: bool
    is_past: bool
    tasks_count: int           # GÖREV sayısı (etkinlik dahil)
    planned: int               # soru hacmi (test+deneme karışık — geriye uyum)
    completed: int
    pct: float                 # görev tamamlama % (0..1)
    # Görev/test/deneme ayrımı — "122 test" (deneme soruları test sayılıyordu) yerine:
    test_planned: int = 0      # soru bankası test hacmi (deneme HARİÇ)
    test_completed: int = 0
    question_completed: int = 0  # çözülen SORU (kalemsiz görev + soru birimli kalem; test değil)
    deneme_planned: int = 0    # branş+tam deneme (AYRI; soru/deneme adedi)
    deneme_completed: int = 0
    deneme_count: int = 0      # deneme görev adedi
    etkinlik_count: int = 0    # video/özet/tekrar görev adedi
    tasks: list[TeacherTask]
    # Paket 3.5a — Jinja parity zenginleştirmesi (geriye uyumlu, varsayılan None/empty)
    draft_count: int = 0
    subject_summary: list[TeacherDaySubjectSummary] = []
    suggestions: list[TeacherSuggestionInline] = []


class TeacherStudentWeekResponse(BaseModel):
    """GET /api/v2/teacher/students/{id}/week"""
    student_id: int
    start_date: str
    end_date: str
    prev_start: str
    next_start: str
    week_start_anchor: str           # _student_week_start çıktısı
    days: list[TeacherStudentWeekDay]
    total_planned: int
    total_completed: int
    total_pct: float
    notes: list[TeacherWeekNote]
    # Paket 3.5a — Jinja parity zenginleştirmesi (geriye uyumlu)
    week_anchor: str | None = None
    anchor_is_manual: bool = False
    week_draft_total: int = 0
    maturity_value: float = 0.0
    # Öneri isabeti (gece ölçümü): koçun verdiği bölümün ekrandaki önerilerde olma oranı
    rec_hit_rate: float | None = None
    rec_hit_items: int | None = None
    maturity_label: str = ""
    weeks_observed: int = 0
    days_observed: int = 0
    active_phase: TeacherActivePhase | None = None
    track_required: bool = False
    track_missing: bool = False
    track_label: str | None = None
    # WP2 — Program-aware response (Frontend bunlara göre üst başlık + dropdown)
    active_program_id: int | None = None        # bugünü içeren aktif program
    current_program_id: int | None = None       # gösterilen pencere bir program mı (görünür blok)
    current_program_label: str | None = None    # "Yeni Hafta · 30 May–5 Haz"
    current_program_name: str | None = None     # koç verdiyse özel ad
    current_program_day_count: int | None = None
    programs: list["WeeklyProgramItem"] = []    # dropdown için tüm programlar (en yeni→en eski)
    unlinked_task_count: int = 0                # mavi banner için
    unlinked_earliest: str | None = None
    unlinked_latest: str | None = None


# =============================================================================
# Paket 3.5a — Haftalık plan ek şemaları
# =============================================================================


class WeekNoteAddBody(BaseModel):
    week_start: str                   # ISO YYYY-MM-DD
    body: str                         # >= 1 karakter (server trim eder)


class WeekNoteToggleResult(BaseModel):
    id: int
    is_done: bool


class PublishDayBody(BaseModel):
    task_date: str                    # ISO


class PublishWeekBody(BaseModel):
    week_start: str                   # ISO (eski parametre — geriye uyum)
    program_id: int | None = None     # WP2 — varsa program tarih aralığı kullanılır


class PublishResult(BaseModel):
    published_count: int
    week_draft_total: int             # sonra kalan taslak (UI banner için)


class TasksReorderBody(BaseModel):
    task_date: str                    # ISO
    task_ids: list[int]               # yeni sıra


class TasksReorderResult(BaseModel):
    reordered_count: int


class NotifyParentsBody(BaseModel):
    week_start: str                   # ISO (eski parametre — geriye uyum)
    program_id: int | None = None     # WP2 — varsa program tarih aralığı kullanılır


class NotifyParentsResult(BaseModel):
    fired: int
    skipped_recent: int
    no_tasks: bool
    message: str                      # insancıl özet


# ---- Veliye duyur ÖNİZLEME (gönderim öncesi "ne gidecek") ----


class ParentProgramPreviewItem(BaseModel):
    book: str                         # kitap adı
    section: str                      # konu/bölüm
    planned: int                      # atanan TEST sayısı
    completed: int


class ParentProgramPreviewGroup(BaseModel):
    """Ders bazlı grup — başlık + konu kalemleri (mailde ders gruplaması)."""
    subject: str
    items: list[ParentProgramPreviewItem]
    total_planned: int


class ParentProgramPreviewActivity(BaseModel):
    """Kalemsiz etkinlik (Diğer/Video/Özet/Tekrar) — sayı yok."""
    title: str
    type: str


class ParentProgramPreviewDeneme(BaseModel):
    """Deneme görevi (AYRI — test'e karışmaz)."""
    title: str
    planned: int
    completed: int
    is_tam: bool = False              # True → birim "soru"; False → "deneme"


class ParentProgramPreviewDay(BaseModel):
    day_iso: str
    day_name: str                     # Pzt/Sal/...
    day_label: str                    # "31 May"
    has_tasks: bool
    subject_groups: list[ParentProgramPreviewGroup]
    denemeler: list[ParentProgramPreviewDeneme] = []
    activities: list[ParentProgramPreviewActivity]
    total_planned: int                # gün toplam TEST (yalnız soru bankası)
    # GÖREV-bazlı (her madde 1 görev; deneme/test AYRI)
    gorev_total: int = 0
    test_planned: int = 0
    deneme_count: int = 0


class ParentProgramPreviewExam(BaseModel):
    """Son 90 gün denemesi (bilgi amaçlı, veli mailindeki tabloyla aynı)."""
    title: str
    date_iso: str | None = None
    net: float | None = None
    correct: int = 0
    wrong: int = 0
    blank: int = 0
    section: str | None = None


class ParentProgramPreviewRecipient(BaseModel):
    name: str
    email: bool = True
    whatsapp: bool = False
    recently_notified: bool = False   # son 24s içinde aynı program duyurulmuş mu


class ParentProgramPreviewResponse(BaseModel):
    student_id: int
    student_name: str
    week_start: str
    week_end: str
    total_tasks: int                  # yayınlanmış (taslak hariç) görev sayısı
    daily_breakdown: list[ParentProgramPreviewDay]
    recent_exams: list[ParentProgramPreviewExam]
    recipients: list[ParentProgramPreviewRecipient]
    has_recipients: bool


# ---- Sidebar (3 seviyeli) ----


class SidebarSection(BaseModel):
    id: int
    label: str
    topic_name: str | None
    total: int
    completed: int
    reserved: int
    remaining: int
    # Bu üniteye verilen en son görevin tarihi (YYYY-MM-DD) — yoksa None.
    last_task_date: str | None = None


class SidebarBook(BaseModel):
    id: int
    name: str
    type: str                         # book.type.value (test/deneme türü için unit_word)
    total: int                        # sum(sections.test_count)
    completed: int
    reserved: int
    remaining: int
    sections: list[SidebarSection]
    # "Kaldığı yer" (2026-10-08): kitapta EN SON görev verilen ünite (tarih,
    # eşitlikte en yeni görev). Kitap sırası sık atlandığı için sıradan değil
    # son görevden çıkarılır. Hiç görev yoksa None.
    last_section_id: int | None = None
    last_section_label: str | None = None
    last_task_date: str | None = None


class SidebarSubjectSummary(BaseModel):
    total: int
    completed: int
    reserved: int
    remaining: int
    books_count: int


class SidebarSubject(BaseModel):
    id: int
    name: str
    summary: SidebarSubjectSummary
    books: list[SidebarBook]


class SidebarResponse(BaseModel):
    subjects: list[SidebarSubject]
    focused_subject_id: int | None    # form'dan ders seçilince filtrelenmiş bool
    grand_total: int
    grand_completed: int
    grand_reserved: int
    grand_remaining: int


# ---- Cascade form yardımcıları ----


class BookOption(BaseModel):
    id: int
    name: str


class BookOptionsResponse(BaseModel):
    items: list[BookOption]
    subject_id: int | None


class SubjectBrief(BaseModel):
    """Görev formu Video/Özet/Tekrar/Diğer dropdown'ı için — kitap atanma
    şartı olmadan öğrencinin müfredat havuzundaki tüm dersler."""
    id: int
    name: str


class SubjectListResponse(BaseModel):
    items: list[SubjectBrief]


class SectionOption(BaseModel):
    id: int
    label: str
    topic_name: str | None
    remaining: int
    total: int


class SectionOptionsResponse(BaseModel):
    items: list[SectionOption]
    is_deneme: bool


class SectionStatsResponse(BaseModel):
    section_id: int
    section_label: str
    book_name: str
    topic_name: str | None
    total: int
    completed: int
    reserved: int
    remaining: int


# ---- FSRS Tekrar önerisi chip'leri ----


class ReviewStruggleChip(BaseModel):
    card_id: int
    topic_name: str
    state: str                        # "relearning" | "review" | "new" | ...
    lapse_count: int
    score: int                        # 0..100
    reasons: list[str]


class ReviewStruggleResponse(BaseModel):
    items: list[ReviewStruggleChip]
    target_date: str
    subject_id: int


# ----------------------- Serbest iş bloğu (Katman 3) -----------------------


class WorkBlockItem(BaseModel):
    """GET /students/{id}/work-blocks satırı — hesaplanan dağıtılan/kalan dahil."""
    id: int
    title: str
    subject_id: int | None = None
    subject_name: str | None = None
    total_count: int
    unit: str                         # test | soru | deneme
    note: str | None = None
    status: str                       # active | done | archived
    distributed: int                  # bloğa bağlı görevlerin planlanan toplamı
    completed: int                    # bloğa bağlı görevlerde çözülen toplam
    remaining: int                    # max(0, total - distributed)
    task_count: int                   # bloğa bağlı görev sayısı
    created_at: datetime
    archived_at: datetime | None = None


class WorkBlockListResponse(BaseModel):
    """GET /api/v2/teacher/students/{id}/work-blocks"""
    items: list[WorkBlockItem]


class WorkBlockCreateBody(BaseModel):
    """POST /api/v2/teacher/students/{id}/work-blocks"""
    title: str
    total_count: int                  # ≥1
    unit: str = "test"                # test | soru | deneme
    subject_id: int | None = None
    note: str | None = None


class WorkBlockUpdateBody(BaseModel):
    """POST /api/v2/teacher/work-blocks/{id} — None geçilen alan değişmez."""
    title: str | None = None
    total_count: int | None = None
    unit: str | None = None
    subject_id: int | None = None
    note: str | None = None
    status: str | None = None         # active | done | archived


# ----------------------- Mutation bodyleri -----------------------


class TaskItemBody(BaseModel):
    """POST /tasks ve POST /tasks/{id}/items için kalem.

    Üç kalem tipi:
      · kitaplı        → book_id + section_id (rezerv/kapasite işler)
      · kitapsız deneme → book_id None + label (tam deneme adı)
      · KAYNAKSIZ KONU  → book_id None + topic_id (2026-09-07): koç kitap
        seçmeden müfredattan konu verir. Rezerv/kapasite atlanır ama konu bağı
        sayesinde görev müfredat takibine ve konu performansına GİRER.
    """
    book_id: int | None = None
    section_id: int | None = None
    topic_id: int | None = None      # kaynaksız kalemde müfredat konusu
    label: str | None = None         # kitapsız deneme kaleminde deneme adı
    planned_count: int               # ≥1 — service ek olarak kontrol eder
    # Kayıtlı kapasite dolsa bile atamaya izin ver (2026-09-07). Kitabın test
    # sayısı gerçeği her zaman yansıtmaz; envanter koçun programını
    # engellememeli. Varsayılan False → eski davranış (422) korunur.
    allow_over_capacity: bool = False
    # DENEME KALEMİ (D1, 2026-10-20) — dolu ise 1 kalem = 1 deneme (planned_count=1).
    # Genelde /deneme-tasks ucu doldurur; ayrıntı: app.services.deneme_service.
    exam_kind: Literal["brans", "genel"] | None = None
    exam_section: str | None = None
    subject_id: int | None = None        # kitapsız branş denemesinin dersi
    question_count: int | None = None    # deneme başına soru (öğrenci esnek değiştirir)
    # BİRİM (2026-10-22) — yalnız KAYNAKSIZ KONULU kalemde (book_id None + topic_id):
    # test (varsayılan) | soru | sayfa. Sayfada page_from/page_to verilirse planned_count
    # aralıktan hesaplanır (to − from + 1).
    unit: Literal["test", "soru", "sayfa"] | None = None
    page_from: int | None = None
    page_to: int | None = None


class TaskCreateBody(BaseModel):
    """POST /api/v2/teacher/students/{student_id}/tasks

    `is_draft=None` (default): smart varsayılan — gelecek tarihler taslak, bugün/geçmiş canlı.
    `is_draft=True/False`: açık değer, smart varsayılan'ı override eder.
    """
    date: str                        # "YYYY-MM-DD"
    type: TaskTypeLiteral = "test"
    title: str
    scheduled_hour: int | None = None  # 0..23
    period: str | None = None          # "morning"|"noon"|"evening"|None (M6)
    is_draft: bool | None = None
    notes: str | None = None
    # Video/etkinlik bağlantısı (2026-09-16). Verilmezse notes içindeki ilk
    # http(s) URL alınır (eski istemci sözleşmesi — URL notes'a gömülüydü).
    link_url: str | None = None
    items: list[TaskItemBody]        # ≥1
    # Opsiyonel serbest iş bloğu bağı (Katman 3) — verilirse görev bu bloğa
    # sayılır (blok "dağıtılan" = bağlı görevlerin planlananı).
    work_block_id: int | None = None
    # Etkinlik görevinin müfredat konusu (2026-10-22): video/özet/tekrar/diğer görevi bu
    # konuya bağlanır; tamamlanınca konu "çalışıldı" (test sayısına girmez).
    topic_id: int | None = None


class BoardSourceItem(BaseModel):
    book_id: int
    book_name: str
    section_id: int
    section_label: str
    total: int
    remaining: int
    full: bool
    #: O bölümde çözülmüş test — "devam ettiğimiz kaynak" işareti (2026-09-09).
    completed: int = 0
    #: Sistemin önerdiği kaynak; panel bunu "devam" rozetiyle üste koyar.
    recommended: bool = False


class BoardTopicItem(BaseModel):
    """Müfredat panelindeki bir konu kartı — kapatma kararının tüm girdileri."""
    topic_id: int
    name: str
    order: int
    unit_name: str | None = None
    status: str                    # kapali|devam|planlandi|baslanmadi|kaynak_yok
    closed: bool = False
    closed_at: str | None = None
    tests_solved: int = 0
    correct: int = 0
    wrong: int = 0
    accuracy_pct: int | None = None      # D/Y girilmemişse None — uydurulmaz
    last_solved_at: str | None = None
    sourceless_completed: int = 0
    remaining: int = 0
    exam_wrong: int = 0
    open_wrongs: int = 0
    readiness: str = "none"              # ready | caution | none
    readiness_note: str = ""
    sources: list[BoardSourceItem] = []


class BoardUnmappedSectionItem(BaseModel):
    """Müfredata bağlı olmayan bölüm — sayıma girmez, koç eşleştirmeli."""
    section_id: int
    label: str
    test_count: int
    book_id: int
    book_name: str


class BoardSubjectItem(BaseModel):
    subject_id: int
    name: str
    total_topics: int
    closed_topics: int
    coverage_pct: int
    topics: list[BoardTopicItem] = []
    unmapped_sections: list[BoardUnmappedSectionItem] = []


class BoardSubjectOptionItem(BaseModel):
    """Ders seçici — filtre ne olursa olsun TÜM uygulanabilir dersler."""
    subject_id: int
    name: str
    has_source: bool


class TopicBoardResponse(BaseModel):
    subjects: list[BoardSubjectItem] = []
    subject_options: list[BoardSubjectOptionItem] = []


class PickerSourceItem(BaseModel):
    """Konunun altındaki bir kaynak (kitap bölümü)."""
    book_id: int
    book_name: str
    section_id: int
    section_label: str
    total: int
    remaining: int
    full: bool           # kapasite doldu — gizlenmez, işaretlenir (P1)


class PickerTopicItem(BaseModel):
    topic_id: int
    topic_name: str
    subject_id: int
    subject_name: str
    status: str
    badge: str | None = None      # sıradaki | zayıf | son çalışılan | kapalı
    quantity: int                 # koçun bu derste tipik verdiği sayı (P3)
    quantity_reason: str
    sources: list[PickerSourceItem] = []
    theme_name: str | None = None
    grade_level: int | None = None
    match: str | None = None      # arama: tam | kısmi | tema
    # topic | outside (atanmış kitabın başka müfredattaki konusu) | unmapped
    # (konusu bağlanmamış bölüm; topic_id = −section_id, yalnız kitaptan verilir)
    kind: str = "topic"


class PickerGroupItem(BaseModel):
    key: str
    label: str
    items: list[PickerTopicItem] = []


class TaskPickerResponse(BaseModel):
    """Görev ekleme kutusunun içeriği — konu ekseninde, kaynaklar altta."""
    groups: list[PickerGroupItem] = []


class TaskQuantityResponse(BaseModel):
    """Koçun bu derste tipik verdiği test sayısı (öğrenilmiş öntanımlı)."""
    quantity: int
    source: str          # student | coach | default
    sample_size: int
    reason: str          # "bu derste genelde 3" — koça gerekçe gösterilir


class TopicCloseBody(BaseModel):
    """POST /teacher/students/{id}/topics/{topic_id}/close"""
    note: str | None = None


class CurriculumTopicItem(BaseModel):
    topic_id: int
    name: str
    order: int
    has_resource: bool
    test_total: int
    completed: int
    reserved: int
    status: str                      # kaynak_yok|baslanmadi|planlandi|devam|tamamlandi
    pct: int
    unit_name: str | None = None     # ait olduğu tema/ünite (Maarif) — UI gruplama
    grade_level: int | None = None   # konunun sınıfı — UI sınıf başlığı
    in_focus: bool = True             # ilerleme/projeksiyona giren konu (odak sınıf; TYT/AYT dersinde tüm konular)
    # Koç "bu konu bitti" dedi mi (2026-09-07). Müfredat tamamlanmasının
    # kaynağı kitabın sayacı DEĞİL koçun kararıdır.
    closed: bool = False
    closed_at: str | None = None
    # Kaynaksız (kitapsız ama konuya bağlı) görevlerden çözülen test sayısı
    sourceless_completed: int = 0
    # HAVUZ (2026-10-14): açık dönemde bu konudan bekleyen birim · seansta işaretlenen kaynaksız birim
    pool_remaining: int = 0
    pool_marked: int = 0
    # Deneme çapraz doğrulaması (self-study Faz 3): işlenmiş görünen konuda
    # son denemeler düşük doğruluk gösteriyorsa True + detaylar
    exam_mismatch: bool = False
    exam_accuracy_pct: int | None = None   # cevaplananlarda doğruluk % (boş hariç)
    exam_answered: int | None = None       # son 90g cevaplanmış soru sayısı
    exam_manual_heavy: bool = False        # işlenmişin çoğu elle/bağımsız girişten
    # Kaynak kırılımı: tamamlanma kuralı (tek kaynak %98 · çok kaynak biri tam +
    # ikincisi %90) hangi kitaptan geliyor
    sources: list["CurriculumTopicSource"] = []


class CurriculumTopicSource(BaseModel):
    book_name: str
    completed: int
    total: int


class CurriculumSubjectItem(BaseModel):
    subject_id: int
    name: str
    order: int
    total_topics: int
    started_topics: int
    completed_topics: int
    no_resource_topics: int
    coverage_pct: int
    last_topic_name: str | None = None
    next_topic_name: str | None = None
    topics: list[CurriculumTopicItem] = []
    pool_remaining: int = 0
    # Odak sınıf (2026-10-14): yukarıdaki sayımlar içinde bulunulan sınıfın; önceki sınıflar ayrı
    prior_total_topics: int = 0
    prior_started_topics: int = 0
    prior_completed_topics: int = 0


class CurriculumGradeItem(BaseModel):
    grade: int | None = None
    total_topics: int
    started_topics: int
    completed_topics: int
    coverage_pct: int
    is_focus: bool = False


class CurriculumExtraItem(BaseModel):
    section_id: int
    label: str
    book_name: str
    subject_name: str | None = None
    test_total: int
    completed: int


class CurriculumProjectionItem(BaseModel):
    has_exam: bool
    days_to_exam: int | None = None
    remaining_topics: int
    pace_per_week: float
    projected_coverage_pct: int
    verdict: str                     # yetisir|risk|yetismez|sinav_yok|veri_yok
    target_kind: str = "sinav"       # okul_yili_sonu | sinav
    target_date: str | None = None
    target_label: str | None = None


class CurriculumPoolUnlinkedItem(BaseModel):
    item_id: int
    subject_name: str
    title: str
    quantity: int
    done: int


class CurriculumProgressResponse(BaseModel):
    curriculum_model: str | None = None
    grade_level: int | None = None
    overall_total_topics: int
    overall_started_topics: int
    overall_coverage_pct: int
    subjects: list[CurriculumSubjectItem]
    extras: list[CurriculumExtraItem]
    projection: CurriculumProjectionItem | None = None
    program_mode: str = "gun_gun"
    pool_period_id: int | None = None
    pool_unlinked: list[CurriculumPoolUnlinkedItem] = []
    # Odak sınıf: overall_* bu sınıfın konuları; None → kümülatif (12/mezun)
    focus_grade: int | None = None
    cumulative_total_topics: int = 0
    cumulative_started_topics: int = 0
    cumulative_coverage_pct: int = 0
    grades: list[CurriculumGradeItem] = []


# Faz 2 — sıradaki üniteler (atanabilir)
class NextUnitSectionItem(BaseModel):
    book_id: int
    section_id: int
    book_name: str
    section_label: str
    test_total: int
    completed: int
    reserved: int
    remaining: int


class NextUnitItem(BaseModel):
    subject_id: int
    subject_name: str
    topic_id: int
    topic_name: str
    order: int
    status: str
    completed: int
    test_total: int
    sections: list[NextUnitSectionItem] = []
    # AI önceliklendirme (opsiyonel) — doldurulursa öneri sırası + gerekçe
    ai_priority: int | None = None
    ai_reason: str | None = None


class NextUnitsResponse(BaseModel):
    units: list[NextUnitItem]
    ai_used: bool = False
    ai_summary: str | None = None


class CarryoverSectionItem(BaseModel):
    """Devret adayı görevin yapılmamış section kalemi."""
    book_id: int
    section_id: int
    book_name: str
    section_label: str
    remaining: int


class CarryoverItemlessItem(BaseModel):
    """Devret adayı görevin kitapsız (deneme/blok-counter) kalemi."""
    label: str
    count: int


class CarryoverCandidate(BaseModel):
    """Geçmiş haftadan 'yapılmadan kalan' bir GÖREV (devret adayı). Tüm tipler."""
    task_id: int
    task_date: str                   # "YYYY-MM-DD" — kaynak görev tarihi
    title: str
    type: str
    is_activity: bool                # kalemsiz etkinlik (video/özet/tekrar/diğer)
    is_block: bool                   # serbest iş bloğuna bağlı
    period: str | None = None
    section_items: list[CarryoverSectionItem] = []
    itemless_items: list[CarryoverItemlessItem] = []
    total_remaining: int
    notes: str | None = None         # koç notu (URL'ler ayıklanmış)
    link_url: str | None = None      # video/kaynak bağlantısı


class CarryoverCandidatesResponse(BaseModel):
    candidates: list[CarryoverCandidate]
    mode: str                        # "plan" (eylemli) | "browse" (bilgi amaçlı)
    window_start: str                # aday penceresi başlangıç (YYYY-MM-DD)
    window_end: str                  # aday penceresi bitiş (hariç, YYYY-MM-DD)


class CarryoverBody(BaseModel):
    """POST /students/{id}/carryover — seçili görevleri yeni güne taşı."""
    target_date: str                 # "YYYY-MM-DD"
    period: str | None = None        # "morning"|"noon"|"evening"|None
    task_ids: list[int]              # ≥1 — taşınacak kaynak görev id'leri


class CarryoverResult(BaseModel):
    created_tasks: int
    carried_task_ids: list[int]
    target_date: str


class TaskSpreadBody(BaseModel):
    """POST /api/v2/teacher/tasks/{task_id}/spread — görevi başka günlere yay.

    Rutin görevler (2026-08-12): koç Pazartesi'ye girdiği görevi haftanın kalan
    günlerine 3 tıkla çoğaltır. Test görevlerinde rezervden düşülerek gün gün
    ilerlenir; `continue_sections=True` iken bölüm biterse AYNI kitabın sıradaki
    bölümlerinden devam edilir. Kaynak biterse kalan günler atlanır + uyarı.
    """
    dates: list[str]                   # "YYYY-MM-DD" hedef günler (kaynak gün hariç)
    continue_sections: bool = True     # bölüm biterse kitabın sıradakinden devam
    period: str | None = None          # override; None = kaynak görevin periyodu


class TaskSpreadSkip(BaseModel):
    date: str
    reason: str  # past_date | duplicate | source_exhausted | reserve_failed | invalid_date


class TaskSpreadResult(BaseModel):
    created: list[str]                 # görev oluşturulan günler
    partial: list[str]                 # istenenden az testle oluşturulan günler
    skipped: list[TaskSpreadSkip]
    warning: str | None = None


class TaskPatchBody(BaseModel):
    """PATCH /api/v2/teacher/tasks/{task_id}

    None geçilen alanlar değişmez. items burada YOK — kalem değişikliği için
    dedicated endpoint'ler kullanılır (rezerv invariant'ı güvenli).
    """
    title: str | None = None
    type: TaskTypeLiteral | None = None
    scheduled_hour: int | None = None
    period: str | None = None          # "morning"|"noon"|"evening"|""(=null)|None
    date: str | None = None            # "YYYY-MM-DD" — görevi başka güne taşı
    order: int | None = None
    is_draft: bool | None = None
    notes: str | None = None
    # None = değişmez · "" = bağlantıyı kaldır · "https://…" = ayarla
    link_url: str | None = None


class TaskItemPatchBody(BaseModel):
    """PATCH /api/v2/teacher/tasks/{task_id}/items/{item_id}"""
    planned_count: int
    allow_over_capacity: bool = False


class TaskItemResultBody(BaseModel):
    """POST /api/v2/teacher/tasks/{task_id}/items/{item_id}/result

    Koç bir kalemin "çözdüm + doğru/yanlış" sonucunu düzenler. Öğrenci girmedi/
    yanlış girdiyse koç düzeltir. Boş D/Y geçirmek (None) → o alan değişmez;
    `0` geçmek → temizlemek anlamı (öğrenci eski D/Y'sini sıfırlamak için).

    Validation: correct + wrong + blank ≤ completed (kitapsız). completed >
    planned_count → klamp.
    """
    completed: int
    correct: int | None = None
    wrong: int | None = None
    blank: int | None = None


class TaskSingleItemEditBody(BaseModel):
    """PATCH /api/v2/teacher/tasks/{task_id}/single-item

    Tek kalemli görev için atomik düzenleme. Kullanıcı kaynak (book/section),
    sayıyı, tarihi ve diğer meta alanları aynı form'dan değiştirir; backend
    rezerv'i otomatik dengeler ve başlığı yeniden üretir.

    Kalem sayısı ≠ 1 ise 422 (multi_item_task).
    `book_id`/`section_id` değişti AMA `completed_count > 0` ise 422
    (source_change_with_completed).
    Yeni `planned_count < completed_count` ise 422 (planned_below_completed).
    """
    date: str                          # "YYYY-MM-DD"
    scheduled_hour: int | None = None  # 0..23 veya None = saatsiz
    type: TaskTypeLiteral
    period: str | None = None          # "morning"|"noon"|"evening"|None (zaman dilimi)
    # Kitaplı kalem: book_id + section_id. KAYNAKSIZ kalem (2026-10-22): book_id None +
    # topic_id (+ label = kitap notu, unit test|soru|sayfa, sayfa aralığı).
    book_id: int | None = None
    section_id: int | None = None
    topic_id: int | None = None
    label: str | None = None
    unit: Literal["test", "soru", "sayfa"] | None = None
    page_from: int | None = None
    page_to: int | None = None
    planned_count: int
    notes: str | None = None
    link_url: str | None = None
    allow_over_capacity: bool = False
    # Tamamlanmış görevin konusu yanlış girilmişse (öğrenci başka konuyu
    # çözmüş): True → çözülen testler de yeni bölüme taşınır (eski bölümün
    # "çözüldü" sayacı düşer, yeni bölümünki artar). Yeni sayı çözülenin
    # altındaysa çözülen yeni sayıya kırpılır. (2026-10-08)
    move_completed: bool = False
    # Koç çözüleni aynı pencereden düzeltir (2026-12-07; Beril vakası: sayı 1→20
    # düzeltilince tamamlanmış görev 1/20'ye düşüyordu). None = dokunma.
    # 0..planned_count; kaynak değişiyorsa yok sayılır.
    completed_count: int | None = Field(default=None, ge=0)


class BulkTaskItem(BaseModel):
    date: str
    type: TaskTypeLiteral = "test"
    title: str
    scheduled_hour: int | None = None
    is_draft: bool = False
    notes: str | None = None
    items: list[TaskItemBody]


class BulkTasksBody(BaseModel):
    """POST /api/v2/teacher/students/{student_id}/bulk-tasks

    Atomik — hepsi geçer ya da hiçbiri. Max 20 görev. İlk hatada rollback.
    """
    tasks: list[BulkTaskItem]


class BulkResult(BaseModel):
    created_count: int
    task_ids: list[int]              # başarıyla oluşturulanlar (atomik commit sonrası)


# =============================================================================
# Paket 3 — Talep Yanıtlama (öğretmen perspektifi)
# =============================================================================

RequestTypeLiteral = Literal["change", "replace", "remove", "question", "add"]
RequestStatusLiteral = Literal["pending", "approved", "rejected", "withdrawn", "resolved"]


class TeacherRequestListItem(BaseModel):
    """Öğretmen liste satırı — kompakt, sayfalanır."""
    id: int
    student_id: int
    student_name: str
    type: RequestTypeLiteral
    status: RequestStatusLiteral
    task_id: int | None
    task_title: str | None
    task_date: str | None                  # "YYYY-MM-DD"
    message: str | None
    proposed_count: int | None
    proposed_date: str | None              # "YYYY-MM-DD"
    teacher_response: str | None
    created_at: datetime
    responded_at: datetime | None
    # True → bekleyen "sayı değiştir" talebinde önerilen sayı mevcutla aynı;
    # onaylamak programda hiçbir şeyi değiştirmez (2026-10-08).
    no_effect: bool = False


class TeacherRequestListResponse(BaseModel):
    """GET /api/v2/teacher/requests — filtre + sayfa + bekleyen sayım."""
    items: list[TeacherRequestListItem]
    total: int
    page: int
    page_size: int
    has_next: bool
    pending_count: int                     # ONAY bekleyen (soru/not hariç)
    open_question_count: int = 0           # görülmemiş soru/not mesajı


class TeacherRequestDetail(BaseModel):
    """GET /api/v2/teacher/requests/{id} — tam detay + öneri snapshot."""
    id: int
    student_id: int
    student_name: str
    student_email: str
    type: RequestTypeLiteral
    status: RequestStatusLiteral

    # Mevcut göreve referans (varsa)
    task_id: int | None
    task_title: str | None
    task_date: str | None                  # "YYYY-MM-DD"

    message: str | None
    teacher_response: str | None

    # Önerilen değerler (CHANGE/REPLACE/ADD için)
    proposed_book_id: int | None
    proposed_book_name: str | None
    proposed_section_id: int | None
    proposed_section_label: str | None
    proposed_count: int | None
    proposed_date: str | None              # "YYYY-MM-DD"

    # Mevcut görev snapshot'ı (varsa) — diff için
    current_items: list[TeacherTaskItem] = []
    # True → "Mevcut görev" bloğu TALEP ANINDAKİ dondurulmuş hâli gösteriyor
    # (onay görevi değiştirdiği için canlı hâl önerilenle aynı olurdu).
    current_is_snapshot: bool = False
    no_effect: bool = False                # bkz. TeacherRequestListItem.no_effect

    created_at: datetime
    updated_at: datetime
    responded_at: datetime | None


class RequestApproveBody(BaseModel):
    """POST /api/v2/teacher/requests/{id}/approve — opsiyonel kısa not."""
    response: str | None = None


class RequestRejectBody(BaseModel):
    """POST /api/v2/teacher/requests/{id}/reject — gerekçe zorunlu."""
    reason: str                            # boş ≠ valid (route 422 döner)


class RequestRespondBody(BaseModel):
    """POST /api/v2/teacher/requests/{id}/respond — soru cevabı."""
    response: str                          # boş ≠ valid


# =============================================================================
# Paket 4 — Students CRUD (öğrenci yönetimi)
# =============================================================================

TrackLiteral = Literal["sayisal", "ea", "sozel", "dil"]
GraduateModeLiteral = Literal["full_time", "dershane"]
ParentRelationLiteral = Literal["anne", "baba", "vasi", "diger"]


class StudentCreateBody(BaseModel):
    """POST /api/v2/teacher/students — yeni öğrenci.

    Şifre üretimi server-side; cevapta `temp_password` döner (UI bir kez gösterir).
    grade_level: 5–12 ya da None (None + is_graduate=True → mezun).
    11+ veya is_graduate=True ise `track` zorunlu (yoksa 422 track_required).
    is_graduate=True ise `graduate_mode` zorunlu (yoksa 422 graduate_mode_required).
    """
    full_name: str
    email: str
    grade_level: int | None = 8
    is_graduate: bool = False
    track: TrackLiteral | None = None
    graduate_mode: GraduateModeLiteral | None = None
    academic_year_id: int | None = None
    class_group: str | None = None


class StudentPatchBody(BaseModel):
    """PATCH /api/v2/teacher/students/{id} — profil alanları, None geçilirse değişmez."""
    full_name: str | None = None
    email: str | None = None      # boş string → değişmez; format/çakışma backend'de
    grade_level: int | None = None
    is_graduate: bool | None = None
    track: TrackLiteral | None = None
    graduate_mode: GraduateModeLiteral | None = None
    academic_year_id: int | None = None
    class_group: str | None = None   # None = değişmez · "" = şubeyi kaldır


class StudentCreateResult(BaseModel):
    """Yeni öğrenci sonucu — temp_password yalnız bir kez döner."""
    id: int
    full_name: str
    email: str
    grade_level: int | None
    is_graduate: bool
    is_active: bool
    temp_password: str


class StudentBookSectionProgressRow(BaseModel):
    """Bir kitabın tek ünite/bölüm satırı — Jinja `<details>` kırılım paritesi."""
    section_id: int
    label: str
    order: int
    topic_id: int | None
    topic_name: str | None
    test_count: int
    completed_count: int
    reserved_count: int
    # completed'ın elle/bağımsız-çalışma girişinden gelen kısmı (görev dışı)
    manual_count: int = 0


class StudentBookListItem(BaseModel):
    """Öğrenciye atanmış kitap özet satırı.

    Ders bazlı gruplama + Jinja kart parite için ekstra alanlar (subject/publisher
    + section breakdown) doludur — geri uyumlu (eski tüketici alanları görmez).
    """
    student_book_id: int
    book_id: int
    book_name: str
    book_type: str                          # BookType.value
    book_type_label_tr: str                 # Türkçe etiket (UI'da doğrudan)
    publisher: str | None
    subject_id: int
    subject_name: str
    section_count: int
    section_total_tests: int
    section_reserved_total: int
    section_completed_total: int
    has_reservations: bool                  # silme bloklanır mı?
    is_archived: bool = False               # P4 soft arşiv
    archived_on: str | None = None
    source_kind: str | None = None          # catalog | template | manual | None
    source_label: str | None = None
    sections: list[StudentBookSectionProgressRow]


class StudentBookListResponse(BaseModel):
    items: list[StudentBookListItem]
    total: int
    # Arşiv (P4): varsayılan liste yalnız AKTİF kitapları döner; koç
    # "Arşivlenenler (N)" ile açar (?include_archived=true).
    archived_count: int = 0
    showing_archived: bool = False


class StudentBookAssignBody(BaseModel):
    """POST /api/v2/teacher/students/{id}/books — kitap ata."""
    book_id: int


class SectionCompletedBaselineBody(BaseModel):
    """Bir bölümü 'öğrenci zaten çözmüş' işaretle (geçmiş yıl baseline).

    completed_count doğrudan set edilir; bölümün kalanı (test - rezerv - tamam)
    düşer → programda bir daha atanmaz. 0 = işareti kaldır (tüm bölüm yeniden
    atanabilir).
    """
    completed_count: int = Field(ge=0)


class StudentBookBulkAssignBody(BaseModel):
    """POST /api/v2/teacher/students/{id}/books/bulk — birden fazla kitabı tek seferde ata.

    `book_ids` listesindeki:
      - öğretmenin sahibi olmadığı id'ler `skipped_invalid_ids`'a düşer
      - zaten atanmış olanlar `skipped_already_ids`'a düşer
      - kalanlar oluşturulur ve `assigned` listesinde döner
    """
    book_ids: list[int]


class StudentBookBulkAssignResult(BaseModel):
    assigned: list[StudentBookListItem]
    assigned_count: int
    skipped_already_ids: list[int]
    skipped_invalid_ids: list[int]


class ParentLinkItem(BaseModel):
    link_id: int
    parent_id: int
    parent_email: str
    parent_full_name: str
    relation: ParentRelationLiteral
    is_primary: bool
    muted: bool
    created_at: datetime


class PendingParentInvitation(BaseModel):
    invitation_id: int
    invited_email: str
    relation: ParentRelationLiteral
    is_primary: bool
    expires_at: datetime
    created_at: datetime


class StudentParentsResponse(BaseModel):
    """GET /api/v2/teacher/students/{id}/parents — aktif + bekleyen."""
    links: list[ParentLinkItem]
    pending_invitations: list[PendingParentInvitation]


class ParentInviteBody(BaseModel):
    """POST /api/v2/teacher/students/{id}/parents — veli daveti."""
    parent_email: str
    relation: ParentRelationLiteral = "diger"
    is_primary: bool = False


class ParentInviteResult(BaseModel):
    invitation_id: int
    invited_email: str
    expires_at: datetime


class TeacherBookListItem(BaseModel):
    """Öğretmenin sahip olduğu bir kitabın özet bilgisi — kitap atama UI'sı için."""
    id: int
    name: str
    type: str                                # BookType.value
    subject_id: int
    subject_name: str | None
    section_count: int
    # 2026-09-27 atama penceresi zenginleştirmesi (additive)
    type_label: str | None = None
    publisher: str | None = None
    total_tests: int = 0
    source_kind: str | None = None           # catalog | template | manual | None
    source_label: str | None = None          # "Katalogdan" / "Şablondan" / "Elle oluşturuldu"
    assigned_student_count: int = 0          # bu kitabın atandığı aktif öğrenci
    grade_label: str | None = None           # "9-10. sınıf · mezun"
    fits_student: bool | None = None         # ?student_id verildiyse sınıfa uygun mu
    created_at: str | None = None            # YYYY-MM-DD
    same_name_count: int = 1                 # aynı adla kaç kitabın var


class TeacherBookListResponse(BaseModel):
    items: list[TeacherBookListItem]
    total: int


# =============================================================================
# Paket 3.5c — Sınıf Yükselt / Hedefler / Tekrar / DNA / Odak
# =============================================================================

# --- Sınıf Yükselt (Promote) ---

GradeChoiceLiteral = Literal["5", "6", "7", "8", "9", "10", "11", "12", "graduate"]
TrackChoiceLiteral = Literal["sayisal", "ea", "sozel", "dil"]
GraduateModeChoiceLiteral = Literal["full_time", "dershane"]


class PromoteYearOption(BaseModel):
    id: int
    name: str
    start_year: int | None


class PromoteChoice(BaseModel):
    value: str
    label: str


class PromoteFormResponse(BaseModel):
    """GET /api/v2/teacher/students/{id}/promote-form."""
    student_id: int
    student_name: str
    current_grade_label: str
    current_track: str | None
    current_track_label: str | None
    current_curriculum_model: str | None
    current_curriculum_label: str | None
    current_exam_label: str
    current_graduate_mode: str | None
    current_academic_year_name: str | None
    entry_year_grade9: int | None
    is_graduate: bool
    years: list[PromoteYearOption]
    suggested_year_id: int | None
    suggested_grade: str
    grade_choices: list[PromoteChoice]
    track_choices: list[PromoteChoice]
    graduate_mode_choices: list[PromoteChoice]
    maarif_first_grade9_year: int = 2024


class PromoteBody(BaseModel):
    """POST /api/v2/teacher/students/{id}/promote."""
    grade: GradeChoiceLiteral
    academic_year_id: int | None = None
    track: TrackChoiceLiteral | None = None
    graduate_mode: GraduateModeChoiceLiteral | None = None
    entry_year_grade9: int | None = None


class PromoteResult(BaseModel):
    student_id: int
    new_grade_label: str
    new_curriculum_label: str
    new_track_label: str | None
    new_graduate_mode_label: str | None
    new_academic_year_name: str | None
    message: str


# --- Odak (Focus) — read-only öğretmen görünümü ---

FocusKindLiteral = Literal["work", "short_break", "long_break"]


class FocusSessionRow(BaseModel):
    id: int
    kind: FocusKindLiteral
    started_at: datetime
    ended_at: datetime | None
    planned_minutes: int
    actual_minutes: int
    interrupted: bool
    label: str | None


class FocusBadge(BaseModel):
    kind: str
    title: str
    emoji: str
    description: str
    earned_at: datetime


class TeacherFocusResponse(BaseModel):
    """GET /api/v2/teacher/students/{id}/focus."""
    student_id: int
    student_name: str
    today_work_sessions: int
    today_work_minutes: int
    today_break_minutes: int
    today_interrupted_count: int
    streak_days: int
    longest_streak: int
    points_total: int
    work_minutes_30d: int
    badges: list[FocusBadge]
    recent_sessions: list[FocusSessionRow]


# --- DNA + Tükenmişlik ---

DnaChronotypeLiteral = Literal["morning", "afternoon", "evening", "night", "unknown"]
DnaTrendDirectionLiteral = Literal["up", "down", "flat", "insufficient"]
BurnoutRiskLevelLiteral = Literal["healthy", "watch", "warn", "critical"]
BurnoutSeverityLiteral = Literal["low", "medium", "high"]


class DnaSubjectRow(BaseModel):
    subject_id: int | None
    subject_name: str
    planned: int
    completed: int
    completion_rate: float


class DnaTrendInfo(BaseModel):
    direction: DnaTrendDirectionLiteral
    this_week_completed: int
    last_week_completed: int
    delta_pct: float | None


class BurnoutSignalRow(BaseModel):
    kind: str
    severity: BurnoutSeverityLiteral
    label: str
    emoji: str
    detail: str
    metric: float | None = None


class TeacherDnaResponse(BaseModel):
    """GET /api/v2/teacher/students/{id}/dna."""
    student_id: int
    student_name: str
    window_days: int
    has_enough_data: bool
    total_completed: int
    total_planned: int
    completion_rate: float
    chronotype: DnaChronotypeLiteral
    peak_hour: int | None
    peak_day_idx: int | None
    peak_day_name: str | None
    heatmap: list[list[int]]
    morning_count: int
    afternoon_count: int
    evening_count: int
    night_count: int
    weekend_count: int
    weekday_count: int
    by_subject: list[DnaSubjectRow]
    trend: DnaTrendInfo | None
    hour_data_confidence: int
    batch_completion_count: int
    fallback_scheduled_count: int
    burnout_risk_score: int
    burnout_risk_level: BurnoutRiskLevelLiteral
    burnout_signals: list[BurnoutSignalRow]
    parent_count: int
    parent_message_preview: str


class DnaNotifyParentBody(BaseModel):
    body: str


class DnaNotifyParentResult(BaseModel):
    note_id: int
    student_id: int
    parent_count: int


# --- Tekrar (Review / FSRS) ---

ReviewStateLiteral = Literal["new", "learning", "review", "relearning", "mastered"]


class ReviewBreakdownInfo(BaseModel):
    new: int
    learning: int
    review: int
    relearning: int
    due_now: int
    total: int
    mastered: int = 0
    new_waiting: int = 0
    new_per_day: int = 10


class ReviewCardRow(BaseModel):
    id: int
    topic_id: int
    topic_name: str
    subject_id: int | None
    subject_name: str | None
    state: ReviewStateLiteral
    state_label: str
    due_at: datetime | None
    last_reviewed_at: datetime | None
    last_rating: int | None
    review_count: int
    lapse_count: int
    stability: float
    difficulty: float


class StruggleSectionOption(BaseModel):
    id: int
    book_id: int
    book_name: str
    label: str
    test_count: int


class StruggleCardRow(BaseModel):
    topic_id: int
    topic_name: str
    subject_id: int
    subject_name: str
    card_id: int
    state: ReviewStateLiteral
    state_label: str
    difficulty: float
    stability: float
    lapse_count: int
    review_count: int
    score: float
    reasons: list[str]
    sections: list[StruggleSectionOption]


class ReviewSubjectOption(BaseModel):
    id: int
    name: str


class TeacherReviewResponse(BaseModel):
    """GET /api/v2/teacher/students/{id}/review."""
    student_id: int
    student_name: str
    grade_label: str
    exam_label: str
    breakdown: ReviewBreakdownInfo
    cards: list[ReviewCardRow]
    subjects: list[ReviewSubjectOption]
    struggle_cards: list[StruggleCardRow]


class ReviewSeedBody(BaseModel):
    subject_id: int
    # Verilirse yalnız bu konular kart olur (dersin aday listesinden olmalı).
    # Verilmezse (eski istemci/mobil) yalnız ÖNERİLEN konular eklenir —
    # dersin tamamı DEĞİL (2026-11-01).
    topic_ids: list[int] | None = None


class ReviewSeedResult(BaseModel):
    subject_id: int
    subject_name: str
    added: int
    skipped_existing: int
    skipped_invalid: int = 0
    used_recommended: bool = False


class ReviewCandidateRow(BaseModel):
    topic_id: int
    name: str
    grade_level: int | None
    unit_name: str | None
    tests_done: int
    exam_wrong: int
    open_wrong: int
    closed: bool
    recommended: bool
    reasons: list[str]
    card_id: int | None
    card_state: str | None


class ReviewCandidatesResponse(BaseModel):
    subject_id: int
    subject_name: str
    student_grade: int | None
    topics: list[ReviewCandidateRow]
    recommended_count: int
    new_per_day: int


class ReviewCardIdsBody(BaseModel):
    card_ids: list[int]


class ReviewCardsActionResult(BaseModel):
    count: int


# --- Hedefler (Goals) ---

GoalKindLiteral = Literal["exam_target", "subject", "topic", "weekly", "daily", "custom"]
GoalStatusLiteral = Literal["active", "achieved", "abandoned"]


class GoalNodeRow(BaseModel):
    id: int
    parent_id: int | None
    kind: GoalKindLiteral
    kind_label: str
    kind_emoji: str
    status: GoalStatusLiteral
    title: str
    description: str | None
    target_value: float | None
    current_value: float | None
    unit: str | None
    target_date: str | None
    is_auto_generated: bool
    progress_pct: int | None
    aggregated_pct: int | None
    achieved_count: int
    total_count: int
    achieved_at: datetime | None
    created_at: datetime
    children: list["GoalNodeRow"] = []


class GoalTopicProgressRow(BaseModel):
    section_id: int
    section_label: str
    book_id: int
    book_name: str
    completed_tests: int
    target_tests: int
    progress_pct: int


class GoalSubjectProgressRow(BaseModel):
    subject_id: int
    subject_name: str
    total_completed: int
    total_target: int
    progress_pct: int
    topics: list[GoalTopicProgressRow]


class GoalSummaryInfo(BaseModel):
    total: int
    active: int
    achieved: int
    abandoned: int
    overall_pct: int | None
    next_target_date: str | None


class TeacherGoalsResponse(BaseModel):
    """GET /api/v2/teacher/students/{id}/goals."""
    student_id: int
    student_name: str
    subjects: list[GoalSubjectProgressRow]
    topic_count: int
    overall_pct: int
    roots: list[GoalNodeRow]
    summary: GoalSummaryInfo
    finished_topic_count: int
    kind_options: list[PromoteChoice]


class TeacherGoalCreateBody(BaseModel):
    title: str
    kind: GoalKindLiteral = "custom"
    parent_id: int | None = None
    description: str | None = None
    target_value: float | None = None
    current_value: float | None = None
    unit: str | None = None
    target_date: str | None = None


class TeacherGoalUpdateBody(BaseModel):
    title: str | None = None
    description: str | None = None
    target_value: float | None = None
    current_value: float | None = None
    unit: str | None = None
    target_date: str | None = None


class TeacherGoalActionResult(BaseModel):
    goal_id: int
    student_id: int
    status: GoalStatusLiteral | None = None
    deleted: bool = False


GoalNodeRow.model_rebuild()


# =============================================================================
# Paket 3.5d.1 — Analitik / Veliye Not / Fleet panoları
# =============================================================================

# --- Analitik ---


class AnalyticsTrendPoint(BaseModel):
    date: str           # ISO YYYY-MM-DD
    label: str          # "05 Eki"
    completed: int
    planned: int


class AnalyticsSubjectRow(BaseModel):
    subject_id: int
    name: str
    total: int
    completed: int
    reserved: int
    remaining: int
    percent_done: int
    percent_reserved: int
    last_completed_at: datetime | None


class AnalyticsSummary(BaseModel):
    """Tempo + istikrar manşeti."""
    rate_7d: float              # son 7 gün test/gün hızı (yalnız soru bankası)
    rate_30d: float             # son 30 gün test/gün
    consistency_7d_pct: int     # son 7 günün kaçında aktif (0..100)
    consistency_30d_pct: int
    hit_rate_7d_pct: int        # planlanan→tamamlanan (0..100)
    active_days_30: int         # son 30 günde aktif gün sayısı
    longest_streak_30: int      # son 30 günde en uzun kesintisiz aktif seri
    worst_warning_level: str    # green/amber/red


class AnalyticsWeekPoint(BaseModel):
    week_start: str             # ISO Pazartesi
    label: str                  # "12 May"
    planned: int
    completed: int
    pct: int                    # 0..100 (tamamlama)
    kind: str = "hafta"         # hafta | donem (havuz dönemi: birim bazlı)


class AnalyticsDayFlag(BaseModel):
    date: str                   # ISO
    weekday: int                # 0=Pazartesi
    active: bool                # o gün tik var mı
    has_plan: bool              # o gün planlı görev var mıydı


class AnalyticsDow(BaseModel):
    weekday: int                # 0=Pazartesi
    label: str                  # "Pzt"
    avg_completed: float        # o güne ait ortalama tamamlanan test
    hit_pct: int                # o günün tutturma oranı (0..100)
    measured: bool              # geçmişte planlı gün olup ölçülebildi mi


class AnalyticsProjection(BaseModel):
    exam_label: str | None
    exam_date: str | None       # ISO
    days_left: int | None
    total_tests: int
    completed: int
    remaining: int              # total − completed (kalan iş)
    projected_completable: int  # mevcut tempoyla erişilebilir
    gap: int                    # projeksiyon − kalan iş
    rate_per_day: float
    required_rate: float        # günlük gereken hız
    confidence_level: str       # high/medium/low
    status: str                 # green/amber/red


class AnalyticsExamPoint(BaseModel):
    title: str
    exam_date: str | None
    section_label: str
    net: float
    # 2026-12-07: seri gruplu, açıklamalı liste
    series_key: str | None = None
    is_general: bool = False          # genel deneme (tam) mi, branş mı
    questions: int | None = None      # soru sayısı
    delta: float | None = None        # AYNI serideki bir önceki denemeye göre fark
    prev_net: float | None = None
    prev_date: str | None = None
    series_count: int = 0             # bu seride (dönem içi) toplam deneme
    series_avg: float | None = None   # bu serinin ortalama neti


class AnalyticsWarningItem(BaseModel):
    level: str                  # green/amber/red
    code: str
    title: str
    detail: str


class TeacherStudentAnalyticsResponse(BaseModel):
    student_id: int
    student_name: str
    window_days: int
    trend: list[AnalyticsTrendPoint]
    subjects: list[AnalyticsSubjectRow]
    # --- Zenginleştirme (koçun "program süreci" panosu) ---
    summary: AnalyticsSummary
    weekly_trend: list[AnalyticsWeekPoint]
    activity_calendar: list[AnalyticsDayFlag]
    dow_performance: list[AnalyticsDow]
    projection: AnalyticsProjection
    exam_trend: list[AnalyticsExamPoint]
    exam_trend_section: str | None = None
    exam_trend_delta: float | None = None
    warnings: list[AnalyticsWarningItem]
    # --- 2026-10-15: kaynak ayrımlı çalışma + müfredat ilerlemesi (additive) ---
    mix: "AnalyticsMix | None" = None
    subject_work: list["AnalyticsSubjectWork"] = []
    dow_all: list["AnalyticsDowAll"] = []
    curriculum: "AnalyticsCurriculum | None" = None
    program_mode: str = "gun_gun"
    work: "AnalyticsWork | None" = None       # son 30 gün, tüm görev türleri
    work_7d: "AnalyticsWork | None" = None    # son 7 gün


class AnalyticsMix(BaseModel):
    window_days: int
    book_planned: int
    book_completed: int
    sourceless_planned: int
    sourceless_completed: int
    session_tests: int
    total_tests: int
    correct: int
    wrong: int
    blank: int
    tests_with_result: int
    result_coverage_pct: int | None = None
    accuracy_pct: int | None = None


class AnalyticsWorkKind(BaseModel):
    """Bir görev türünün hacmi — KENDİ biriminde (test/soru/sayfa/deneme/video/etkinlik)."""
    key: str
    label: str
    unit: str
    planned: int
    done: int
    tasks: int
    tasks_done: int


class AnalyticsWork(BaseModel):
    """Tür tür çalışma özeti (2026-12-07): ortak ölçü görev + her tür kendi birimiyle."""
    window_days: int
    gorev_total: int
    gorev_done: int
    gorev_pct: int | None = None
    kinds: list[AnalyticsWorkKind] = []
    extra_questions: int = 0
    dominant: str | None = None


class AnalyticsSubjectWork(BaseModel):
    subject_id: int
    name: str
    book_tests: int
    sourceless_tests: int
    session_tests: int
    total: int
    planned: int
    correct: int
    wrong: int
    blank: int
    tests_with_result: int
    accuracy_pct: int | None = None
    coverage_pct: int | None = None
    started_topics: int = 0
    total_topics: int = 0
    next_topic: str | None = None
    last_topic: str | None = None
    work: AnalyticsWork | None = None   # bu dersteki tüm görev türleri (son 30 gün)


class AnalyticsDowAll(BaseModel):
    weekday: int
    label: str
    avg_completed: float
    hit_pct: int | None = None
    programmed_days: int


class AnalyticsCurriculum(BaseModel):
    focus_grade: int | None = None
    coverage_pct: int
    started_topics: int
    total_topics: int
    cumulative_coverage_pct: int
    cumulative_started_topics: int
    cumulative_total_topics: int
    verdict: str | None = None              # yetisir | risk | yetismez | sinav_yok | veri_yok
    days_to_exam: int | None = None
    remaining_topics: int | None = None
    pace_per_week: float | None = None
    projected_coverage_pct: int | None = None
    target_kind: str | None = None          # okul_yili_sonu | sinav
    target_date: str | None = None
    target_label: str | None = None


TeacherStudentAnalyticsResponse.model_rebuild()


# --- Veliye Not Gönder ---


class ParentNoteBody(BaseModel):
    body: str


class ParentNoteResult(BaseModel):
    note_id: int
    fired: int
    parent_count: int


# --- Fleet panoları (Burnout + Review) ---


class TeacherBurnoutFleetRow(BaseModel):
    student_id: int
    full_name: str
    risk_score: int
    risk_level: BurnoutRiskLevelLiteral
    signal_count: int
    is_active: bool


class TeacherBurnoutFleetResponse(BaseModel):
    rows: list[TeacherBurnoutFleetRow]
    healthy_count: int
    watch_count: int
    warn_count: int
    critical_count: int


class TeacherReviewFleetRow(BaseModel):
    student_id: int
    full_name: str
    due_now: int
    total: int
    is_active: bool


class TeacherReviewFleetResponse(BaseModel):
    rows: list[TeacherReviewFleetRow]
    total_due: int
    total_cards: int


# =============================================================================
# Paket 3.5d.2 — Dashboard warnings-feed + reset-password
# =============================================================================


class DashboardWarningRow(BaseModel):
    student_id: int
    student_name: str
    level: WarningLevelLiteral
    code: str                       # uyarı kimliği (gördüm/ertele için)
    title: str
    detail: str
    is_paused: bool
    age_days: int                   # kaç gündür sürüyor (tazelik)
    snoozed: bool                   # ertelenmiş mi (aktif akışta gizli)
    snooze_until: datetime | None
    evidence: list[WarningEvidence] = []   # neden üretildi (veri)
    link: str | None = None                # kanıt sayfası
    link_label: str | None = None


class DashboardWarningsFeedResponse(BaseModel):
    rows: list[DashboardWarningRow]          # aktif (ertelenmemiş) uyarılar
    snoozed_rows: list[DashboardWarningRow]  # ertelenenler (geri alınabilir)
    total: int                               # aktif sayım
    snoozed_count: int


class WarningAckBody(BaseModel):
    student_id: int
    code: str
    snooze_days: int = 3


class WarningUnackBody(BaseModel):
    student_id: int
    code: str


class StudentResetPasswordResult(BaseModel):
    student_id: int
    email: str
    temp_password: str
    full_name: str


# =============================================================================
# KP4a — Deneme sınavı sonuçları (Akademik Çıktı / Deneme Takibi)
# =============================================================================

# ExamSection enum'unun aynası — yeni tür eklenince BURASI da genişletilir
# (2026-09-09: Maarif Modeli türleri).
ExamSectionLiteral = Literal[
    "lgs", "tyt", "ayt_say", "ayt_ea", "ayt_soz", "ayt_dil", "okul",
    "maarif_1", "maarif_2", "maarif_9", "maarif_10", "maarif_11", "gis_12",
]


class ExamSectionOption(BaseModel):
    value: ExamSectionLiteral
    label: str


class ExamSubjectInput(BaseModel):
    """Ders kırılımı girişi (opsiyonel) — doluysa toplamlar bundan türetilir."""
    name: str
    correct: int = 0
    wrong: int = 0
    blank: int = 0


class ExamCreateBody(BaseModel):
    title: str
    exam_date: str  # ISO YYYY-MM-DD
    section: ExamSectionLiteral
    total_correct: int = 0
    total_wrong: int = 0
    total_blank: int = 0
    subjects: list[ExamSubjectInput] = []
    note: str | None = None
    force: bool = False  # mükerrer uyarısına (aynı ad + tarih) rağmen kaydet
    # 2026-10-06: genel/branş — "auto" (varsayılan) sistem tanır; koç elle işaretleyebilir
    scope: Literal["auto", "genel", "brans"] | None = None


class ExamScopeBody(BaseModel):
    scope: Literal["auto", "genel", "brans"]


class ExamSectionBody(BaseModel):
    section: str


class ExamSubjectRow(BaseModel):
    name: str
    correct: int
    wrong: int
    blank: int
    net: float
    # True → bu satır Rotam müfredat dersine BAĞLANMAMIŞ; ad belgeden geldiği
    # gibi ("Sosyal Bilimler" gibi taksonomide karşılığı olmayan bir başlık
    # olabilir). UI bunu gerçek dersten ayırır; koç satırları düzeltince kaybolur.
    unmatched: bool = False


class ExamScoreInfo(BaseModel):
    """Karneden okunan puan / sıralama (PDF içe aktarmada saklanır)."""
    score: float | None = None
    rank_overall: int | None = None
    participants: int | None = None
    extra: str | None = None


class ExamQuestionItem(BaseModel):
    """Denemenin bir soru satırı — salt okuma (deneme detayı / karne)."""
    subject: str                     # belgedeki ders başlığı (karne gruplaması)
    question_no: int | None = None
    topic_label: str | None = None   # belgede yazan konu
    topic_name: str | None = None    # bağlanan müfredat konusu
    correct_answer: str | None = None
    student_answer: str | None = None
    result: str                      # dogru | yanlis | bos


class ExamQuestionsResponse(BaseModel):
    exam_id: int
    items: list[ExamQuestionItem]


class ExamAverages(BaseModel):
    """Katılımcı genel ortalaması — ders adı → ortalama net (Faz 3)."""
    label: str = "Genel ortalama"
    total: float | None = None
    source: str = "auto"   # auto (karneden) | manual (koç girdi)
    subjects: dict[str, float] = {}


class ExamResultRow(BaseModel):
    id: int
    title: str
    exam_date: str
    section: ExamSectionLiteral
    section_label: str
    total_correct: int
    total_wrong: int
    total_blank: int
    total_questions: int
    net: float
    subjects: list[ExamSubjectRow]
    # Koç veliye duyurduysa damga — düğme "Duyuruldu"ya döner (2026-09-05)
    parent_notified_at: str | None = None
    note: str | None = None
    created_at: datetime
    created_by_name: str | None = None
    # karneden okunan puan/sıralama (yalnız PDF içe aktarımında; yoksa None)
    score: ExamScoreInfo | None = None
    import_source: str | None = None       # "pdf_import" → satır-düzeyi düzenleme açılır
    averages: "ExamAverages | None" = None  # Faz 3: genel ortalama (karne / koç girişi)
    # 2026-10-06: genel/branş ayrımı (exam_scope) — netler yalnız AYNI seride kıyaslanır
    scope: str = "genel"                    # "genel" | "brans"
    scope_subject: str | None = None        # branşta ders ("Matematik")
    scope_session: str | None = None        # tek oturum: LGS "sozel" | "sayisal" · AYT "mat" | "fen" | "edsos1" | "sos2"
    scope_forced: bool = False              # koç elle işaretlediyse
    series_key: str = ""                    # "lgs" | "lgs~matematik"
    series_label: str = ""                  # "LGS (genel deneme)" | "LGS · Matematik branş"
    # Toplu sonuç (2026-11-08): bu kayıt kaç denemeyi kapsıyor (görevde toplamı tek satıra girildiyse >1)
    exam_count: int = 1


class ExamListSummary(BaseModel):
    count: int
    avg_net: float
    best_net: float
    last_net: float | None = None
    first_net: float | None = None
    trend_delta: float | None = None  # son - ilk (gelişim)
    # Net ortalaması/en iyi/eğilim YALNIZ bu seriden (TYT ile AYT netleri birlikte ortalanmaz)
    series_label: str | None = None
    series_count: int | None = None
    # Tam deneme yokken (yalnız oturum/branş) ders bazlı ilerleme: [{name, count, first_net, last_net, change}]
    subject_progress: list[dict] = []


class StudentExamListResponse(BaseModel):
    summary: ExamListSummary
    rows: list[ExamResultRow]
    section_options: list[ExamSectionOption]
    # P3: hangi sınıf dönemine göre süzüldü
    period: PeriodFilterMeta | None = None
    # Programdaki deneme görevlerinden gelen sonuçlar (konu analizi yok) — analiz
    # listesine/özetine KARIŞMAZ, ayrı bölümde gösterilir (2026-10-20).
    program_rows: list[ExamResultRow] = []
    # Satırdaki tür seçicisi sınıfa göre seçenek gösterir (PDF beyan listesiyle aynı).
    student_grade: str | None = None


# =============================================================================
# Ders → Konu performansı (çözülen test + D/Y + doğruluk) — koç/öğrenci/veli ortak
# =============================================================================


class TopicPerfRow(BaseModel):
    topic_id: int | None = None
    topic_name: str
    tests_solved: int
    correct: int
    wrong: int
    answered: int
    accuracy_pct: int | None = None
    last_solved_at: datetime | None = None
    # 2026-10-14 — veri kalitesi + deneme kıyası + seviye
    blank: int = 0
    tests_with_result: int = 0
    session_tests: int = 0
    exam_answered: int = 0
    exam_correct: int = 0
    exam_accuracy_pct: int | None = None
    level: str = "veri_yok"            # zayif | dikkat | iyi | veri_yok
    loss_score: int = 0
    subject_id: int | None = None
    subject_name: str | None = None
    exam_only: bool = False
    # Seviye, yeterli veri varsa son görevlerin doğruluğuna göre verilir (dönem toplamı yanında)
    recent_correct: int = 0
    recent_wrong: int = 0
    recent_tasks: int = 0
    recent_accuracy_pct: int | None = None
    recent_trend: str | None = None    # toparladi | dustu


class SubjectPerfRow(BaseModel):
    subject_id: int
    subject_name: str
    tests_solved: int
    correct: int
    wrong: int
    answered: int
    accuracy_pct: int | None = None
    topics: list[TopicPerfRow] = []
    blank: int = 0
    tests_with_result: int = 0
    session_tests: int = 0
    weak_topics: int = 0


class TopicPerformanceOverall(BaseModel):
    tests_solved: int
    correct: int
    wrong: int
    answered: int
    accuracy_pct: int | None = None
    subject_count: int
    topic_count: int
    blank: int = 0
    tests_with_result: int = 0
    session_tests: int = 0
    # sonucu girilebilir testlerin (seans işareti hariç) yüzde kaçında D/Y/B var
    result_coverage_pct: int | None = None
    weak_topics: int = 0


class TopicPerformanceResponse(BaseModel):
    overall: TopicPerformanceOverall
    subjects: list[SubjectPerfRow]
    # "Nerede kaybediyor": zayıf/dikkat konular kayıp puanına göre (yalnız denemede olanlar dahil)
    focus: list[TopicPerfRow] = []
    # P3: hangi sınıf dönemine göre süzüldü (applied=False → tüm geçmiş)
    period: PeriodFilterMeta | None = None


def _topic_perf_row(t) -> "TopicPerfRow":
    return TopicPerfRow(
        topic_id=t.topic_id, topic_name=t.topic_name, tests_solved=t.tests_solved,
        correct=t.correct, wrong=t.wrong, answered=t.answered, accuracy_pct=t.accuracy_pct,
        last_solved_at=t.last_solved_at, blank=t.blank, tests_with_result=t.tests_with_result,
        session_tests=t.session_tests, exam_answered=t.exam_answered, exam_correct=t.exam_correct,
        exam_accuracy_pct=t.exam_accuracy_pct, level=t.level, loss_score=t.loss_score,
        subject_id=t.subject_id, subject_name=t.subject_name, exam_only=t.exam_only,
        recent_correct=t.recent_correct, recent_wrong=t.recent_wrong, recent_tasks=t.recent_tasks,
        recent_accuracy_pct=t.recent_accuracy_pct, recent_trend=t.recent_trend,
    )


def build_topic_performance_response(
    subjects: list, period: "PeriodFilterMeta | None" = None, focus: list | None = None,
) -> "TopicPerformanceResponse":
    """topic_performance.SubjectPerf listesini API yanıtına çevirir (3 yüzey ortak)."""
    rows: list[SubjectPerfRow] = []
    t = {"tests": 0, "correct": 0, "wrong": 0, "blank": 0, "with": 0, "session": 0, "weak": 0}
    topic_count = 0
    for s in subjects:
        t["tests"] += s.tests_solved
        t["correct"] += s.correct
        t["wrong"] += s.wrong
        t["blank"] += s.blank
        t["with"] += s.tests_with_result
        t["session"] += s.session_tests
        t["weak"] += s.weak_topics
        topic_count += len(s.topics)
        rows.append(SubjectPerfRow(
            subject_id=s.subject_id, subject_name=s.subject_name, tests_solved=s.tests_solved,
            correct=s.correct, wrong=s.wrong, answered=s.answered, accuracy_pct=s.accuracy_pct,
            topics=[_topic_perf_row(tp) for tp in s.topics], blank=s.blank,
            tests_with_result=s.tests_with_result, session_tests=s.session_tests,
            weak_topics=s.weak_topics,
        ))
    answered = t["correct"] + t["wrong"]
    enterable = t["tests"] - t["session"]
    overall = TopicPerformanceOverall(
        tests_solved=t["tests"], correct=t["correct"], wrong=t["wrong"], answered=answered,
        accuracy_pct=(int(round(100 * t["correct"] / answered)) if answered > 0 else None),
        subject_count=len(rows), topic_count=topic_count, blank=t["blank"],
        tests_with_result=t["with"], session_tests=t["session"],
        result_coverage_pct=(int(round(100 * t["with"] / enterable)) if enterable > 0 else None),
        weak_topics=t["weak"],
    )
    return TopicPerformanceResponse(
        overall=overall, subjects=rows, period=period,
        focus=[_topic_perf_row(x) for x in (focus or [])],
    )


# =============================================================================
# KS1 — Koçluk seansı / değerlendirme kaydı
# =============================================================================

SessionStatusLiteral = Literal["done", "postponed", "cancelled", "no_show"]
SessionChannelLiteral = Literal["in_person", "online", "phone"]


SessionCaptureSourceLiteral = Literal["manual", "voice", "photo"]


class CoachingSessionCreateBody(BaseModel):
    session_date: str  # ISO YYYY-MM-DD
    status: SessionStatusLiteral = "done"
    duration_min: int | None = None
    channel: SessionChannelLiteral | None = None
    agenda: str
    next_change: str | None = None
    coach_note: str | None = None
    mood: int | None = None  # 1-5
    tags: list[str] = []
    capture_source: SessionCaptureSourceLiteral | None = None
    # Haftalık rapor köprüsü (2026-08-19): seans bir rapordan açıldıysa
    report_id: int | None = None
    agenda_items: list[str] = []


class CoachingSessionRow(BaseModel):
    id: int
    session_date: str
    status: SessionStatusLiteral
    status_label: str
    duration_min: int | None = None
    channel: SessionChannelLiteral | None = None
    channel_label: str | None = None
    agenda: str
    next_change: str | None = None
    coach_note: str | None = None
    mood: int | None = None
    tags: list[str]
    auto_snapshot: dict | None = None
    capture_source: str
    report_id: int | None = None
    agenda_items: list[str] = []
    created_at: datetime


class CoachingSessionSummary(BaseModel):
    total: int
    done_count: int
    postponed_count: int
    cancelled_count: int
    no_show_count: int
    last_session_date: str | None = None


class StudentSessionListResponse(BaseModel):
    summary: CoachingSessionSummary
    rows: list[CoachingSessionRow]


class SessionPrefillSubject(BaseModel):
    name: str
    percent_done: int


class SessionPrefillExam(BaseModel):
    title: str
    exam_date: str
    section_label: str
    net: float
    net_pct: int | None = None


class SessionCoveredUnit(BaseModel):
    subject: str
    topic: str
    tests: int


class SessionPrefillResponse(BaseModel):
    """Seans formu 'Bu haftanın verisi' otomatik paneli (Kova 1)."""
    week_planned: int
    week_completed: int
    week_completion_pct: int | None = None
    recent_rate: float
    behind_subjects: list[SessionPrefillSubject]
    latest_exam: SessionPrefillExam | None = None
    exam_count: int
    recent_units: list[SessionCoveredUnit] = []   # Faz 3: son 7 günde işlenen üniteler
    # Haftalık rapor köprüsü (2026-08-19): en güncel raporun gündem maddeleri
    latest_report_id: int | None = None
    latest_report_week: str | None = None         # "12–18 Ağustos" görünümü frontend'de
    latest_report_agenda: list[dict] = []         # [{key,title,detail,severity}] (AI varsa AI)


# =============================================================================
# KS2 — Tahsilat (koç ↔ öğrenci)
# =============================================================================

PaymentMethodLiteral = Literal["cash", "transfer", "other"]
BillingStatusLiteral = Literal["no_rate", "paid", "partial", "pending"]


class RateUpdateBody(BaseModel):
    session_fee: int  # TL, seans başı


class PaymentCreateBody(BaseModel):
    amount: int
    paid_at: str  # ISO YYYY-MM-DD
    method: PaymentMethodLiteral = "cash"
    period_month: str | None = None  # "YYYY-MM"
    note: str | None = None


class PaymentRow(BaseModel):
    id: int
    amount: int
    paid_at: str
    method: PaymentMethodLiteral
    method_label: str
    period_month: str | None = None
    note: str | None = None
    created_at: datetime


class StudentPaymentsResponse(BaseModel):
    rows: list[PaymentRow]
    total_paid: int


class BillingStudentRow(BaseModel):
    student_id: int
    student_name: str
    session_fee: int | None = None
    done_sessions: int
    accrued: int | None = None
    paid: int
    balance: int | None = None
    status: BillingStatusLiteral
    is_active: bool = True   # pasif öğrenci de bu ay aktivitesi varsa listede görünür


class BillingTotals(BaseModel):
    accrued: int
    paid: int
    balance: int


class BillingMonthResponse(BaseModel):
    month: str  # "YYYY-MM"
    rows: list[BillingStudentRow]
    totals: BillingTotals


# =============================================================================
# KS3a — AI yakalama (foto → metin)
# =============================================================================


class AiConsentResponse(BaseModel):
    consented: bool
    consent_at: str | None = None
    ai_premium: bool = False        # AI özellikleri ücretli pakette açık mı
    plan_code: str | None = None    # geçerli plan kodu (UI yükseltme yönlendirmesi)


# --- AI erişim anahtarları + kullanım dökümü (2026-08-03) ---


class AiTogglesResponse(BaseModel):
    """Öğrenci bazında AI erişim durumu (koç yönetir)."""
    student_ai_enabled: bool   # öğrencinin kendi tetiklediği AI (YSA etiket, PDF)
    parent_ai_enabled: bool    # bu öğrencinin velilerinin Rota AI'ı


class AiTogglesBody(BaseModel):
    """Yalnız gönderilen alan değişir (kısmi güncelleme)."""
    student_ai_enabled: bool | None = None
    parent_ai_enabled: bool | None = None


class AiUsageKindRow(BaseModel):
    kind: str
    label: str
    credits: int
    count: int


class AiUsagePersonRow(BaseModel):
    user_id: int | None = None
    name: str
    role_label: str            # Öğrenci · Veli · Koç (sen) · Sistem
    credits: int
    count: int
    last_at: str | None = None


class AiUsageEventRow(BaseModel):
    at: str
    kind_label: str
    credits: int
    actor_name: str


class AiUsageResponse(BaseModel):
    days: int
    total_credits: int
    total_count: int
    kinds: list[AiUsageKindRow]
    persons: list[AiUsagePersonRow]
    events: list[AiUsageEventRow]


class ParsePhotoBody(BaseModel):
    image_base64: str
    media_type: str  # image/jpeg | image/png | image/webp


class ParseVoiceBody(BaseModel):
    audio_base64: str
    media_type: str  # audio/webm | audio/mp4 | audio/ogg | audio/mpeg | audio/wav


class TranscribeResponse(BaseModel):
    """Saf ses→metin dikte sonucu (alan doldurma için)."""
    text: str


class SessionDraftResponse(BaseModel):
    """AI'dan dönen seans form taslağı (KAYDEDİLMEZ — koç onaylar)."""
    agenda: str
    coach_note: str
    next_change: str
    mood: int | None = None
    tags: list[str]


class CoachingInsightResponse(BaseModel):
    """AI koçluk içgörüsü — bir sonraki seans hazırlığı (DB'de cache'lenir — öneri)."""
    summary: str
    agenda_suggestions: list[str]
    psychological_tips: list[str]
    watch_outs: list[str]
    based_on_sessions: int
    generated_at: str | None = None


class CoachingInsightCacheResponse(BaseModel):
    """İçgörü cache okuması — kredi düşmeden DB'den (None = henüz üretilmemiş)."""
    insight: CoachingInsightResponse | None = None
    is_stale: bool = False


# =============================================================================
# Bağımsız koç — Paket (plan) görüntüleme + yükseltme
# =============================================================================


class TeacherPlanOption(BaseModel):
    code: str
    label: str
    short_description: str
    price_monthly_try: int
    max_students: int | None = None   # öğrenci tavanı; null = sınırsız
    tier_rank: int
    ai_included: bool           # bu planda AI premium özellikleri açık mı
    is_current: bool
    is_upgrade: bool            # mevcut plandan yükseltme mi (UI buton)
    is_recommended: bool = False  # öğrenci sayısına en uygun tier


class PlanPaymentIssue(BaseModel):
    kind: str                    # failed | abandoned
    title: str
    detail: str
    plan_code: str | None = None
    plan_label: str | None = None
    cycle: str | None = None     # monthly | academic_year | one_time
    occurred_at: str


class TeacherPlanResponse(BaseModel):
    plan_code: str
    plan_label: str
    is_solo: bool               # bağımsız koç mu (self-serve yükseltme uygun)
    ai_premium: bool            # şu an AI premium açık mı
    trial_active: bool
    trial_days_left: int | None = None
    options: list[TeacherPlanOption]
    note: str | None = None     # kurumlu kullanıcı için açıklama
    # Uygulama-içi abonelik ekranı (Faz 1) — /pricing ile tutarlı tek kaynak.
    # trialing | active | past_due | free | managed | payment_required
    # payment_required = ücretli plan ama abonelik/ödeme kaydı yok (anormal —
    # normalde oluşmaz; oluşursa UI ödeme çağrısı gösterir).
    status: str = "free"
    student_count: int = 0      # bağımsız koçun aktif öğrenci sayısı
    solo_monthly_price: int = 0 # öğrenci sayısına uygun Solo tier aylık ücreti (₺)
    recommended_plan: str = ""  # öğrenci sayısına en uygun solo tier kodu
    annual_paid_months: int = 10  # akademik yıl = N ay öde (2 ay bedava)
    sales_email: str = ""       # manuel aktivasyon iletişimi (pricing.contact)
    subscription_status: str | None = None       # active | canceled | past_due | None
    subscription_period_end: str | None = None  # aktif abonede yenileme tarihi (ISO)
    subscription_cycle: str | None = None        # monthly | academic_year
    # Aboneliğin satın alındığı kanal: iyzico | app_store | manual | None.
    # app_store → web'de "App Store'dan yönetiliyor" notu; mobil IAP ekranı
    # yönetim linki gösterir; iyzico ödeme butonları gizlenir.
    subscription_platform: str | None = None
    # Signup'ta seçilen "14 gün dene" paketinin kodu — trial bitince bu plan'a
    # geçmek için ödeme talep edilir (yoksa solo_free'ye düşer).
    post_trial_plan: str | None = None
    post_trial_plan_label: str | None = None
    # Deneme bitince geçilecek plan'ın aylık AI kredi miktarı — kullanıcıya
    # "Şu an 50 kredi (deneme), Solo Başlangıç'a geçince 1.500/ay" mesajı için.
    post_trial_plan_credits: int | None = None
    # AI kredi durumu — /teacher/plan üst kartında ilerleme çubuğu için
    ai_credits_used: int = 0
    ai_credits_allocated: int = 0
    # Bekleyen ödeme/abonelik talebi var mı (ContactRequest source=subscription_request,
    # status=new). True ise UI "Ödeme talebi gönder" butonunu pasifleştirir +
    # "Talebin alındı" gösterir (tekrar gönderim engellenir).
    has_pending_subscription_request: bool = False
    # Son ödeme denemesi sorunluysa (başarısız / 3D Secure yarım kaldı) sade
    # dille ne olduğu + ne yapılacağı (2026-10-03). Sorun yoksa None.
    last_payment_issue: PlanPaymentIssue | None = None
    # Aktif (iptal edilmemiş) aboneliğin bitişine kalan gün — yenileme çağrısı.
    renewal_days_left: int | None = None


class SubscriptionRequestBody(BaseModel):
    """Koç uygulama-içi abonelik talebi (manuel aktivasyon akışı)."""
    plan: str = "solo_pro"          # solo_pro | solo_elite
    cycle: str = "monthly"          # monthly | academic_year


class SubscriptionRequestResult(BaseModel):
    ok: bool = True
    message: str
    already_pending: bool = False


class SubscriptionCancelBody(BaseModel):
    """İptal-anı neden anketi (Faz 3B, opsiyonel — eski istemci gövdesiz çağırır)."""
    reason_code: str | None = Field(
        default=None,
        pattern="^(price|usage|missing_feature|season_break|student_drop|other)$",
    )
    note: str | None = Field(default=None, max_length=500)


class TrialStatusResponse(BaseModel):
    """Bağımsız koç trial/ödeme-duvarı durumu — teacher-shell banner için."""
    is_solo: bool
    plan_code: str
    plan_label: str
    trial_active: bool
    days_left: int | None = None
    trial_critical: bool            # trial aktif ve ≤3 gün kaldı (uyarı bandı)
    student_count: int
    student_limit: int              # -1 = sınırsız
    over_limit: bool
    paywall: bool                   # ücretsiz+limit aşıldı VEYA past_due → salt-okunur
    subscription_status: str | None = None  # active | past_due | canceled | None
    past_due: bool = False          # abonelik yenilenmedi
    upgrade_target: str | None = None
    # Deneme bitti + signup'ta ücretli paket seçilmişti + henüz ödenmedi →
    # kalıcı (kapatılabilir) "ödemeni tamamla" hatırlatma bandı.
    payment_pending: bool = False
    intended_plan: str | None = None        # signup'ta seçilen paket kodu
    intended_plan_label: str | None = None  # "Patika" vb.
    # Faz 2D — deneme değer sayacı: "değeri gördün" anlatımı (yalnız trial_active
    # iken dolar; hepsi 0 ise banner satır basmaz)
    trial_value: dict | None = None  # {karne, veli, etiket, icgoru, toplam_kredi}
    # 2026-10-02: ücretli paketin kapasitesi aşıldı (uyarı + kısıtlama + teklif)
    capacity_exceeded: bool = False
    recommended_plan: str | None = None     # öğrenci sayısına yeten en küçük paket
    recommended_label: str | None = None
    recommended_monthly: int = 0
    # Kayıtta deneme verilmediyse nedeni (device | phone | email)
    trial_denied_reason: str | None = None
    subscription_platform: str | None = None  # iyzico | app_store | manual


# =============================================================================
# Görev şablonları (TaskTemplate) — sık kullanılan görev kalıpları
# =============================================================================


class TaskTemplateItemModel(BaseModel):
    book_id: int
    section_id: int
    book_name: str
    section_label: str
    planned_count: int


class TaskTemplateModel(BaseModel):
    id: int
    name: str
    type: TaskTypeLiteral
    items: list[TaskTemplateItemModel]
    item_count: int
    total_planned: int
    created_at: datetime


class TaskTemplateListResponse(BaseModel):
    items: list[TaskTemplateModel]


class TaskTemplateItemBody(BaseModel):
    book_id: int
    section_id: int
    planned_count: int


class TaskTemplateCreateBody(BaseModel):
    name: str
    type: TaskTypeLiteral = "test"
    items: list[TaskTemplateItemBody]


class TaskTemplateFromTaskBody(BaseModel):
    name: str


class ApplyTaskTemplateBody(BaseModel):
    template_id: int
    date: str                          # "YYYY-MM-DD"
    scheduled_hour: int | None = None
    is_draft: bool | None = None


# =============================================================================
# WP1 — Weekly Programs (yeni program oluştur akışı, 2026-05-31)
# =============================================================================


class WeeklyProgramOverlapItem(BaseModel):
    """Çakışma uyarısı — UI dialog'unda gösterilir."""
    program_id: int
    label: str
    start_date: str                # "YYYY-MM-DD"
    end_date: str
    overlap_days: int
    task_count_in_overlap: int     # silme kararı için info
    trimmable: bool = False        # eski program yeni başlangıçtan önce bitirilebilir
    trim_to: str | None = None     # kırpılırsa yeni bitiş tarihi
    cut_days: int = 0
    cut_untouched: int = 0
    cut_partial: int = 0
    cut_completed: int = 0
    cut_release_tests: int = 0


class WeeklyProgramItem(BaseModel):
    """Tek program — listede + aktif gösterimde."""
    id: int
    student_id: int
    start_date: str
    end_date: str
    day_count: int                 # (end - start) + 1
    name: str | None
    notes: str | None
    is_active: bool                # bugünü içeriyor mu
    created_at: datetime
    label: str                     # UI'da gösterilecek varsayılan ad
    # Bu programın tarih aralığındaki görev sayısı (taslak dahil). Koç "boş
    # programı sil" kararını buna bakarak verir; 0 ise silme uyarısız yapılır.
    task_count: int = 0


class WeeklyProgramListResponse(BaseModel):
    """GET /api/v2/teacher/students/{id}/programs"""
    student_id: int
    items: list[WeeklyProgramItem]
    active_program_id: int | None  # bugünü içeren
    # Mevcut öğrenci için hatırlatıcı: programa bağlı olmayan görev sayısı
    unlinked_task_count: int
    unlinked_earliest: str | None
    unlinked_latest: str | None


class WeeklyProgramCreateBody(BaseModel):
    """POST /api/v2/teacher/students/{id}/programs"""
    start_date: str                # "YYYY-MM-DD"
    end_date: str
    name: str | None = None
    notes: str | None = None
    # Kullanıcı çakışma uyarısını gördü ve onayladı (advanced)
    allow_overlap: bool = False
    # Önceki program bitmeden yeni program: gerekçe + kalan günler (transfer | refund)
    early_end_reason: str | None = None
    early_end_mode: str | None = None


class WeeklyProgramUpdateBody(BaseModel):
    """POST /api/v2/teacher/students/{id}/programs/{program_id}"""
    start_date: str | None = None
    end_date: str | None = None
    name: str | None = None
    notes: str | None = None
    allow_overlap: bool = False
    early_end_reason: str | None = None
    early_end_mode: str | None = None


class WeeklyProgramDeleteBody(BaseModel):
    """POST /api/v2/teacher/students/{id}/programs/{program_id}/delete"""
    delete_tasks: bool = False     # default: program siler, görevler korunur


class WeeklyProgramWrapLegacyBody(BaseModel):
    """POST /api/v2/teacher/students/{id}/programs/wrap-legacy
    Tek tık "Eski Dönem programı yarat" akışı."""
    name: str | None = None        # default "Eski Dönem"


# ============================ Sınıf dönemleri (P2) ============================


class GradePeriodItem(BaseModel):
    """Öğrencinin bir sınıf dönemi (8. sınıf 2025-26 gibi)."""
    id: int
    grade_level: int | None = None
    is_graduate: bool = False
    grade_label: str
    curriculum_model: str | None = None
    curriculum_label: str | None = None
    track: str | None = None
    academic_year_id: int | None = None
    academic_year_name: str | None = None
    started_on: str
    ended_on: str | None = None
    is_current: bool
    # Sınırın doğru çizilip çizilmediğini koç bir bakışta görsün diye:
    task_count: int = 0
    exam_count: int = 0


class GradePeriodListResponse(BaseModel):
    student_id: int
    periods: list[GradePeriodItem] = []


class GradePeriodUpdateBody(BaseModel):
    """POST /api/v2/teacher/students/{id}/grade-periods/{period_id}"""
    started_on: str        # YYYY-MM-DD


class GradePeriodMutationResult(BaseModel):
    student_id: int
    period_id: int | None = None
    message: str


# ============================== Kitap arşivi (P4) =============================


class BookArchiveBody(BaseModel):
    """POST /api/v2/teacher/students/{id}/books/archive"""
    book_ids: list[int] = []
    archived: bool = True          # False = arşivden çıkar


class BookArchiveResult(BaseModel):
    student_id: int
    changed: int
    archived_count: int
    message: str


class ArchiveCandidateItem(BaseModel):
    book_id: int
    book_name: str
    subject_name: str | None = None
    assigned_on: str | None = None
    total_tests: int = 0
    completed_tests: int = 0
    reserved_tests: int = 0


class ArchiveCandidatesResponse(BaseModel):
    """Sınıf yükseltme sonrası 'geçen dönemin kitaplarını arşivleyelim mi?' adımı."""
    student_id: int
    period_started_on: str | None = None
    period_label: str | None = None
    candidates: list[ArchiveCandidateItem] = []


# ========================= Sınıf geçişi önizlemesi (P5) =======================


class TransitionPreviewResponse(BaseModel):
    """GET /api/v2/teacher/students/{id}/transition-preview

    Yükseltme uygulanırsa NE OLACAĞINI önceden gösterir; hiçbir şeyi değiştirmez.
    """
    student_id: int
    current_grade_label: str
    current_curriculum: str | None = None
    current_curriculum_label: str | None = None
    target_grade_label: str
    target_curriculum: str | None = None
    target_curriculum_label: str | None = None
    # Müfredat modeli değişiyor mu (8→9 LGS→Maarif gibi)
    model_changes: bool = False
    needs_wizard: bool = False
    # P2 — açılacak dönemin sınırı + geçen döneme yazılacak veri
    period_boundary: str
    previous_period_label: str | None = None
    previous_task_count: int = 0
    previous_exam_count: int = 0
    # P4 — arşiv adayları
    archive_candidates: list[ArchiveCandidateItem] = []
    notes: list[str] = []


class ExamNotifyParentsResult(BaseModel):
    """POST /api/v2/teacher/exams/{id}/notify-parents"""
    exam_id: int
    queued: int                       # GERÇEKTEN kuyruğa giren (suppressed hariç)
    suppressed: int = 0               # velinin kapattığı bildirimler
    notified_at: str | None = None    # yalnız gerçek gönderim olduysa damga
    message: str


# --- Deneme duyurusu: gönderim öncesi önizleme + koç düzenlemesi (2026-09-10) --


class ExamNotifyParentsBody(BaseModel):
    """Koçun önizlemede düzenlediği içerik.

    İkisi de opsiyonel — gövdesiz POST eski davranışı korur (kural motorunun
    ürettiği metin + ders tablosu). Mobil/eski istemciler etkilenmez.
    """
    #: None = kural motorunun önerisi. [] = yorumsuz (yalnız sayılar) gider.
    narrative: list[str] | None = None
    #: Ders kırılımı tablosu maile girsin mi.
    include_subjects: bool = True
    #: Geçmiş denemelerle karşılaştırma tablosu (aynı tür, son 4 deneme).
    include_history: bool = True
    #: "Nerede net kazanabilir?" — net fırsatı tablosu.
    include_opportunities: bool = True
    #: Hedef net · genel ortalama · tahmini puan kutuları (2026-10-02).
    include_goal: bool = True


class ExamParentPreviewSubject(BaseModel):
    name: str
    correct: int
    wrong: int
    blank: int
    net: float
    questions: int
    #: Müfredata bağlanmamış satır (ham belge başlığı) — koç uyarılır.
    unmatched: bool = False
    #: Denemenin bu dersteki genel ortalaması (karneden / koç girişi).
    avg: float | None = None


class ExamParentPreviewGoal(BaseModel):
    """Hedef net · genel ortalama · tahmini puan (veri yoksa alan None)."""
    target_net_text: str | None = None
    target_reached: bool = False
    target_gap_text: str | None = None
    target_progress_pct: float | None = None
    target_date_tr: str | None = None
    avg_label: str | None = None
    avg_total_text: str | None = None
    avg_diff_text: str | None = None
    avg_direction: str | None = None      # above | below | equal
    score_label: str | None = None
    score_text: str | None = None
    karne_score_text: str | None = None


class ExamParentPreviewOpportunity(BaseModel):
    """Bir konu kapanırsa deneme başına kazanılacak net."""
    subject: str
    topic: str
    gain: float
    gain_text: str
    wrong: int = 0
    blank: int = 0


class ExamParentPreviewHistoryExam(BaseModel):
    title: str
    date_tr: str
    net_text: str
    is_current: bool = False


class ExamParentPreviewHistoryRow(BaseModel):
    subject: str
    #: Sütun başına net (sırayla); veri yoksa None → mailde "—".
    nets: list[str | None] = []
    #: up | down | flat | None — son iki dolu hücrenin karşılaştırması.
    direction: str | None = None


class ExamParentPreviewHistory(BaseModel):
    exams: list[ExamParentPreviewHistoryExam] = []
    rows: list[ExamParentPreviewHistoryRow] = []
    totals: list[str] = []
    has_data: bool = False


class ExamParentPreviewRecipient(BaseModel):
    parent_id: int
    name: str
    #: True ise bu veliye GİTMEZ; sebebi `blocked_label`.
    blocked: bool = False
    blocked_label: str | None = None


class ExamParentPreviewResponse(BaseModel):
    """GET /api/v2/teacher/exams/{id}/parent-preview — gönderim YOK, salt okuma."""
    exam_id: int
    student_id: int
    student_name: str
    exam_title: str
    exam_date: str | None = None
    exam_date_tr: str = "—"
    section_label: str = "—"

    net: float = 0.0
    net_text: str = "0,00"
    correct: int = 0
    wrong: int = 0
    blank: int = 0
    total_questions: int = 0

    delta_direction: str | None = None      # up | down | flat | None
    delta_text: str | None = None
    prev_title: str | None = None
    prev_net_text: str | None = None
    prev_date_tr: str | None = None

    subjects: list[ExamParentPreviewSubject] = []
    #: Kural motorunun önerdiği cümleler — koç düzenler/siler/ekler.
    narrative: list[str] = []

    #: "Nerede net kazanabilir?" — koç panelindeki tabloyla AYNI servis.
    opportunities: list[ExamParentPreviewOpportunity] = []
    opportunity_total_text: str | None = None
    opportunity_exam_count: int = 0
    #: Geçmiş denemelerle karşılaştırma (aynı tür; <2 deneme varsa boş).
    history: ExamParentPreviewHistory | None = None
    #: Hedef · ortalama · tahmini puan kutuları (yoksa None).
    goal: ExamParentPreviewGoal | None = None

    recipients: list[ExamParentPreviewRecipient] = []
    #: Gerçekten gidecek veli sayısı (bastırılanlar hariç).
    deliverable_count: int = 0
    already_notified: bool = False
    notified_at: str | None = None
    #: True → içerik veliye GİDEN mailden okundu (kural motorunun tazesi değil).
    is_sent_snapshot: bool = False
    #: Koçun düzenleme sınırları (UI aynı sayıyı gösterir).
    max_lines: int = 12
    max_line_length: int = 500
CurriculumTopicItem.model_rebuild()


class PageLastRange(BaseModel):
    page_from: int
    page_to: int
    date: str | None = None
    note: str | None = None
    source: str  # gorev | havuz


class PageSuggestionResponse(BaseModel):
    """Sayfa birimli kaynaksız görev için "kaldığı yer" (2026-10-22)."""
    last: PageLastRange | None = None
    next_from: int | None = None
    notes: list[str] = []


class StudentDataDeleteBody(BaseModel):
    reason: str | None = None


class StudentDataDeleteStatus(BaseModel):
    student_id: int
    request_id: int | None
    scheduled_at: datetime | None
    source: str | None
    can_cancel: bool

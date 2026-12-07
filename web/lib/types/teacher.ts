/**
 * Manuel TypeScript tipleri — `/api/v2/teacher/*` için.
 *
 * Pydantic şemalarıyla (`app/routes/api_v2/schemas/teacher.py`) birebir aynı.
 *
 * Bu modül SADECE okuma + mutation body/result tiplerini içerir — hook
 * imzalarında kullanılır. Mutation hook'ları Paket 7'de eklenir.
 */
import type { TaskStatus, TaskType, BookType } from "@/lib/types/student";
import type { PeriodFilterMeta } from "@/lib/types/period";

export type { TaskStatus, TaskType, BookType };

// =============================================================================
// Ortak literal'lar
// =============================================================================

export type WarningLevel = "green" | "amber" | "red";
export type RiskLevel = "ok" | "medium" | "high" | "critical";
export type RequestType = "change" | "replace" | "remove" | "question" | "add";
export type RequestStatus =
  | "pending"
  | "approved"
  | "rejected"
  | "withdrawn"
  | "resolved";
export type Track = "sayisal" | "ea" | "sozel" | "dil";
export type GraduateMode = "full_time" | "dershane";
export type ParentRelation = "anne" | "baba" | "vasi" | "diger";

// =============================================================================
// TR etiketler — UI'da enum.value göstermek yerine
// =============================================================================

export const WARNING_LABELS_TR: Record<WarningLevel, string> = {
  green: "Yolunda",
  amber: "Uyarı",
  red: "Kritik",
};

export const RISK_LABELS_TR: Record<RiskLevel, string> = {
  ok: "İyi",
  medium: "Orta",
  high: "Yüksek",
  critical: "Kritik",
};

export const REQUEST_TYPE_LABELS_TR: Record<RequestType, string> = {
  change: "Sayı değiştir",
  replace: "Kaynağı değiştir",
  remove: "Çıkar",
  question: "Soru / not",
  add: "Ekle",
};

export const REQUEST_STATUS_LABELS_TR: Record<RequestStatus, string> = {
  pending: "Bekliyor",
  approved: "Onaylandı",
  rejected: "Reddedildi",
  withdrawn: "Geri çekildi",
  resolved: "Cevaplandı",
};

export const TRACK_LABELS_TR: Record<Track, string> = {
  sayisal: "Sayısal",
  ea: "Eşit Ağırlık",
  sozel: "Sözel",
  dil: "Dil",
};

export const GRADUATE_MODE_LABELS_TR: Record<GraduateMode, string> = {
  full_time: "Tam zamanlı",
  dershane: "Dershane",
};

export const PARENT_RELATION_LABELS_TR: Record<ParentRelation, string> = {
  anne: "Anne",
  baba: "Baba",
  vasi: "Vasi",
  diger: "Diğer",
};

// =============================================================================
// Dashboard
// =============================================================================

export interface RiskRow {
  student_id: number;
  full_name: string;
  level: RiskLevel;
  reasons: string[];
}

export interface DashboardRequest {
  id: number;
  student_id: number;
  student_name: string;
  type: RequestType;
  task_id: number | null;
  task_title: string | null;
  created_at: string;
}

export interface TeacherDashboardResponse {
  student_count: number;
  active_student_count: number;
  at_risk_count: number;
  at_risk_critical: number;

  pending_requests_count: number;
  /** Görülmemiş soru/not mesajı — onay beklemez. */
  open_question_count?: number;

  today_planned: number;
  today_completed: number;
  week_planned: number;
  week_completed: number;
  week_completion_rate: number;

  // GÖREV-bazlı (görev/test/deneme AYRI)
  gorev_today_total: number;
  gorev_today_done: number;
  gorev_week_total: number;
  gorev_week_done: number;
  gorev_week_rate: number;
  test_week_planned: number;
  test_week_completed: number;

  fleet_red: number;
  fleet_amber: number;
  fleet_green: number;

  top_5_at_risk: RiskRow[];
  recent_requests: DashboardRequest[];
}

// =============================================================================
// Öğrenci listesi + detay
// =============================================================================

export interface TeacherStudentListItem {
  id: number;
  full_name: string;
  email: string;
  grade_level: number | null;
  is_active: boolean;
  is_paused?: boolean;        // mola modu (takip duraklatıldı)
  pause_label?: string | null; // mola gerekçesi
  is_graduate?: boolean;
  last_login_at: string | null;
  /** Şube ("10-A") — süzme + toplu işlem anahtarı. */
  class_group?: string | null;
  worst_warning_level: WarningLevel;
  worst_warning_title: string | null;
  worst_warning_detail: string | null;
  today_planned: number;
  today_completed: number;
  today_gorev_total?: number;
  today_gorev_done?: number;
  week_pct: number;
  /** Son 7 gün (bugün dahil) GÖREV tamamlama — etkinlik görevleri dahil. */
  week_gorev_total?: number;
  week_gorev_done?: number;
  /** Havuz öğrencisi: dönem durumu — doluysa "Son 7 gün" yerine dönem yüzdesi gösterilir. */
  pool?: PoolStatus | null;
  has_pending_request: boolean;
  /** KVKK: verilerin silineceği an (pasif öğrenci). */
  deletion_scheduled_at?: string | null;
  /** "request" = silme talebi (30 gün) · "retention" = koçluk bittikten 3 ay sonra */
  deletion_source?: "request" | "retention" | null;
  /** Açık (iptal edilebilir) silme talebi var mı. */
  deletion_request_pending?: boolean;
  /** risk_analysis seviyesi (özet kutuları + risk süzgeci ile aynı). Pasifte null. */
  risk_level?: "critical" | "warning" | "ok" | null;
}

/** Liste üstü durum özeti — risk süzgeci hariç diğer süzgeçlere uyar. */
export interface StudentListSummary {
  critical: number;
  warning: number;
  ok: number;
  paused: number;
  inactive: number;
  pending_requests: number;
}

export interface TeacherStudentListResponse {
  items: TeacherStudentListItem[];
  total: number;
  page: number;
  page_size: number;
  has_next: boolean;
  /** Şube seçicisi: durum süzgecine uyan öğrencilerde şubeler (null = şubesiz). */
  class_groups?: { class_group: string | null; count: number }[];
  summary?: StudentListSummary;
}

export interface StudentClassGroupResult {
  updated_count: number;
  class_group: string | null;
  skipped_invalid_ids: number[];
}

export interface StudentBriefProfile {
  id: number;
  full_name: string;
  email: string;
  grade_level: number | null;
  is_active: boolean;
  is_paused?: boolean;        // mola modu (koçun koyduğu mola)
  pause_label?: string | null; // "Koçluğa ara verdi" · "Yaz molası" · "Henüz başlamadı"
  pause_reason?: string | null;
  paused_at?: string | null;
  /** Program modu: gün-gün (varsayılan) ya da haftalık görev havuzu (dershane) */
  program_mode?: "gun_gun" | "havuz";
  is_graduate: boolean;
  class_group?: string | null;
  institution_id: number | null;
  teacher_id: number | null;
  last_login_at: string | null;
  created_at: string | null;
  // Paket 3.5b — header rozetleri için (Jinja student_detail.html:5-75 parite)
  display_grade_label?: string | null;
  track?: Track | null;
  track_label?: string | null;
  track_required?: boolean;
  track_missing?: boolean;
  curriculum_model?: "lgs" | "klasik_lise" | "maarif_lise" | null;
  curriculum_label?: string | null;
  exam_target?: string | null;
  exam_label?: string | null;
  exam_date?: string | null;
  graduate_mode?: GraduateMode | null;
  academic_year_name?: string | null;
}

export interface StudentPauseResult {
  student: StudentBriefProfile;
  released_tests: number;   // mola açılışında serbest kalan ölü rezerv (test)
  released_items: number;
}

export interface StudentProgramSummary {
  today_planned: number;
  today_completed: number;
  today_pct: number;
  week_planned: number;
  week_completed: number;
  week_pct: number;
  consistency_7d: number;
  hit_rate_7d: number;
  rate_7d?: number;
  // Görev-bazlı (etkinlik/"Diğer" dahil) — Durum Özeti + KPI "X/Y görev"
  today_tasks_total?: number;
  today_tasks_done?: number;
  today_task_pct?: number;
  week_tasks_total?: number;
  week_tasks_done?: number;
  week_task_pct?: number;
  /** Havuz öğrencisi: dönem durumu (görev bazlı sayılar havuzda %100'e yapışır). */
  pool?: PoolStatus | null;
}

/** Havuz öğrencisinin dönem durumu (backend pool_metrics.PoolStatus). */
export interface PoolStatus {
  period_id: number;
  is_open: boolean;
  status: string;
  opened_on: string;
  expected_next_on: string | null;
  closed_on: string | null;
  total_units: number;
  done_units: number;
  pct: number;
  day_no: number;
  days_planned: number;
  pool_days_7: number;
  active_days_7: number;
  idle_streak: number;
  last_active: string | null;
}

export interface GorevSubjectItem {
  subject_name: string;
  gorev_total: number;
  gorev_done: number;
  pct: number;            // görev tamamlama %
  test_planned: number;   // o derste test (soru) hacmi
  test_completed: number;
}

export interface GorevDenemeItem {
  title: string;
  subject?: string | null;
  category: "deneme" | "tam_deneme" | string;
  planned: number;        // soru sayısı
  completed: number;
  done: boolean;
}

export interface GorevBreakdown {
  gorev_total: number;
  gorev_done: number;
  gorev_pct: number;      // 0..100
  test_planned: number;   // soru bankası test hacmi (deneme HARİÇ)
  test_completed: number;
  deneme_planned: number; // branş + tam deneme (AYRI)
  deneme_completed: number;
  deneme_count: number;
  deneme_done: number;
  etkinlik_count: number;
  etkinlik_done: number;
  subjects: GorevSubjectItem[];
  denemeler: GorevDenemeItem[];
}

export interface StudentActivePhase {
  kind: "regular" | "winter_break" | "summer_camp" | "exam_prep" | string;
  kind_label: string;
  kind_badge: string;
  name: string;
  start_date: string;
  end_date: string;
}

export interface WarningItem {
  level: string;          // red | amber | green
  code: string;
  title: string;
  detail: string;
  link: string;           // /teacher/students/{id}/<sayfa>
  link_label: string;
  evidence?: WarningEvidence[];
}

/** Uyarının kanıt satırı (neden üretildi): etiket → değer. */
export interface WarningEvidence {
  label: string;
  value: string;
}

export interface TeacherStudentDetailResponse {
  student: StudentBriefProfile;
  program_summary: StudentProgramSummary;
  worst_warning_level: WarningLevel;
  warnings: string[];
  warning_items?: WarningItem[];
  /** Bayrak motoru: bastırılan belirtiler + bilgi sinyalleri. */
  extra_items?: WarningItem[];
  /** Bayrak motoru: iyi gidenler. */
  good_items?: WarningItem[];
  /** Tek cümle durum özeti. */
  headline?: string;
  pending_request_count: number;
  // Paket 3.5b
  active_phase?: StudentActivePhase | null;
  week_anchor?: string | null;
  anchor_is_manual?: boolean;
  has_active_program?: boolean;
  gorev_today?: GorevBreakdown | null;
  gorev_week?: GorevBreakdown | null;
}

export interface SetWeekAnchorBody {
  // "clear" → manuel anchor sıfırla; YYYY-MM-DD → set
  anchor: string;
}

export interface SetWeekAnchorResult {
  anchor: string | null;
  is_manual: boolean;
}

// =============================================================================
// Polling + me
// =============================================================================

export interface TeacherBadgesResponse {
  pending_request_count: number;
  at_risk_count: number;
  support_answered_count: number;
  support_inbox_pending: number;
  /** Test sayısı yazılmış ama konuya/kaynağa bağlanmamış görev (2026-10-16) */
  unlinked_test_tasks: number;
  checked_at: string;
}

export interface TeacherMeResponse {
  id: number;
  full_name: string;
  email: string;
  institution_id: number | null;
  plan: string | null;
  student_count: number;
  active_student_count: number;
}

// =============================================================================
// Görev (öğretmen perspektifi)
// =============================================================================

export interface TeacherTaskItem {
  id: number;
  book_id: number;
  book_name: string;
  book_type?: string | null;       // BookType.value — birim (test/deneme/soru)
  subject_id: number | null;
  subject_name: string | null;
  section_id: number;
  section_label: string | null;
  topic_name: string | null;
  /** Kaynaksız konu kalemi: kitap yok ama müfredat konusu var → TEST birimi (deneme değil) */
  topic_id?: number | null;
  /** Müfredat konusu: kitaplı → bölümün konusu · kaynaksız → kalem konusu */
  curriculum_topic_id?: number | null;
  planned_count: number;
  completed_count: number;
  section_total_tests: number;
  section_reserved_count: number;
  section_completed_count: number;
  section_remaining: number;
  // Opsiyonel sonuç — öğrenci girdiyse veya koç düzelttiyse.
  correct_count: number | null;
  wrong_count: number | null;
  blank_count: number | null;
  /** Deneme kalemi (D1): 'brans' | 'genel'; 1 kalem = 1 deneme. */
  exam_kind?: "brans" | "genel" | null;
  exam_section?: string | null;
  /** Deneme başına soru (koçun başlangıç değeri; öğrenci esnek değiştirir). */
  question_count?: number | null;
  /** Birim (2026-10-22): kaynaksız konulu kalemde test | soru | sayfa + sayfa aralığı */
  unit?: ItemUnit;
  page_from?: number | null;
  page_to?: number | null;
  /** D2: süre (dk) · net (sonuç girildiyse) · çözüldü ama sonuç bekliyor */
  duration_minutes?: number | null;
  net?: number | null;
  result_pending?: boolean;
  combined_into_id?: number | null;
  combined_count?: number | null;
  /** Birleşik branş denemesi grubu ("TYT Fen Bilimleri") — tek derse bağlı değil */
  exam_group?: string | null;
}

export interface TaskItemResultBody {
  completed: number;
  correct?: number | null;
  wrong?: number | null;
  blank?: number | null;
}

export interface TaskSingleItemEditBody {
  date: string;
  scheduled_hour: number | null;
  type: TaskType;
  period?: TaskPeriod | null;        // zaman dilimi (Sabah/Öğle/Akşam/null)
  /** Kitaplı kalemde dolu; KAYNAKSIZ kalemde null + topic_id (2026-10-22). */
  book_id: number | null;
  section_id: number | null;
  topic_id?: number | null;
  /** Kaynaksız kalemde kitap adı notu (sayaca bağlanmaz). */
  label?: string | null;
  unit?: ItemUnit | null;
  page_from?: number | null;
  page_to?: number | null;
  planned_count: number;
  notes?: string | null;
  link_url?: string | null;
  allow_over_capacity?: boolean;
  /** Kaynak değişiyorsa çözülen testleri de yeni bölüme taşı (2026-10-08). */
  move_completed?: boolean;
  /** Koçun düzelttiği çözülen sayısı (0..planned). Gönderilmezse dokunulmaz. */
  completed_count?: number | null;
}

export type TaskPeriod = "morning" | "noon" | "evening";

export interface TeacherTask {
  id: number;
  student_id: number;
  date: string;
  type: TaskType;
  status: TaskStatus;
  title: string;
  scheduled_hour: string | null;
  period: TaskPeriod | null;       // M6 — opsiyonel periyot
  order: number;
  is_draft: boolean;
  notes: string | null;
  // Etkin bağlantı (video vb.) — kolon > notes içindeki URL (2026-09-16)
  link_url?: string | null;
  // Video Sepeti'nden konan videolar (çoklu link) — boşsa link_url tek bağlantı
  videos?: TaskVideoRef[];
  items: TeacherTaskItem[];
  planned_count: number;
  completed_count: number;
  pct: number;
  solved_count?: number | null;    // kalemsiz (etkinlik) görevde öğrencinin çözdüğü soru
  has_pending_request: boolean;
  // Serbest iş bloğu bağı (Katman 3)
  work_block_id?: number | null;
  work_block_title?: string | null;
  work_block_unit?: string | null;
  activity_topic_id?: number | null;
  activity_topic_name?: string | null;
  // Bloğu silinmiş görev → DENEME değil 'Diğer' gösterilir.
  block_detached?: boolean;
}

// --------------------------- Serbest iş bloğu (Katman 3) ---------------------

export interface WorkBlock {
  id: number;
  title: string;
  subject_id: number | null;
  subject_name: string | null;
  total_count: number;
  unit: string;                     // test | soru | deneme
  note: string | null;
  status: string;                   // active | done | archived
  distributed: number;              // bloğa bağlı görevlerin planlananı
  completed: number;                // bağlı görevlerde çözülen
  remaining: number;                // max(0, total - distributed)
  task_count: number;
  created_at: string;
  archived_at: string | null;
}

export interface WorkBlockListResponse {
  items: WorkBlock[];
}

export interface WorkBlockCreateBody {
  title: string;
  total_count: number;
  unit?: string;
  subject_id?: number | null;
  note?: string | null;
}

export interface WorkBlockUpdateBody {
  title?: string;
  total_count?: number;
  unit?: string;
  subject_id?: number | null;
  note?: string | null;
  status?: string;
}

export interface TeacherWeekNote {
  id: number;
  body: string;
  order: number;
  is_done: boolean;
}

export interface TeacherStudentDayResponse {
  student_id: number;
  date: string;
  is_today: boolean;
  is_future: boolean;
  is_past: boolean;
  prev_date: string;
  next_date: string;
  tasks: TeacherTask[];
  today_planned: number;
  today_completed: number;
  today_pct: number;
  gorev?: GorevBreakdown | null;
  day_note?: string;               // öğrencinin günlük düşünce notu (salt-okuma)
}

export interface TeacherDaySubjectSummary {
  subject_id: number;
  subject_name: string;
  task_count: number;
  tests: number;
  denemeler: number;
  /** Birleşik branş denemesi grubu (TYT Fen Bilimleri) — gerçek ders değil */
  is_group?: boolean;
}

export interface TeacherSuggestionInline {
  book_id: number;
  book_name: string;
  book_type: string;
  section_id: number;
  section_label: string;
  subject_id: number;
  subject_name: string;
  topic_name: string | null;
  planned_count: number;
  remaining: number;
  confidence: number;
  confidence_label: string;
  score: number;
  reasons: string[];
}

export interface TeacherActivePhase {
  kind: string;
  kind_label: string;
  kind_badge: string;
  capacity_multiplier: number;
  is_no_school: boolean;
}

export interface TeacherStudentWeekDay {
  date: string;
  dow_label: string;
  is_today: boolean;
  is_future: boolean;
  is_past: boolean;
  tasks_count: number;
  planned: number;
  completed: number;
  pct: number;
  // Görev/test/deneme ayrımı
  test_planned?: number;
  test_completed?: number;
  /** Çözülen SORU (kalemsiz göreve girilen; test değil). */
  question_completed?: number;
  deneme_planned?: number;
  deneme_completed?: number;
  deneme_count?: number;
  etkinlik_count?: number;
  tasks: TeacherTask[];
  // Paket 3.5a parity (server defaults exist for backward compat)
  draft_count?: number;
  subject_summary?: TeacherDaySubjectSummary[];
  suggestions?: TeacherSuggestionInline[];
}

export interface WeeklyProgramItem {
  id: number;
  student_id: number;
  start_date: string;            // "YYYY-MM-DD"
  end_date: string;
  day_count: number;
  name: string | null;
  notes: string | null;
  is_active: boolean;
  created_at: string;
  label: string;
  /** Bu programın tarih aralığındaki görev sayısı (taslak dahil) — 0 = boş program. */
  task_count: number;
}

export interface WeeklyProgramOverlapItem {
  program_id: number;
  label: string;
  start_date: string;
  end_date: string;
  overlap_days: number;
  task_count_in_overlap: number;
  trimmable?: boolean;
  trim_to?: string | null;
  cut_days?: number;
  cut_untouched?: number;
  cut_partial?: number;
  cut_completed?: number;
  cut_release_tests?: number;
}

export interface WeeklyProgramListResponse {
  student_id: number;
  items: WeeklyProgramItem[];
  active_program_id: number | null;
  unlinked_task_count: number;
  unlinked_earliest: string | null;
  unlinked_latest: string | null;
}

export interface WeeklyProgramCreateBody {
  start_date: string;
  end_date: string;
  name?: string | null;
  notes?: string | null;
  allow_overlap?: boolean;
  early_end_reason?: string | null;
  early_end_mode?: "transfer" | "refund" | null;
}

export interface WeeklyProgramUpdateBody {
  start_date?: string | null;
  end_date?: string | null;
  name?: string | null;
  notes?: string | null;
  allow_overlap?: boolean;
  early_end_reason?: string | null;
  early_end_mode?: "transfer" | "refund" | null;
}

export interface TeacherStudentWeekResponse {
  student_id: number;
  start_date: string;
  end_date: string;
  prev_start: string;
  next_start: string;
  week_start_anchor: string;
  days: TeacherStudentWeekDay[];
  total_planned: number;
  total_completed: number;
  total_pct: number;
  notes: TeacherWeekNote[];
  // Paket 3.5a parity
  week_anchor?: string | null;
  anchor_is_manual?: boolean;
  week_draft_total?: number;
  maturity_value?: number;
  /** Öneri isabeti (0..1): koçun verdiği bölüm ekrandaki önerilerde miydi — gece ölçümü */
  rec_hit_rate?: number | null;
  rec_hit_items?: number | null;
  maturity_label?: string;
  weeks_observed?: number;
  days_observed?: number;
  active_phase?: TeacherActivePhase | null;
  track_required?: boolean;
  track_missing?: boolean;
  track_label?: string | null;
  // WP2 — Program-aware ek alanlar
  active_program_id?: number | null;
  current_program_id?: number | null;
  current_program_label?: string | null;
  current_program_name?: string | null;
  current_program_day_count?: number | null;
  programs?: WeeklyProgramItem[];
  unlinked_task_count?: number;
  unlinked_earliest?: string | null;
  unlinked_latest?: string | null;
}

// "Veliye duyur" gönderim öncesi önizleme — veliye gidecek tam içerik (ders gruplu)
export interface ParentProgramPreviewItem {
  book: string;
  section: string;
  planned: number;
  completed: number;
}
export interface ParentProgramPreviewGroup {
  subject: string;
  items: ParentProgramPreviewItem[];
  total_planned: number;
}
export interface ParentProgramPreviewActivity {
  title: string;
  type: TaskType;
}
export interface ParentProgramPreviewDeneme {
  title: string;
  planned: number;
  completed: number;
  is_tam: boolean;                 // true → birim "soru"; false → "deneme"
}
export interface ParentProgramPreviewDay {
  day_iso: string;
  day_name: string;
  day_label: string;
  has_tasks: boolean;
  subject_groups: ParentProgramPreviewGroup[];
  denemeler: ParentProgramPreviewDeneme[];
  activities: ParentProgramPreviewActivity[];
  total_planned: number;           // yalnız soru bankası (deneme HARİÇ)
  gorev_total: number;
  test_planned: number;
  deneme_count: number;
}
export interface ParentProgramPreviewExam {
  title: string;
  date_iso: string | null;
  net: number | null;
  correct: number;
  wrong: number;
  blank: number;
  section: string | null;
}
export interface ParentProgramPreviewRecipient {
  name: string;
  email: boolean;
  whatsapp: boolean;
  recently_notified: boolean;
}
export interface ParentProgramPreviewResponse {
  student_id: number;
  student_name: string;
  week_start: string;
  week_end: string;
  total_tasks: number;
  daily_breakdown: ParentProgramPreviewDay[];
  recent_exams: ParentProgramPreviewExam[];
  recipients: ParentProgramPreviewRecipient[];
  has_recipients: boolean;
}

// =============================================================================
// Paket 3.5a — Mutation body'leri + ek response tipleri
// =============================================================================

export interface WeekNoteAddBody {
  week_start: string;
  body: string;
}

export interface WeekNoteToggleResult {
  id: number;
  is_done: boolean;
}

export interface PublishDayBody {
  task_date: string;
}

export interface PublishWeekBody {
  week_start: string;
  program_id?: number | null;
}

export interface PublishResult {
  published_count: number;
  week_draft_total: number;
}

export interface TasksReorderBody {
  task_date: string;
  task_ids: number[];
}

export interface TasksReorderResult {
  reordered_count: number;
}

export interface NotifyParentsBody {
  week_start: string;
  program_id?: number | null;
}

export interface NotifyParentsResult {
  fired: number;
  skipped_recent: number;
  no_tasks: boolean;
  message: string;
}

// Sidebar — 3 seviyeli

export interface SidebarSection {
  id: number;
  label: string;
  topic_name: string | null;
  total: number;
  completed: number;
  reserved: number;
  remaining: number;
  /** Bu üniteye verilen en son görevin tarihi (YYYY-MM-DD) */
  last_task_date?: string | null;
}

export interface SidebarBook {
  id: number;
  name: string;
  type: string;
  total: number;
  completed: number;
  reserved: number;
  remaining: number;
  sections: SidebarSection[];
  /** Kaldığı yer: kitapta en son görev verilen ünite */
  last_section_id?: number | null;
  last_section_label?: string | null;
  last_task_date?: string | null;
}

export interface SidebarSubjectSummary {
  total: number;
  completed: number;
  reserved: number;
  remaining: number;
  books_count: number;
}

export interface SidebarSubject {
  id: number;
  name: string;
  summary: SidebarSubjectSummary;
  books: SidebarBook[];
}

export interface SidebarResponse {
  subjects: SidebarSubject[];
  focused_subject_id: number | null;
  grand_total: number;
  grand_completed: number;
  grand_reserved: number;
  grand_remaining: number;
}

// Cascade form

export interface BookOption {
  id: number;
  name: string;
}

export interface BookOptionsResponse {
  items: BookOption[];
  subject_id: number | null;
}

// Görev formu Video/Özet/Tekrar/Diğer için — kitap atanma şartı olmadan
// öğrencinin müfredat havuzundaki tüm dersler.
export interface SubjectBrief {
  id: number;
  name: string;
}

export interface SubjectListResponse {
  items: SubjectBrief[];
}

export interface SectionOption {
  id: number;
  label: string;
  topic_name: string | null;
  remaining: number;
  total: number;
}

export interface SectionOptionsResponse {
  items: SectionOption[];
  is_deneme: boolean;
}

export interface SectionStatsResponse {
  section_id: number;
  section_label: string;
  book_name: string;
  topic_name: string | null;
  total: number;
  completed: number;
  reserved: number;
  remaining: number;
}

export interface ReviewStruggleChip {
  card_id: number;
  topic_name: string;
  state: string;
  lapse_count: number;
  score: number;
  reasons: string[];
}

export interface ReviewStruggleResponse {
  items: ReviewStruggleChip[];
  target_date: string;
  subject_id: number;
}

// =============================================================================
// Mutation body'leri — Paket 7'de kullanılacak (şimdilik referans)
// =============================================================================

/** Müfredat panelindeki bir kaynak. */
export interface BoardSourceItem {
  book_id: number;
  book_name: string;
  section_id: number;
  section_label: string;
  total: number;
  remaining: number;
  full: boolean;
  /** O bölümde çözülmüş test — "devam ettiğimiz kaynak" işareti */
  completed: number;
  /** Sistemin önerdiği kaynak (listede ilk) — koç yine de satırdan seçer */
  recommended: boolean;
}

/** Müfredat panelindeki konu kartı — kapatma kararının tüm girdileri. */
export interface BoardTopicItem {
  topic_id: number;
  name: string;
  order: number;
  unit_name: string | null;
  status: string;
  closed: boolean;
  closed_at: string | null;
  tests_solved: number;
  correct: number;
  wrong: number;
  /** D/Y girilmemişse null — doğruluk UYDURULMAZ */
  accuracy_pct: number | null;
  last_solved_at: string | null;
  sourceless_completed: number;
  remaining: number;
  exam_wrong: number;
  open_wrongs: number;
  /** ready | caution | none — ipucu, KARAR değil */
  readiness: string;
  readiness_note: string;
  sources: BoardSourceItem[];
}

/** Müfredata bağlı olmayan bölüm — sayıma girmez, koç eşleştirmeli (2026-09-08). */
export interface BoardUnmappedSectionItem {
  section_id: number;
  label: string;
  test_count: number;
  book_id: number;
  book_name: string;
}

export interface BoardSubjectItem {
  subject_id: number;
  name: string;
  total_topics: number;
  closed_topics: number;
  coverage_pct: number;
  topics: BoardTopicItem[];
  unmapped_sections: BoardUnmappedSectionItem[];
}

/** Ders seçici satırı — filtre uygulansa da tüm uygulanabilir dersler (2026-09-08). */
export interface BoardSubjectOption {
  subject_id: number;
  name: string;
  has_source: boolean;
}

/** GET /teacher/students/{id}/task-quantity — koçun bu derste tipik verdiği adet (P3). */
export interface TaskQuantityResponse {
  quantity: number;
  source: "student" | "coach" | "default" | string;
  sample_size: number;
  reason: string;
}

export interface TopicBoardResponse {
  subjects: BoardSubjectItem[];
  subject_options: BoardSubjectOption[];
}

/** Görev kutusundaki bir kaynak (kitap bölümü). */
export interface PickerSourceItem {
  book_id: number;
  book_name: string;
  section_id: number;
  section_label: string;
  total: number;
  remaining: number;
  /** Kapasite doldu — gizlenmez, işaretlenir (P1: envanter engel değil). */
  full: boolean;
}

export interface PickerTopicItem {
  topic_id: number;
  topic_name: string;
  subject_id: number;
  subject_name: string;
  status: string;
  badge: string | null;
  /** Koçun bu derste tipik verdiği sayı (P3) + gerekçesi */
  quantity: number;
  quantity_reason: string;
  sources: PickerSourceItem[];
  /** Üst başlık (tema/ünite) — arama "neden bunu buldu" ipucu */
  theme_name?: string | null;
  grade_level?: number | null;
  /** Arama eşleşmesi: tam | kısmi | tema */
  match?: string | null;
  /** topic | outside (atanmış kitabın başka müfredattaki konusu) | unmapped
   *  (konusu bağlanmamış bölüm; topic_id = −section_id, yalnız kitaptan verilir) */
  kind?: "topic" | "outside" | "unmapped";
}

export interface PickerGroupItem {
  key: string;
  label: string;
  items: PickerTopicItem[];
}

export interface TaskPickerResponse {
  groups: PickerGroupItem[];
}

export interface TaskItemBody {
  book_id: number | null;
  section_id: number | null;
  /** Kaynaksız kalem: kitap yok ama müfredat konusu var (2026-09-07). */
  topic_id?: number | null;
  label?: string | null;        // kitapsız deneme kaleminde deneme adı · kaynaksızda kitap notu
  planned_count: number;
  /** Kaynaksız konulu kalemde birim (varsayılan test) + sayfa aralığı (2026-10-22). */
  unit?: ItemUnit | null;
  page_from?: number | null;
  page_to?: number | null;
  /**
   * Kayıtlı kapasite dolsa bile atamaya izin ver (2026-09-07). Kitabın test
   * sayısı gerçeği her zaman yansıtmaz; envanter programı engellememeli.
   */
  allow_over_capacity?: boolean;
}

export interface TaskCreateBody {
  date: string;
  type?: TaskType;
  title: string;
  scheduled_hour?: number | null;
  period?: TaskPeriod | null;       // M6 — opsiyonel periyot
  // null/undefined: backend smart varsayılan (gelecek tarihler taslak).
  // true/false: açık değer.
  is_draft?: boolean | null;
  notes?: string | null;
  // Video/etkinlik bağlantısı — verilmezse backend notes içindeki URL'i alır
  link_url?: string | null;
  items: TaskItemBody[];
  work_block_id?: number | null;    // opsiyonel serbest iş bloğu bağı (Katman 3)
  /** Etkinlik görevinin müfredat konusu (2026-10-22): tamamlanınca konu "çalışıldı" */
  topic_id?: number | null;
}

export interface TaskSpreadBody {
  dates: string[];
  continue_sections?: boolean;
  period?: TaskPeriod | "" | null;   // override; verilmezse kaynak görevin periyodu
}

export interface TaskSpreadSkip {
  date: string;
  reason: string; // past_date | duplicate | source_exhausted | reserve_failed | invalid_date
}

export interface TaskSpreadResult {
  created: string[];
  partial: string[];
  skipped: TaskSpreadSkip[];
  warning: string | null;
}

export interface TaskPatchBody {
  title?: string | null;
  type?: TaskType | null;
  scheduled_hour?: number | null;
  period?: TaskPeriod | "" | null;  // M6 — "" → temizle (NULL'a düşür)
  date?: string | null;             // "YYYY-MM-DD" — görevi başka güne taşı
  order?: number | null;
  is_draft?: boolean | null;
  notes?: string | null;
  // undefined = değişmez · "" = bağlantıyı kaldır · "https://…" = ayarla
  link_url?: string | null;
}

// Müfredat ilerleme (Faz 1)
export interface CurriculumTopicItem {
  topic_id: number;
  name: string;
  order: number;
  has_resource: boolean;
  test_total: number;
  completed: number;
  reserved: number;
  status: "kaynak_yok" | "baslanmadi" | "planlandi" | "devam" | "tamamlandi";
  pct: number;
  unit_name: string | null;
  grade_level: number | null;
  /** İlerleme/projeksiyona giren konu (odak sınıf; TYT/AYT dersinde tüm konular) */
  in_focus?: boolean;
  /**
   * Koç "bu konu bitti" dedi mi (2026-09-07). Müfredat tamamlanmasının kaynağı
   * kitabın test sayacı DEĞİL koçun kararıdır.
   */
  closed?: boolean;
  closed_at?: string | null;
  /** Kaynaksız (kitapsız ama konuya bağlı) görevlerden çözülen test sayısı */
  sourceless_completed?: number;
  /** HAVUZ: açık dönemde bu konudan bekleyen birim · seansta işaretlenen kaynaksız birim */
  pool_remaining?: number;
  pool_marked?: number;
  /** Deneme çaprazı (Faz 3): işlenmiş görünen konuda denemeler düşük doğruluk */
  exam_mismatch: boolean;
  exam_accuracy_pct: number | null;
  exam_answered: number | null;
  exam_manual_heavy: boolean;
  /** Kaynak kırılımı — tamamlanma kuralı (tek kaynak %98 · çok kaynak biri tam + ikincisi %90) */
  sources?: { book_name: string; completed: number; total: number }[];
}

export interface CurriculumSubjectItem {
  subject_id: number;
  name: string;
  order: number;
  total_topics: number;
  started_topics: number;
  completed_topics: number;
  no_resource_topics: number;
  coverage_pct: number;
  last_topic_name: string | null;
  next_topic_name: string | null;
  topics: CurriculumTopicItem[];
  /** HAVUZ: açık dönemde bu dersten bekleyen birim (konulu kalemler) */
  pool_remaining?: number;
  /** Önceki sınıfların konuları (yukarıdaki sayımlar içinde bulunulan sınıfın) */
  prior_total_topics?: number;
  prior_started_topics?: number;
  prior_completed_topics?: number;
}

export interface CurriculumExtraItem {
  section_id: number;
  label: string;
  book_name: string;
  subject_name: string | null;
  test_total: number;
  completed: number;
}

export interface CurriculumProjectionItem {
  has_exam: boolean;
  days_to_exam: number | null;
  remaining_topics: number;
  pace_per_week: number;
  projected_coverage_pct: number;
  verdict: "yetisir" | "risk" | "yetismez" | "sinav_yok" | "veri_yok";
  /** okul_yili_sonu: o sınıfın müfredatı eğitim yılı sonuna (15 Haziran) · sinav: mezun, tüm konular */
  target_kind?: "okul_yili_sonu" | "sinav";
  target_date?: string | null;
  target_label?: string | null;
}

export interface CurriculumGradeItem {
  grade: number | null;
  total_topics: number;
  started_topics: number;
  completed_topics: number;
  coverage_pct: number;
  is_focus: boolean;
}

export interface CurriculumProgressResponse {
  curriculum_model: string | null;
  grade_level: number | null;
  overall_total_topics: number;
  overall_started_topics: number;
  overall_coverage_pct: number;
  subjects: CurriculumSubjectItem[];
  extras: CurriculumExtraItem[];
  projection: CurriculumProjectionItem | null;
  /** havuz → konu satırında "Havuza ekle" (açık dönem varsa) */
  program_mode?: "gun_gun" | "havuz";
  pool_period_id?: number | null;
  /** Açık dönemde konusu belirsiz havuz kalemleri — müfredata işlenmez */
  pool_unlinked?: { item_id: number; subject_name: string; title: string; quantity: number; done: number }[];
  /** Odak sınıf (2026-10-14): overall_* bu sınıfın konuları; null → kümülatif (12/mezun) */
  focus_grade?: number | null;
  cumulative_total_topics?: number;
  cumulative_started_topics?: number;
  cumulative_coverage_pct?: number;
  grades?: CurriculumGradeItem[];
}

// Faz 2 — sıradaki atanabilir üniteler
export interface NextUnitSectionItem {
  book_id: number;
  section_id: number;
  book_name: string;
  section_label: string;
  test_total: number;
  completed: number;
  reserved: number;
  remaining: number;
}

export interface NextUnitItem {
  subject_id: number;
  subject_name: string;
  topic_id: number;
  topic_name: string;
  order: number;
  status: string;
  completed: number;
  test_total: number;
  sections: NextUnitSectionItem[];
  ai_priority: number | null;
  ai_reason: string | null;
}

export interface NextUnitsResponse {
  units: NextUnitItem[];
  ai_used: boolean;
  ai_summary: string | null;
}

// Devret (carryover) — geçen haftadan yapılmadan kalan GÖREVLER (tüm tipler)
export interface CarryoverSectionItem {
  book_id: number;
  section_id: number;
  book_name: string;
  section_label: string;
  remaining: number;
}

export interface CarryoverItemlessItem {
  label: string;
  count: number;
}

export interface CarryoverCandidate {
  task_id: number;
  task_date: string;
  title: string;
  type: string;
  is_activity: boolean;
  is_block: boolean;
  period: TaskPeriod | null;
  section_items: CarryoverSectionItem[];
  itemless_items: CarryoverItemlessItem[];
  total_remaining: number;
  notes?: string | null;
  link_url?: string | null;
}

export interface CarryoverCandidatesResponse {
  candidates: CarryoverCandidate[];
  mode: "plan" | "browse";
  window_start: string;
  window_end: string;
}

export interface CarryoverBody {
  target_date: string;
  period?: TaskPeriod | null;
  task_ids: number[];
}

export interface CarryoverResult {
  created_tasks: number;
  carried_task_ids: number[];
  target_date: string;
}

export interface TaskItemPatchBody {
  planned_count: number;
  allow_over_capacity?: boolean;
}

export interface BulkTaskItem {
  date: string;
  type?: TaskType;
  title: string;
  scheduled_hour?: number | null;
  is_draft?: boolean;
  notes?: string | null;
  items: TaskItemBody[];
}

export interface BulkTasksBody {
  tasks: BulkTaskItem[];
}

export interface BulkResult {
  created_count: number;
  task_ids: number[];
}

// =============================================================================
// Talepler (öğretmen perspektifi)
// =============================================================================

export interface TeacherRequestListItem {
  id: number;
  student_id: number;
  student_name: string;
  type: RequestType;
  status: RequestStatus;
  task_id: number | null;
  task_title: string | null;
  task_date: string | null;
  message: string | null;
  proposed_count: number | null;
  proposed_date: string | null;
  teacher_response: string | null;
  created_at: string;
  responded_at: string | null;
  /** Bekleyen sayı talebinde önerilen sayı mevcutla aynı — onay hiçbir şeyi değiştirmez. */
  no_effect?: boolean;
}

export interface TeacherRequestListResponse {
  items: TeacherRequestListItem[];
  total: number;
  page: number;
  page_size: number;
  has_next: boolean;
  pending_count: number;
  /** Görülmemiş soru/not mesajı — onay beklemez. */
  open_question_count?: number;
}

export interface TeacherRequestDetail {
  id: number;
  student_id: number;
  student_name: string;
  student_email: string;
  type: RequestType;
  status: RequestStatus;
  task_id: number | null;
  task_title: string | null;
  task_date: string | null;
  message: string | null;
  teacher_response: string | null;
  proposed_book_id: number | null;
  proposed_book_name: string | null;
  proposed_section_id: number | null;
  proposed_section_label: string | null;
  proposed_count: number | null;
  proposed_date: string | null;
  current_items: TeacherTaskItem[];
  /** true → "Mevcut görev" bloğu talep anındaki dondurulmuş hâli gösteriyor. */
  current_is_snapshot?: boolean;
  /** bkz. TeacherRequestListItem.no_effect */
  no_effect?: boolean;
  created_at: string;
  updated_at: string;
  responded_at: string | null;
}

export interface RequestApproveBody {
  response?: string | null;
}

export interface RequestRejectBody {
  reason: string;
}

export interface RequestRespondBody {
  response: string;
}

// =============================================================================
// Students CRUD (Paket 4 backend) — body/result tipleri
// =============================================================================

export interface StudentCreateBody {
  full_name: string;
  email: string;
  grade_level?: number | null;
  is_graduate?: boolean;
  track?: Track | null;
  graduate_mode?: GraduateMode | null;
  academic_year_id?: number | null;
  class_group?: string | null;
}

export interface StudentPatchBody {
  full_name?: string | null;
  email?: string | null;
  grade_level?: number | null;
  is_graduate?: boolean | null;
  track?: Track | null;
  graduate_mode?: GraduateMode | null;
  academic_year_id?: number | null;
  /** "" = şubeyi kaldır · alan yok = değişmez */
  class_group?: string | null;
}

export interface StudentCreateResult {
  id: number;
  full_name: string;
  email: string;
  grade_level: number | null;
  is_graduate: boolean;
  is_active: boolean;
  temp_password: string;
}

export interface StudentBookSectionProgressRow {
  section_id: number;
  label: string;
  order: number;
  topic_id: number | null;
  topic_name: string | null;
  test_count: number;
  completed_count: number;
  reserved_count: number;
  /** completed'ın elle/bağımsız-çalışma girişinden gelen kısmı */
  manual_count: number;
}

export interface StudentBookListItem {
  student_book_id: number;
  book_id: number;
  book_name: string;
  book_type: BookType;
  book_type_label_tr: string;
  publisher: string | null;
  subject_id: number;
  subject_name: string;
  section_count: number;
  section_total_tests: number;
  section_reserved_total: number;
  section_completed_total: number;
  has_reservations: boolean;
  /** P4 soft arşiv — kayıt silinmez, yalnız ileriye dönük yüzeylerde gizlenir. */
  is_archived?: boolean;
  archived_on?: string | null;
  source_kind?: string | null;
  source_label?: string | null;
  sections: StudentBookSectionProgressRow[];
}

export interface StudentBookListResponse {
  items: StudentBookListItem[];
  total: number;
  archived_count?: number;
  showing_archived?: boolean;
}

/** P4 — geçen dönemin kitapları (arşiv önerisi). */
export interface ArchiveCandidateItem {
  book_id: number;
  book_name: string;
  subject_name?: string | null;
  assigned_on?: string | null;
  total_tests: number;
  completed_tests: number;
  reserved_tests: number;
}

export interface ArchiveCandidatesResponse {
  student_id: number;
  period_started_on?: string | null;
  period_label?: string | null;
  candidates: ArchiveCandidateItem[];
}

export interface BookArchiveResult {
  student_id: number;
  changed: number;
  archived_count: number;
  message: string;
}

export interface StudentBookAssignBody {
  book_id: number;
}

export interface StudentBookBulkAssignBody {
  book_ids: number[];
}

export interface StudentBookBulkAssignResult {
  assigned: StudentBookListItem[];
  assigned_count: number;
  skipped_already_ids: number[];
  skipped_invalid_ids: number[];
}

export interface ParentLinkItem {
  link_id: number;
  parent_id: number;
  parent_email: string;
  parent_full_name: string;
  relation: ParentRelation;
  is_primary: boolean;
  muted: boolean;
  created_at: string;
}

export interface PendingParentInvitation {
  invitation_id: number;
  invited_email: string;
  relation: ParentRelation;
  is_primary: boolean;
  expires_at: string;
  created_at: string;
}

export interface StudentParentsResponse {
  links: ParentLinkItem[];
  pending_invitations: PendingParentInvitation[];
}

export interface ParentInviteBody {
  parent_email: string;
  relation?: ParentRelation;
  is_primary?: boolean;
}

export interface ParentInviteResult {
  invitation_id: number;
  invited_email: string;
  expires_at: string;
}

// =============================================================================
// Öğretmenin kendi kitapları (atama UI için listeleme)
// =============================================================================

export interface TeacherBookListItem {
  id: number;
  name: string;
  type: string;
  subject_id: number;
  subject_name: string | null;
  section_count: number;
  type_label?: string | null;
  publisher?: string | null;
  total_tests?: number;
  /** "catalog" | "template" | "manual" | null (eski kayıt) */
  source_kind?: string | null;
  source_label?: string | null;
  assigned_student_count?: number;
  grade_label?: string | null;
  fits_student?: boolean | null;
  created_at?: string | null;
  same_name_count?: number;
}

export interface TeacherBookListResponse {
  items: TeacherBookListItem[];
  total: number;
}

// =============================================================================
// Paket 3.5c — Sınıf Yükselt / Hedefler / Tekrar / DNA / Odak
// =============================================================================

// --- Promote ---

export type GradeChoice =
  | "5" | "6" | "7" | "8" | "9" | "10" | "11" | "12" | "graduate";

export interface PromoteYearOption {
  id: number;
  name: string;
  start_year: number | null;
}

export interface PromoteChoice {
  value: string;
  label: string;
}

export interface PromoteFormResponse {
  student_id: number;
  student_name: string;
  current_grade_label: string;
  current_track: Track | null;
  current_track_label: string | null;
  current_curriculum_model: string | null;
  current_curriculum_label: string | null;
  current_exam_label: string;
  current_graduate_mode: GraduateMode | null;
  current_academic_year_name: string | null;
  entry_year_grade9: number | null;
  is_graduate: boolean;
  years: PromoteYearOption[];
  suggested_year_id: number | null;
  suggested_grade: string;
  grade_choices: PromoteChoice[];
  track_choices: PromoteChoice[];
  graduate_mode_choices: PromoteChoice[];
  maarif_first_grade9_year: number;
}

export interface PromoteBody {
  grade: GradeChoice;
  academic_year_id?: number | null;
  track?: Track | null;
  graduate_mode?: GraduateMode | null;
  entry_year_grade9?: number | null;
}

export interface PromoteResult {
  student_id: number;
  new_grade_label: string;
  new_curriculum_label: string;
  new_track_label: string | null;
  new_graduate_mode_label: string | null;
  new_academic_year_name: string | null;
  message: string;
}

// --- Focus (Odak) ---

export type FocusKind = "work" | "short_break" | "long_break";

export interface FocusSessionRow {
  id: number;
  kind: FocusKind;
  started_at: string;
  ended_at: string | null;
  planned_minutes: number;
  actual_minutes: number;
  interrupted: boolean;
  label: string | null;
}

export interface FocusBadge {
  kind: string;
  title: string;
  emoji: string;
  description: string;
  earned_at: string;
}

export interface TeacherFocusResponse {
  student_id: number;
  student_name: string;
  today_work_sessions: number;
  today_work_minutes: number;
  today_break_minutes: number;
  today_interrupted_count: number;
  streak_days: number;
  longest_streak: number;
  points_total: number;
  work_minutes_30d: number;
  badges: FocusBadge[];
  recent_sessions: FocusSessionRow[];
}

// --- DNA + Burnout ---

export type DnaChronotype = "morning" | "afternoon" | "evening" | "night" | "unknown";
export type DnaTrendDirection = "up" | "down" | "flat" | "insufficient";
export type BurnoutRiskLevel = "healthy" | "watch" | "warn" | "critical";
export type BurnoutSeverity = "low" | "medium" | "high";

export interface DnaSubjectRow {
  subject_id: number | null;
  subject_name: string;
  planned: number;
  completed: number;
  completion_rate: number;
}

export interface DnaTrendInfo {
  direction: DnaTrendDirection;
  this_week_completed: number;
  last_week_completed: number;
  delta_pct: number | null;
}

export interface BurnoutSignalRow {
  kind: string;
  severity: BurnoutSeverity;
  label: string;
  emoji: string;
  detail: string;
  metric: number | null;
}

export interface TeacherDnaResponse {
  student_id: number;
  student_name: string;
  window_days: number;
  has_enough_data: boolean;
  total_completed: number;
  total_planned: number;
  completion_rate: number;
  chronotype: DnaChronotype;
  peak_hour: number | null;
  peak_day_idx: number | null;
  peak_day_name: string | null;
  heatmap: number[][];
  morning_count: number;
  afternoon_count: number;
  evening_count: number;
  night_count: number;
  weekend_count: number;
  weekday_count: number;
  by_subject: DnaSubjectRow[];
  trend: DnaTrendInfo | null;
  hour_data_confidence: number;
  batch_completion_count: number;
  fallback_scheduled_count: number;
  burnout_risk_score: number;
  burnout_risk_level: BurnoutRiskLevel;
  burnout_signals: BurnoutSignalRow[];
  parent_count: number;
  parent_message_preview: string;
}

export interface DnaNotifyParentBody {
  body: string;
}

export interface DnaNotifyParentResult {
  note_id: number;
  student_id: number;
  parent_count: number;
}

// --- Review (FSRS) ---

export type ReviewState = "new" | "learning" | "review" | "relearning" | "mastered";

export interface ReviewBreakdownInfo {
  new: number;
  learning: number;
  review: number;
  relearning: number;
  due_now: number;
  total: number;
  mastered: number;
  /** Bugünkü günlük kotanın dışında sırada bekleyen yeni kart. */
  new_waiting: number;
  new_per_day: number;
}

export interface ReviewCardRow {
  id: number;
  topic_id: number;
  topic_name: string;
  subject_id: number | null;
  subject_name: string | null;
  state: ReviewState;
  state_label: string;
  due_at: string | null;
  last_reviewed_at: string | null;
  last_rating: number | null;
  review_count: number;
  lapse_count: number;
  stability: number;
  difficulty: number;
}

export interface StruggleSectionOption {
  id: number;
  book_id: number;
  book_name: string;
  label: string;
  test_count: number;
}

export interface StruggleCardRow {
  topic_id: number;
  topic_name: string;
  subject_id: number;
  subject_name: string;
  card_id: number;
  state: ReviewState;
  state_label: string;
  difficulty: number;
  stability: number;
  lapse_count: number;
  review_count: number;
  score: number;
  reasons: string[];
  sections: StruggleSectionOption[];
}

export interface ReviewSubjectOption {
  id: number;
  name: string;
}

export interface TeacherReviewResponse {
  student_id: number;
  student_name: string;
  grade_label: string;
  exam_label: string;
  breakdown: ReviewBreakdownInfo;
  cards: ReviewCardRow[];
  subjects: ReviewSubjectOption[];
  struggle_cards: StruggleCardRow[];
}

export interface ReviewSeedBody {
  subject_id: number;
  /** Verilmezse yalnız önerilen konular eklenir. */
  topic_ids?: number[];
}

export interface ReviewSeedResult {
  subject_id: number;
  subject_name: string;
  added: number;
  skipped_existing: number;
  skipped_invalid: number;
  used_recommended: boolean;
}

export interface ReviewCandidateRow {
  topic_id: number;
  name: string;
  grade_level: number | null;
  unit_name: string | null;
  tests_done: number;
  exam_wrong: number;
  open_wrong: number;
  closed: boolean;
  recommended: boolean;
  reasons: string[];
  card_id: number | null;
  card_state: string | null;
}

export interface ReviewCandidatesResponse {
  subject_id: number;
  subject_name: string;
  student_grade: number | null;
  topics: ReviewCandidateRow[];
  recommended_count: number;
  new_per_day: number;
}

export interface ReviewCardsActionResult {
  count: number;
}

// --- Goals (Hedefler) ---

export type GoalKind = "exam_target" | "subject" | "topic" | "weekly" | "daily" | "custom";
export type GoalStatus = "active" | "achieved" | "abandoned";

export interface GoalNodeRow {
  id: number;
  parent_id: number | null;
  kind: GoalKind;
  kind_label: string;
  kind_emoji: string;
  status: GoalStatus;
  title: string;
  description: string | null;
  target_value: number | null;
  current_value: number | null;
  unit: string | null;
  target_date: string | null;
  is_auto_generated: boolean;
  progress_pct: number | null;
  aggregated_pct: number | null;
  achieved_count: number;
  total_count: number;
  achieved_at: string | null;
  created_at: string;
  children: GoalNodeRow[];
}

export interface GoalTopicProgressRow {
  section_id: number;
  section_label: string;
  book_id: number;
  book_name: string;
  completed_tests: number;
  target_tests: number;
  progress_pct: number;
}

export interface GoalSubjectProgressRow {
  subject_id: number;
  subject_name: string;
  total_completed: number;
  total_target: number;
  progress_pct: number;
  topics: GoalTopicProgressRow[];
}

export interface GoalSummaryInfo {
  total: number;
  active: number;
  achieved: number;
  abandoned: number;
  overall_pct: number | null;
  next_target_date: string | null;
}

export interface TeacherGoalsResponse {
  student_id: number;
  student_name: string;
  subjects: GoalSubjectProgressRow[];
  topic_count: number;
  overall_pct: number;
  roots: GoalNodeRow[];
  summary: GoalSummaryInfo;
  finished_topic_count: number;
  kind_options: PromoteChoice[];
}

export interface TeacherGoalCreateBody {
  title: string;
  kind: GoalKind;
  parent_id?: number | null;
  description?: string | null;
  target_value?: number | null;
  current_value?: number | null;
  unit?: string | null;
  target_date?: string | null;
}

export interface TeacherGoalUpdateBody {
  title?: string | null;
  description?: string | null;
  target_value?: number | null;
  current_value?: number | null;
  unit?: string | null;
  target_date?: string | null;
}

export interface TeacherGoalActionResult {
  goal_id: number;
  student_id: number;
  status?: GoalStatus;
  deleted?: boolean;
}

// =============================================================================
// Paket 3.5d.1 — Analitik / Veliye Not / Fleet
// =============================================================================

export interface AnalyticsTrendPoint {
  date: string;
  label: string;
  completed: number;
  planned: number;
}

export interface AnalyticsSubjectRow {
  subject_id: number;
  name: string;
  total: number;
  completed: number;
  reserved: number;
  remaining: number;
  percent_done: number;
  percent_reserved: number;
  last_completed_at: string | null;
}

export interface AnalyticsSummary {
  rate_7d: number;
  rate_30d: number;
  consistency_7d_pct: number;
  consistency_30d_pct: number;
  hit_rate_7d_pct: number;
  active_days_30: number;
  longest_streak_30: number;
  worst_warning_level: "green" | "amber" | "red";
}

export interface AnalyticsWeekPoint {
  week_start: string;
  label: string;
  planned: number;
  completed: number;
  pct: number;
  /** hafta | donem (havuz dönemi — birim bazlı) */
  kind?: "hafta" | "donem";
}

export interface AnalyticsDayFlag {
  date: string;
  weekday: number;
  active: boolean;
  has_plan: boolean;
}

export interface AnalyticsDow {
  weekday: number;
  label: string;
  avg_completed: number;
  hit_pct: number;
  measured: boolean;
}

export interface AnalyticsProjection {
  exam_label: string | null;
  exam_date: string | null;
  days_left: number | null;
  total_tests: number;
  completed: number;
  remaining: number;
  projected_completable: number;
  gap: number;
  rate_per_day: number;
  required_rate: number;
  confidence_level: "high" | "medium" | "low";
  status: "green" | "amber" | "red";
}

export interface AnalyticsExamPoint {
  title: string;
  exam_date: string | null;
  section_label: string;
  net: number;
  series_key?: string | null;
  is_general?: boolean;
  questions?: number | null;
  /** Aynı serideki bir önceki denemeye göre fark. */
  delta?: number | null;
  prev_net?: number | null;
  prev_date?: string | null;
  series_count?: number;
  series_avg?: number | null;
}

export interface AnalyticsWarningItem {
  level: "green" | "amber" | "red";
  code: string;
  title: string;
  detail: string;
}

export interface TeacherStudentAnalyticsResponse {
  student_id: number;
  student_name: string;
  window_days: number;
  trend: AnalyticsTrendPoint[];
  subjects: AnalyticsSubjectRow[];
  // Zenginleştirme — koçun "program süreci" panosu
  summary: AnalyticsSummary;
  weekly_trend: AnalyticsWeekPoint[];
  activity_calendar: AnalyticsDayFlag[];
  dow_performance: AnalyticsDow[];
  projection: AnalyticsProjection;
  exam_trend: AnalyticsExamPoint[];
  exam_trend_section: string | null;
  exam_trend_delta: number | null;
  warnings: AnalyticsWarningItem[];
  // 2026-10-15 — kaynak ayrımlı çalışma + müfredat
  mix?: AnalyticsMix | null;
  subject_work?: AnalyticsSubjectWork[];
  work?: AnalyticsWork | null;
  work_7d?: AnalyticsWork | null;
  dow_all?: AnalyticsDowAll[];
  curriculum?: AnalyticsCurriculum | null;
  program_mode?: string;
}

/** Son N gün çözülen test — kaynağa göre (deneme hariç). */
export interface AnalyticsMix {
  window_days: number;
  book_planned: number;
  book_completed: number;
  sourceless_planned: number;
  sourceless_completed: number;
  session_tests: number;
  total_tests: number;
  correct: number;
  wrong: number;
  blank: number;
  tests_with_result: number;
  result_coverage_pct: number | null;
  accuracy_pct: number | null;
}

/** Bir görev türünün hacmi — kendi biriminde. */
export interface AnalyticsWorkKind {
  key: "test" | "soru" | "sayfa" | "deneme" | "video" | "etkinlik";
  label: string;
  unit: string;
  planned: number;
  done: number;
  tasks: number;
  tasks_done: number;
}

/** Tür tür çalışma özeti: ortak ölçü görev + her tür kendi birimiyle. */
export interface AnalyticsWork {
  window_days: number;
  gorev_total: number;
  gorev_done: number;
  gorev_pct: number | null;
  kinds: AnalyticsWorkKind[];
  extra_questions: number;
  dominant: string | null;
}

export interface AnalyticsSubjectWork {
  work?: AnalyticsWork | null;
  subject_id: number;
  name: string;
  book_tests: number;
  sourceless_tests: number;
  session_tests: number;
  total: number;
  planned: number;
  correct: number;
  wrong: number;
  blank: number;
  tests_with_result: number;
  accuracy_pct: number | null;
  coverage_pct: number | null;
  started_topics: number;
  total_topics: number;
  next_topic: string | null;
  last_topic: string | null;
}

export interface AnalyticsDowAll {
  weekday: number;
  label: string;
  avg_completed: number;
  hit_pct: number | null;
  programmed_days: number;
}

export interface AnalyticsCurriculum {
  focus_grade: number | null;
  coverage_pct: number;
  started_topics: number;
  total_topics: number;
  cumulative_coverage_pct: number;
  cumulative_started_topics: number;
  cumulative_total_topics: number;
  verdict: "yetisir" | "risk" | "yetismez" | "sinav_yok" | "veri_yok" | null;
  days_to_exam: number | null;
  remaining_topics: number | null;
  pace_per_week: number | null;
  projected_coverage_pct: number | null;
  target_kind?: "okul_yili_sonu" | "sinav" | null;
  target_date?: string | null;
  target_label?: string | null;
}

export interface ParentNoteBody {
  body: string;
}

export interface ParentNoteResult {
  note_id: number;
  fired: number;
  parent_count: number;
}

export interface TeacherBurnoutFleetRow {
  student_id: number;
  full_name: string;
  risk_score: number;
  risk_level: BurnoutRiskLevel;
  signal_count: number;
  is_active: boolean;
}

export interface TeacherBurnoutFleetResponse {
  rows: TeacherBurnoutFleetRow[];
  healthy_count: number;
  watch_count: number;
  warn_count: number;
  critical_count: number;
}

export interface TeacherReviewFleetRow {
  student_id: number;
  full_name: string;
  due_now: number;
  total: number;
  is_active: boolean;
}

export interface TeacherReviewFleetResponse {
  rows: TeacherReviewFleetRow[];
  total_due: number;
  total_cards: number;
}

// =============================================================================
// Paket 3.5d.2 — Dashboard warnings + reset-password + password-change
// =============================================================================

export interface DashboardWarningRow {
  student_id: number;
  student_name: string;
  level: WarningLevel;
  code: string;
  title: string;
  detail: string;
  is_paused: boolean;
  age_days: number;
  snoozed: boolean;
  snooze_until: string | null;
  evidence?: WarningEvidence[];
  link?: string | null;
  link_label?: string | null;
}

export interface DashboardWarningsFeedResponse {
  rows: DashboardWarningRow[];
  snoozed_rows: DashboardWarningRow[];
  total: number;
  snoozed_count: number;
}

export interface StudentResetPasswordResult {
  student_id: number;
  email: string;
  temp_password: string;
  full_name: string;
}

export interface PasswordChangeBody {
  current_password?: string;
  new_password: string;
  confirm_password: string;
}

export interface PasswordChangeResult {
  must_change_password: boolean;
  password_changed_at: string;
}

// =============================================================================
// KP4a — Deneme sınavı sonuçları (Akademik Çıktı)
// =============================================================================

export type ExamSectionValue =
  | "lgs"
  | "tyt"
  | "ayt_say"
  | "ayt_ea"
  | "ayt_soz"
  | "ayt_dil"
  | "okul" // okul/sınıf denemesi (PDF içe aktarma, 2026-07-16)
  // Maarif Modeli denemeleri (2026-09-09): 1. Basamak ≈ TYT (9-10),
  // 2. Basamak ≈ AYT (11-12) + sınıf düzeyi denemeleri.
  | "maarif_1"
  | "maarif_2"
  | "maarif_9"
  | "maarif_10"
  | "maarif_11"
  | "gis_12";

export interface ExamSectionOption {
  value: ExamSectionValue;
  label: string;
}

export interface ExamSubjectInput {
  name: string;
  correct: number;
  wrong: number;
  blank: number;
}

export interface ExamCreateBody {
  title: string;
  exam_date: string;
  section: ExamSectionValue;
  total_correct?: number;
  total_wrong?: number;
  total_blank?: number;
  subjects?: ExamSubjectInput[];
  note?: string | null;
  /** Mükerrer uyarısına (aynı ad + aynı/yakın tarih) rağmen kaydet. */
  force?: boolean;
}

export interface ExamSubjectRow {
  name: string;
  correct: number;
  wrong: number;
  blank: number;
  net: number;
  /** true → Rotam dersine bağlanmadı; ad belgeden geldi. */
  unmatched?: boolean;
}

export interface ExamResultRow {
  id: number;
  title: string;
  exam_date: string;
  section: ExamSectionValue;
  section_label: string;
  total_correct: number;
  total_wrong: number;
  total_blank: number;
  total_questions: number;
  net: number;
  subjects: ExamSubjectRow[];
  note: string | null;
  created_at: string;
  created_by_name: string | null;
  /** "pdf_import" → satır-düzeyi düzenleme (içe aktarımı düzelt) açılabilir */
  import_source: string | null;
  /** Koç veliye duyurduysa damga — düğme 'Duyuruldu'ya döner. */
  parent_notified_at?: string | null;
  /** Karneden okunan puan/sıralama (yalnız PDF içe aktarımında). */
  score?: ExamScoreInfo | null;
  /** Faz 3: katılımcı genel ortalaması (karneden ya da koç girişi). */
  averages?: ExamAverages | null;
  /** Genel deneme mi branş mı (2026-10-06) — netler yalnız aynı seride kıyaslanır. */
  scope?: "genel" | "brans";
  scope_subject?: string | null;
  /** LGS tek oturum: "sozel" | "sayisal" (tam LGS serisine girmez). */
  scope_session?: string | null;
  scope_forced?: boolean;
  /** "lgs" (genel) | "lgs~matematik" (branş) */
  series_key?: string;
  /** Toplu sonuç: kayıt kaç denemeyi kapsıyor */
  exam_count?: number;
  series_label?: string;
}

export interface ExamScoreInfo {
  score: number | null;
  rank_overall: number | null;
  participants: number | null;
  extra: string | null;
}

/** Denemenin bir soru satırı (salt okuma — deneme detayı / karne). */
export interface ExamQuestionItem {
  subject: string;
  question_no: number | null;
  topic_label: string | null;
  topic_name: string | null;
  correct_answer: string | null;
  student_answer: string | null;
  result: "dogru" | "yanlis" | "bos" | string;
}

export interface ExamQuestionsResponse {
  exam_id: number;
  items: ExamQuestionItem[];
}

export interface ExamListSummary {
  count: number;
  avg_net: number;
  best_net: number;
  last_net: number | null;
  first_net: number | null;
  trend_delta: number | null;
  /** Net ortalaması/en iyi/eğilim yalnız bu seriden (ana genel deneme serisi). */
  series_label?: string | null;
  series_count?: number | null;
}

export interface StudentExamListResponse {
  summary: ExamListSummary;
  rows: ExamResultRow[];
  section_options: ExamSectionOption[];
  /** P3 — hangi sınıf dönemine göre süzüldü. */
  period?: PeriodFilterMeta | null;
  /** Programdaki deneme görevlerinden gelen sonuçlar — analize karışmaz (2026-10-20). */
  program_rows?: ExamResultRow[];
  student_grade?: string | null;
}

// =============================================================================
// KS1 — Koçluk seansı / değerlendirme kaydı
// =============================================================================

export type SessionStatus = "done" | "postponed" | "cancelled" | "no_show";
export type SessionChannel = "in_person" | "online" | "phone";

export interface SessionPrefillSubject {
  name: string;
  percent_done: number;
}

export interface SessionPrefillExam {
  title: string;
  exam_date: string;
  section_label: string;
  net: number;
  net_pct: number | null;
}

export interface SessionCoveredUnit {
  subject: string;
  topic: string;
  tests: number;
}

export interface SessionPrefillResponse {
  week_planned: number;
  week_completed: number;
  week_completion_pct: number | null;
  recent_rate: number;
  behind_subjects: SessionPrefillSubject[];
  latest_exam: SessionPrefillExam | null;
  exam_count: number;
  recent_units?: SessionCoveredUnit[];
  // Haftalık rapor köprüsü — en güncel raporun gündem maddeleri
  latest_report_id?: number | null;
  latest_report_week?: string | null;
  latest_report_agenda?: ReportAgendaItem[];
}

// ============================================================================
// Haftalık koç raporu (2026-08-19)
// ============================================================================
export interface ReportAgendaItem {
  key?: string | null;
  title: string;
  detail: string;
  severity?: "high" | "medium" | "info" | null;
}

export interface CoachingReportRow {
  id: number;
  week_start: string;
  week_end: string;
  version: number;
  generated_at: string;
  has_ai_agenda: boolean;
  agenda_count: number;
  session_count: number;
}

export interface CoachingReportListResponse {
  rows: CoachingReportRow[];
}

export interface CoachingReportDetail {
  id: number;
  student_id: number;
  student_name: string;
  week_start: string;
  week_end: string;
  version: number;
  generated_at: string;
  agenda: ReportAgendaItem[];
  ai_agenda: ReportAgendaItem[] | null;
  ai_summary: string | null;
  ai_tips: string[];
  ai_watch_outs: string[];
  ai_generated_at: string | null;
}

export interface CoachingSessionCreateBody {
  session_date: string;
  status: SessionStatus;
  duration_min?: number | null;
  channel?: SessionChannel | null;
  agenda: string;
  next_change?: string | null;
  coach_note?: string | null;
  mood?: number | null;
  tags?: string[];
  capture_source?: string;
  // Haftalık rapor köprüsü
  report_id?: number | null;
  agenda_items?: string[];
}

export interface CoachingSessionRow {
  id: number;
  session_date: string;
  status: SessionStatus;
  status_label: string;
  duration_min: number | null;
  channel: SessionChannel | null;
  channel_label: string | null;
  agenda: string;
  next_change: string | null;
  coach_note: string | null;
  mood: number | null;
  tags: string[];
  auto_snapshot: SessionPrefillResponse | null;
  capture_source: string;
  created_at: string;
  report_id?: number | null;
  agenda_items?: string[];
}

export interface CoachingSessionSummary {
  total: number;
  done_count: number;
  postponed_count: number;
  cancelled_count: number;
  no_show_count: number;
  last_session_date: string | null;
}

export interface StudentSessionListResponse {
  summary: CoachingSessionSummary;
  rows: CoachingSessionRow[];
}

export interface AiConsentResponse {
  consented: boolean;
  consent_at: string | null;
  ai_premium: boolean;
  plan_code: string | null;
}

// --- AI erişim anahtarları + kullanım dökümü (2026-08-03) ---

export interface AiTogglesResponse {
  student_ai_enabled: boolean;
  parent_ai_enabled: boolean;
}

export interface AiUsageKindRow {
  kind: string;
  label: string;
  credits: number;
  count: number;
}

export interface AiUsagePersonRow {
  user_id: number | null;
  name: string;
  role_label: string;
  credits: number;
  count: number;
  last_at: string | null;
}

export interface AiUsageEventRow {
  at: string;
  kind_label: string;
  credits: number;
  actor_name: string;
}

export interface AiUsageResponse {
  days: number;
  total_credits: number;
  total_count: number;
  kinds: AiUsageKindRow[];
  persons: AiUsagePersonRow[];
  events: AiUsageEventRow[];
}

export interface TeacherPlanOption {
  code: string;
  label: string;
  short_description: string;
  price_monthly_try: number;
  max_students: number | null;   // null = sınırsız
  tier_rank: number;
  ai_included: boolean;
  is_current: boolean;
  is_upgrade: boolean;
  is_recommended: boolean;
}

export interface TeacherPlanResponse {
  plan_code: string;
  plan_label: string;
  is_solo: boolean;
  ai_premium: boolean;
  trial_active: boolean;
  trial_days_left: number | null;
  options: TeacherPlanOption[];
  note: string | null;
  status: string;              // trialing | active | past_due | free | managed
  student_count: number;
  solo_monthly_price: number;  // öğrenci sayısına uygun Solo tier aylık (₺)
  recommended_plan: string;    // öğrenci sayısına en uygun solo tier kodu
  annual_paid_months: number;
  sales_email: string;
  subscription_status: string | null;   // active | canceled | past_due | null
  subscription_period_end: string | null;
  subscription_cycle: string | null;
  // Aboneligin satin alindigi kanal: iyzico | app_store | manual | null.
  // app_store -> iptal/degisiklik iOS uygulamasindan; web butonlari gizlenir.
  subscription_platform: string | null;
  // Signup'ta seçilen "14 gün dene" paketinin kodu (solo_pro/elite/unlimited).
  // Trial bitince koç bu pakete geçmek için ödeme yapar; aksi halde solo_free.
  post_trial_plan: string | null;
  post_trial_plan_label: string | null;
  post_trial_plan_credits: number | null;
  // AI kredi durumu — /teacher/plan ilerleme çubuğu
  ai_credits_used: number;
  ai_credits_allocated: number;
  // Bekleyen ödeme/abonelik talebi (true → buton pasif + "Talebin alındı")
  has_pending_subscription_request: boolean;
  /** Son ödeme denemesi sorunluysa sade dille ne oldu + ne yapılacak. */
  last_payment_issue?: PlanPaymentIssue | null;
  /** Aktif (iptal edilmemiş) aboneliğin bitişine kalan gün. */
  renewal_days_left?: number | null;
}

export interface PlanPaymentIssue {
  kind: "failed" | "abandoned";
  title: string;
  detail: string;
  plan_code: string | null;
  plan_label: string | null;
  cycle: "monthly" | "academic_year" | "one_time" | null;
  occurred_at: string;
}

export interface SubscriptionRequestBody {
  plan: string;    // solo_pro | solo_elite
  cycle: string;   // monthly | academic_year
}

export interface SubscriptionRequestResult {
  ok: boolean;
  message: string;
  already_pending: boolean;
}

export interface TrialStatusResponse {
  is_solo: boolean;
  plan_code: string;
  plan_label: string;
  trial_active: boolean;
  days_left: number | null;
  trial_critical: boolean;
  student_count: number;
  student_limit: number;   // -1 = sınırsız
  over_limit: boolean;
  paywall: boolean;
  subscription_status: string | null;
  past_due: boolean;
  upgrade_target: string | null;
  // Deneme bitti + signup'ta ücretli paket seçilmişti + henüz ödenmedi
  payment_pending: boolean;
  intended_plan: string | null;
  intended_plan_label: string | null;
  /** Deneme değer sayacı — {karne, veli, etiket, icgoru, toplam_kredi}; 0'sa yok */
  trial_value: Record<string, number> | null;
  /** Ücretli paketin kapasitesi aşıldı → uyarı + kısıtlama + yükseltme teklifi */
  capacity_exceeded?: boolean;
  /** Aktif öğrenci sayısına yeten en küçük paket */
  recommended_plan?: string | null;
  recommended_label?: string | null;
  recommended_monthly?: number;
  /** Kayıtta deneme verilmediyse nedeni: device | phone | email */
  trial_denied_reason?: string | null;
  /** iyzico | app_store | manual */
  subscription_platform?: string | null;
}

export interface SessionDraftResponse {
  agenda: string;
  coach_note: string;
  next_change: string;
  mood: number | null;
  tags: string[];
}

export interface TranscribeResponse {
  text: string;
}

export interface CoachingInsightResponse {
  summary: string;
  agenda_suggestions: string[];
  psychological_tips: string[];
  watch_outs: string[];
  based_on_sessions: number;
  generated_at: string | null;
}

export interface CoachingInsightCacheResponse {
  insight: CoachingInsightResponse | null;
  is_stale: boolean;
}

// =============================================================================
// KS2 — Tahsilat
// =============================================================================

export type PaymentMethod = "cash" | "transfer" | "other";
export type BillingStatus = "no_rate" | "paid" | "partial" | "pending";

export interface PaymentRow {
  id: number;
  amount: number;
  paid_at: string;
  method: PaymentMethod;
  method_label: string;
  period_month: string | null;
  note: string | null;
  created_at: string;
}

export interface StudentPaymentsResponse {
  rows: PaymentRow[];
  total_paid: number;
}

export interface PaymentCreateBody {
  amount: number;
  paid_at: string;
  method?: PaymentMethod;
  period_month?: string | null;
  note?: string | null;
}

export interface BillingStudentRow {
  student_id: number;
  student_name: string;
  session_fee: number | null;
  done_sessions: number;
  accrued: number | null;
  paid: number;
  balance: number | null;
  status: BillingStatus;
  is_active?: boolean;
}

export interface BillingTotals {
  accrued: number;
  paid: number;
  balance: number;
}

export interface BillingMonthResponse {
  month: string;
  rows: BillingStudentRow[];
  totals: BillingTotals;
}

// Görev şablonları (TaskTemplate)
export interface TaskTemplateItemModel {
  book_id: number;
  section_id: number;
  book_name: string;
  section_label: string;
  planned_count: number;
}

export interface TaskTemplateModel {
  id: number;
  name: string;
  type: string;
  items: TaskTemplateItemModel[];
  item_count: number;
  total_planned: number;
  created_at: string;
}

export interface TaskTemplateListResponse {
  items: TaskTemplateModel[];
}

export interface TaskTemplateItemBody {
  book_id: number;
  section_id: number;
  planned_count: number;
}

export interface TaskTemplateCreateBody {
  name: string;
  type: string;
  items: TaskTemplateItemBody[];
}

export interface ApplyTaskTemplateBody {
  template_id: number;
  date: string;
  scheduled_hour?: number | null;
  is_draft?: boolean | null;
}

/** POST /api/v2/teacher/exams/{id}/notify-parents */
export interface ExamNotifyParentsResult {
  exam_id: number;
  queued: number;
  suppressed?: number;
  notified_at?: string | null;
  message: string;
}

/** Koçun önizlemede düzenlediği içerik (ikisi de opsiyonel). */
export interface ExamNotifyParentsBody {
  /** undefined = kural motorunun önerisi · [] = yorumsuz (yalnız sayılar) */
  narrative?: string[];
  include_subjects?: boolean;
  /** Geçmiş denemelerle karşılaştırma tablosu */
  include_history?: boolean;
  /** "Nerede net kazanabilir?" — net fırsatı tablosu */
  include_opportunities?: boolean;
  /** Hedef net · genel ortalama · tahmini puan kutuları */
  include_goal?: boolean;
}

/** Hedef net · genel ortalama · tahmini puan (veri yoksa alan null). */
export interface ExamParentPreviewGoal {
  target_net_text: string | null;
  target_reached: boolean;
  target_gap_text: string | null;
  target_progress_pct: number | null;
  target_date_tr: string | null;
  avg_label: string | null;
  avg_total_text: string | null;
  avg_diff_text: string | null;
  /** above | below | equal */
  avg_direction: string | null;
  score_label: string | null;
  score_text: string | null;
  karne_score_text: string | null;
}

/** Bir konu kapanırsa deneme başına kazanılacak net. */
export interface ExamParentPreviewOpportunity {
  subject: string;
  topic: string;
  gain: number;
  gain_text: string;
  wrong: number;
  blank: number;
}

export interface ExamParentPreviewHistoryExam {
  title: string;
  date_tr: string;
  net_text: string;
  is_current: boolean;
}

export interface ExamParentPreviewHistoryRow {
  subject: string;
  /** Sütun başına net; veri yoksa null → "—" */
  nets: (string | null)[];
  /** up | down | flat | null */
  direction: string | null;
}

export interface ExamParentPreviewHistory {
  exams: ExamParentPreviewHistoryExam[];
  rows: ExamParentPreviewHistoryRow[];
  totals: string[];
  has_data: boolean;
}

export interface ExamParentPreviewSubject {
  name: string;
  correct: number;
  wrong: number;
  blank: number;
  net: number;
  questions: number;
  /** Müfredata bağlanmamış satır — koç uyarılır */
  unmatched: boolean;
  /** Denemenin bu dersteki genel ortalaması */
  avg?: number | null;
}

export interface ExamParentPreviewRecipient {
  parent_id: number;
  name: string;
  /** true → bu veliye GİTMEZ */
  blocked: boolean;
  blocked_label: string | null;
}

/** GET /api/v2/teacher/exams/{id}/parent-preview — gönderim YOK, salt okuma */
export interface ExamParentPreviewResponse {
  exam_id: number;
  student_id: number;
  student_name: string;
  exam_title: string;
  exam_date: string | null;
  exam_date_tr: string;
  section_label: string;

  net: number;
  net_text: string;
  correct: number;
  wrong: number;
  blank: number;
  total_questions: number;

  delta_direction: string | null;
  delta_text: string | null;
  prev_title: string | null;
  prev_net_text: string | null;
  prev_date_tr: string | null;

  subjects: ExamParentPreviewSubject[];
  narrative: string[];

  opportunities: ExamParentPreviewOpportunity[];
  opportunity_total_text: string | null;
  opportunity_exam_count: number;
  history: ExamParentPreviewHistory | null;
  /** Hedef · ortalama · tahmini puan (yoksa null) */
  goal?: ExamParentPreviewGoal | null;

  recipients: ExamParentPreviewRecipient[];
  deliverable_count: number;
  already_notified: boolean;
  notified_at: string | null;
  /** true → içerik veliye GİDEN mailden okundu (kural motorunun tazesi değil) */
  is_sent_snapshot: boolean;
  max_lines: number;
  max_line_length: number;
}

/** Göreve bağlı video (Video Sepeti). */
export interface TaskVideoRef {
  id: number;
  youtube_id: string;
  title: string;
  url: string;
  duration_min: number | null;
  role: string;
}


/** Deneme genel ortalaması — ders adı → ortalama net (Faz 3). */
export interface ExamAverages {
  label: string;
  total: number | null;
  source: "auto" | "manual";
  subjects: Record<string, number>;
}

// ── Hafta ızgarası konu özeti (2026-10-18) ──────────────────────────────────
export interface TopicInsight {
  topic_id: number;
  name: string;
  subject: string | null;
  status: "tamamlandi" | "devam" | "planlandi" | "baslanmadi" | "kaynak_yok";
  status_label: string;
  pct: number;
  closed: boolean;
  test_total: number;
  completed: number;
  reserved: number;
  sourceless_completed: number;
  sources: { book: string; solved: number; total: number }[];
  perf: {
    tests_solved: number;
    correct: number;
    wrong: number;
    blank: number;
    accuracy_pct: number | null;
    tests_with_result: number;
    level: string;
    level_label: string | null;
    exam_answered: number;
    exam_accuracy_pct: number | null;
    last_solved_at: string | null;
  } | null;
}


/** Görev kaleminin birimi (2026-10-22) — sayfa/soru test hacmine girmez. */
export type ItemUnit = "test" | "soru" | "sayfa";

export interface PageSuggestionResponse {
  last: { page_from: number; page_to: number; date: string | null; note: string | null; source: string } | null;
  next_from: number | null;
  notes: string[];
}


export interface StudentDataDeleteStatus {
  student_id: number;
  request_id: number | null;
  scheduled_at: string | null;
  source: "request" | "retention" | null;
  can_cancel: boolean;
}

/**
 * Deneme PDF içe aktarma — API v2 tipleri (schemas/exam_import.py aynası).
 */

export type ImportTopicSource = "alias" | "auto" | "ai" | "none" | "kayitli";
export type ImportResultValue = "dogru" | "yanlis" | "bos";

export interface ImportDraftRow {
  exam_part: string | null;
  subject_raw: string | null;
  subject_id: number | null;
  subject_name: string | null;
  /** Okul-müfredat sınavında sunum grubu (sınıf dersinin adı); yoksa null */
  display_subject?: string | null;
  question_no: number | null;
  topic_raw: string | null;
  topic_id: number | null;
  topic_name: string | null;
  topic_source: ImportTopicSource | null;
  correct_answer: string | null;
  student_answer: string | null;
  result: ImportResultValue | null;
  is_suspect: boolean;
}

export interface ImportDraftSubject {
  name: string;
  part: string | null;
  questions: number;
  correct: number;
  wrong: number;
  blank: number;
  net: number;
  doc_net: number | null;
}

export interface ImportPart {
  part: string | null;
  section: string;
  section_label: string;
  question_count: number;
}

export interface ImportCheck {
  code: string;
  label: string;
  ok: boolean;
  detail: string | null;
}

export interface ImportMatchStats {
  alias: number;
  auto: number;
  ai: number;
  none: number;
}

export interface SectionChoice {
  value: string;
  label: string;
}

export interface TopicChoice {
  id: number;
  name: string;
  subject_name: string;
  grade_level?: number | null;
}

export interface ExamImportDraft {
  title: string | null;
  exam_date: string | null;
  grade_hint: number | null;
  universe: "tyt" | "ayt" | "lgs" | "okul";
  section: string;
  section_label: string;
  scope: "full" | "brans" | "session";
  /** LGS tek oturum karnesi: "sozel" (50 soru) | "sayisal" (40 soru). */
  session?: "sozel" | "sayisal" | null;
  confidence: "high" | "medium" | "low";
  parts: ImportPart[];
  subjects: ImportDraftSubject[];
  rows: ImportDraftRow[];
  checks: ImportCheck[];
  suspect_count: number;
  match_stats: ImportMatchStats;
  duplicate_exam_id: number | null;
  /** Mükerrer tespiti (exam_duplicate TEK MERKEZ): exact → kayıt açılmaz
   *  (yol: yerine yaz); likely → uyarı, koç yerine yazar ya da ayrı kaydeder. */
  duplicate: ImportDuplicate | null;
  score_info: Record<string, unknown> | null;
  topic_choices: TopicChoice[];
  section_choices: SectionChoice[];
  credits_charged: number;
  /** Ücretsiz paket hakkıyla yapıldıysa kalan hak; ücretli pakette null. */
  free_quota_left?: number | null;
}

/** PDF analizi hakkı — ücretsiz pakette tek seferlik sayılı hak. */
export interface ExamImportQuota {
  available: boolean;
  free_mode: boolean;
  quota: number;
  used: number;
  left: number;
  credits_per_import: number;
}

export interface ImportDuplicate {
  exam_id: number;
  level: "exact" | "likely";
  reason:
    | "same_file"
    | "same_answers"
    | "near_answers"
    | "same_title_date"
    | "near_title_date";
  reason_label: string;
  title: string;
  exam_date: string;
  similarity: number;
}

export interface ConfirmRow {
  subject_raw: string | null;
  question_no: number | null;
  topic_raw: string | null;
  topic_id: number | null;
  correct_answer: string | null;
  student_answer: string | null;
  result: ImportResultValue;
  is_suspect: boolean;
  manually_edited: boolean;
}

export interface ExamImportConfirmBody {
  title: string;
  exam_date: string;
  section: string;
  scope?: string | null;
  grade_hint?: number | null;
  note?: string | null;
  /** "likely" mükerrere rağmen AYRI kaydet (exact'te sunucu yok sayar). */
  force?: boolean;
  /** Mevcut kaydın YERİNE yaz — yeni kayıt açılmaz, analiz iki kez saymaz. */
  replace_exam_id?: number | null;
  score_info?: Record<string, unknown> | null;
  rows: ConfirmRow[];
}

export interface ExamImportConfirmResult {
  exam_id: number;
  title: string;
  exam_date: string;
  section: string;
  section_label: string;
  net: number;
  total_correct: number;
  total_wrong: number;
  total_blank: number;
  question_count: number;
  matched_topic_count: number;
  wrong_topic_ids: number[];
}

// ============================================================================
// Konu × deneme analizi (Faz 2)
// ============================================================================

export interface AnalysisSectionOption {
  value: string;
  label: string;
  count: number;
}

export interface AnalysisExamMeta {
  id: number;
  title: string;
  exam_date: string;
  net: number;
}

export interface AnalysisCell {
  exam_id: number;
  total: number;
  correct: number;
  wrong: number;
  blank: number;
  accuracy: number;
}

export interface AnalysisTopicRow {
  topic_id: number;
  topic_name: string;
  subject_name: string;
  total: number;
  correct: number;
  wrong: number;
  blank: number;
  accuracy: number;
  exams_seen: number;
  cells: AnalysisCell[];
}

export interface AnalysisOpportunity {
  topic_id: number;
  topic_name: string;
  subject_name: string;
  total: number;
  wrong: number;
  blank: number;
  accuracy: number;
  net_gain_per_exam: number;
  recent_total?: number | null;
  recent_lost?: number | null;
  older_total?: number | null;
  older_lost?: number | null;
}

/** Önceki denemelerde kayıp vardı; son denemelerde soru geldi, kayıp yok. */
export interface AnalysisClosedTopic {
  topic_id: number;
  topic_name: string;
  subject_name: string;
  recent_total: number;
  recent_lost: number;
  older_total: number;
  older_lost: number;
}

export interface AnalysisEvidenceQuestion {
  question_id: number;
  question_no: number | null;
  result: "dogru" | "yanlis" | "bos" | string;
  student_answer: string | null;
  correct_answer: string | null;
  label_raw: string | null;
  subject_raw: string | null;
}

/** Kanıt: bir denemede bu konudan gelen sorular (sorulmadıysa asked=false). */
export interface AnalysisEvidenceExam {
  exam_id: number;
  title: string;
  exam_date: string;
  half: "first" | "last";
  asked: boolean;
  correct: number;
  wrong: number;
  blank: number;
  total: number;
  questions: AnalysisEvidenceQuestion[];
}

export interface AnalysisTrendTopic {
  topic_id: number;
  topic_name: string;
  subject_name: string;
  first_accuracy: number;
  last_accuracy: number;
  first_correct: number;
  first_total: number;
  last_correct: number;
  last_total: number;
  last_wrong: number;
  last_blank: number;
  first_exam_count: number;
  last_exam_count: number;
  evidence_level: "zayif" | "orta" | "guclu";
  latest_exam_date: string | null;
  latest_correct: number;
  latest_total: number;
  evidence: AnalysisEvidenceExam[];
}

export interface ExamTopicAnalysisResponse {
  section: string | null;
  section_label: string | null;
  section_options: AnalysisSectionOption[];
  exams: AnalysisExamMeta[];
  topics: AnalysisTopicRow[];
  opportunities: AnalysisOpportunity[];
  forgotten: AnalysisTrendTopic[];
  improved: AnalysisTrendTopic[];
  closed?: AnalysisClosedTopic[];
  recent_exam_count?: number;
  unmatched_questions: number;
  analyzed_question_count: number;
  /** İstenen seride PDF'ten aktarılmış deneme yok (başka seriye kaymaz). */
  series_missing?: boolean;
}

/** Seçici köprü: denemenin bir yanlış sorusu (arşiv durumu işaretli). */
export interface ExamWrongRow {
  question_id: number;
  question_no: number | null;
  subject: string | null;
  topic_id: number | null;
  topic_name: string | null;
  topic_label_raw: string | null;
  correct_answer: string | null;
  student_answer: string | null;
  archived: boolean;
}

export interface ExamWrongRowsResponse {
  exam_id: number;
  title: string;
  rows: ExamWrongRow[];
  error_types: { value: string; label: string }[];
}

export interface WrongBridgeItem {
  question_id: number;
  error_type?: string | null;
}

/** İçe aktarmada kullanıcı beyanı (BEYAN ESAS — tespit bekçiye döner). */
export interface ImportDeclaration {
  declaredSection?: string | null;
  declaredGrade?: number | null;
}

/** Deneme → Yanlış Soru Arşivi köprüsü sonucu (Faz 3, idempotent). */
export interface WrongBridgeResult {
  created: number;
  skipped_existing: number;
  skipped_no_topic: number;
  total_wrong: number;
}

// ---------------------------------------------------------------------------
// Arka plan okuma işi (2026-10-29)
// ---------------------------------------------------------------------------

export type AiJobStatus = "queued" | "running" | "done" | "failed" | "consumed" | "dismissed";

export interface AiJobBrief {
  id: number;
  kind: string;
  status: AiJobStatus;
  status_label: string;
  stage: string | null;
  student_id: number | null;
  student_name: string | null;
  own_upload: boolean;
  filename: string | null;
  created_at: string | null;
  finished_at: string | null;
  error_code: string | null;
  error_message: string | null;
  error_details: Record<string, unknown> | null;
  retryable: boolean;
  credits_charged: number | null;
  acknowledged: boolean;
}

export interface AiJobDetail {
  job: AiJobBrief;
  draft: ExamImportDraft | null;
}

export interface AiJobListResponse {
  items: AiJobBrief[];
  active_count: number;
  ready_count: number;
}

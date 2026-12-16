/**
 * Öğretmen paneli endpoint'lerinin tipli sarmalayıcıları (Paket 5).
 *
 * Bu modül SADECE okuma (GET) sarmalayıcıları içerir. Mutation hook'ları
 * Paket 7'de gelir.
 *
 * QueryKey sözleşmesi backend `MutationResponse.invalidate` listesindeki
 * "teacher:{teacher_id}:students:{id}:day:{date}" gibi düz string'lerle birebir
 * uyumlu olmalıdır (applyInvalidate `:` ile split eder — R-006).
 *
 * Frontend "me" placeholder'ı kullanıyor: öğretmen kendi id'sini bilmeden
 * queryKey üretebilsin diye. Backend invalidate'inde gerçek teacher_id geçer
 * ama uzunluk eşleşmesi yapılmaz; her queryKey o teacher'a özeldir (cookie).
 */
import { api, type MutationResponse } from "@/lib/api";
import type {
  GradePeriodListResponse,
  TransitionPreview,
} from "@/lib/types/period";
import type {
  ArchiveCandidatesResponse,
  ExamNotifyParentsBody,
  ExamNotifyParentsResult,
  ExamParentPreviewResponse,
  BookArchiveResult,
  CoachingReportDetail,
  CoachingReportListResponse,
  BookOptionsResponse,
  DashboardWarningsFeedResponse,
  PromoteFormResponse,
  ReviewStruggleResponse,
  SectionOptionsResponse,
  TaskPickerResponse,
  TopicBoardResponse,
  TaskQuantityResponse,
  PageSuggestionResponse,
  SectionStatsResponse,
  SidebarResponse,
  SubjectListResponse,
  StudentBookListResponse,
  StudentExamListResponse,
  ExamQuestionsResponse,
  WorkBlockListResponse,
  StudentSessionListResponse,
  SessionPrefillResponse,
  BillingMonthResponse,
  StudentPaymentsResponse,
  AiConsentResponse,
  AiTogglesResponse,
  AiUsageResponse,
  CoachingInsightCacheResponse,
  TeacherPlanResponse,
  TrialStatusResponse,
  SubscriptionRequestBody,
  SubscriptionRequestResult,
  StudentParentsResponse,
  TeacherBadgesResponse,
  TeacherBookListResponse,
  TeacherBurnoutFleetResponse,
  TeacherDashboardResponse,
  TeacherDnaResponse,
  TeacherFocusResponse,
  TeacherGoalsResponse,
  TeacherMeResponse,
  TeacherRequestDetail,
  TeacherRequestListResponse,
  TeacherReviewFleetResponse,
  CarryoverCandidatesResponse,
  CurriculumProgressResponse,
  TopicInsight,
  NextUnitsResponse,
  TeacherReviewResponse,
  ReviewCandidatesResponse,
  TeacherStudentAnalyticsResponse,
  TeacherStudentDayResponse,
  ParentProgramPreviewResponse,
  TeacherStudentDetailResponse,
  TeacherStudentListResponse,
  TeacherStudentWeekResponse,
  TeacherWeekNote,
} from "@/lib/types/teacher";

// =============================================================================
// QueryKey üreticileri
// =============================================================================

export const teacherKeys = {
  me: () => ["teacher", "me"] as const,
  dashboard: () => ["teacher", "me", "dashboard"] as const,
  badges: () => ["teacher", "me", "badges"] as const,

  // /students — params kısmı listede string olarak normalize edildi (q + filter + page)
  studentsList: (params: TeacherStudentsListParams) =>
    [
      "teacher",
      "me",
      "students",
      params.q ?? "",
      params.risk ?? "all",
      // status anahtara DAHİL olmalı — eksikken filtre değişimi aynı cache'i
      // gösterip "filtre çalışmıyor" görünüyordu (2026-08-11 saha bulgusu)
      params.status ?? "tum",
      params.grade_level ?? "",
      params.class_group ?? "",
      String(params.page ?? 1),
      String(params.page_size ?? 25),
    ] as const,

  student: (id: number) => ["teacher", "me", "students", String(id)] as const,
  studentSummary: (id: number) =>
    ["teacher", "me", "students", String(id), "summary"] as const,
  studentDay: (id: number, date: string) =>
    ["teacher", "me", "students", String(id), "day", date] as const,
  studentWeek: (id: number, start: string) =>
    ["teacher", "me", "students", String(id), "week", start] as const,
  studentPrograms: (id: number) =>
    ["teacher", "me", "students", String(id), "programs"] as const,
  studentBooks: (id: number, includeArchived = false) =>
    includeArchived
      ? (["teacher", "me", "students", String(id), "books", "all"] as const)
      : (["teacher", "me", "students", String(id), "books"] as const),
  gradePeriods: (id: number) =>
    ["teacher", "me", "students", String(id), "grade-periods"] as const,
  archiveCandidates: (id: number) =>
    ["teacher", "me", "students", String(id), "books", "archive-candidates"] as const,
  studentParents: (id: number) =>
    ["teacher", "me", "students", String(id), "parents"] as const,
  carryoverCandidates: (id: number, programId?: number | null) =>
    ["teacher", "me", "students", String(id), "carryover", String(programId ?? "active")] as const,
  topicInsights: (id: number, topicIds: number[]) =>
    ["teacher", "me", "students", String(id), "topic-insights", topicIds.join(",")] as const,
  studentCurriculum: (id: number) =>
    ["teacher", "me", "students", String(id), "curriculum"] as const,
  studentNextUnits: (id: number) =>
    ["teacher", "me", "students", String(id), "next-units"] as const,

  // Paket 3.5a — haftalık plan yardımcıları
  studentSidebar: (id: number, subjectId: number | null) =>
    [
      "teacher",
      "me",
      "students",
      String(id),
      "sidebar",
      subjectId === null ? "" : String(subjectId),
    ] as const,
  studentAllSubjects: (id: number) =>
    ["teacher", "me", "students", String(id), "all-subjects"] as const,
  studentTaskPicker: (id: number, q: string) =>
    ["teacher", "me", "students", String(id), "task-picker", q] as const,
  studentTopicBoard: (id: number, subjectId: number | "") =>
    [
      "teacher", "me", "students", String(id), "topic-board",
      subjectId === "" ? "" : String(subjectId),
    ] as const,
  pageSuggestion: (id: number, topicId: number | null, note: string, excludeTaskId: number | null = null) =>
    [
      "teacher", "me", "students", String(id), "page-suggestion",
      topicId === null ? "" : String(topicId), note, excludeTaskId === null ? "" : String(excludeTaskId),
    ] as const,
  taskQuantity: (id: number, subjectId: number | null) =>
    [
      "teacher", "me", "students", String(id), "task-quantity",
      subjectId === null ? "" : String(subjectId),
    ] as const,
  studentBooksBySubject: (id: number, subjectId: number | null) =>
    [
      "teacher",
      "me",
      "students",
      String(id),
      "books-by-subject",
      subjectId === null ? "" : String(subjectId),
    ] as const,
  studentBookSections: (id: number, bookId: number) =>
    [
      "teacher",
      "me",
      "students",
      String(id),
      "book-sections",
      String(bookId),
    ] as const,
  studentSectionStats: (id: number, sectionId: number) =>
    [
      "teacher",
      "me",
      "students",
      String(id),
      "section-stats",
      String(sectionId),
    ] as const,
  studentReviewChips: (
    id: number,
    subjectId: number,
    targetDate: string,
  ) =>
    [
      "teacher",
      "me",
      "students",
      String(id),
      "review-chips",
      String(subjectId),
      targetDate,
    ] as const,

  requestsList: (params: TeacherRequestsListParams) =>
    [
      "teacher",
      "me",
      "requests",
      params.status ?? "pending",
      params.type ?? "all",
      params.student_id !== undefined ? String(params.student_id) : "",
      String(params.page ?? 1),
      String(params.page_size ?? 25),
    ] as const,
  request: (id: number) => ["teacher", "me", "requests", String(id)] as const,

  books: () => ["teacher", "me", "books"] as const,
  studentBookGrid: (studentId: number, bookId: number) =>
    [
      "teacher",
      "me",
      "students",
      String(studentId),
      "book-grid",
      String(bookId),
    ] as const,

  // Paket 3.5c — Sınıf Yükselt / Hedefler / Tekrar / DNA / Odak
  studentPromoteForm: (studentId: number) =>
    ["teacher", "me", "students", String(studentId), "promote-form"] as const,
  studentFocus: (studentId: number) =>
    ["teacher", "me", "students", String(studentId), "focus"] as const,
  studentDna: (studentId: number) =>
    ["teacher", "me", "students", String(studentId), "dna"] as const,
  studentReview: (studentId: number) =>
    ["teacher", "me", "students", String(studentId), "review"] as const,
  studentReviewCandidates: (studentId: number, subjectId: number) =>
    ["teacher", "me", "students", String(studentId), "review", "candidates", String(subjectId)] as const,
  studentGoals: (studentId: number) =>
    ["teacher", "me", "students", String(studentId), "goals"] as const,

  // Paket 3.5d.1 — Analitik / Fleet panoları
  studentAnalytics: (studentId: number) =>
    ["teacher", "me", "students", String(studentId), "analytics"] as const,
  burnoutFleet: () => ["teacher", "me", "burnout"] as const,
  reviewFleet: () => ["teacher", "me", "review"] as const,

  // Paket 3.5d.2 — Dashboard warnings feed
  warningsFeed: () => ["teacher", "me", "dashboard", "warnings-feed"] as const,
  taskTemplates: () => ["teacher", "me", "task-templates"] as const,
  studentWorkBlocks: (id: number) =>
    ["teacher", "me", "students", String(id), "work-blocks"] as const,
  studentExams: (id: number, period?: string) =>
    ["teacher", "me", "students", String(id), "exams", period ?? "current"] as const,
  /** Denemenin soru satırları (salt okuma) — deneme detayı / karne. */
  examQuestions: (examId: number) =>
    ["teacher", "me", "exams", String(examId), "questions"] as const,
  /** Deneme duyurusu önizlemesi — gönderim öncesi salt-okuma içerik. */
  examParentPreview: (examId: number) =>
    ["teacher", "me", "exams", String(examId), "parent-preview"] as const,
  studentSessions: (id: number) =>
    ["teacher", "me", "students", String(id), "sessions"] as const,
  sessionPrefill: (id: number) =>
    ["teacher", "me", "students", String(id), "sessions", "prefill"] as const,
  billing: (month: string) => ["teacher", "me", "billing", month] as const,
  studentPayments: (id: number) =>
    ["teacher", "me", "students", String(id), "payments"] as const,
  aiConsent: () => ["teacher", "me", "ai-consent"] as const,
  aiToggles: (id: number) =>
    ["teacher", "me", "students", String(id), "ai-toggles"] as const,
  aiUsage: (days: number) => ["teacher", "me", "ai-usage", String(days)] as const,
  coachingInsight: (id: number) =>
    ["teacher", "me", "students", String(id), "coaching-insight"] as const,
  weeklyReports: (id: number) =>
    ["teacher", "me", "students", String(id), "weekly-reports"] as const,
  weeklyReport: (reportId: number) =>
    ["teacher", "me", "weekly-reports", String(reportId)] as const,
  plan: () => ["teacher", "me", "plan"] as const,
  trialStatus: () => ["teacher", "me", "trial-status"] as const,
} as const;

// =============================================================================
// Filtre tipleri
// =============================================================================

export interface TeacherStudentsListParams {
  q?: string;
  grade_level?: number;
  risk?: "all" | "ok" | "medium" | "high" | "critical" | "at_risk";
  /** aktif / pasif / tum — verilmezse backend "tum" (geriye uyum). */
  status?: "aktif" | "molada" | "pasif" | "tum";
  /** Şube; "__none__" = şubesiz öğrenciler */
  class_group?: string;
  page?: number;
  page_size?: number;
}

export interface TeacherRequestsListParams {
  status?: "pending" | "approved" | "rejected" | "withdrawn" | "resolved" | "all";
  type?: "change" | "replace" | "remove" | "question" | "add" | "all";
  student_id?: number;
  page?: number;
  page_size?: number;
}

// =============================================================================
// GET sarmalayıcıları
// =============================================================================

function buildQuery(params: Record<string, string | number | undefined>): string {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "") continue;
    qs.set(k, String(v));
  }
  const s = qs.toString();
  return s ? `?${s}` : "";
}

export function getTeacherMe(): Promise<TeacherMeResponse> {
  return api<TeacherMeResponse>("/api/v2/teacher/me");
}

export function getTeacherDashboard(): Promise<TeacherDashboardResponse> {
  return api<TeacherDashboardResponse>("/api/v2/teacher/dashboard");
}

export function getTeacherBadges(): Promise<TeacherBadgesResponse> {
  return api<TeacherBadgesResponse>("/api/v2/teacher/badges");
}

export function getTeacherStudentExams(
  studentId: number,
  period?: string,
): Promise<StudentExamListResponse> {
  const q = period ? `?period=${encodeURIComponent(period)}` : "";
  return api<StudentExamListResponse>(
    `/api/v2/teacher/students/${studentId}/exams${q}`,
  );
}

export function getTeacherExamQuestions(examId: number): Promise<ExamQuestionsResponse> {
  return api<ExamQuestionsResponse>(`/api/v2/teacher/exams/${examId}/questions`);
}

export function getTeacherWorkBlocks(
  studentId: number,
  includeArchived = false,
): Promise<WorkBlockListResponse> {
  const qs = includeArchived ? "?include_archived=true" : "";
  return api<WorkBlockListResponse>(
    `/api/v2/teacher/students/${studentId}/work-blocks${qs}`,
  );
}

export function getTeacherStudentSessions(
  studentId: number,
): Promise<StudentSessionListResponse> {
  return api<StudentSessionListResponse>(
    `/api/v2/teacher/students/${studentId}/sessions`,
  );
}

export function getTeacherSessionPrefill(
  studentId: number,
): Promise<SessionPrefillResponse> {
  return api<SessionPrefillResponse>(
    `/api/v2/teacher/students/${studentId}/sessions/prefill`,
  );
}

export function getTeacherBilling(month: string): Promise<BillingMonthResponse> {
  return api<BillingMonthResponse>(`/api/v2/teacher/billing?month=${month}`);
}

export function getTeacherStudentPayments(
  studentId: number,
): Promise<StudentPaymentsResponse> {
  return api<StudentPaymentsResponse>(
    `/api/v2/teacher/students/${studentId}/payments`,
  );
}

export function getTeacherAiConsent(): Promise<AiConsentResponse> {
  return api<AiConsentResponse>("/api/v2/teacher/ai-consent");
}

export function getTeacherAiToggles(studentId: number): Promise<AiTogglesResponse> {
  return api<AiTogglesResponse>(`/api/v2/teacher/students/${studentId}/ai-toggles`);
}

export function getTeacherAiUsage(days: number): Promise<AiUsageResponse> {
  return api<AiUsageResponse>(`/api/v2/teacher/ai-usage?days=${days}`);
}

export function getTeacherCoachingInsight(
  studentId: number,
): Promise<CoachingInsightCacheResponse> {
  return api<CoachingInsightCacheResponse>(
    `/api/v2/teacher/students/${studentId}/coaching-insight`,
  );
}

export function getTeacherWeeklyReports(
  studentId: number,
): Promise<CoachingReportListResponse> {
  return api<CoachingReportListResponse>(
    `/api/v2/teacher/students/${studentId}/weekly-reports`,
  );
}

export function getTeacherWeeklyReport(
  reportId: number,
): Promise<CoachingReportDetail> {
  return api<CoachingReportDetail>(`/api/v2/teacher/weekly-reports/${reportId}`);
}

export function teacherWeeklyReportHtmlUrl(reportId: number): string {
  return `/api/v2/teacher/weekly-reports/${reportId}/html`;
}

export function teacherWeeklyReportParentHtmlUrl(reportId: number): string {
  return `/api/v2/teacher/weekly-reports/${reportId}/parent-html`;
}

export function getTeacherPlan(): Promise<TeacherPlanResponse> {
  return api<TeacherPlanResponse>("/api/v2/teacher/plan");
}

export function getTeacherTrialStatus(): Promise<TrialStatusResponse> {
  return api<TrialStatusResponse>("/api/v2/teacher/trial-status");
}

export function submitSubscriptionRequest(
  body: SubscriptionRequestBody,
): Promise<MutationResponse<SubscriptionRequestResult>> {
  return api<MutationResponse<SubscriptionRequestResult>>(
    "/api/v2/teacher/subscription-request",
    { method: "POST", body: JSON.stringify(body) },
  );
}

export function cancelSubscription(
  body?: { reason_code?: string | null; note?: string | null },
): Promise<MutationResponse<SubscriptionRequestResult>> {
  // Faz 3B: opsiyonel iptal-anı neden anketi — gövdesiz çağrı geriye uyumlu.
  return api<MutationResponse<SubscriptionRequestResult>>(
    "/api/v2/teacher/subscription/cancel",
    { method: "POST", ...(body ? { body: JSON.stringify(body) } : {}) },
  );
}

export function resumeSubscription(): Promise<MutationResponse<SubscriptionRequestResult>> {
  return api<MutationResponse<SubscriptionRequestResult>>(
    "/api/v2/teacher/subscription/resume", { method: "POST" },
  );
}

export function getTeacherStudents(
  params: TeacherStudentsListParams,
): Promise<TeacherStudentListResponse> {
  const qs = buildQuery({
    q: params.q,
    grade_level: params.grade_level,
    risk: params.risk,
    status: params.status,
    class_group: params.class_group,
    page: params.page,
    page_size: params.page_size,
  });
  return api<TeacherStudentListResponse>(`/api/v2/teacher/students${qs}`);
}

export function getTeacherStudent(id: number): Promise<TeacherStudentDetailResponse> {
  return api<TeacherStudentDetailResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(id))}`,
  );
}

export function getTeacherStudentDay(
  id: number,
  date?: string,
): Promise<TeacherStudentDayResponse> {
  const qs = buildQuery({ date });
  return api<TeacherStudentDayResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(id))}/day${qs}`,
  );
}

export function getTeacherStudentWeek(
  id: number,
  start?: string,
  programId?: number | null,
  end?: string,
): Promise<TeacherStudentWeekResponse> {
  const qs = buildQuery({
    start,
    program_id: programId != null ? String(programId) : undefined,
    end,
  });
  return api<TeacherStudentWeekResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(id))}/week${qs}`,
  );
}

export function getTopicInsights(id: number, topicIds: number[]): Promise<{ items: TopicInsight[] }> {
  return api<{ items: TopicInsight[] }>(
    `/api/v2/teacher/students/${encodeURIComponent(String(id))}/topic-insights?topic_ids=${topicIds.join(",")}`,
  );
}

export function getTeacherStudentCurriculum(
  id: number,
): Promise<CurriculumProgressResponse> {
  return api<CurriculumProgressResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(id))}/curriculum`,
  );
}

export function getTeacherNextUnits(id: number): Promise<NextUnitsResponse> {
  return api<NextUnitsResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(id))}/next-units`,
  );
}

export function getCarryoverCandidates(
  id: number,
  programId?: number | null,
): Promise<CarryoverCandidatesResponse> {
  const qs = buildQuery({
    program_id: programId != null ? String(programId) : undefined,
  });
  return api<CarryoverCandidatesResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(id))}/carryover-candidates${qs}`,
  );
}

export function getParentProgramPreview(
  id: number,
  opts: { start?: string; programId?: number | null } = {},
): Promise<ParentProgramPreviewResponse> {
  const qs = buildQuery({
    week_start: opts.start,
    program_id: opts.programId != null ? String(opts.programId) : undefined,
  });
  return api<ParentProgramPreviewResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(id))}/program/parent-preview${qs}`,
  );
}

export function getTeacherStudentPrograms(
  id: number,
): Promise<import("@/lib/types/teacher").WeeklyProgramListResponse> {
  return api(
    `/api/v2/teacher/students/${encodeURIComponent(String(id))}/programs`,
  );
}

export function getTeacherStudentBooks(
  id: number,
  includeArchived = false,
): Promise<StudentBookListResponse> {
  const q = includeArchived ? "?include_archived=true" : "";
  return api<StudentBookListResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(id))}/books${q}`,
  );
}

/** P4 — geçen dönemden kalan kitaplar (arşiv önerisi). */
export function getArchiveCandidates(
  id: number,
): Promise<ArchiveCandidatesResponse> {
  return api<ArchiveCandidatesResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(id))}/books/archive-candidates`,
  );
}

/** P4 — kitapları arşivle / arşivden çıkar (toplu, idempotent). */
export function archiveStudentBooks(
  id: number,
  bookIds: number[],
  archived: boolean,
): Promise<MutationResponse<BookArchiveResult>> {
  return api<MutationResponse<BookArchiveResult>>(
    `/api/v2/teacher/students/${encodeURIComponent(String(id))}/books/archive`,
    { method: "POST", body: JSON.stringify({ book_ids: bookIds, archived }) },
  );
}

export function getTeacherStudentParents(id: number): Promise<StudentParentsResponse> {
  return api<StudentParentsResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(id))}/parents`,
  );
}

export function getTeacherRequests(
  params: TeacherRequestsListParams,
): Promise<TeacherRequestListResponse> {
  const qs = buildQuery({
    status: params.status,
    type: params.type,
    student_id: params.student_id,
    page: params.page,
    page_size: params.page_size,
  });
  return api<TeacherRequestListResponse>(`/api/v2/teacher/requests${qs}`);
}

export function getTeacherRequest(id: number): Promise<TeacherRequestDetail> {
  return api<TeacherRequestDetail>(
    `/api/v2/teacher/requests/${encodeURIComponent(String(id))}`,
  );
}

export function getTeacherBooks(
  studentId?: number,
): Promise<TeacherBookListResponse> {
  return api<TeacherBookListResponse>(
    studentId
      ? `/api/v2/teacher/books?student_id=${encodeURIComponent(String(studentId))}`
      : "/api/v2/teacher/books",
  );
}

// =============================================================================
// Paket 3.5a — haftalık plan yardımcı GET'leri
// =============================================================================

export function getStudentSidebar(
  studentId: number,
  subjectId: number | null,
): Promise<SidebarResponse> {
  const qs = buildQuery({
    subject_id: subjectId !== null ? String(subjectId) : "",
  });
  return api<SidebarResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(studentId))}/sidebar-items${qs}`,
  );
}

export function getStudentAllSubjects(
  studentId: number,
): Promise<SubjectListResponse> {
  return api<SubjectListResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(studentId))}/all-subjects`,
  );
}

export function getTaskPicker(
  studentId: number,
  q: string,
): Promise<TaskPickerResponse> {
  const qs = buildQuery({ q: q.trim() });
  return api<TaskPickerResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(studentId))}/task-picker${qs}`,
  );
}

/** Sayfa birimli kaynaksız görev: son aralık + devam sayfası + kitap notu önerileri. */
export function getPageSuggestion(
  studentId: number,
  topicId: number | null,
  note: string,
  excludeTaskId: number | null = null,
): Promise<PageSuggestionResponse> {
  const qs = buildQuery({
    topic_id: topicId !== null ? String(topicId) : "",
    note: note.trim(),
    exclude_task_id: excludeTaskId !== null ? String(excludeTaskId) : "",
  });
  return api<PageSuggestionResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(studentId))}/page-suggestion${qs}`,
  );
}

/** P3 öğrenilmiş görev adedi — "+N test" butonlarının varsayılanı. */
export function getTaskQuantity(
  studentId: number,
  subjectId: number | null,
): Promise<TaskQuantityResponse> {
  const qs = buildQuery({
    subject_id: subjectId !== null ? String(subjectId) : "",
  });
  return api<TaskQuantityResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(studentId))}/task-quantity${qs}`,
  );
}

export function getTopicBoard(
  studentId: number,
  subjectId: number | null,
): Promise<TopicBoardResponse> {
  const qs = buildQuery({
    subject_id: subjectId !== null ? String(subjectId) : "",
  });
  return api<TopicBoardResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(studentId))}/topic-board${qs}`,
  );
}

export function getStudentBooksBySubject(
  studentId: number,
  subjectId: number | null,
): Promise<BookOptionsResponse> {
  const qs = buildQuery({
    subject_id: subjectId !== null ? String(subjectId) : "",
  });
  return api<BookOptionsResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(studentId))}/books-by-subject${qs}`,
  );
}

export function getStudentBookSections(
  studentId: number,
  bookId: number,
): Promise<SectionOptionsResponse> {
  return api<SectionOptionsResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(studentId))}/book-sections?book_id=${encodeURIComponent(String(bookId))}`,
  );
}

/**
 * Sinema-koltuğu grid (öğretmen → öğrencinin kitabı).
 * Eşdeğer Jinja: book_grid_content.html partial. Tipler v2 student schema'sı
 * ile aynı (BookGridResponse).
 */
export function getTeacherStudentBookGrid(
  studentId: number,
  bookId: number,
): Promise<import("@/lib/types/student").BookGridResponse> {
  return api<import("@/lib/types/student").BookGridResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(studentId))}/books/${encodeURIComponent(String(bookId))}/book-grid`,
  );
}

export function getStudentSectionStats(
  studentId: number,
  sectionId: number,
): Promise<SectionStatsResponse> {
  return api<SectionStatsResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(studentId))}/section-stats?section_id=${encodeURIComponent(String(sectionId))}`,
  );
}

export function getStudentReviewChips(
  studentId: number,
  subjectId: number,
  targetDate: string,
): Promise<ReviewStruggleResponse> {
  return api<ReviewStruggleResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(studentId))}/review-struggle-suggestions?subject_id=${encodeURIComponent(String(subjectId))}&target_date=${encodeURIComponent(targetDate)}`,
  );
}

export function getStudentWeekNotes(
  studentId: number,
  weekStart: string,
): Promise<TeacherWeekNote[]> {
  return api<TeacherWeekNote[]>(
    `/api/v2/teacher/students/${encodeURIComponent(String(studentId))}/week-notes?week_start=${encodeURIComponent(weekStart)}`,
  );
}

// =============================================================================
// Paket 3.5c — Sınıf Yükselt / Hedefler / Tekrar / DNA / Odak (GET)
// =============================================================================

export function getTeacherPromoteForm(
  studentId: number,
): Promise<PromoteFormResponse> {
  return api<PromoteFormResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(studentId))}/promote-form`,
  );
}

export function getTeacherStudentFocus(
  studentId: number,
): Promise<TeacherFocusResponse> {
  return api<TeacherFocusResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(studentId))}/focus`,
  );
}

export function getTeacherStudentDna(
  studentId: number,
): Promise<TeacherDnaResponse> {
  return api<TeacherDnaResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(studentId))}/dna`,
  );
}

export function getTeacherStudentReviewCandidates(
  studentId: number,
  subjectId: number,
): Promise<ReviewCandidatesResponse> {
  return api<ReviewCandidatesResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(studentId))}/review/candidates?subject_id=${encodeURIComponent(String(subjectId))}`,
  );
}

export function getTeacherStudentReview(
  studentId: number,
): Promise<TeacherReviewResponse> {
  return api<TeacherReviewResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(studentId))}/review`,
  );
}

export function getTeacherStudentGoals(
  studentId: number,
): Promise<TeacherGoalsResponse> {
  return api<TeacherGoalsResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(studentId))}/goals`,
  );
}

// =============================================================================
// Paket 3.5d.1 — Analitik / Fleet (GET)
// =============================================================================

export function getTeacherStudentAnalytics(
  studentId: number,
): Promise<TeacherStudentAnalyticsResponse> {
  return api<TeacherStudentAnalyticsResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(studentId))}/analytics`,
  );
}

export function getTeacherBurnoutFleet(): Promise<TeacherBurnoutFleetResponse> {
  return api<TeacherBurnoutFleetResponse>("/api/v2/teacher/burnout");
}

export function getTeacherReviewFleet(): Promise<TeacherReviewFleetResponse> {
  return api<TeacherReviewFleetResponse>("/api/v2/teacher/review");
}

// =============================================================================
// Paket 3.5d.2 — Dashboard warnings feed
// =============================================================================

export function getTeacherWarningsFeed(): Promise<DashboardWarningsFeedResponse> {
  return api<DashboardWarningsFeedResponse>(
    "/api/v2/teacher/dashboard/warnings-feed",
  );
}

export function getTaskTemplates(): Promise<
  import("@/lib/types/teacher").TaskTemplateListResponse
> {
  return api<import("@/lib/types/teacher").TaskTemplateListResponse>(
    "/api/v2/teacher/task-templates",
  );
}

/** Kitap ızgarasındaki "sayaç uyumsuzluğu"nu onarır (koç tetikler). */
export async function reconcileBookCounters(
  studentId: number,
  bookId: number,
): Promise<
  MutationResponse<{
    fixed: number;
    details: {
      section: string;
      reserved: [number, number];
      completed: [number, number];
    }[];
  }>
> {
  return api(
    `/api/v2/teacher/students/${studentId}/books/${bookId}/reconcile-counters`,
    { method: "POST" },
  );
}

export interface GridRevertResult {
  reverted: number;
  task_status: string | null;
  task_date: string | null;
  section_remaining: number;
}

/** Koltuk ızgarası: yanlış işaretlenmiş "çözüldü"yü geri al (görev silinmez). */
export async function revertGridCompleted(
  studentId: number,
  bookId: number,
  sectionId: number,
  body: { task_id: number | null; count: number },
): Promise<MutationResponse<GridRevertResult>> {
  return api(
    `/api/v2/teacher/students/${studentId}/books/${bookId}/sections/${sectionId}/revert-completed`,
    { method: "POST", body: JSON.stringify(body) },
  );
}

/** Koltuk ızgarası: sarı koltuktan rezervi kaldır (kalem/görev boşalırsa silinir). */
export async function releaseGridReserved(
  studentId: number,
  bookId: number,
  sectionId: number,
  body: { task_id: number; count: number },
): Promise<
  MutationResponse<{ released: number; task_deleted: boolean; task_date: string }>
> {
  return api(
    `/api/v2/teacher/students/${studentId}/books/${bookId}/sections/${sectionId}/release-reserved`,
    { method: "POST", body: JSON.stringify(body) },
  );
}

/** P2/P3 — öğrencinin sınıf dönemleri (görev/deneme sayılı). */
export function getGradePeriods(
  studentId: number,
): Promise<GradePeriodListResponse> {
  return api<GradePeriodListResponse>(
    `/api/v2/teacher/students/${studentId}/grade-periods`,
  );
}

/** Dönem başlangıcını düzelt (komşu dönemin bitişi birlikte kayar). */
export function updateGradePeriod(
  studentId: number,
  periodId: number,
  startedOn: string,
): Promise<MutationResponse<GradePeriodListResponse>> {
  return api<MutationResponse<GradePeriodListResponse>>(
    `/api/v2/teacher/students/${studentId}/grade-periods/${periodId}`,
    { method: "POST", body: JSON.stringify({ started_on: startedOn }) },
  );
}

/** Gereksiz dönemi sil — aralığı komşu devralır, GÖREVLER SİLİNMEZ. */
export function deleteGradePeriod(
  studentId: number,
  periodId: number,
): Promise<MutationResponse<GradePeriodListResponse>> {
  return api<MutationResponse<GradePeriodListResponse>>(
    `/api/v2/teacher/students/${studentId}/grade-periods/${periodId}/delete`,
    { method: "POST" },
  );
}

/** P5 — yükseltme uygulanırsa ne olacağını önceden göster (yazma YOK). */
export function getTransitionPreview(
  studentId: number,
  grade: string,
  academicYearId?: number | null,
): Promise<TransitionPreview> {
  const q = new URLSearchParams({ grade });
  if (academicYearId != null) q.set("academic_year_id", String(academicYearId));
  return api<TransitionPreview>(
    `/api/v2/teacher/students/${studentId}/transition-preview?${q.toString()}`,
  );
}

/** Deneme sonucunu bağlı velilere e-posta ile duyur (deneme başına bir kez).
 *
 * `body` verilirse koçun önizlemede düzenlediği metin gönderilir; verilmezse
 * kural motorunun önerisi gider (eski davranış). */
export function notifyParentsExam(
  examId: number,
  body?: ExamNotifyParentsBody,
): Promise<MutationResponse<ExamNotifyParentsResult>> {
  return api<MutationResponse<ExamNotifyParentsResult>>(
    `/api/v2/teacher/exams/${examId}/notify-parents`,
    { method: "POST", body: body ? JSON.stringify(body) : undefined },
  );
}

/** Veliye gidecek deneme e-postasının içeriği — gönderim YOK, salt okuma. */
export function getExamParentPreview(
  examId: number,
): Promise<ExamParentPreviewResponse> {
  return api<ExamParentPreviewResponse>(
    `/api/v2/teacher/exams/${examId}/parent-preview`,
  );
}

/** Veliye gidecek mailin YAZDIRILABİLİR hâli (koç PDF'e kaydeder).
 *
 * Gövde = modaldaki güncel düzenleme; çıktı ekrandakiyle birebir. Gönderim
 * YAPMAZ. HTML string döner — çağıran onu bir iframe'e yazıp print() eder.
 */
export async function getExamParentPreviewHtml(
  examId: number,
  body?: ExamNotifyParentsBody,
): Promise<string> {
  // eslint-disable-next-line lgs/no-bare-fetch -- HTML/text yanıt; api() JSON sarmalayıcısı uyumsuz
  const res = await fetch(
    `/api/v2/teacher/exams/${examId}/parent-preview.html`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body ?? {}),
      credentials: "same-origin",
    },
  );
  if (!res.ok) throw new Error("preview_html_failed");
  return res.text();
}

/** Denemenin veli analiz raporu bağlantısı (varsa geçerli olan, yoksa yeni — 60 gün). */
export interface ExamParentReportLink {
  url: string;
  token: string;
  expires_at: string;
  created: boolean;
}

export function getExamParentReportLink(examId: number) {
  return api<ExamParentReportLink>(`/api/v2/teacher/exams/${examId}/parent-report`, { method: "POST" });
}

export function revokeExamParentReport(examId: number) {
  return api<MutationResponse<null>>(`/api/v2/teacher/exams/${examId}/parent-report/revoke`, { method: "POST" });
}

/** Veli analiz raporunun PDF'i (sunucu üretir) — duyuru penceresi ve WhatsApp ile aynı standart. */
export async function downloadExamParentReportPdf(
  examId: number,
  body?: ExamNotifyParentsBody,
): Promise<void> {
  const res = await api<Response>(`/api/v2/teacher/exams/${examId}/parent-report.pdf`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body ?? {}),
    raw: true,
  });
  const blob = await res.blob();
  const cd = res.headers.get("Content-Disposition") ?? "";
  const name = /filename="([^"]+)"/.exec(cd)?.[1] ?? "deneme-raporu.pdf";
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/** Gelişim / haftalık veli raporu — istek gövdesi. */
export interface StudentParentReportBody {
  kind: "progress" | "weekly";
  series?: string | null;
  week_start?: string | null;
}

/** Veliye gönderilebilecek program haftaları (yeniden eskiye; öğrencinin verisinden). */
export interface ReportWeekOption {
  start: string;
  end: string;
  label: string;
  kind: "program" | "takvim" | "donem";
  days: number;
  task_count: number;
  ends_today: boolean;
}

export function getStudentReportWeeks(studentId: number) {
  return api<{ weeks: ReportWeekOption[] }>(`/api/v2/teacher/students/${studentId}/report-weeks`);
}

export function getStudentParentReportLink(studentId: number, body: StudentParentReportBody) {
  return api<ExamParentReportLink>(`/api/v2/teacher/students/${studentId}/parent-report-link`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export async function downloadStudentParentReportPdf(studentId: number, body: StudentParentReportBody) {
  const res = await api<Response>(`/api/v2/teacher/students/${studentId}/parent-report.pdf`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    raw: true,
  });
  await saveBlobResponse(res, "veli-raporu.pdf");
}

async function saveBlobResponse(res: Response, fallback: string) {
  const blob = await res.blob();
  const cd = res.headers.get("Content-Disposition") ?? "";
  const name = /filename="([^"]+)"/.exec(cd)?.[1] ?? fallback;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

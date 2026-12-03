"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { api, ApiError, type MutationResponse } from "@/lib/api";
import { applyInvalidate } from "@/lib/invalidate";
import {
  archiveStudentBooks,
  notifyParentsExam,
  reconcileBookCounters,
  releaseGridReserved,
  revertGridCompleted,
  type GridRevertResult,
  teacherKeys,
} from "@/lib/api/teacher";
import type {
  BookArchiveResult,
  ExamNotifyParentsBody,
  ExamNotifyParentsResult,
  CoachingReportDetail,
  CoachingReportRow,
  BulkResult,
  BulkTasksBody,
  CarryoverBody,
  CarryoverResult,
  DnaNotifyParentBody,
  DnaNotifyParentResult,
  ExamCreateBody,
  ExamResultRow,
  CoachingSessionCreateBody,
  CoachingSessionRow,
  PaymentCreateBody,
  AiConsentResponse,
  AiTogglesResponse,
  SessionDraftResponse,
  TranscribeResponse,
  CoachingInsightCacheResponse,
  GoalNodeRow,
  ParentInviteBody,
  ParentInviteResult,
  ParentNoteBody,
  ParentNoteResult,
  StudentResetPasswordResult,
  PromoteBody,
  PromoteResult,
  RequestApproveBody,
  RequestRejectBody,
  RequestRespondBody,
  ReviewCardsActionResult,
  StudentDataDeleteStatus,
  ReviewSeedBody,
  ReviewSeedResult,
  StudentBookAssignBody,
  StudentBookBulkAssignBody,
  StudentBookBulkAssignResult,
  StudentBookListItem,
  StudentBriefProfile,
  StudentCreateBody,
  StudentCreateResult,
  StudentPatchBody,
  StudentPauseResult,
  TaskCreateBody,
  TaskItemBody,
  SetWeekAnchorBody,
  SetWeekAnchorResult,
  TaskItemPatchBody,
  TaskItemResultBody,
  TaskPatchBody,
  TaskSpreadBody,
  TaskSpreadResult,
  TaskSingleItemEditBody,
  WorkBlock,
  WorkBlockCreateBody,
  WorkBlockUpdateBody,
  TeacherGoalActionResult,
  TeacherGoalCreateBody,
  TeacherGoalUpdateBody,
  TeacherRequestDetail,
  TeacherStudentDayResponse,
  TeacherTask,
} from "@/lib/types/teacher";

/**
 * Öğretmen paneli mutation hook'ları (Dalga 3 Paket 7).
 *
 * Sözleşme:
 *   - Tüm mutation'lar başarıda backend'in MutationResponse.invalidate listesini
 *     applyInvalidate ile uygular (R-006 OOB swap karşılığı).
 *   - Görev mutasyonları gün cache'i üzerinde optimistic update yapar; 4xx
 *     hatasında rollback + toast (RESERVE_OVER_CAPACITY, has_history, vs.)
 *   - 422 detail.code'a göre Türkçe açıklayıcı toast mesajı.
 *
 * Geliştirici notu: `dateIso` parametresi alan hook'lar gün cache'i üzerinde
 * çalışır; gün-bağımsız işlemler (öğrenci CRUD, kitap atama, veli) için bu yok.
 */

// =============================================================================
// Ortak yardımcılar
// =============================================================================

function errorMessage(e: unknown, fallback: string): string {
  if (e instanceof ApiError) return e.detail?.message ?? fallback;
  return fallback;
}

function errorCode(e: unknown): string | undefined {
  if (e instanceof ApiError) return e.detail?.code;
  return undefined;
}

/**
 * ai_credit_exhausted (402) — backend `details.upgrade_url` + `upgrade_to_plan_label`
 * döner. Toast'ta "Solo Başlangıç paketini al →" linki gösterip /teacher/plan'a
 * yönlendirir. Sonner toast.action API'sini kullanır.
 */
function showCreditExhaustedToast(e: unknown): void {
  let message = "Bu ay için yapay zekâ kredin bitti.";
  let upgradeLabel = "Solo Başlangıç";
  let upgradeUrl = "/teacher/plan";
  if (e instanceof ApiError) {
    if (e.detail?.message) message = e.detail.message;
    const details = (e.detail as { details?: { upgrade_url?: string; upgrade_to_plan_label?: string } })?.details;
    if (details?.upgrade_url) upgradeUrl = details.upgrade_url;
    if (details?.upgrade_to_plan_label) upgradeLabel = details.upgrade_to_plan_label;
  }
  toast.error(message, {
    description: `${upgradeLabel} paketine geçerek kesintisiz devam et.`,
    action: {
      label: "Paketi al",
      onClick: () => {
        if (typeof window !== "undefined") window.location.href = upgradeUrl;
      },
    },
    duration: 8000,
  });
}

/** detail.code'a göre kullanıcı dostu kısa başlık (toast title). */
function errorTitle(e: unknown, fallback: string): string {
  const code = errorCode(e);
  switch (code) {
    case "RESERVE_OVER_CAPACITY":
      return "Kapasite yetersiz";
    case "has_history":
      return "Silinemiyor: geçmiş var";
    case "has_reservations":
      return "Silinemiyor: aktif rezerv var";
    case "email_taken":
      return "E-posta zaten kayıtlı";
    case "email_taken_own_student":
      return "Bu öğrencin zaten kayıtlı";
    case "already_invited":
      return "Bekleyen davet var";
    case "already_linked":
      return "Veli zaten bağlı";
    case "already_assigned":
      return "Kitap zaten atalı";
    case "plan_quota_exceeded":
      return "Plan kotası dolu";
    case "paywall_active":
      return "Koçluk şimdilik kısıtlı";
    case "free_tier_duplicate_account":
      return "Ücretsiz paket kişi başına bir hesaptır";
    case "track_required":
    case "graduate_mode_required":
    case "full_name_required":
    case "invalid_email":
    case "invalid_grade":
    case "invalid_section":
      return "Eksik veya hatalı bilgi";
    case "already_answered":
      return "Talep zaten yanıtlandı";
    case "request_not_found":
    case "student_not_found":
    case "task_not_found":
    case "book_not_found":
    case "assignment_not_found":
    case "link_not_found":
      return "Bulunamadı";
    default:
      return fallback;
  }
}

/**
 * Backend'in "işlem oldu ama bunu bil" mesajları (MutationResponse.warnings).
 * Hata DEĞİL — örn. kayıtlı kapasite aşılarak yapılan atama. Başarı toast'ının
 * yerine geçer ki koç iki bildirim birden görmesin.
 */
function showWarnings(res: { warnings?: string[] }, successTitle: string): void {
  const w = res.warnings ?? [];
  if (w.length === 0) {
    toast.success(successTitle);
    return;
  }
  toast.warning(successTitle, { description: w.join(" · ") });
}

function showError(e: unknown, fallbackTitle: string) {
  const code = errorCode(e);
  // Kısıtlama / ücretsiz hesap tekilliği: sebep + TEK TIK çözüm (paket sayfası,
  // uygun paket seçili ve ödeme penceresi açık gelir).
  if (code === "paywall_active" || code === "free_tier_duplicate_account") {
    const details =
      e instanceof ApiError
        ? (e.detail as { details?: { upgrade_url?: string; recommended_label?: string } })?.details
        : undefined;
    const url = details?.upgrade_url || "/teacher/plan";
    toast.error(errorTitle(e, fallbackTitle), {
      description: errorMessage(e, "Paketini kontrol et."),
      action: {
        label: details?.recommended_label ? `${details.recommended_label} paketine geç` : "Paketleri gör",
        onClick: () => {
          if (typeof window !== "undefined") window.location.href = url;
        },
      },
      duration: 10000,
    });
    return;
  }
  toast.error(errorTitle(e, fallbackTitle), {
    description: errorMessage(e, "Sunucu hatası."),
  });
}

// =============================================================================
// GÜN CACHE — gün üzerinde task ekle/güncelle/sil
// =============================================================================

function setDayCache(
  qc: ReturnType<typeof useQueryClient>,
  studentId: number,
  dateIso: string,
  patch: (prev: TeacherStudentDayResponse) => TeacherStudentDayResponse,
): TeacherStudentDayResponse | undefined {
  const key = teacherKeys.studentDay(studentId, dateIso);
  const prev = qc.getQueryData<TeacherStudentDayResponse>(key);
  if (!prev) return undefined;
  const next = patch(prev);
  // KPI'ları yeniden hesapla
  const planned = next.tasks.reduce((s, t) => s + t.planned_count, 0);
  const completed = next.tasks.reduce((s, t) => s + t.completed_count, 0);
  next.today_planned = planned;
  next.today_completed = completed;
  next.today_pct = planned > 0 ? completed / planned : 0;
  qc.setQueryData(key, next);
  return prev;
}

interface DayCacheCtx {
  previous: TeacherStudentDayResponse | undefined;
  dateIso: string;
}

// =============================================================================
// TASK CRUD
// =============================================================================

/**
 * Konu kapatma (P2/P5) — müfredat tamamlanmasının kaynağı koçun kararıdır,
 * kitabın test sayacı değil. İdempotent; iki kez basmak güvenli.
 */
export function useCloseTopic(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<{ topic_id: number; closed: boolean }>,
    ApiError,
    { topicId: number; note?: string }
  >({
    mutationFn: ({ topicId, note }) =>
      api<MutationResponse<{ topic_id: number; closed: boolean }>>(
        `/api/v2/teacher/students/${studentId}/topics/${topicId}/close`,
        { method: "POST", body: JSON.stringify({ note: note ?? null }) },
      ),
    onError: (e) => showError(e, "Konu kapatılamadı"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      qc.invalidateQueries({
        queryKey: ["teacher", "me", "students", String(studentId), "topic-board"],
      });
      toast.success("Konu kapatıldı");
    },
  });
}

export function useReopenTopic(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<{ topic_id: number; closed: boolean }>,
    ApiError,
    { topicId: number }
  >({
    mutationFn: ({ topicId }) =>
      api<MutationResponse<{ topic_id: number; closed: boolean }>>(
        `/api/v2/teacher/students/${studentId}/topics/${topicId}/reopen`,
        { method: "POST" },
      ),
    onError: (e) => showError(e, "Konu yeniden açılamadı"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      qc.invalidateQueries({
        queryKey: ["teacher", "me", "students", String(studentId), "topic-board"],
      });
      toast.success("Konu yeniden açıldı");
    },
  });
}

export function useCreateTask(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<TeacherTask>,
    ApiError,
    { body: TaskCreateBody }
  >({
    mutationFn: ({ body }) =>
      api<MutationResponse<TeacherTask>>(
        `/api/v2/teacher/students/${studentId}/tasks`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => showError(err, "Görev oluşturulamadı"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      showWarnings(res, "Görev eklendi");
    },
  });
}

// --------------------------- Deneme görevi (D1) -------------------------------

export function useCreateDenemeTask(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<TeacherTask>,
    ApiError,
    { body: import("@/lib/api/deneme").DenemeTaskBody }
  >({
    mutationFn: ({ body }) =>
      api<MutationResponse<TeacherTask>>(
        `/api/v2/teacher/students/${studentId}/deneme-tasks`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => showError(err, "Deneme eklenemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      showWarnings(res, "Deneme eklendi");
    },
  });
}

// --------------------------- Devret (carryover) ------------------------------

export function useCarryover(studentId: number) {
  const qc = useQueryClient();
  return useMutation<MutationResponse<CarryoverResult>, ApiError, { body: CarryoverBody }>({
    mutationFn: ({ body }) =>
      api<MutationResponse<CarryoverResult>>(
        `/api/v2/teacher/students/${studentId}/carryover`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => showError(err, "Görevler taşınamadı"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      // carryover listesini (tüm program varyantları) tazele → taşınan düşsün
      qc.invalidateQueries({
        queryKey: ["teacher", "me", "students", String(studentId), "carryover"],
      });
      const n = res.data?.created_tasks ?? 0;
      toast.success(n > 0 ? `${n} görev bu haftaya taşındı` : "Görev taşındı");
    },
  });
}

// --------------------------- Serbest iş bloğu (Katman 3) ---------------------

export function useCreateWorkBlock(studentId: number) {
  const qc = useQueryClient();
  return useMutation<MutationResponse<WorkBlock>, ApiError, { body: WorkBlockCreateBody }>({
    mutationFn: ({ body }) =>
      api<MutationResponse<WorkBlock>>(
        `/api/v2/teacher/students/${studentId}/work-blocks`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => showError(err, "İş bloğu oluşturulamadı"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("İş bloğu oluşturuldu");
    },
  });
}

// eslint-disable-next-line @typescript-eslint/no-unused-vars -- API tutarlılığı (blok id'si üzerinden; invalidate backend'den gelir)
export function useUpdateWorkBlock(_studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<WorkBlock>,
    ApiError,
    { blockId: number; body: WorkBlockUpdateBody }
  >({
    mutationFn: ({ blockId, body }) =>
      api<MutationResponse<WorkBlock>>(`/api/v2/teacher/work-blocks/${blockId}`, {
        method: "POST",
        body: JSON.stringify(body),
      }),
    onError: (err) => showError(err, "İş bloğu güncellenemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("İş bloğu güncellendi");
    },
  });
}

// eslint-disable-next-line @typescript-eslint/no-unused-vars -- API tutarlılığı (blok id'si üzerinden; invalidate backend'den gelir)
export function useArchiveWorkBlock(_studentId: number) {
  const qc = useQueryClient();
  return useMutation<MutationResponse<{ ok: boolean }>, ApiError, { blockId: number }>({
    mutationFn: ({ blockId }) =>
      api<MutationResponse<{ ok: boolean }>>(
        `/api/v2/teacher/work-blocks/${blockId}/archive`,
        { method: "POST" },
      ),
    onError: (err) => showError(err, "İş bloğu arşivlenemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("İş bloğu arşivlendi");
    },
  });
}

// eslint-disable-next-line @typescript-eslint/no-unused-vars -- API tutarlılığı (blok id'si üzerinden; invalidate backend'den gelir)
export function useDeleteWorkBlock(_studentId: number) {
  const qc = useQueryClient();
  return useMutation<MutationResponse<{ ok: boolean }>, ApiError, { blockId: number }>({
    mutationFn: ({ blockId }) =>
      api<MutationResponse<{ ok: boolean }>>(`/api/v2/teacher/work-blocks/${blockId}`, {
        method: "DELETE",
      }),
    onError: (err) => showError(err, "İş bloğu silinemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("İş bloğu silindi");
    },
  });
}

/**
 * POST /api/v2/teacher/students/{id}/set-week-anchor
 * Manuel anchor set veya "clear" ile sıfırla (Jinja teacher_program.py:518-552 parite).
 * 422 invalid_anchor_date hata kodlarını toast'lar.
 */
export function useSetWeekAnchor(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<SetWeekAnchorResult>,
    ApiError,
    { body: SetWeekAnchorBody }
  >({
    mutationFn: ({ body }) =>
      api<MutationResponse<SetWeekAnchorResult>>(
        `/api/v2/teacher/students/${studentId}/set-week-anchor`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => {
      const code = errorCode(err);
      if (code === "invalid_anchor_date") {
        toast.error("Geçersiz tarih", {
          description: err.detail?.message ?? "YYYY-MM-DD bekleniyor.",
        });
      } else {
        showError(err, "Anchor güncellenemedi");
      }
    },
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success(
        res.data.is_manual
          ? "Anchor güncellendi"
          : "Manuel anchor sıfırlandı",
      );
    },
  });
}

export function usePatchTask(studentId: number, dateIso: string) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<TeacherTask>,
    ApiError,
    { taskId: number; body: TaskPatchBody },
    DayCacheCtx
  >({
    mutationFn: ({ taskId, body }) =>
      api<MutationResponse<TeacherTask>>(`/api/v2/teacher/tasks/${taskId}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      }),
    onMutate: async ({ taskId, body }) => {
      await qc.cancelQueries({
        queryKey: teacherKeys.studentDay(studentId, dateIso),
      });
      const previous = setDayCache(qc, studentId, dateIso, (prev) => ({
        ...prev,
        tasks: prev.tasks.map((t) =>
          t.id !== taskId
            ? t
            : {
                ...t,
                title: body.title ?? t.title,
                type: body.type ?? t.type,
                scheduled_hour:
                  body.scheduled_hour !== undefined && body.scheduled_hour !== null
                    ? `${String(body.scheduled_hour).padStart(2, "0")}:00`
                    : body.scheduled_hour === null
                      ? null
                      : t.scheduled_hour,
                order: body.order ?? t.order,
                is_draft: body.is_draft ?? t.is_draft,
                notes: body.notes !== undefined ? body.notes : t.notes,
              },
        ),
      }));
      return { previous, dateIso };
    },
    onError: (err, _vars, ctx) => {
      if (ctx?.previous)
        qc.setQueryData(
          teacherKeys.studentDay(studentId, ctx.dateIso),
          ctx.previous,
        );
      showError(err, "Görev güncellenemedi");
    },
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
    },
  });
}

/**
 * Tek kalemli görev için atomik düzenleme (kaynak/sayı/tarih/saat/tip).
 * Backend rezerv'i otomatik dengeler, başlığı yeniden üretir.
 * 422 hata kodları: multi_item_task, source_change_with_completed,
 * planned_below_completed.
 */
// eslint-disable-next-line @typescript-eslint/no-unused-vars -- API tutarlılığı (taskId üzerinden gidiyor; future invalidation için imza korunur)
export function usePatchTaskSingleItem(_studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<TeacherTask>,
    ApiError,
    { taskId: number; body: TaskSingleItemEditBody }
  >({
    mutationFn: ({ taskId, body }) =>
      api<MutationResponse<TeacherTask>>(
        `/api/v2/teacher/tasks/${taskId}/single-item`,
        { method: "PATCH", body: JSON.stringify(body) },
      ),
    onError: (err) => {
      const code = errorCode(err);
      if (code === "source_change_with_completed") {
        toast.error("Çözülen test var", {
          description: err.detail?.message ?? "Kaynak değişikliği yapılamaz.",
        });
      } else if (code === "planned_below_completed") {
        toast.error("Sayı çok düşük", {
          description: err.detail?.message ?? "Tamamlanan miktardan az olamaz.",
        });
      } else if (code === "multi_item_task") {
        toast.error("Çok kalemli görev", {
          description: "Bu form yalnızca tek kalemli görevler için geçerli.",
        });
      } else {
        showError(err, "Görev güncellenemedi");
      }
    },
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      showWarnings(res, "Görev güncellendi");
    },
  });
}

/**
 * Görevi başka günlere yay (rutin görev — 2026-08-12). Kopyalar taslak iner;
 * test görevlerinde rezerv gün gün düşer, kaynak biterse uyarı döner.
 */
export function useSpreadTask() {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<TaskSpreadResult>,
    ApiError,
    { taskId: number; body: TaskSpreadBody }
  >({
    mutationFn: ({ taskId, body }) =>
      api<MutationResponse<TaskSpreadResult>>(
        `/api/v2/teacher/tasks/${taskId}/spread`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
    },
    onError: (err) => showError(err, "Görev yayılamadı"),
  });
}

/**
 * Görevi başka güne/periyoda taşı (Hafta Izgarası sürükle-bırak).
 * Mevcut PATCH /tasks/{id} ucunu kullanır; optimistik yok — yanıtın
 * invalidate listesi hafta+gün cache'lerini tazeler.
 */
export function useMoveTaskDate() {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<TeacherTask>,
    ApiError,
    { taskId: number; body: TaskPatchBody }
  >({
    mutationFn: ({ taskId, body }) =>
      api<MutationResponse<TeacherTask>>(`/api/v2/teacher/tasks/${taskId}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      }),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
    },
    onError: (err) => showError(err, "Görev taşınamadı"),
  });
}

/** Görevin kitaba "çözüldü" yazılmış test sayısı (kitapsız kalemler hariç). */
export function taskSolvedTests(task: {
  items: { book_id: number | null; completed_count: number }[];
}): number {
  return task.items.reduce(
    (n, it) => n + (it.book_id != null ? it.completed_count || 0 : 0),
    0,
  );
}

/**
 * Silme onayı (window.confirm'li yüzeyler). Görevde çözülmüş test varsa ikinci
 * soru: çözülenler kitapta kalsın mı, geri mi alınsın?
 * null → vazgeçildi.
 */
export function confirmTaskDelete(
  task: { title: string; items: { book_id: number | null; completed_count: number }[] },
): { revertCompleted: boolean } | null {
  if (
    !window.confirm(
      `"${task.title}" görevi silinsin mi? Rezerv edilen testler iade edilir.`,
    )
  ) {
    return null;
  }
  const solved = taskSolvedTests(task);
  if (solved <= 0) return { revertCompleted: false };
  const revert = window.confirm(
    `Bu görevde ${solved} test "çözüldü" işaretli.

` +
      `TAMAM → çözülenler de GERİ ALINSIN (görev yanlış konuya girildiyse; ` +
      `kitapta bu ${solved} test tekrar "çözülmedi" olur).
` +
      `İPTAL → çözüldü olarak KALSIN (öğrenci bu testleri gerçekten çözdü).`,
  );
  return { revertCompleted: revert };
}

export function useDeleteTask(studentId: number, dateIso: string) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<{ deleted: boolean; task_id: number }>,
    ApiError,
    { taskId: number; revertCompleted?: boolean },
    DayCacheCtx
  >({
    // revertCompleted: görevde çözüldü işaretli testleri kitap sayacından da
    // geri al (yanlış konuya girilen görev). Varsayılan: çözülenler korunur.
    mutationFn: ({ taskId, revertCompleted }) =>
      api<MutationResponse<{ deleted: boolean; task_id: number }>>(
        `/api/v2/teacher/tasks/${taskId}${
          revertCompleted ? "?revert_completed=true" : ""
        }`,
        { method: "DELETE" },
      ),
    onMutate: async ({ taskId }) => {
      await qc.cancelQueries({
        queryKey: teacherKeys.studentDay(studentId, dateIso),
      });
      const previous = setDayCache(qc, studentId, dateIso, (prev) => ({
        ...prev,
        tasks: prev.tasks.filter((t) => t.id !== taskId),
      }));
      return { previous, dateIso };
    },
    onError: (err, _vars, ctx) => {
      if (ctx?.previous)
        qc.setQueryData(
          teacherKeys.studentDay(studentId, ctx.dateIso),
          ctx.previous,
        );
      showError(err, "Görev silinemedi");
    },
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      // Devredilmiş görev silinmiş olabilir → kaynak listeye döner (geri-al).
      qc.invalidateQueries({
        queryKey: ["teacher", "me", "students", String(studentId), "carryover"],
      });
      toast.success("Görev silindi");
    },
  });
}

export function useAddTaskItem(studentId: number, dateIso: string) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<TeacherTask>,
    ApiError,
    { taskId: number; body: TaskItemBody }
  >({
    mutationFn: ({ taskId, body }) =>
      api<MutationResponse<TeacherTask>>(
        `/api/v2/teacher/tasks/${taskId}/items`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => showError(err, "Kalem eklenemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      showWarnings(res, "Kalem eklendi");
      // Optimistic update yapmadık (yeni kalem ID'si server'dan gelir);
      // invalidate gün cache'ini bayatlayıp yeniden çeker.
      void studentId;
      void dateIso;
    },
  });
}

export function usePatchTaskItem(studentId: number, dateIso: string) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<TeacherTask>,
    ApiError,
    { taskId: number; itemId: number; body: TaskItemPatchBody },
    DayCacheCtx
  >({
    mutationFn: ({ taskId, itemId, body }) =>
      api<MutationResponse<TeacherTask>>(
        `/api/v2/teacher/tasks/${taskId}/items/${itemId}`,
        { method: "PATCH", body: JSON.stringify(body) },
      ),
    onMutate: async ({ taskId, itemId, body }) => {
      await qc.cancelQueries({
        queryKey: teacherKeys.studentDay(studentId, dateIso),
      });
      const previous = setDayCache(qc, studentId, dateIso, (prev) => ({
        ...prev,
        tasks: prev.tasks.map((t) => {
          if (t.id !== taskId) return t;
          const items = t.items.map((it) =>
            it.id !== itemId ? it : { ...it, planned_count: body.planned_count },
          );
          const planned = items.reduce((s, it) => s + it.planned_count, 0);
          return {
            ...t,
            items,
            planned_count: planned,
            pct: planned > 0 ? t.completed_count / planned : 0,
          };
        }),
      }));
      return { previous, dateIso };
    },
    onError: (err, _vars, ctx) => {
      if (ctx?.previous)
        qc.setQueryData(
          teacherKeys.studentDay(studentId, ctx.dateIso),
          ctx.previous,
        );
      showError(err, "Kalem güncellenemedi");
    },
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      // Sessiz akış (optimistik güncelleme) — yalnız kapasite aşımı gibi
      // koçun bilmesi gereken bir durum varsa bildirim çıkar.
      if ((res.warnings ?? []).length > 0) {
        toast.warning("Kalem güncellendi", {
          description: (res.warnings ?? []).join(" · "),
        });
      }
    },
  });
}

/**
 * Koç tarafı: bir görev kaleminin "çözüldü + D/Y" sonucunu düzenler.
 * Öğrenci girmediyse veya yanlış girdiyse koç düzeltir.
 * Backend: POST /api/v2/teacher/tasks/{taskId}/items/{itemId}/result
 */
export function useSetTaskItemResult(studentId: number, dateIso: string) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<TeacherTask>,
    ApiError,
    { taskId: number; itemId: number; body: TaskItemResultBody },
    DayCacheCtx
  >({
    mutationFn: ({ taskId, itemId, body }) =>
      api<MutationResponse<TeacherTask>>(
        `/api/v2/teacher/tasks/${taskId}/items/${itemId}/result`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onMutate: async ({ taskId, itemId, body }) => {
      await qc.cancelQueries({
        queryKey: teacherKeys.studentDay(studentId, dateIso),
      });
      const previous = setDayCache(qc, studentId, dateIso, (prev) => ({
        ...prev,
        tasks: prev.tasks.map((t) => {
          if (t.id !== taskId) return t;
          const items = t.items.map((it) => {
            if (it.id !== itemId) return it;
            const effectiveCompleted = Math.max(
              0,
              Math.min(body.completed, it.planned_count),
            );
            return {
              ...it,
              completed_count: effectiveCompleted,
              // completed=0 → backend D/Y null'a düşürür (optimistic match)
              correct_count:
                effectiveCompleted === 0
                  ? null
                  : body.correct !== undefined
                    ? body.correct
                    : it.correct_count,
              wrong_count:
                effectiveCompleted === 0
                  ? null
                  : body.wrong !== undefined
                    ? body.wrong
                    : it.wrong_count,
              blank_count:
                effectiveCompleted === 0
                  ? null
                  : body.blank !== undefined
                    ? body.blank
                    : it.blank_count,
            };
          });
          const completed = items.reduce((s, it) => s + it.completed_count, 0);
          return {
            ...t,
            items,
            completed_count: completed,
            pct: t.planned_count > 0 ? completed / t.planned_count : 0,
          };
        }),
      }));
      return { previous, dateIso };
    },
    onError: (err, _vars, ctx) => {
      if (ctx?.previous)
        qc.setQueryData(
          teacherKeys.studentDay(studentId, ctx.dateIso),
          ctx.previous,
        );
      showError(err, "Sonuç kaydedilemedi");
    },
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
    },
  });
}

export function useBulkTasks(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<BulkResult>,
    ApiError,
    { body: BulkTasksBody }
  >({
    mutationFn: ({ body }) =>
      api<MutationResponse<BulkResult>>(
        `/api/v2/teacher/students/${studentId}/bulk-tasks`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => showError(err, "Toplu görev oluşturulamadı"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success(`${res.data.created_count} görev eklendi`);
    },
  });
}

// =============================================================================
// REQUEST AKSİYONLARI
// =============================================================================

export function useApproveRequest(requestId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<TeacherRequestDetail>,
    ApiError,
    { body: RequestApproveBody }
  >({
    mutationFn: ({ body }) =>
      api<MutationResponse<TeacherRequestDetail>>(
        `/api/v2/teacher/requests/${requestId}/approve`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => showError(err, "Talep onaylanamadı"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Talep onaylandı");
    },
  });
}

export function useRejectRequest(requestId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<TeacherRequestDetail>,
    ApiError,
    { body: RequestRejectBody }
  >({
    mutationFn: ({ body }) =>
      api<MutationResponse<TeacherRequestDetail>>(
        `/api/v2/teacher/requests/${requestId}/reject`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => showError(err, "Talep reddedilemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Talep reddedildi");
    },
  });
}

export function useRespondRequest(requestId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<TeacherRequestDetail>,
    ApiError,
    { body: RequestRespondBody }
  >({
    mutationFn: ({ body }) =>
      api<MutationResponse<TeacherRequestDetail>>(
        `/api/v2/teacher/requests/${requestId}/respond`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => showError(err, "Cevap gönderilemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Cevap gönderildi");
    },
  });
}

/** Soru/not mesajını cevap yazmadan "Gördüm" ile kapatır. */
export function useAcknowledgeRequest(requestId: number) {
  const qc = useQueryClient();
  return useMutation<MutationResponse<TeacherRequestDetail>, ApiError, void>({
    mutationFn: () =>
      api<MutationResponse<TeacherRequestDetail>>(
        `/api/v2/teacher/requests/${requestId}/acknowledge`,
        { method: "POST" },
      ),
    onError: (err) => showError(err, "Mesaj kapatılamadı"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Mesaj görüldü olarak kapatıldı");
    },
  });
}

// =============================================================================
// STUDENT CRUD
// =============================================================================

export function useCreateStudent() {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<StudentCreateResult>,
    ApiError,
    { body: StudentCreateBody }
  >({
    mutationFn: ({ body }) =>
      api<MutationResponse<StudentCreateResult>>("/api/v2/teacher/students", {
        method: "POST",
        body: JSON.stringify(body),
      }),
    onError: (err) => showError(err, "Öğrenci eklenemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      // temp_password toast başlığında DEĞİL — modal kendisi gösterecek.
      toast.success("Öğrenci eklendi");
    },
  });
}

export function usePatchStudent(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<StudentBriefProfile>,
    ApiError,
    { body: StudentPatchBody }
  >({
    mutationFn: ({ body }) =>
      api<MutationResponse<StudentBriefProfile>>(
        `/api/v2/teacher/students/${studentId}`,
        { method: "PATCH", body: JSON.stringify(body) },
      ),
    onError: (err) => showError(err, "Öğrenci güncellenemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Öğrenci güncellendi");
    },
  });
}

export function useDeactivateStudent(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<StudentBriefProfile>,
    ApiError,
    void
  >({
    mutationFn: () =>
      api<MutationResponse<StudentBriefProfile>>(
        `/api/v2/teacher/students/${studentId}/deactivate`,
        { method: "POST" },
      ),
    onError: (err) => showError(err, "Pasifleştirilemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Öğrenci pasifleştirildi");
    },
  });
}

export function useReactivateStudent(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<StudentBriefProfile>,
    ApiError,
    void
  >({
    mutationFn: () =>
      api<MutationResponse<StudentBriefProfile>>(
        `/api/v2/teacher/students/${studentId}/reactivate`,
        { method: "POST" },
      ),
    onError: (err) => showError(err, "Aktifleştirilemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Öğrenci aktifleştirildi");
    },
  });
}

/** Mola modu (yaz molası): takibi duraklat + ölü rezervi serbest bırak. */
export function usePauseStudent(studentId: number) {
  const qc = useQueryClient();
  return useMutation<MutationResponse<StudentPauseResult>, ApiError, string>({
    mutationFn: (reason) =>
      api<MutationResponse<StudentPauseResult>>(
        `/api/v2/teacher/students/${studentId}/pause`,
        { method: "POST", body: JSON.stringify({ reason }) },
      ),
    onError: (err) => showError(err, "Mola moduna alınamadı"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      const n = res.data.released_tests;
      toast.success(
        n > 0
          ? `Öğrenci molaya alındı — ${n} test rezervi serbest bırakıldı`
          : "Öğrenci molaya alındı — uyarılar durduruldu",
      );
    },
  });
}

/** Mola modunu kapat — takibe devam et (uyarılar geri gelir). */
export function useResumeStudent(studentId: number) {
  const qc = useQueryClient();
  return useMutation<MutationResponse<StudentPauseResult>, ApiError, void>({
    mutationFn: () =>
      api<MutationResponse<StudentPauseResult>>(
        `/api/v2/teacher/students/${studentId}/resume`,
        { method: "POST" },
      ),
    onError: (err) => showError(err, "Takibe devam edilemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Takibe devam edildi");
    },
  });
}

export function useDeleteStudent(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<{ deleted: boolean; student_id: number }>,
    ApiError,
    void
  >({
    mutationFn: () =>
      api<MutationResponse<{ deleted: boolean; student_id: number }>>(
        `/api/v2/teacher/students/${studentId}`,
        { method: "DELETE" },
      ),
    onError: (err) => showError(err, "Öğrenci silinemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Öğrenci silindi");
    },
  });
}

// =============================================================================
// KİTAP ATAMA / VELİ
// =============================================================================

export function useAssignBook(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<StudentBookListItem>,
    ApiError,
    { body: StudentBookAssignBody }
  >({
    mutationFn: ({ body }) =>
      api<MutationResponse<StudentBookListItem>>(
        `/api/v2/teacher/students/${studentId}/books`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => showError(err, "Kitap atanamadı"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Kitap atandı");
    },
  });
}

export function useBulkAssignBooks(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<StudentBookBulkAssignResult>,
    ApiError,
    { body: StudentBookBulkAssignBody }
  >({
    mutationFn: ({ body }) =>
      api<MutationResponse<StudentBookBulkAssignResult>>(
        `/api/v2/teacher/students/${studentId}/books/bulk`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => showError(err, "Toplu kitap atanamadı"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      const { assigned_count, skipped_already_ids, skipped_invalid_ids } = res.data;
      if (assigned_count === 0 && skipped_already_ids.length === 0 && skipped_invalid_ids.length === 0) {
        toast.success("Atanacak kitap seçilmedi.");
        return;
      }
      const parts: string[] = [];
      if (assigned_count > 0) parts.push(`${assigned_count} kitap atandı`);
      if (skipped_already_ids.length > 0) parts.push(`${skipped_already_ids.length} zaten atalıydı`);
      if (skipped_invalid_ids.length > 0) parts.push(`${skipped_invalid_ids.length} geçersiz`);
      toast.success(parts.join(" · "));
    },
  });
}

export function useUnassignBook(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<{ unassigned: boolean; book_id: number; student_id: number }>,
    ApiError,
    { bookId: number }
  >({
    mutationFn: ({ bookId }) =>
      api<
        MutationResponse<{
          unassigned: boolean;
          book_id: number;
          student_id: number;
        }>
      >(`/api/v2/teacher/students/${studentId}/books/${bookId}`, {
        method: "DELETE",
      }),
    onError: (err) => showError(err, "Kitap kaldırılamadı"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Atama kaldırıldı");
    },
  });
}

/** Bir bölümü "öğrenci zaten çözmüş" işaretle (geçmiş yıl baseline). */
export function useSetSectionCompleted(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<StudentBookListItem>,
    ApiError,
    { studentBookId: number; sectionId: number; completedCount: number }
  >({
    mutationFn: ({ studentBookId, sectionId, completedCount }) =>
      api<MutationResponse<StudentBookListItem>>(
        `/api/v2/teacher/students/${studentId}/books/${studentBookId}/sections/${sectionId}/completed`,
        { method: "POST", body: JSON.stringify({ completed_count: completedCount }) },
      ),
    onError: (err) => showError(err, "Bölüm işaretlenemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      // Azaltma görevlere uzandıysa hangi görevin yeniden açıldığı uyarıda gelir.
      showWarnings(res, "Bölüm güncellendi");
    },
  });
}

export function useInviteParent(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<ParentInviteResult>,
    ApiError,
    { body: ParentInviteBody }
  >({
    mutationFn: ({ body }) =>
      api<MutationResponse<ParentInviteResult>>(
        `/api/v2/teacher/students/${studentId}/parents`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => showError(err, "Veli daveti gönderilemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Davet gönderildi");
    },
  });
}

export function useUnlinkParent(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<{ unlinked: boolean; link_id: number; student_id: number }>,
    ApiError,
    { linkId: number }
  >({
    mutationFn: ({ linkId }) =>
      api<
        MutationResponse<{
          unlinked: boolean;
          link_id: number;
          student_id: number;
        }>
      >(`/api/v2/teacher/students/${studentId}/parents/${linkId}`, {
        method: "DELETE",
      }),
    onError: (err) => showError(err, "Bağlantı kaldırılamadı"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Veli bağlantısı kaldırıldı");
    },
  });
}

export function useRevokeParentInvitation(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<{ revoked: boolean; invitation_id: number; student_id: number }>,
    ApiError,
    { invitationId: number }
  >({
    mutationFn: ({ invitationId }) =>
      api<
        MutationResponse<{
          revoked: boolean;
          invitation_id: number;
          student_id: number;
        }>
      >(
        `/api/v2/teacher/students/${studentId}/parent-invitations/${invitationId}`,
        { method: "DELETE" },
      ),
    onError: (err) => showError(err, "Davet geri çekilemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Veli daveti geri çekildi");
    },
  });
}

// =============================================================================
// Paket 3.5c — Promote / Goals / Review / DNA / Focus mutations
// =============================================================================

export function usePromoteStudent(studentId: number) {
  const qc = useQueryClient();
  return useMutation<MutationResponse<PromoteResult>, ApiError, { body: PromoteBody }>({
    mutationFn: ({ body }) =>
      api<MutationResponse<PromoteResult>>(
        `/api/v2/teacher/students/${studentId}/promote`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => {
      const code = errorCode(err);
      if (code === "track_required") {
        toast.error("11. sınıf, 12. sınıf ve mezunlar için alan zorunlu.");
        return;
      }
      if (code === "graduate_mode_required") {
        toast.error("Mezun öğrenciler için çalışma şekli zorunlu.");
        return;
      }
      if (code === "invalid_academic_year") {
        toast.error("Seçili akademik yıl bulunamadı veya sizin değil.");
        return;
      }
      showError(err, "Sınıf yükseltilemedi");
    },
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success(res.data.message);
    },
  });
}

export function useReviewSeedSubject(studentId: number) {
  const qc = useQueryClient();
  return useMutation<MutationResponse<ReviewSeedResult>, ApiError, { body: ReviewSeedBody }>({
    mutationFn: ({ body }) =>
      api<MutationResponse<ReviewSeedResult>>(
        `/api/v2/teacher/students/${studentId}/review/seed`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => showError(err, "Konular eklenemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      const { added, skipped_existing, subject_name } = res.data;
      const parts = [`${added} yeni kart eklendi`];
      if (skipped_existing > 0) parts.push(`${skipped_existing} kart zaten vardı`);
      toast.success(`${subject_name} · ${parts.join(" · ")}`);
    },
  });
}

function useReviewCardsAction(
  studentId: number,
  action: "delete" | "reopen",
  done: (n: number) => string,
  failTitle: string,
) {
  const qc = useQueryClient();
  return useMutation<MutationResponse<ReviewCardsActionResult>, ApiError, { cardIds: number[] }>({
    mutationFn: ({ cardIds }) =>
      api<MutationResponse<ReviewCardsActionResult>>(
        `/api/v2/teacher/students/${studentId}/review/cards/${action}`,
        { method: "POST", body: JSON.stringify({ card_ids: cardIds }) },
      ),
    onError: (err) => showError(err, failTitle),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success(done(res.data.count));
    },
  });
}

export function useDeleteReviewCards(studentId: number) {
  return useReviewCardsAction(studentId, "delete", (n) => `${n} kart silindi`, "Kartlar silinemedi");
}

export function useReopenReviewCards(studentId: number) {
  return useReviewCardsAction(
    studentId, "reopen", (n) => `${n} kart yeniden tekrar kuyruğunda`, "Kartlar açılamadı",
  );
}

export function useDnaNotifyParent(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<DnaNotifyParentResult>,
    ApiError,
    { body: DnaNotifyParentBody }
  >({
    mutationFn: ({ body }) =>
      api<MutationResponse<DnaNotifyParentResult>>(
        `/api/v2/teacher/students/${studentId}/dna/notify-parent`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => {
      const code = errorCode(err);
      if (code === "empty_message") {
        toast.error("Mesaj boş olamaz.");
        return;
      }
      if (code === "no_active_parents") {
        toast.error("Bu öğrenciye bağlı aktif veli yok.");
        return;
      }
      showError(err, "Veli bildirimi gönderilemedi");
    },
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success(
        `Bildirim kuyruğa düştü — ${res.data.parent_count} veliye gönderiliyor.`,
      );
    },
  });
}

export function useCreateGoal(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<GoalNodeRow>,
    ApiError,
    { body: TeacherGoalCreateBody }
  >({
    mutationFn: ({ body }) =>
      api<MutationResponse<GoalNodeRow>>(
        `/api/v2/teacher/students/${studentId}/goals`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => {
      const code = errorCode(err);
      if (code === "invalid_title") {
        toast.error("Hedef başlığı boş olamaz.");
        return;
      }
      if (code === "invalid_date") {
        toast.error("Tarih formatı geçersiz. YYYY-AA-GG bekleniyor.");
        return;
      }
      showError(err, "Hedef oluşturulamadı");
    },
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Hedef eklendi");
    },
  });
}

export function useUpdateGoal() {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<TeacherGoalActionResult>,
    ApiError,
    { goalId: number; body: TeacherGoalUpdateBody }
  >({
    mutationFn: ({ goalId, body }) =>
      api<MutationResponse<TeacherGoalActionResult>>(
        `/api/v2/teacher/goals/${goalId}`,
        { method: "PATCH", body: JSON.stringify(body) },
      ),
    onError: (err) => showError(err, "Hedef güncellenemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Hedef güncellendi");
    },
  });
}

export function useAchieveGoal() {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<TeacherGoalActionResult>,
    ApiError,
    { goalId: number }
  >({
    mutationFn: ({ goalId }) =>
      api<MutationResponse<TeacherGoalActionResult>>(
        `/api/v2/teacher/goals/${goalId}/achieve`,
        { method: "POST" },
      ),
    onError: (err) => showError(err, "Hedef tamamlanamadı"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Hedef tamamlandı");
    },
  });
}

export function useAbandonGoal() {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<TeacherGoalActionResult>,
    ApiError,
    { goalId: number }
  >({
    mutationFn: ({ goalId }) =>
      api<MutationResponse<TeacherGoalActionResult>>(
        `/api/v2/teacher/goals/${goalId}/abandon`,
        { method: "POST" },
      ),
    onError: (err) => showError(err, "Hedef bırakılamadı"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Hedef bırakıldı olarak işaretlendi");
    },
  });
}

export function useDeleteGoal() {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<TeacherGoalActionResult>,
    ApiError,
    { goalId: number }
  >({
    mutationFn: ({ goalId }) =>
      api<MutationResponse<TeacherGoalActionResult>>(
        `/api/v2/teacher/goals/${goalId}`,
        { method: "DELETE" },
      ),
    onError: (err) => showError(err, "Hedef silinemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Hedef silindi");
    },
  });
}

export function useResetStudentPassword(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<StudentResetPasswordResult>,
    ApiError,
    Record<string, never>
  >({
    mutationFn: () =>
      api<MutationResponse<StudentResetPasswordResult>>(
        `/api/v2/teacher/students/${studentId}/reset-password`,
        { method: "POST" },
      ),
    onError: (err) => showError(err, "Şifre sıfırlanamadı"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Geçici şifre oluşturuldu");
    },
  });
}

export function useSendParentNote(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<ParentNoteResult>,
    ApiError,
    { body: ParentNoteBody }
  >({
    mutationFn: ({ body }) =>
      api<MutationResponse<ParentNoteResult>>(
        `/api/v2/teacher/students/${studentId}/parent-note`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => {
      const code = errorCode(err);
      if (code === "note_too_short") {
        toast.error("Not en az 10 karakter olmalıdır.");
        return;
      }
      if (code === "no_active_parents") {
        toast.error("Bu öğrenciye bağlı aktif veli yok.");
        return;
      }
      showError(err, "Not gönderilemedi");
    },
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      const { fired } = res.data;
      if (fired === 0) {
        toast.success("Not kaydedildi (aktif veli bulunamadı).");
      } else {
        toast.success(`Not ${fired} veliye iletildi (kuyruğa alındı).`);
      }
    },
  });
}

export function useSeedExamGoals(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<TeacherGoalActionResult>,
    ApiError,
    Record<string, never>
  >({
    mutationFn: () =>
      api<MutationResponse<TeacherGoalActionResult>>(
        `/api/v2/teacher/students/${studentId}/goals/seed-exam`,
        { method: "POST" },
      ),
    onError: (err) => {
      const code = errorCode(err);
      if (code === "no_exam_target") {
        toast.error("Önce öğrenciye sınav hedefi tanımla.");
        return;
      }
      if (code === "already_seeded") {
        toast.error("Otomatik hedef ağacı zaten kurulu.");
        return;
      }
      showError(err, "Otomatik hedef ağacı kurulamadı");
    },
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Sınav hedefinden otomatik ağaç kuruldu");
    },
  });
}

// =============================================================================
// KP4a — Deneme sınavı sonuçları
// =============================================================================

export function useCreateExam(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<ExamResultRow>,
    ApiError,
    { body: ExamCreateBody }
  >({
    mutationFn: ({ body }) =>
      api<MutationResponse<ExamResultRow>>(
        `/api/v2/teacher/students/${studentId}/exams`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => {
      const code = errorCode(err);
      if (code === "empty_exam") {
        toast.error("Eksik değer", {
          description: "En az bir doğru/yanlış/boş değeri girin.",
        });
      } else if (code === "invalid_date") {
        toast.error("Geçersiz tarih", { description: "YYYY-MM-DD bekleniyor." });
      } else if (code === "title_required") {
        toast.error("Deneme adı zorunlu");
      } else {
        showError(err, "Deneme eklenemedi");
      }
    },
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Deneme sonucu eklendi");
    },
  });
}

export function useUpdateExam() {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<ExamResultRow>,
    ApiError,
    { examId: number; body: ExamCreateBody }
  >({
    mutationFn: ({ examId, body }) =>
      api<MutationResponse<ExamResultRow>>(
        `/api/v2/teacher/exams/${examId}`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => {
      const code = errorCode(err);
      if (code === "empty_exam") {
        toast.error("Eksik değer", {
          description: "En az bir doğru/yanlış/boş değeri girin.",
        });
      } else if (code === "invalid_date") {
        toast.error("Geçersiz tarih", { description: "YYYY-MM-DD bekleniyor." });
      } else if (code === "title_required") {
        toast.error("Deneme adı zorunlu");
      } else {
        showError(err, "Deneme güncellenemedi");
      }
    },
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Deneme güncellendi");
    },
  });
}

export function useDeleteExam() {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<{ deleted: boolean; id: number }>,
    ApiError,
    { examId: number }
  >({
    mutationFn: ({ examId }) =>
      api<MutationResponse<{ deleted: boolean; id: number }>>(
        `/api/v2/teacher/exams/${examId}`,
        { method: "DELETE" },
      ),
    onError: (err) => showError(err, "Deneme silinemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Deneme silindi");
    },
  });
}

/** Denemeyi genel / branş işaretle ("auto" → sistem tanır). 2026-10-06 */
export function useSetExamScope() {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<ExamResultRow>,
    ApiError,
    { examId: number; scope: "auto" | "genel" | "brans" }
  >({
    mutationFn: ({ examId, scope }) =>
      api<MutationResponse<ExamResultRow>>(`/api/v2/teacher/exams/${examId}/scope`, {
        method: "POST",
        body: JSON.stringify({ scope }),
      }),
    onError: (err) => showError(err, "Deneme türü değiştirilemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success(
        res.data.scope === "brans"
          ? `Branş denemesi olarak işaretlendi (${res.data.scope_subject ?? "ders"})`
          : "Genel deneme olarak işaretlendi",
      );
    },
  });
}

/** Deneme türünü değiştir (PDF beyan listesindeki türler). 2026-10-27 */
export function useSetExamSection() {
  const qc = useQueryClient();
  return useMutation<MutationResponse<ExamResultRow>, ApiError, { examId: number; section: string }>({
    mutationFn: ({ examId, section }) =>
      api<MutationResponse<ExamResultRow>>(`/api/v2/teacher/exams/${examId}/section`, {
        method: "POST",
        body: JSON.stringify({ section }),
      }),
    onError: (err) => showError(err, "Deneme türü değiştirilemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success(`Deneme türü: ${res.data.section_label}`);
    },
  });
}

// =============================================================================
// KS1 — Koçluk seansları
// =============================================================================

function sessionError(err: unknown) {
  const code = errorCode(err);
  if (code === "agenda_required") toast.error("Gündem zorunlu", { description: "Konuşulacakları girin." });
  else if (code === "invalid_date") toast.error("Geçersiz tarih", { description: "YYYY-MM-DD bekleniyor." });
  else if (code === "invalid_mood") toast.error("Ruh hali 1-5 arası olmalı");
  else showError(err, "Seans kaydedilemedi");
}

export function useCreateSession(studentId: number) {
  const qc = useQueryClient();
  return useMutation<MutationResponse<CoachingSessionRow>, ApiError, { body: CoachingSessionCreateBody }>({
    mutationFn: ({ body }) =>
      api<MutationResponse<CoachingSessionRow>>(
        `/api/v2/teacher/students/${studentId}/sessions`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: sessionError,
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Seans kaydedildi");
    },
  });
}

export function useUpdateSession() {
  const qc = useQueryClient();
  return useMutation<MutationResponse<CoachingSessionRow>, ApiError, { sessionId: number; body: CoachingSessionCreateBody }>({
    mutationFn: ({ sessionId, body }) =>
      api<MutationResponse<CoachingSessionRow>>(
        `/api/v2/teacher/sessions/${sessionId}`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: sessionError,
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Seans güncellendi");
    },
  });
}

export function useDeleteSession() {
  const qc = useQueryClient();
  return useMutation<MutationResponse<{ deleted: boolean; id: number }>, ApiError, { sessionId: number }>({
    mutationFn: ({ sessionId }) =>
      api<MutationResponse<{ deleted: boolean; id: number }>>(
        `/api/v2/teacher/sessions/${sessionId}`,
        { method: "DELETE" },
      ),
    onError: (err) => showError(err, "Seans silinemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Seans silindi");
    },
  });
}

// =============================================================================
// KS2 — Tahsilat
// =============================================================================

export function useSetRate(studentId: number) {
  const qc = useQueryClient();
  return useMutation<MutationResponse<{ student_id: number; session_fee: number }>, ApiError, { sessionFee: number }>({
    mutationFn: ({ sessionFee }) =>
      api<MutationResponse<{ student_id: number; session_fee: number }>>(
        `/api/v2/teacher/students/${studentId}/rate`,
        { method: "POST", body: JSON.stringify({ session_fee: sessionFee }) },
      ),
    onError: (err) => {
      if (errorCode(err) === "invalid_fee") toast.error("Ücret negatif olamaz");
      else showError(err, "Ücret kaydedilemedi");
    },
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Ücret güncellendi");
    },
  });
}

export function useCreatePayment(studentId: number) {
  const qc = useQueryClient();
  return useMutation<MutationResponse<{ id: number }>, ApiError, { body: PaymentCreateBody }>({
    mutationFn: ({ body }) =>
      api<MutationResponse<{ id: number }>>(
        `/api/v2/teacher/students/${studentId}/payments`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => {
      const code = errorCode(err);
      if (code === "invalid_amount") toast.error("Tutar 0'dan büyük olmalı");
      else if (code === "invalid_date") toast.error("Geçersiz tarih");
      else showError(err, "Ödeme kaydedilemedi");
    },
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Ödeme kaydedildi");
    },
  });
}

export function useDeletePayment() {
  const qc = useQueryClient();
  return useMutation<MutationResponse<{ deleted: boolean; id: number }>, ApiError, { paymentId: number }>({
    mutationFn: ({ paymentId }) =>
      api<MutationResponse<{ deleted: boolean; id: number }>>(
        `/api/v2/teacher/payments/${paymentId}`,
        { method: "DELETE" },
      ),
    onError: (err) => showError(err, "Ödeme silinemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Ödeme silindi");
    },
  });
}

// =============================================================================
// KS3a — AI yakalama (foto → metin)
// =============================================================================

export function useSetAiConsent() {
  const qc = useQueryClient();
  return useMutation<MutationResponse<AiConsentResponse>, ApiError, void>({
    mutationFn: () =>
      api<MutationResponse<AiConsentResponse>>("/api/v2/teacher/ai-consent", { method: "POST" }),
    onError: (err) => showError(err, "Onay kaydedilemedi"),
    onSuccess: (res) => applyInvalidate(qc, res.invalidate),
  });
}

export function useRevokeAiConsent() {
  const qc = useQueryClient();
  return useMutation<MutationResponse<AiConsentResponse>, ApiError, void>({
    mutationFn: () =>
      api<MutationResponse<AiConsentResponse>>("/api/v2/teacher/ai-consent/revoke", {
        method: "POST",
      }),
    onError: (err) => showError(err, "Onay geri alınamadı"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Yapay zekâ onayın geri alındı", {
        description:
          "Senin, öğrencilerinin ve velilerin tüm yapay zekâ özellikleri durdu. İstediğinde yeniden açabilirsin.",
      });
    },
  });
}

export function useSetStudentAiToggles(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<AiTogglesResponse>,
    ApiError,
    { student_ai_enabled?: boolean; parent_ai_enabled?: boolean }
  >({
    mutationFn: (body) =>
      api<MutationResponse<AiTogglesResponse>>(
        `/api/v2/teacher/students/${studentId}/ai-toggles`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (err) => showError(err, "Ayar kaydedilemedi"),
    onSuccess: (res) => {
      qc.setQueryData(teacherKeys.aiToggles(studentId), res.data);
      applyInvalidate(qc, res.invalidate);
    },
  });
}

export function useParseSessionPhoto(studentId: number) {
  // Fotoğraf yalnızca metne çevrilir; DB'ye hiçbir şey yazılmaz (taslak döner).
  // Bu yüzden cache bayatlatması gerekmez; kural bilerek susturuldu.
  // eslint-disable-next-line lgs/missing-invalidate -- parse yan etkisiz, taslak döner
  return useMutation<SessionDraftResponse, ApiError, { imageBase64: string; mediaType: string }>({
    mutationFn: ({ imageBase64, mediaType }) =>
      api<SessionDraftResponse>(
        `/api/v2/teacher/students/${studentId}/sessions/parse-photo`,
        { method: "POST", body: JSON.stringify({ image_base64: imageBase64, media_type: mediaType }) },
      ),
    onError: (err) => {
      const code = errorCode(err);
      if (code === "consent_required") toast.error("Önce AI işleme onayı gerekli");
      else if (code === "plan_upgrade_required") toast.error("Bu özellik ücretli pakette", { description: "Paketinizi yükseltin." });
      else if (code === "ai_credit_exhausted") showCreditExhaustedToast(err);
      else if (code === "photo_unreadable") toast.error("Fotoğraf okunamadı", { description: "Daha net bir fotoğraf deneyin." });
      else if (code === "invalid_media_type") toast.error("Desteklenmeyen görsel türü (JPEG/PNG/WebP)");
      else if (code === "image_too_large") toast.error("Görsel çok büyük");
      else if (code === "ai_unavailable") toast.error("AI servisi şu an kullanılamıyor");
      else showError(err, "Fotoğraf işlenemedi");
    },
  });
}

export function useTranscribeAudio(studentId: number) {
  // Ses → DÜZ METİN (alan dikte). DB'ye yazmaz; sonuç form alanına eklenir.
  // eslint-disable-next-line lgs/missing-invalidate -- transkripsiyon yan etkisiz
  return useMutation<TranscribeResponse, ApiError, { audioBase64: string; mediaType: string }>({
    mutationFn: ({ audioBase64, mediaType }) =>
      api<TranscribeResponse>(
        `/api/v2/teacher/students/${studentId}/sessions/transcribe`,
        { method: "POST", body: JSON.stringify({ audio_base64: audioBase64, media_type: mediaType }) },
      ),
    onError: (err) => {
      const code = errorCode(err);
      if (code === "consent_required") toast.error("Önce AI işleme onayı gerekli");
      else if (code === "plan_upgrade_required") toast.error("Bu özellik ücretli pakette", { description: "Paketinizi yükseltin." });
      else if (code === "ai_credit_exhausted") showCreditExhaustedToast(err);
      else if (code === "voice_unreadable") toast.error("Ses anlaşılamadı", { description: "Daha sessiz bir ortamda, net konuşarak tekrar deneyin." });
      else if (code === "invalid_media_type") toast.error("Desteklenmeyen ses türü");
      else if (code === "audio_too_large") toast.error("Ses kaydı çok uzun");
      else if (code === "ai_unavailable") toast.error("AI servisi şu an kullanılamıyor");
      else showError(err, "Ses işlenemedi");
    },
  });
}

// NOT (2026-07-24): useUpgradePlan KALDIRILDI — arkadaki ödemesiz
// POST /teacher/plan/upgrade ucu güvenlik nedeniyle kapatıldı. Paket
// yükseltme yalnız ödemeyle olur: web "Kartla Öde" (iyzico init) / iOS IAP.

export function useCreateWeeklyReport(studentId: number) {
  const qc = useQueryClient();
  return useMutation<MutationResponse<CoachingReportRow>, ApiError, { weekEnd?: string | null }>({
    mutationFn: ({ weekEnd }) =>
      api<MutationResponse<CoachingReportRow>>(
        `/api/v2/teacher/students/${studentId}/weekly-reports`,
        { method: "POST", body: JSON.stringify(weekEnd ? { week_end: weekEnd } : {}) },
      ),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      qc.invalidateQueries({ queryKey: teacherKeys.sessionPrefill(studentId) });
      toast.success("Haftalık rapor oluşturuldu");
    },
    onError: (err) => showError(err, "Rapor oluşturulamadı"),
  });
}

export function useGenerateReportAiAgenda(studentId: number) {
  const qc = useQueryClient();
  // POST = AI gündemi üret (KREDİ DÜŞER, KS4 kredisi). Sonuç rapora cache'lenir.
  return useMutation<CoachingReportDetail, ApiError, { reportId: number }>({
    mutationFn: ({ reportId }) =>
      api<CoachingReportDetail>(`/api/v2/teacher/weekly-reports/${reportId}/ai-agenda`, { method: "POST" }),
    onSuccess: (data) => {
      qc.setQueryData(teacherKeys.weeklyReport(data.id), data);
      qc.invalidateQueries({ queryKey: teacherKeys.weeklyReports(studentId) });
      qc.invalidateQueries({ queryKey: teacherKeys.sessionPrefill(studentId) });
      toast.success("AI seans gündemi hazır");
    },
    onError: (err) => {
      const code = errorCode(err);
      if (code === "consent_required") toast.error("Önce AI işleme onayı gerekli");
      else if (code === "plan_upgrade_required") toast.error("Bu özellik ücretli pakette", { description: "Paketinizi yükseltin." });
      else if (code === "ai_credit_exhausted") showCreditExhaustedToast(err);
      else if (code === "agenda_unreadable") toast.error("Gündem üretilemedi", { description: "Lütfen tekrar deneyin." });
      else if (code === "ai_unavailable") toast.error("AI servisi şu an kullanılamıyor");
      else showError(err, "Gündem üretilemedi");
    },
  });
}

export function useGenerateCoachingInsight(studentId: number) {
  const qc = useQueryClient();
  // POST = üret/yenile (KREDİ DÜŞER). Sonuç DB'ye cache'lenir; GET ücretsiz okur.
  // Başarıda cache query'sini setQueryData ile günceller (invalidate yerine doğrudan yaz).
  // eslint-disable-next-line lgs/missing-invalidate -- setQueryData ile cache güncelleniyor
  return useMutation<CoachingInsightCacheResponse, ApiError, void>({
    mutationFn: () =>
      api<CoachingInsightCacheResponse>(`/api/v2/teacher/students/${studentId}/coaching-insight`, { method: "POST" }),
    onSuccess: (data) => {
      qc.setQueryData(teacherKeys.coachingInsight(studentId), data);
    },
    onError: (err) => {
      const code = errorCode(err);
      if (code === "consent_required") toast.error("Önce AI işleme onayı gerekli");
      else if (code === "plan_upgrade_required") toast.error("Bu özellik ücretli pakette", { description: "Paketinizi yükseltin." });
      else if (code === "ai_credit_exhausted") showCreditExhaustedToast(err);
      else if (code === "not_enough_data") toast.error("İçgörü için en az bir seans kaydı gerekir");
      else if (code === "insight_unreadable") toast.error("İçgörü üretilemedi", { description: "Lütfen tekrar deneyin." });
      else if (code === "ai_unavailable") toast.error("AI servisi şu an kullanılamıyor");
      else showError(err, "İçgörü alınamadı");
    },
  });
}

// =============================================================================
// Uyarı akışı — gördüm/ertele (WarningState)
// =============================================================================

export function useAckWarning() {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<{ ok: boolean }>,
    ApiError,
    { student_id: number; code: string; snooze_days?: number }
  >({
    mutationFn: (body) =>
      api<MutationResponse<{ ok: boolean }>>(
        "/api/v2/teacher/dashboard/warnings/ack",
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (e) => showError(e, "Uyarı ertelenemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Uyarı ertelendi");
    },
  });
}

export function useUnackWarning() {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<{ ok: boolean }>,
    ApiError,
    { student_id: number; code: string }
  >({
    mutationFn: (body) =>
      api<MutationResponse<{ ok: boolean }>>(
        "/api/v2/teacher/dashboard/warnings/unack",
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (e) => showError(e, "Geri alınamadı"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Uyarı akışa döndü");
    },
  });
}

// =============================================================================
// Görev şablonları (TaskTemplate)
// =============================================================================

export function useCreateTaskTemplate() {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<import("@/lib/types/teacher").TaskTemplateModel>,
    ApiError,
    { body: import("@/lib/types/teacher").TaskTemplateCreateBody }
  >({
    mutationFn: ({ body }) =>
      api<MutationResponse<import("@/lib/types/teacher").TaskTemplateModel>>(
        "/api/v2/teacher/task-templates",
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (e) => showError(e, "Şablon oluşturulamadı"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Görev şablonu oluşturuldu");
    },
  });
}

export function useTaskTemplateFromTask() {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<import("@/lib/types/teacher").TaskTemplateModel>,
    ApiError,
    { taskId: number; name: string }
  >({
    mutationFn: ({ taskId, name }) =>
      api<MutationResponse<import("@/lib/types/teacher").TaskTemplateModel>>(
        `/api/v2/teacher/task-templates/from-task/${taskId}`,
        { method: "POST", body: JSON.stringify({ name }) },
      ),
    onError: (e) => showError(e, "Şablon kaydedilemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Görev şablon olarak kaydedildi");
    },
  });
}

export function useDeleteTaskTemplate() {
  const qc = useQueryClient();
  return useMutation<MutationResponse<{ deleted: number }>, ApiError, { id: number }>({
    mutationFn: ({ id }) =>
      api<MutationResponse<{ deleted: number }>>(
        `/api/v2/teacher/task-templates/${id}`,
        { method: "DELETE" },
      ),
    onError: (e) => showError(e, "Şablon silinemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Şablon silindi");
    },
  });
}

export function useApplyTaskTemplate(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<import("@/lib/types/teacher").TeacherTask>,
    ApiError,
    { body: import("@/lib/types/teacher").ApplyTaskTemplateBody }
  >({
    mutationFn: ({ body }) =>
      api<MutationResponse<import("@/lib/types/teacher").TeacherTask>>(
        `/api/v2/teacher/students/${studentId}/tasks/from-template`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onError: (e) => {
      showError(e, "Şablon uygulanamadı");
    },
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Görev şablondan eklendi");
    },
  });
}

// =============================================================================
// WP3 — Weekly Programs (yeni program oluştur akışı)
// =============================================================================

import type {
  WeeklyProgramCreateBody,
  WeeklyProgramItem,
  WeeklyProgramUpdateBody,
} from "@/lib/types/teacher";

interface WPProgramErrorDetail {
  code?: string;
  message?: string;
  overlaps?: Array<{
    program_id: number;
    label: string;
    start_date: string;
    end_date: string;
    overlap_days: number;
    task_count_in_overlap: number;
  }>;
}

export function useCreateProgram(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<WeeklyProgramItem>,
    ApiError,
    WeeklyProgramCreateBody
  >({
    mutationFn: (body) =>
      api<MutationResponse<WeeklyProgramItem>>(
        `/api/v2/teacher/students/${studentId}/programs`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      qc.invalidateQueries({
        queryKey: ["teacher", "me", "students", String(studentId), "programs"],
      });
      qc.invalidateQueries({
        queryKey: ["teacher", "me", "students", String(studentId), "week"],
      });
      toast.success("Yeni program oluşturuldu");
    },
    onError: (e) => {
      const detail = (e.detail as WPProgramErrorDetail) ?? {};
      const code = detail.code;
      const messages: Record<string, string> = {
        too_long: "Program en fazla 14 gün olabilir.",
        too_short: "Program en az 1 gün olmalı.",
        invalid_range: "Bitiş tarihi başlangıçtan önce olamaz.",
        invalid_date: "Geçersiz tarih formatı.",
        not_found: "Öğrenci bulunamadı.",
        // overlap kullanıcıya dialog gösterilecek, bu mesaj atlanır
      };
      if (code === "overlap") return; // dialog handle ediyor
      toast.error(messages[code ?? ""] ?? "Program oluşturulamadı");
    },
  });
}

export function useUpdateProgram(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<WeeklyProgramItem>,
    ApiError,
    { programId: number; body: WeeklyProgramUpdateBody }
  >({
    mutationFn: ({ programId, body }) =>
      api<MutationResponse<WeeklyProgramItem>>(
        `/api/v2/teacher/students/${studentId}/programs/${programId}`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      qc.invalidateQueries({
        queryKey: ["teacher", "me", "students", String(studentId), "programs"],
      });
      qc.invalidateQueries({
        queryKey: ["teacher", "me", "students", String(studentId), "week"],
      });
      toast.success("Program güncellendi");
    },
    onError: (e) => {
      const detail = (e.detail as WPProgramErrorDetail) ?? {};
      if (detail.code === "overlap") return;
      toast.error(detail.message ?? "Program güncellenemedi");
    },
  });
}

export function useDeleteProgram(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<{ deleted: number; tasks_deleted: number }>,
    ApiError,
    { programId: number; deleteTasks: boolean }
  >({
    mutationFn: ({ programId, deleteTasks }) =>
      api<MutationResponse<{ deleted: number; tasks_deleted: number }>>(
        `/api/v2/teacher/students/${studentId}/programs/${programId}/delete`,
        { method: "POST", body: JSON.stringify({ delete_tasks: deleteTasks }) },
      ),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      qc.invalidateQueries({
        queryKey: ["teacher", "me", "students", String(studentId), "programs"],
      });
      qc.invalidateQueries({
        queryKey: ["teacher", "me", "students", String(studentId), "week"],
      });
      const td = res.data?.tasks_deleted ?? 0;
      toast.success(
        td > 0
          ? `Program silindi (${td} görev de temizlendi)`
          : "Program silindi",
      );
    },
    onError: (e) => showError(e, "Program silinemedi"),
  });
}

export function useWrapLegacyTasks(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<WeeklyProgramItem>,
    ApiError,
    { name?: string | null }
  >({
    mutationFn: (body) =>
      api<MutationResponse<WeeklyProgramItem>>(
        `/api/v2/teacher/students/${studentId}/programs/wrap-legacy`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      qc.invalidateQueries({
        queryKey: ["teacher", "me", "students", String(studentId), "programs"],
      });
      qc.invalidateQueries({
        queryKey: ["teacher", "me", "students", String(studentId), "week"],
      });
      toast.success("Eski görevler programa bağlandı");
    },
    onError: (e) => {
      const detail = (e.detail as WPProgramErrorDetail) ?? {};
      if (detail.code === "no_unlinked_tasks") {
        toast.error("Programa bağlı olmayan görev yok.");
        return;
      }
      showError(e, "İşlem başarısız");
    },
  });
}

/**
 * Kitap ızgarasındaki sayaç uyumsuzluğunu onar (ölü rezervi serbest bırakır).
 * Koç geri bildirimi 2026-09-03: uyarı görünüyordu ama düzeltme yolu yoktu.
 */
/** Koltuk ızgarasından "çözüldü"yü geri al — görev silinmez, kısmi/bekliyor olur. */
export function useRevertGridCompleted(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<GridRevertResult>,
    ApiError,
    { bookId: number; sectionId: number; taskId: number | null; count: number }
  >({
    mutationFn: ({ bookId, sectionId, taskId, count }) =>
      revertGridCompleted(studentId, bookId, sectionId, {
        task_id: taskId,
        count,
      }),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      const d = res.data;
      toast.success(`${d?.reverted ?? 0} test "çözülmedi" olarak geri alındı`, {
        description: `Bu bölümde atanabilir: ${d?.section_remaining ?? 0} test`,
      });
    },
    onError: (e) => showError(e, "Geri alınamadı"),
  });
}

/** Koltuk ızgarasından rezervi kaldır — görevin bekleyen testleri iade edilir. */
export function useReleaseGridReserved(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<{ released: number; task_deleted: boolean; task_date: string }>,
    ApiError,
    { bookId: number; sectionId: number; taskId: number; count: number }
  >({
    mutationFn: ({ bookId, sectionId, taskId, count }) =>
      releaseGridReserved(studentId, bookId, sectionId, {
        task_id: taskId,
        count,
      }),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      const d = res.data;
      toast.success(`${d?.released ?? 0} test rezervden çıkarıldı`, {
        description: d?.task_deleted
          ? "Görevde başka test kalmadığı için görev programdan silindi."
          : "Görev programda kalan testleriyle duruyor.",
      });
    },
    onError: (e) => showError(e, "Rezerv kaldırılamadı"),
  });
}

export function useReconcileBookCounters(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<{
      fixed: number;
      details: {
        section: string;
        reserved: [number, number];
        completed: [number, number];
      }[];
    }>,
    ApiError,
    { bookId: number }
  >({
    mutationFn: ({ bookId }) => reconcileBookCounters(studentId, bookId),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      const n = res.data?.fixed ?? 0;
      if (n > 0) {
        const first = res.data?.details?.[0];
        toast.success(
          n === 1 ? "Sayaç düzeltildi" : `${n} bölümün sayacı düzeltildi`,
          {
            description: first
              ? `${first.section}: rezerv ${first.reserved[0]} → ${first.reserved[1]}`
              : undefined,
          },
        );
      } else {
        toast.info("Sayaçlar zaten doğru — düzeltilecek bir şey yok.");
      }
    },
    onError: (e) => showError(e, "Sayaçlar düzeltilemedi"),
  });
}

/**
 * P4 — kitapları arşivle / arşivden çıkar.
 * Soft arşiv: kayıt silinmez, görev geçmişi ve sayaçlar korunur; kitap yalnız
 * ileriye dönük yüzeylerde (kaynak seçici, kapasite, öneri, müfredat) gizlenir.
 */
export function useArchiveBooks(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<BookArchiveResult>,
    ApiError,
    { bookIds: number[]; archived: boolean }
  >({
    mutationFn: ({ bookIds, archived }) =>
      archiveStudentBooks(studentId, bookIds, archived),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      qc.invalidateQueries({
        queryKey: teacherKeys.archiveCandidates(studentId),
      });
      qc.invalidateQueries({
        queryKey: teacherKeys.studentBooks(studentId, true),
      });
      toast.success(res.data?.message ?? "Arşiv güncellendi");
    },
    onError: (e) => showError(e, "Arşiv güncellenemedi"),
  });
}

/**
 * Deneme sonucunu veliye duyur (2026-09-05).
 * Program duyurusuyla aynı desen: otomatik değil, koçun kasıtlı eylemi.
 * Damga yalnız GERÇEK gönderim olduğunda atılır — tüm veliler bildirimi
 * kapatmışsa düğme "Veliye duyur" olarak kalır.
 */
export function useNotifyParentsExam(studentId: number) {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<ExamNotifyParentsResult>,
    ApiError,
    { examId: number; body?: ExamNotifyParentsBody }
  >({
    mutationFn: ({ examId, body }) => notifyParentsExam(examId, body),
    onSuccess: (res, vars) => {
      applyInvalidate(qc, res.invalidate);
      qc.invalidateQueries({ queryKey: teacherKeys.studentExams(studentId) });
      // Önizleme artık GÖNDERİLEN içeriği döndürür (duyuru sonrası koç maili
      // yeniden açıp PDF'leyebilsin) → bayat cache eski metni gösterirdi.
      qc.invalidateQueries({
        queryKey: teacherKeys.examParentPreview(vars.examId),
      });
      const d = res.data;
      if (d && d.queued > 0) {
        toast.success(d.message);
      } else {
        toast.info(d?.message ?? "Gönderim yapılmadı");
      }
    },
    onError: (e) => {
      const code =
        e instanceof ApiError
          ? ((e.detail as { code?: string } | undefined)?.code ?? "")
          : "";
      if (code === "already_notified") {
        toast.info("Bu denemenin duyurusu zaten yapılmış.");
        return;
      }
      if (code === "no_parent") {
        toast.error("Bu öğrenciye bağlı veli yok.");
        return;
      }
      showError(e, "Duyuru gönderilemedi");
    },
  });
}


/** Seçili öğrencileri bir şubeye ata ("" = şubeyi kaldır). */
export function useSetStudentsClassGroup() {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<import("@/lib/types/teacher").StudentClassGroupResult>,
    ApiError,
    { studentIds: number[]; classGroup: string; force?: boolean }
  >({
    mutationFn: ({ studentIds, classGroup, force }) =>
      api("/api/v2/teacher/students/class-group", {
        method: "POST",
        body: JSON.stringify({
          student_ids: studentIds,
          class_group: classGroup,
          force: !!force,
        }),
      }),
    onError: (e) => {
      // Sınıf uyuşmazlığı çubuğun kendisinde ayrıntılı gösterilir.
      if (e.detail?.code === "grade_mismatch") return;
      toast.error("Şube atanamadı", { description: e.message });
    },
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      const r = res.data;
      toast.success(
        r.class_group
          ? `${r.updated_count} öğrenci “${r.class_group}” şubesine alındı`
          : `${r.updated_count} öğrencinin şubesi kaldırıldı`,
      );
    },
  });
}


// --------------------------- Deneme sonuçları — koç (D2) ---------------------------

export function useSetDenemeResultsCoach() {
  const qc = useQueryClient();
  return useMutation<
    MutationResponse<TeacherTask>,
    ApiError,
    { taskId: number; rows: import("@/components/shared/deneme-result-dialog").DenemeRowOutput[] }
  >({
    mutationFn: ({ taskId, rows }) =>
      api<MutationResponse<TeacherTask>>(`/api/v2/teacher/tasks/${taskId}/deneme-results`, {
        method: "POST",
        body: JSON.stringify({ rows }),
      }),
    onError: (err) => showError(err, "Deneme sonucu kaydedilemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Deneme sonucu kaydedildi");
    },
  });
}


/** KVKK: koçluğu sonlandırılmış öğrencinin verileri için silme talebi (30 gün). */
export function useStudentDataDelete(studentId: number) {
  const qc = useQueryClient();
  return useMutation<MutationResponse<StudentDataDeleteStatus>, ApiError, { reason?: string }>({
    mutationFn: (body) =>
      api<MutationResponse<StudentDataDeleteStatus>>(
        `/api/v2/teacher/students/${studentId}/data-delete`,
        { method: "POST", body: JSON.stringify(body ?? {}) },
      ),
    onError: (err) => showError(err, "Silme talebi açılamadı"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Silme talebi açıldı", {
        description: "Veriler 30 gün sonra silinecek; bu süre içinde iptal edebilirsin.",
      });
    },
  });
}

export function useCancelStudentDataDelete(studentId: number) {
  const qc = useQueryClient();
  return useMutation<MutationResponse<StudentDataDeleteStatus>, ApiError, void>({
    mutationFn: () =>
      api<MutationResponse<StudentDataDeleteStatus>>(
        `/api/v2/teacher/students/${studentId}/data-delete/cancel`,
        { method: "POST" },
      ),
    onError: (err) => showError(err, "Talep iptal edilemedi"),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      toast.success("Silme talebi iptal edildi");
    },
  });
}

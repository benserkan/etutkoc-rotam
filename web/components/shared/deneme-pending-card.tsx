"use client";

/**
 * Sonucu girilmemiş denemeler (D3, 2026-10-20).
 *
 * Çözüldü işaretlenmiş ama doğru/yanlışı girilmemiş deneme satırları. Sonuç girilince
 * deneme Denemeler'e (net grafiği, gelişim raporu) kendiliğinden yazılır. Liste boşsa
 * kart hiç çizilmez. Öğrenci (Bugün, Denemelerim) ve koç (Denemeler sekmesi) ortak.
 */
import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardList } from "lucide-react";
import { toast } from "sonner";

import { DenemeResultDialog, type DenemeRowOutput } from "@/components/shared/deneme-result-dialog";
import { Button } from "@/components/ui/button";
import { api, type ApiError, type MutationResponse } from "@/lib/api";
import { applyInvalidate } from "@/lib/invalidate";

export interface DenemePendingRow {
  task_id: number;
  item_id: number;
  date: string;
  task_title: string;
  label: string;
  exam_kind: string;
  question_count: number | null;
  days_waiting: number;
  exam_section: string | null;
  duration_minutes: number | null;
}

export interface DenemePendingResponse {
  count: number;
  tasks: number;
  rows: DenemePendingRow[];
}

type Audience = { kind: "student" } | { kind: "coach"; studentId: number };

export function denemePendingKey(a: Audience) {
  return a.kind === "student"
    ? (["student", "deneme-pending"] as const)
    : (["teacher", "me", "students", String(a.studentId), "deneme-pending"] as const);
}

function fmtDate(iso: string): string {
  const [y, m, d] = iso.split("-");
  return `${d}.${m}.${y}`;
}

function waitText(days: number): string {
  if (days <= 0) return "bugün";
  if (days === 1) return "dün";
  return `${days} gün önce`;
}

export function DenemePendingCard({ audience }: { audience: Audience }) {
  const qc = useQueryClient();
  const url =
    audience.kind === "student"
      ? "/api/v2/student/deneme-pending"
      : `/api/v2/teacher/students/${audience.studentId}/deneme-pending`;
  const q = useQuery<DenemePendingResponse>({
    queryKey: denemePendingKey(audience),
    queryFn: () => api<DenemePendingResponse>(url),
    staleTime: 30_000,
  });
  const [openRow, setOpenRow] = React.useState<DenemePendingRow | null>(null);
  const save = useMutation<MutationResponse<unknown>, ApiError, { row: DenemePendingRow; rows: DenemeRowOutput[] }>({
    mutationFn: ({ row, rows }) =>
      api<MutationResponse<unknown>>(
        audience.kind === "student"
          ? `/api/v2/student/tasks/${row.task_id}/deneme-results`
          : `/api/v2/teacher/tasks/${row.task_id}/deneme-results`,
        { method: "POST", body: JSON.stringify({ rows }) },
      ),
    onError: (err) =>
      toast.error("Sonuç kaydedilemedi", { description: err.message || "Sunucu hatası." }),
    onSuccess: (res) => {
      applyInvalidate(qc, res.invalidate);
      void qc.invalidateQueries({ queryKey: denemePendingKey(audience) });
      toast.success("Deneme sonucu kaydedildi — Denemeler'e işlendi");
      setOpenRow(null);
    },
  });

  const data = q.data;
  if (!data || data.count === 0) return null;
  const isCoach = audience.kind === "coach";
  const sig = `${audience.kind === "coach" ? audience.studentId : "me"}:${Math.max(...data.rows.map((r) => r.item_id))}`;
  return (
    <PendingBody key={sig} sig={sig} data={data} isCoach={isCoach} onOpen={setOpenRow}>
      <DenemeResultDialog
        open={openRow != null}
        onClose={() => setOpenRow(null)}
        title={openRow ? openRow.label : "Deneme sonucu"}
        audience={isCoach ? "coach" : "student"}
        saving={save.isPending}
        rows={
          // Aynı görevin sonucu eksik tüm denemeleri birlikte açılır — öğrenci toplamı
          // tek satıra yazarsa pencere diğer satırlara bağlamayı önerebilsin (toplu giriş).
          openRow
            ? data.rows.filter((x) => x.task_id === openRow.task_id).map((x) => ({
                id: x.item_id,
                label: x.label,
                examSection: x.exam_section,
                questionCount: x.question_count,
                completed: 1,
                correct: null,
                wrong: null,
                blank: null,
                durationMinutes: x.duration_minutes,
              }))
            : []
        }
        onSubmit={(rows) => openRow && save.mutate({ row: openRow, rows })}
      />
    </PendingBody>
  );
}

const FRESH_DAYS = 14; // bundan eski denemeler "eskiler" bölümünde katlı durur
const QUIET_AFTER = 3; // koç aynı listeyi bu kadar kez gördüyse kart tek satıra iner
const SHOW_STEP = 5;

function seenCount(sig: string): number {
  try {
    return Number(window.localStorage.getItem(`rotam:deneme-pending:${sig}`) || 0);
  } catch {
    return 0;
  }
}

interface Group {
  label: string;
  rows: DenemePendingRow[];
}

function groupRows(rows: DenemePendingRow[]): Group[] {
  const m = new Map<string, Group>();
  for (const r of rows) {
    const g = m.get(r.label) ?? { label: r.label, rows: [] };
    g.rows.push(r);
    m.set(r.label, g);
  }
  // en yeni denemesi olan grup üstte
  return [...m.values()].sort((a, z) => (a.rows[a.rows.length - 1].date < z.rows[z.rows.length - 1].date ? 1 : -1));
}

/**
 * Kısa ve öncelikli liste (2026-12-07): 48 satırlık liste sayfanın geri kalanını
 * görünmez yapıyordu. Aynı adlı denemeler tek satırda toplanır, son 14 gün önde,
 * eskiler katlı; koç aynı listeyi 3 kez gördüyse kart tek satıra iner (yeni bir
 * sonuçsuz deneme gelince yeniden açılır).
 */
function PendingBody({
  sig,
  data,
  isCoach,
  onOpen,
  children,
}: {
  sig: string;
  data: DenemePendingResponse;
  isCoach: boolean;
  onOpen: (r: DenemePendingRow) => void;
  children: React.ReactNode;
}) {
  const [open, setOpen] = React.useState(() => !(isCoach && seenCount(sig) >= QUIET_AFTER));
  const [quietAtStart] = React.useState(() => !open);
  const [limit, setLimit] = React.useState(SHOW_STEP);
  const [showOld, setShowOld] = React.useState(false);
  React.useEffect(() => {
    if (!isCoach) return;
    try {
      window.localStorage.setItem(`rotam:deneme-pending:${sig}`, String(seenCount(sig) + 1));
    } catch {
      /* depolama kapalıysa kart hep açık kalır */
    }
  }, [sig, isCoach]);

  const fresh = groupRows(data.rows.filter((r) => r.days_waiting <= FRESH_DAYS));
  const old = groupRows(data.rows.filter((r) => r.days_waiting > FRESH_DAYS));
  const freshN = fresh.reduce((a, g) => a + g.rows.length, 0);
  const oldN = data.count - freshN;
  const oldest = Math.max(...data.rows.map((r) => r.days_waiting));

  return (
    <section data-section="deneme-pending" className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <ClipboardList className="size-5 shrink-0 text-amber-700" aria-hidden />
        <h3 className="text-sm font-semibold text-amber-950">Sonucu girilmemiş {data.count} deneme</h3>
        <span className="text-xs text-amber-900">
          son {FRESH_DAYS} günde {freshN} · daha eski {oldN} · en eskisi {oldest} gün önce
        </span>
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
          className="ml-auto rounded-md border border-amber-400 bg-card px-2.5 py-1 text-xs font-semibold text-amber-950 hover:bg-amber-100"
        >
          {open ? "Gizle" : "Listeyi aç"}
        </button>
      </div>
      {!open ? (
        quietAtStart ? (
          <p className="mt-1 text-xs text-amber-900">
            Bu listeyi {QUIET_AFTER} kez gördüğün için küçültüldü. Yeni bir sonuçsuz deneme olunca kendiliğinden açılır.
          </p>
        ) : null
      ) : (
        <>
          <p className="mt-1 text-xs text-amber-900">
            {isCoach
              ? "Öğrenci bu denemeleri çözdü ama doğru/yanlışını girmedi. Seansta birlikte girebilirsin; girilen sonuç Denemeler'e ve net grafiğine işlenir."
              : "Bu denemeleri çözdün ama doğru/yanlışını girmedin. Sonucu girince Denemelerim'e ve net grafiğine işlenir."}
          </p>
          {fresh.length ? (
            <GroupList groups={fresh.slice(0, limit)} onOpen={onOpen} />
          ) : (
            <p className="mt-2 text-xs text-amber-900">Son {FRESH_DAYS} günde sonucu eksik deneme yok.</p>
          )}
          {fresh.length > limit ? (
            <button type="button" onClick={() => setLimit(fresh.length)} className="mt-2 text-xs font-semibold text-cyan-800 underline">
              Son {FRESH_DAYS} günün tümünü göster ({fresh.length - limit} satır daha)
            </button>
          ) : null}
          {old.length ? (
            <div className="mt-3 border-t border-amber-200 pt-2">
              <button
                type="button"
                onClick={() => setShowOld((v) => !v)}
                aria-expanded={showOld}
                className="text-xs font-semibold text-amber-950 underline"
              >
                {showOld ? "Eskileri gizle" : `${FRESH_DAYS} günden eski ${oldN} deneme — göster`}
              </button>
              {showOld ? <GroupList groups={old} onOpen={onOpen} /> : null}
            </div>
          ) : null}
        </>
      )}
      {children}
    </section>
  );
}

function GroupList({ groups, onOpen }: { groups: Group[]; onOpen: (r: DenemePendingRow) => void }) {
  return (
    <ul className="mt-2 grid gap-1.5 lg:grid-cols-2">
      {groups.map((g) => {
        const first = g.rows[0];
        const last = g.rows[g.rows.length - 1];
        return (
          <li
            key={g.label}
            data-testid="deneme-pending-row"
            className="flex items-center gap-2 rounded-lg bg-card px-3 py-1.5 ring-1 ring-amber-200"
          >
            <div className="min-w-0 flex-1">
              <p className="break-words text-[13px] font-medium leading-snug text-foreground">{g.label}</p>
              <p className="text-[11px] text-muted-foreground">
                {g.rows.length > 1
                  ? `${g.rows.length} deneme · ${fmtDate(first.date)} – ${fmtDate(last.date)}`
                  : `${fmtDate(first.date)} · ${waitText(first.days_waiting)}`}
                {first.question_count ? ` · ${first.question_count} soru` : ""}
              </p>
            </div>
            {g.rows.length > 1 ? (
              <span className="shrink-0 rounded-full bg-amber-600 px-2 py-0.5 text-[11px] font-bold text-white">×{g.rows.length}</span>
            ) : null}
            <Button
              type="button"
              size="sm"
              onClick={() => onOpen(first)}
              title={g.rows.length > 1 ? "En eski denemeden başlar; kaydedince sıradaki gelir" : undefined}
              className="h-7 shrink-0 bg-cyan-700 px-2.5 text-xs text-white hover:bg-cyan-800"
            >
              Sonucu gir
            </Button>
          </li>
        );
      })}
    </ul>
  );
}

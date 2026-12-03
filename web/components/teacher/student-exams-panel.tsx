"use client";

import { GuideHint } from "@/components/guide/guide-hint";
import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import {
  BookX,
  Mail,
  MailCheck,
  MessageCircle,
  MoreHorizontal,
  Send,
  UserCheck,
  ChevronDown,
  ClipboardList,
  Eye,
  FileCog,
  Loader2,
  Pencil,
  Plus,
  Trash2,
  X,
} from "lucide-react";

import { ArchiveExamWrongsButton } from "@/components/shared/archive-exam-wrongs-button";
import { ExamAddActions, ExamAddButtons } from "@/components/shared/exam-add-actions";
import { ExamImportDialog, sectionChoicesFor } from "@/components/shared/exam-import-dialog";
import { ExamImportJobsBand } from "@/components/shared/ai-jobs-tracker";
import {
  PeriodContextNote,
  PeriodSelect,
} from "@/components/shared/period-switcher";
import { ColumnHint } from "@/components/ui/column-hint";
import { ExamTopicAnalysis } from "@/components/shared/exam-topic-analysis";
import { ExamOverviewTab } from "@/components/shared/exam-ov/exam-overview-tab";
import { ExamParentAnnounceDialog } from "@/components/teacher/exam-parent-announce-dialog";
import { ExamParentWhatsAppDialog, previousExam } from "@/components/teacher/exams/exam-analytics";
import { ExamBehaviorTab, ExamProgressTab } from "@/components/shared/exam-ov/exam-progress-behavior-tabs";
import { examSeriesOptions, inExamSeries, rowSeries } from "@/lib/exam-format";
import { ExamDetailDialog } from "@/components/teacher/exams/exam-detail-dialog";
import { ExamStudentShareButton } from "@/components/teacher/exams/exam-student-share";
import { ScoreEstimatePanel } from "@/components/shared/exam-faz3";
import { ExamProgressReport } from "@/components/shared/exam-progress-report";
import { examProgressKeys, getExamShares } from "@/lib/api/exam-progress";
import type { ExamShareInfo } from "@/lib/types/exam-progress";

import { getTeacherStudentExams, teacherKeys } from "@/lib/api/teacher";
import {
  useCreateExam,
  useDeleteExam,
  useSetExamScope,
  useSetExamSection,
  useUpdateExam,
} from "@/lib/hooks/use-teacher-mutations";
import type {
  ExamCreateBody,
  ExamResultRow,
  ExamSectionValue,
  ExamSubjectInput,
  StudentExamListResponse,
} from "@/lib/types/teacher";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";
import { StudentProgramExamsPanel } from "@/components/teacher/student-program-exams-panel";
import { denemeKeys, getDenemeAnalysis } from "@/lib/api/deneme";
import { SplitBar, fmtNum } from "@/components/shared/exam-ov/ov-ui";

const fmtNet = (v: number) => fmtNum(v);

// Sınav türü → sabit ton (Tailwind purge güvenli)
const SECTION_TONE: Record<ExamSectionValue, string> = {
  lgs: "border-sky-200 bg-sky-50 text-sky-700",
  tyt: "border-indigo-200 bg-indigo-50 text-indigo-700",
  ayt_say: "border-emerald-200 bg-emerald-50 text-emerald-700",
  ayt_ea: "border-amber-200 bg-amber-50 text-amber-800",
  ayt_soz: "border-violet-200 bg-violet-50 text-violet-700",
  ayt_dil: "border-rose-200 bg-rose-50 text-rose-700",
  okul: "border-slate-200 bg-slate-100 text-slate-700",
  maarif_1: "border-teal-200 bg-teal-50 text-teal-700",
  maarif_2: "border-fuchsia-200 bg-fuchsia-50 text-fuchsia-700",
  maarif_9: "border-lime-200 bg-lime-50 text-lime-800",
  maarif_10: "border-sky-200 bg-sky-50 text-sky-700",
  maarif_11: "border-blue-200 bg-blue-50 text-blue-700",
  gis_12: "border-orange-200 bg-orange-50 text-orange-800",
};

function sectionPenalty(section: ExamSectionValue): number {
  return section === "lgs" ? 3 : 4;
}

function computeNet(correct: number, wrong: number, section: ExamSectionValue): number {
  const raw = correct - wrong / sectionPenalty(section);
  return Math.round(Math.max(raw, 0) * 100) / 100;
}

function formatTRDate(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  if (!y || !m || !d) return iso;
  return `${String(d).padStart(2, "0")}.${String(m).padStart(2, "0")}.${y}`;
}

type ExamTab = "overview" | "progress" | "topics" | "behavior" | "report" | "list";

// 2026-10-27: 8 → 6 alt sekme. Gelişim Raporu (360°) öğrenci detayında kendi sekmesine
// taşındı; Deneme Raporu ile Puan Tahmini tek sekmede alt alta.
const EXAM_TABS: { key: ExamTab; label: string; hint: string }[] = [
  { key: "overview", label: "Genel Bakış", hint: "Son deneme, puan, öne çıkanlar" },
  { key: "progress", label: "Net Gelişimi", hint: "Ders ders net değişimi" },
  { key: "topics", label: "Konu Analizi", hint: "Net fırsatı, zayıf konular" },
  { key: "behavior", label: "Sınav Davranışı", hint: "Boş, yanlış, işaretleme eğilimi" },
  { key: "report", label: "Rapor & Puan", hint: "Hedef net, deneme yorumu, ders gidişatı, yazdır · son netlerden yaklaşık puan" },
  { key: "list", label: "Tüm Denemeler", hint: "Tüm denemeler ve işlemler" },
];

interface Props {
  studentId: number;
  studentName?: string | null;
  /** true → karne denemeleri yerine "Branş denemeleri analizi" görünümü (#program-exams). */
  branchView?: boolean;
  onBranchView?: (open: boolean) => void;
  /** Bağlantıdan gelen hedef: "report" → Rapor & Puan, "target" → ayrıca hedef penceresi açık. */
  focus?: "report" | "target" | null;
}

/**
 * Karne denemeleri | Branş denemeleri anahtarı (2026-10-27). Eskiden üçüncü büyük karttı;
 * şimdi başlığın altında iki seçenekli anahtar. Branş tarafında bekleyen sonuç / dikkat
 * işareti küçük rozet olarak kalır.
 */
function ExamKindSwitch({
  studentId,
  branch,
  onChange,
}: {
  studentId: number;
  branch: boolean;
  onChange: (branch: boolean) => void;
}) {
  const q = useQuery({
    queryKey: denemeKeys.analysis(studentId),
    queryFn: () => getDenemeAnalysis(studentId),
    staleTime: 30_000,
  });
  const ov = q.data?.overview;
  const pending = q.data?.summary.pending ?? 0;
  const series = (q.data?.series ?? []).filter((x) => x.kind === "brans");
  const attention = series.some((x) => x.decline_run >= 3 || x.last_position === "below");
  const item = (active: boolean) =>
    cn(
      "inline-flex h-8 flex-1 items-center justify-center gap-1.5 whitespace-nowrap rounded-md px-2 text-[13px] font-medium transition-colors sm:flex-none sm:px-3 sm:text-sm",
      active ? "bg-card text-foreground" : "text-muted-foreground hover:text-foreground",
    );
  return (
    <div role="tablist" aria-label="Deneme türü" className="flex w-full rounded-lg bg-muted p-1 sm:inline-flex sm:w-auto">
      <button type="button" role="tab" aria-selected={!branch} onClick={() => onChange(false)} className={item(!branch)}>
        Karne denemeleri
      </button>
      <button
        type="button"
        role="tab"
        aria-selected={branch}
        onClick={() => onChange(true)}
        data-testid="branch-exams-entry"
        className={item(branch)}
      >
        <ClipboardList className="size-4" aria-hidden />
        Branş denemeleri
        {ov && ov.exams > 0 ? (
          <span className="rounded-full bg-background px-1.5 text-[11px] tabular-nums text-muted-foreground">{ov.exams}</span>
        ) : null}
        {pending > 0 ? (
          <span className="rounded-full bg-amber-300 px-1.5 text-[11px] font-semibold text-amber-950" title="Sonucu girilmemiş program denemesi">
            {pending} bekliyor
          </span>
        ) : null}
        {attention ? <span className="size-2 rounded-full bg-orange-600" title="Dikkat gerektiren ders var" aria-hidden /> : null}
      </button>
    </div>
  );
}

export function StudentExamsPanel({ studentId, studentName, branchView, onBranchView, focus }: Props) {
  // P3: varsayılan GÜNCEL dönem — geçen yılın denemeleri "bu yılın gidişatı"
  // tablosunu bozmaz; seçiciyle geri getirilir (veri hiçbir zaman silinmez).
  const [period, setPeriod] = React.useState<string | undefined>(undefined);
  const q = useQuery<StudentExamListResponse>({
    queryKey: teacherKeys.studentExams(studentId, period),
    queryFn: () => getTeacherStudentExams(studentId, period),
    staleTime: 30_000,
  });
  const periodMeta = q.data?.period ?? null;
  const [addOpen, setAddOpen] = React.useState(false);
  const [importOpen, setImportOpen] = React.useState(false);
  const [importFile, setImportFile] = React.useState<File | null>(null);
  const [tab, setTab] = React.useState<ExamTab>(focus ? "report" : "overview");
  const [detailId, setDetailId] = React.useState<number | null>(null);
  const data = q.data;
  const sharesQ = useQuery({
    queryKey: examProgressKeys.shares({ kind: "teacher", studentId }),
    queryFn: () => getExamShares({ kind: "teacher", studentId }),
    staleTime: 30_000,
  });
  const shares = sharesQ.data?.shares ?? {};

  // Sınav türleri farklı ölçekte (TYT/120·AYT/80·LGS) ve AYNI türde genel deneme
  // ile branş denemesi (90 soru vs 20 soru) kıyaslanamaz → analizler tek SERİYE
  // göre hesaplanır (2026-10-06). Genel deneme serisi varsayılan seçili.
  const rows = React.useMemo(() => data?.rows ?? [], [data]);
  const sectionsInfo = React.useMemo(() => examSeriesOptions(rows), [rows]);
  const [selSection, setSelSection] = React.useState<string | null>(null);
  const activeSeries =
    selSection && sectionsInfo.some((s) => s.value === selSection)
      ? selSection
      : (sectionsInfo.find((x) => !x.isMixed) ?? sectionsInfo[0])?.value ?? null;
  const sectionRows = React.useMemo(
    () => rows.filter((r) => inExamSeries(r, activeSeries)),
    [rows, activeSeries],
  );
  // detay penceresi: satır + aynı seride bir önceki deneme
  const detailRow = detailId != null ? rows.find((r) => r.id === detailId) ?? null : null;
  const detailPrev = detailRow
    ? previousExam(rows.filter((r) => rowSeries(r) === rowSeries(detailRow)), detailRow)
    : null;

  const headerRow = (
    <div className="flex flex-wrap items-center justify-between gap-3 p-4">
      <div className="flex min-w-0 flex-wrap items-center gap-3">
        <div className="flex items-center gap-1.5">
          <h3 className="text-lg font-semibold">Denemeler</h3>
          <ColumnHint
            label={<span className="sr-only">Net hesabı</span>}
            hint="Netler sınav türüne göre hesaplanır (LGS: doğru − yanlış/3 · YKS: doğru − yanlış/4). Farklı türler ve aynı türün genel denemesiyle branş denemesi ayrı ölçekte olduğu için analizler seçili seriye göredir."
            side="bottom"
          />
        </div>
        {onBranchView ? (
          <ExamKindSwitch studentId={studentId} branch={!!branchView} onChange={onBranchView} />
        ) : null}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <GuideHint module="Denemeler" compact />
        {!branchView ? (
          <ExamAddButtons
            onImport={(f) => {
              setImportFile(f);
              setImportOpen(true);
            }}
            onManual={() => setAddOpen(true)}
          />
        ) : null}
      </div>
    </div>
  );
  // Tek araç kartı: başlık + tür anahtarı + eylemler / sekmeler / dönem + seri çipleri
  // (2026-10-27 — önce dört ayrı satıra dağılmıştı).
  const hasRows = !!data && data.rows.length > 0;
  const showSeries = hasRows && tab !== "list" && sectionsInfo.length > 1;
  const showFilters = hasRows && (showSeries || (periodMeta?.options?.length ?? 0) > 1);
  const toolbar = (
    <div data-section="exams:toolbar" className="rounded-2xl border border-border bg-card">
      {headerRow}
      {!branchView && hasRows ? (
        <div className="border-t border-border px-4">
          <div role="tablist" aria-label="Deneme analizi bölümleri" className="-mb-px flex gap-1 overflow-x-auto">
            {EXAM_TABS.map((t) => (
              <button
                key={t.key}
                type="button"
                role="tab"
                aria-selected={tab === t.key}
                onClick={() => setTab(t.key)}
                title={t.hint}
                className={cn(
                  "shrink-0 whitespace-nowrap border-b-2 px-3 py-3 text-sm font-medium transition-colors",
                  tab === t.key
                    ? "border-cyan-700 text-foreground"
                    : "border-transparent text-muted-foreground hover:text-foreground",
                )}
              >
                {t.label}
                {t.key === "list" ? (
                  <span className="ml-1.5 rounded-full bg-muted px-1.5 text-[11px] tabular-nums">
                    {rows.length}
                  </span>
                ) : null}
              </button>
            ))}
          </div>
        </div>
      ) : null}
      {!branchView && showFilters ? (
        <div
          data-section="exams:filters"
          className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-b-2xl border-t border-border bg-muted/40 px-4 py-2.5"
        >
          <PeriodSelect meta={periodMeta} value={period} onChange={setPeriod} />
          {showSeries ? (
            <div className="flex min-w-0 flex-wrap items-center gap-2">
              <span className="text-xs font-semibold text-muted-foreground">Analiz edilen seri</span>
              <ColumnHint
                label={<span className="sr-only">Seri nedir</span>}
                hint="Netler yalnız aynı türdeki denemeler arasında kıyaslanır (TYT ile AYT, genel deneme ile branş denemesi ayrı ölçekte). Sekmelerdeki analizler seçili seriye göredir."
                side="bottom"
              />
              <div role="radiogroup" aria-label="Deneme serisi" className="flex flex-wrap gap-1.5">
                {sectionsInfo.map((s) => {
                  const on = s.value === activeSeries;
                  return (
                    <button
                      key={s.value}
                      type="button"
                      role="radio"
                      aria-checked={on}
                      onClick={() => setSelSection(s.value)}
                      className={cn(
                        "inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition-colors",
                        on
                          ? "border-cyan-700 bg-cyan-700 text-white"
                          : "border-border bg-background text-foreground hover:border-cyan-600",
                      )}
                    >
                      {s.label}
                      <span
                        className={cn(
                          "rounded-full px-1.5 text-[11px] tabular-nums",
                          on ? "bg-white/20 text-white" : "bg-muted text-muted-foreground",
                        )}
                      >
                        {s.count}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );

  if (branchView) {
    return (
      <div className="space-y-4">
        {toolbar}
        <StudentProgramExamsPanel studentId={studentId} />
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {toolbar}

      <ExamImportDialog
        open={importOpen}
        onOpenChange={(v) => {
          setImportOpen(v);
          if (!v) setImportFile(null);
        }}
        studentId={studentId}
        initialFile={importFile}
      />
      <ExamImportJobsBand studentId={studentId} audience="teacher" />

      <PeriodContextNote meta={periodMeta} value={period} />

      {q.isLoading && !data ? (
        <p className="text-sm text-muted-foreground">Yükleniyor…</p>
      ) : !data || data.rows.length === 0 ? (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm text-muted-foreground">
              {period && period !== "current"
                ? "Bu dönemde deneme sonucu yok."
                : "Henüz deneme sonucu girilmemiş. İlk denemeyi ekleyince analizler burada açılır."}
            </p>
            <PeriodSelect meta={periodMeta} value={period} onChange={setPeriod} />
          </div>
          <ExamAddActions
            onImport={(f) => {
              setImportFile(f);
              setImportOpen(true);
            }}
            onManual={() => setAddOpen(true)}
          />
        </div>
      ) : (
        <>
          <div role="tabpanel">
            {tab === "overview" ? (
              <ExamOverviewTab
                source={{ kind: "teacher", studentId }}
                series={activeSeries}
                period={period}
                rows={sectionRows}
                studentName={studentName}
                onOpenDetail={(r) => setDetailId(r.id)}
              />
            ) : tab === "progress" ? (
              <ExamProgressTab source={{ kind: "teacher", studentId }} series={activeSeries} period={period} />
            ) : tab === "topics" ? (
              <ExamTopicAnalysis studentId={studentId} section={activeSeries} period={period} />
            ) : tab === "behavior" ? (
              <ExamBehaviorTab source={{ kind: "teacher", studentId }} series={activeSeries} period={period} />
            ) : tab === "report" ? (
              <div className="space-y-8">
                <ExamProgressReport
                  source={{ kind: "teacher", studentId }}
                  section={activeSeries}
                  period={period}
                  studentName={studentName}
                  openTarget={focus === "target"}
                />
                <ScoreEstimatePanel source={{ kind: "teacher", studentId }} />
              </div>
            ) : (
              <ul className="space-y-2">
                <li
                  aria-hidden
                  className="hidden px-3 text-xs font-semibold text-muted-foreground md:grid md:grid-cols-[76px_minmax(0,1fr)_76px_140px_64px_auto] md:gap-x-3"
                >
                  <span>Tarih</span>
                  <span>Deneme</span>
                  <span className="text-right">Net</span>
                  <span>Doğru · yanlış · boş</span>
                  <span className="text-right" title="Aynı serideki bir önceki denemeye göre">Fark</span>
                  <span className="w-[340px] text-right">İşlemler</span>
                </li>
                {data.rows.map((row) => (
                  <ExamRow
                    key={row.id}
                    prev={previousExam(rows.filter((r) => rowSeries(r) === rowSeries(row)), row)}
                    row={row}
                    studentId={studentId}
                    sectionOptions={data.section_options ?? []}
                    studentGrade={data.student_grade ?? null}
                    share={shares[String(row.id)] ?? null}
                    onOpenDetail={() => setDetailId(row.id)}
                    studentName={studentName}
                  />
                ))}
              </ul>
            )}
          </div>
        </>
      )}

      {detailRow ? (
        <ExamDetailDialog
          row={detailRow}
          prev={detailPrev}
          studentId={studentId}
          studentName={studentName}
          open
          onOpenChange={(v) => {
            if (!v) setDetailId(null);
          }}
        />
      ) : null}

      <p className="text-[11px] text-muted-foreground leading-relaxed">
        Deneme adı, tarihi ve netler öğrenci ve veli panelinde de görünür; koça özel
        notlar paylaşılmaz. Öğrenciye özel değerlendirme için “Öğrenciyle paylaş”.
      </p>

      <Dialog open={addOpen} onOpenChange={setAddOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>Deneme sonucu ekle</DialogTitle>
          </DialogHeader>
          <ExamForm
            studentId={studentId}
            sectionOptions={data?.section_options ?? []}
            onDone={() => setAddOpen(false)}
          />
        </DialogContent>
      </Dialog>
    </div>
  );
}

// Açılır liste seçenekleri seçicinin renkli yazısını devralıp beyaz zeminde okunmuyordu.
const OPTION_COLORS =
  "[&_option]:bg-white [&_option]:text-slate-900 " +
  "[&_optgroup]:bg-slate-100 [&_optgroup]:text-slate-700";

/** Deneme türü — PDF yüklerken seçilen türlerle aynı liste (sınıfa göre). 2026-10-27 */
function ExamSectionSelect({ row, grade }: { row: ExamResultRow; grade: string | null }) {
  const mut = useSetExamSection();
  const groups = sectionChoicesFor(grade ?? "")
    .map((g) => ({ ...g, options: g.options.filter((o) => o.value) }))
    .filter((g) => g.options.length > 0);
  const listed = groups.some((g) => g.options.some((o) => o.value === row.section));
  const locked = row.import_source === "task";
  return (
    <select
      value={row.section}
      disabled={mut.isPending || locked}
      onChange={(e) => mut.mutate({ examId: row.id, section: e.target.value })}
      aria-label="Deneme türü"
      title={locked ? "Programdaki görevden geldi" : "Deneme türünü değiştir"}
      className={cn(
        "h-6 rounded border px-1 text-[11px] font-medium",
        OPTION_COLORS,
        SECTION_TONE[row.section],
      )}
    >
      {!listed ? <option value={row.section}>{row.section_label}</option> : null}
      {groups.map((g, i) =>
        g.group ? (
          <optgroup key={g.group} label={g.group}>
            {g.options.map((o) => (
              <option key={o.value} value={o.value}>{o.label}</option>
            ))}
          </optgroup>
        ) : (
          g.options.map((o) => (
            <option key={`${i}-${o.value}`} value={o.value}>{o.label}</option>
          ))
        ),
      )}
    </select>
  );
}

const GIS_VALUES = new Set<string>(["maarif_9", "maarif_10", "maarif_11", "gis_12"]);

/** Genel / branş işareti — sistem tanır, koç düzeltir (2026-10-06). */
function ExamScopeSelect({ row }: { row: ExamResultRow }) {
  const mut = useSetExamScope();
  const isBranch = row.scope === "brans";
  const value = row.scope_forced ? (row.scope ?? "genel") : "auto";
  return (
    <select
      value={value}
      disabled={mut.isPending}
      onChange={(e) =>
        mut.mutate({ examId: row.id, scope: e.target.value as "auto" | "genel" | "brans" })
      }
      aria-label="Deneme kapsamı (genel ya da branş)"
      title="Netler yalnız aynı kapsamdaki denemelerle kıyaslanır. Sistem soru sayısından tanır; yanlışsa buradan düzelt."
      className={cn(
        "h-6 rounded border px-1 text-[11px] font-medium",
        OPTION_COLORS,
        isBranch
          ? "border-amber-300 bg-amber-50 text-amber-900"
          : "border-border bg-background text-foreground",
      )}
    >
      <option value="auto">
        {row.scope_forced
          ? "Sisteme bırak"
          : `${row.scope_session ? `${row.scope_subject} oturumu` : isBranch ? `${row.scope_subject ?? "Branş"} branş` : "Genel deneme"} (otomatik)`}
      </option>
      <option value="genel">Genel deneme</option>
      <option value="brans">
        {isBranch && row.scope_subject ? `${row.scope_subject} branş` : "Branş denemesi"}
      </option>
    </select>
  );
}

function ExamRow({
  row,
  studentId,
  sectionOptions,
  studentGrade,
  share,
  onOpenDetail,
  prev,
  studentName,
}: {
  row: ExamResultRow;
  studentId: number;
  sectionOptions: StudentExamListResponse["section_options"];
  studentGrade: string | null;
  share: ExamShareInfo | null;
  onOpenDetail: () => void;
  prev: ExamResultRow | null;
  studentName?: string | null;
}) {
  const [waOpen, setWaOpen] = React.useState(false);
  const diff = prev ? row.net - prev.net : null;
  const [open, setOpen] = React.useState(false);
  const [editOpen, setEditOpen] = React.useState(false);
  const [importEditOpen, setImportEditOpen] = React.useState(false);
  // Veliye duyur: window.confirm YERİNE önizle-düzenle-gönder modalı
  // (koç isteği 2026-09-10) — koç neyin gideceğini görmeden onaylamasın.
  const [announceOpen, setAnnounceOpen] = React.useState(false);
  const [archiveOpen, setArchiveOpen] = React.useState(false);
  const [shareOpen, setShareOpen] = React.useState(false);
  const del = useDeleteExam();
  const hasSubjects = row.subjects.length > 0;

  function onDelete() {
    if (
      !window.confirm(
        `"${row.title}" (${formatTRDate(row.exam_date)}) denemesini silmek istiyor musunuz?`,
      )
    ) {
      return;
    }
    del.mutate({ examId: row.id });
  }

  return (
    <li>
      <Card>
        <CardContent className="p-3">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 md:grid md:grid-cols-[76px_minmax(0,1fr)_76px_140px_64px_auto] md:gap-x-3">
            <div className="hidden text-xs tabular-nums text-muted-foreground md:block">
              {formatTRDate(row.exam_date)}
            </div>
            {/* Net: mobilde solda büyük, masaüstünde kendi sütununda */}
            <div className="w-20 shrink-0 text-center md:hidden">
              <p className="text-2xl font-extrabold tabular-nums leading-none whitespace-nowrap">
                {fmtNet(row.net)}
              </p>
              <p className="mt-0.5 text-[10px] uppercase tracking-wide text-muted-foreground">net</p>
            </div>
            <div className="min-w-0 flex-1 basis-48">
              <div className="flex items-center gap-2 flex-wrap">
                <button
                  type="button"
                  onClick={onOpenDetail}
                  className="text-left font-semibold leading-snug break-words hover:underline"
                  title="Deneme detayını aç"
                >
                  {row.title}
                </button>
                <ExamSectionSelect row={row} grade={studentGrade} />
                {/* Gelişim izleme: soru sayısı/dersler değişken → genel/branş ayrımı yok, tek seri */}
                {GIS_VALUES.has(row.section) ? null : <ExamScopeSelect row={row} />}
              </div>
              <p className="text-xs text-muted-foreground mt-0.5">
                <span className="md:hidden">{formatTRDate(row.exam_date)} · </span>
                <span className="text-emerald-700">{row.total_correct}D</span>{" "}
                <span className="text-rose-700">{row.total_wrong}Y</span>{" "}
                <span>{row.total_blank}B</span>
                {" · "}
                {row.total_questions} soru
                {row.import_source === "pdf_import" ? " · PDF'ten" : " · elle girildi"}
              </p>
              {row.note ? (
                <p className="text-xs text-muted-foreground mt-1 italic">
                  {row.note}
                </p>
              ) : null}
            </div>
            <div className="hidden text-right text-xl font-extrabold tabular-nums md:block">{fmtNet(row.net)}</div>
            <div className="hidden md:block">
              <SplitBar
                parts={[
                  { value: row.total_correct, className: "bg-emerald-500", label: `${row.total_correct} doğru` },
                  { value: row.total_wrong, className: "bg-rose-600", label: `${row.total_wrong} yanlış` },
                  { value: row.total_blank, className: "bg-slate-400", label: `${row.total_blank} boş` },
                ]}
              />
            </div>
            <div
              className={cn(
                "hidden text-right text-sm font-bold tabular-nums md:block",
                diff == null ? "text-muted-foreground" : diff > 0 ? "text-emerald-700" : diff < 0 ? "text-rose-700" : "",
              )}
              title={prev ? `Aynı serideki bir önceki deneme: ${prev.title} (${fmtNet(prev.net)} net)` : "Bu serinin ilk denemesi"}
            >
              {diff == null ? "—" : fmtNum(diff, { plus: true })}
            </div>
            {/* İşlemler (2026-11-10, koç: "simgeler anlaşılmıyor"): tek görünür düğme "Detay",
                durumlar yazılı etiket, gerisi etiketli "İşlemler" menüsünde. */}
            <div className="flex w-full flex-wrap items-center justify-end gap-1.5 sm:w-auto sm:shrink-0 md:flex-nowrap md:pl-2">
              {row.parent_notified_at ? (
                <button
                  type="button"
                  onClick={() => setAnnounceOpen(true)}
                  className="inline-flex items-center gap-1 rounded-full bg-emerald-700 px-2 py-0.5 text-[11px] font-bold text-white hover:bg-emerald-800"
                  title={`Veliye duyuruldu · ${formatTRDate(row.parent_notified_at.slice(0, 10))} — gönderilen maili gör / PDF olarak indir`}
                >
                  <MailCheck className="size-3" aria-hidden />
                  Veliye duyuruldu
                </button>
              ) : null}
              {share ? (
                <button
                  type="button"
                  onClick={() => setShareOpen(true)}
                  className="inline-flex items-center gap-1 rounded-full bg-cyan-700 px-2 py-0.5 text-[11px] font-bold text-white hover:bg-cyan-800"
                  title="Öğrenciyle paylaşıldı — notu düzenle"
                >
                  <UserCheck className="size-3" aria-hidden />
                  Öğrencide
                </button>
              ) : null}
              <Button variant="outline" size="sm" onClick={onOpenDetail} className="h-8 gap-1.5">
                <Eye className="size-4 text-cyan-700" aria-hidden />
                Detay
              </Button>
              <DropdownMenu modal={false}>
                <DropdownMenuTrigger asChild>
                  <Button variant="outline" size="sm" className="h-8 gap-1" aria-label="Deneme işlemleri">
                    <MoreHorizontal className="size-4" aria-hidden />
                    İşlemler
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-64">
                  <DropdownMenuItem onSelect={onOpenDetail}>
                    <Eye className="size-4 text-cyan-700" aria-hidden />
                    Deneme detayı (karne, soru soru)
                  </DropdownMenuItem>
                  {hasSubjects ? (
                    <DropdownMenuItem onSelect={() => setOpen((v) => !v)}>
                      <ChevronDown className={cn("size-4", open && "rotate-180")} aria-hidden />
                      {open ? "Ders kırılımını gizle" : "Ders kırılımını göster"}
                    </DropdownMenuItem>
                  ) : null}
                  {row.import_source === "pdf_import" && row.total_wrong > 0 ? (
                    <DropdownMenuItem onSelect={() => setArchiveOpen(true)}>
                      <BookX className="size-4 text-rose-600" aria-hidden />
                      Yanlışlardan arşive soru seç
                    </DropdownMenuItem>
                  ) : null}
                  {row.import_source === "pdf_import" ? (
                    <DropdownMenuItem onSelect={() => setImportEditOpen(true)}>
                      <FileCog className="size-4 text-violet-600" aria-hidden />
                      Soru satırlarını düzelt
                    </DropdownMenuItem>
                  ) : null}
                  <DropdownMenuSeparator />
                  <DropdownMenuItem onSelect={() => setShareOpen(true)}>
                    <Send className="size-4 text-cyan-700" aria-hidden />
                    {share ? "Öğrenci notunu düzenle" : "Öğrenciyle paylaş"}
                  </DropdownMenuItem>
                  <DropdownMenuItem onSelect={() => setWaOpen(true)}>
                    <MessageCircle className="size-4 text-emerald-700" aria-hidden />
                    Veliye WhatsApp&apos;tan gönder (PDF)
                  </DropdownMenuItem>
                  <DropdownMenuItem onSelect={() => setAnnounceOpen(true)}>
                    {row.parent_notified_at ? (
                      <MailCheck className="size-4 text-emerald-700" aria-hidden />
                    ) : (
                      <Mail className="size-4 text-teal-600" aria-hidden />
                    )}
                    {row.parent_notified_at ? "Veliye giden maili gör / PDF" : "Veliye duyur"}
                  </DropdownMenuItem>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem onSelect={() => setEditOpen(true)}>
                    <Pencil className="size-4" aria-hidden />
                    Denemeyi düzenle
                  </DropdownMenuItem>
                  <DropdownMenuItem
                    onSelect={onDelete}
                    disabled={del.isPending}
                    className="text-rose-700 focus:text-rose-800"
                  >
                    {del.isPending ? (
                      <Loader2 className="size-4 animate-spin" aria-hidden />
                    ) : (
                      <Trash2 className="size-4 text-rose-700" aria-hidden />
                    )}
                    Denemeyi sil
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
              {hasSubjects ? (
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-8"
                  onClick={() => setOpen((v) => !v)}
                  aria-label={open ? "Ders kırılımını gizle" : "Ders kırılımını göster"}
                  title={open ? "Ders kırılımını gizle" : "Ders kırılımını göster"}
                  aria-expanded={open}
                >
                  <ChevronDown className={cn("size-4 transition-transform", open && "rotate-180")} aria-hidden />
                </Button>
              ) : null}
            </div>
          </div>

          <ExamParentWhatsAppDialog
            open={waOpen}
            onClose={() => setWaOpen(false)}
            row={row}
            prev={prev}
            studentId={studentId}
            studentName={studentName}
          />
          <ArchiveExamWrongsButton
            examId={row.id}
            studentId={studentId}
            wrongCount={row.total_wrong}
            open={archiveOpen}
            onOpenChange={setArchiveOpen}
            hideTrigger
          />
          <ExamStudentShareButton row={row} share={share} open={shareOpen} onOpenChange={setShareOpen} hideTrigger />

          <ExamImportDialog
            open={importEditOpen}
            onOpenChange={setImportEditOpen}
            studentId={studentId}
            editExamId={row.id}
          />

          {/* Veliye duyur — önizle + düzenle + gönder. Yalnız açıkken mount
              edilir ki önizleme sorgusu her satır için boşuna koşmasın. */}
          {announceOpen ? (
            <ExamParentAnnounceDialog
              examId={row.id}
              studentId={studentId}
              open={announceOpen}
              onOpenChange={setAnnounceOpen}
            />
          ) : null}

          <Dialog open={editOpen} onOpenChange={setEditOpen}>
            <DialogContent className="max-w-lg">
              <DialogHeader>
                <DialogTitle>Denemeyi düzenle</DialogTitle>
              </DialogHeader>
              <ExamForm
                studentId={studentId}
                sectionOptions={sectionOptions}
                editRow={row}
                onDone={() => setEditOpen(false)}
              />
            </DialogContent>
          </Dialog>

          {open && hasSubjects ? (
            <div className="mt-3 border-t border-border pt-2">
              <table className="w-full text-xs">
                <thead>
                  <tr className="text-muted-foreground text-left">
                    <th className="font-medium py-1">Ders</th>
                    <th className="font-medium py-1 text-right">D</th>
                    <th className="font-medium py-1 text-right">Y</th>
                    <th className="font-medium py-1 text-right">B</th>
                    <th className="font-medium py-1 text-right">Net</th>
                  </tr>
                </thead>
                <tbody>
                  {row.subjects.map((s, i) => (
                    <tr key={i} className="border-t border-border">
                      <td className="py-1">
                        {s.name}
                        {s.unmatched ? (
                          <span
                            className="ml-1.5 inline-flex items-center rounded border border-amber-300 bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-900"
                            title="Bu satır bir Rotam dersine bağlanmadı — ad denemenin kendi başlığından geldi. 'Satırları düzelt' ile konuları bağlayınca doğru derse geçer."
                          >
                            müfredata bağlanmadı
                          </span>
                        ) : null}
                      </td>
                      <td className="py-1 text-right tabular-nums text-emerald-600">
                        {s.correct}
                      </td>
                      <td className="py-1 text-right tabular-nums text-rose-600">
                        {s.wrong}
                      </td>
                      <td className="py-1 text-right tabular-nums text-muted-foreground">
                        {s.blank}
                      </td>
                      <td className="py-1 text-right tabular-nums font-medium">
                        {s.net.toFixed(2)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </CardContent>
      </Card>
    </li>
  );
}

type FormMode = "total" | "subjects";

function ExamForm({
  studentId,
  sectionOptions,
  editRow = null,
  onDone,
}: {
  studentId: number;
  sectionOptions: StudentExamListResponse["section_options"];
  editRow?: ExamResultRow | null;
  onDone: () => void;
}) {
  const create = useCreateExam(studentId);
  const update = useUpdateExam();
  const busy = create.isPending || update.isPending;
  const today = new Date().toISOString().slice(0, 10);
  const editSubjects = !!editRow && editRow.subjects.length > 0;

  const [title, setTitle] = React.useState(editRow?.title ?? "");
  const [examDate, setExamDate] = React.useState(editRow?.exam_date ?? today);
  const [section, setSection] = React.useState<ExamSectionValue>(
    editRow?.section ?? sectionOptions[0]?.value ?? "lgs",
  );
  const [mode, setMode] = React.useState<FormMode>(editSubjects ? "subjects" : "total");
  const [correct, setCorrect] = React.useState(
    editRow && !editSubjects ? String(editRow.total_correct) : "",
  );
  const [wrong, setWrong] = React.useState(
    editRow && !editSubjects ? String(editRow.total_wrong) : "",
  );
  const [blank, setBlank] = React.useState(
    editRow && !editSubjects ? String(editRow.total_blank) : "",
  );
  const [subjects, setSubjects] = React.useState<ExamSubjectInput[]>(
    editSubjects && editRow
      ? editRow.subjects.map((s) => ({
          name: s.name, correct: s.correct, wrong: s.wrong, blank: s.blank,
        }))
      : [{ name: "", correct: 0, wrong: 0, blank: 0 }],
  );
  const [note, setNote] = React.useState(editRow?.note ?? "");
  const [error, setError] = React.useState<string | null>(null);
  // Mükerrer uyarısı (aynı ad + aynı/yakın tarih): sunucu 409 döner, koç
  // bilinçli "yine de kaydet" derse force ile tekrar gönderilir.
  const [dupWarn, setDupWarn] = React.useState<string | null>(null);

  // Canlı net önizlemesi
  const previewNet = React.useMemo(() => {
    if (mode === "total") {
      return computeNet(Number(correct) || 0, Number(wrong) || 0, section);
    }
    const tc = subjects.reduce((a, s) => a + (Number(s.correct) || 0), 0);
    const tw = subjects.reduce((a, s) => a + (Number(s.wrong) || 0), 0);
    return computeNet(tc, tw, section);
  }, [mode, correct, wrong, subjects, section]);

  function updateSubject(idx: number, patch: Partial<ExamSubjectInput>) {
    setSubjects((prev) =>
      prev.map((s, i) => (i === idx ? { ...s, ...patch } : s)),
    );
  }
  function addSubjectRow() {
    setSubjects((prev) => [...prev, { name: "", correct: 0, wrong: 0, blank: 0 }]);
  }
  function removeSubjectRow(idx: number) {
    setSubjects((prev) => prev.filter((_, i) => i !== idx));
  }

  function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const t = title.trim();
    if (!t) {
      setError("Deneme adı zorunlu.");
      return;
    }
    let body: ExamCreateBody;
    if (mode === "total") {
      const c = Number(correct) || 0;
      const w = Number(wrong) || 0;
      const b = Number(blank) || 0;
      if (c + w + b <= 0) {
        setError("En az bir doğru/yanlış/boş değeri girin.");
        return;
      }
      body = {
        title: t,
        exam_date: examDate,
        section,
        total_correct: c,
        total_wrong: w,
        total_blank: b,
        note: note.trim() || null,
      };
    } else {
      const cleaned = subjects
        .map((s) => ({
          name: s.name.trim(),
          correct: Number(s.correct) || 0,
          wrong: Number(s.wrong) || 0,
          blank: Number(s.blank) || 0,
        }))
        .filter((s) => s.name.length > 0);
      if (cleaned.length === 0) {
        setError("En az bir ders satırı girin.");
        return;
      }
      const total = cleaned.reduce(
        (a, s) => a + s.correct + s.wrong + s.blank,
        0,
      );
      if (total <= 0) {
        setError("Ders satırlarında en az bir değer girin.");
        return;
      }
      body = {
        title: t,
        exam_date: examDate,
        section,
        subjects: cleaned,
        note: note.trim() || null,
      };
    }
    if (editRow) {
      update.mutate({ examId: editRow.id, body }, { onSuccess: () => onDone() });
    } else {
      setDupWarn(null);
      create.mutate(
        { body },
        {
          onSuccess: () => onDone(),
          onError: (err) => {
            if (err.status === 409 && err.detail?.code === "duplicate_exam") {
              setDupWarn(err.message);
            }
          },
        },
      );
    }
  }

  function submitForce() {
    // Aynı gövdeyi force ile yeniden gönder (koç kararı: ayrı deneme)
    const t = title.trim();
    const base = { title: t, exam_date: examDate, section, note: note.trim() || null, force: true };
    const body: ExamCreateBody =
      mode === "total"
        ? { ...base, total_correct: Number(correct) || 0, total_wrong: Number(wrong) || 0, total_blank: Number(blank) || 0 }
        : {
            ...base,
            subjects: subjects
              .map((s) => ({ name: s.name.trim(), correct: Number(s.correct) || 0, wrong: Number(s.wrong) || 0, blank: Number(s.blank) || 0 }))
              .filter((s) => s.name.length > 0),
          };
    setDupWarn(null);
    create.mutate({ body }, { onSuccess: () => onDone() });
  }

  return (
    <form onSubmit={submit} className="space-y-3 max-h-[70vh] overflow-y-auto pr-1">
      <div className="space-y-1">
        <Label htmlFor="ex-title">Deneme adı</Label>
        <Input
          id="ex-title"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder="örn. 3D Yayınları LGS Deneme 5"
          required
        />
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-1">
          <Label htmlFor="ex-date">Tarih</Label>
          <Input
            id="ex-date"
            type="date"
            value={examDate}
            onChange={(e) => setExamDate(e.target.value)}
            required
          />
        </div>
        <div className="space-y-1">
          <Label htmlFor="ex-section">Sınav türü</Label>
          <select
            id="ex-section"
            value={section}
            onChange={(e) => setSection(e.target.value as ExamSectionValue)}
            className={cn(
              "h-9 w-full rounded-md border border-input bg-background px-2 text-sm",
              "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
            )}
          >
            {sectionOptions.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Mod seçici */}
      <div className="inline-flex rounded-md border border-border p-0.5 text-xs">
        <button
          type="button"
          onClick={() => setMode("total")}
          className={cn(
            "px-3 py-1 rounded transition-colors",
            mode === "total"
              ? "bg-foreground text-background"
              : "text-muted-foreground hover:text-foreground",
          )}
        >
          Toplam
        </button>
        <button
          type="button"
          onClick={() => setMode("subjects")}
          className={cn(
            "px-3 py-1 rounded transition-colors",
            mode === "subjects"
              ? "bg-foreground text-background"
              : "text-muted-foreground hover:text-foreground",
          )}
        >
          Ders kırılımı
        </button>
      </div>

      {mode === "total" ? (
        <div className="grid grid-cols-3 gap-3">
          <div className="space-y-1">
            <Label htmlFor="ex-c" className="text-emerald-700">Doğru</Label>
            <Input
              id="ex-c"
              type="number"
              min={0}
              value={correct}
              onChange={(e) => setCorrect(e.target.value)}
              placeholder="0"
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="ex-w" className="text-rose-700">Yanlış</Label>
            <Input
              id="ex-w"
              type="number"
              min={0}
              value={wrong}
              onChange={(e) => setWrong(e.target.value)}
              placeholder="0"
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="ex-b">Boş</Label>
            <Input
              id="ex-b"
              type="number"
              min={0}
              value={blank}
              onChange={(e) => setBlank(e.target.value)}
              placeholder="0"
            />
          </div>
        </div>
      ) : (
        <div className="space-y-2">
          <div className="grid grid-cols-[1fr_3rem_3rem_3rem_1.75rem] gap-1.5 text-[10px] uppercase tracking-wide text-muted-foreground px-0.5">
            <span>Ders</span>
            <span className="text-center">D</span>
            <span className="text-center">Y</span>
            <span className="text-center">B</span>
            <span />
          </div>
          {subjects.map((s, i) => (
            <div
              key={i}
              className="grid grid-cols-[1fr_3rem_3rem_3rem_1.75rem] gap-1.5 items-center"
            >
              <Input
                value={s.name}
                onChange={(e) => updateSubject(i, { name: e.target.value })}
                placeholder="Matematik"
                className="h-8"
              />
              <Input
                type="number"
                min={0}
                value={s.correct || ""}
                onChange={(e) => updateSubject(i, { correct: Number(e.target.value) })}
                className="h-8 px-1 text-center"
              />
              <Input
                type="number"
                min={0}
                value={s.wrong || ""}
                onChange={(e) => updateSubject(i, { wrong: Number(e.target.value) })}
                className="h-8 px-1 text-center"
              />
              <Input
                type="number"
                min={0}
                value={s.blank || ""}
                onChange={(e) => updateSubject(i, { blank: Number(e.target.value) })}
                className="h-8 px-1 text-center"
              />
              <button
                type="button"
                onClick={() => removeSubjectRow(i)}
                disabled={subjects.length <= 1}
                className="text-muted-foreground hover:text-rose-600 disabled:opacity-30"
                aria-label="Ders satırını kaldır"
              >
                <X className="size-4" aria-hidden />
              </button>
            </div>
          ))}
          <Button type="button" variant="outline" size="sm" onClick={addSubjectRow}>
            <Plus className="size-4" aria-hidden />
            Ders ekle
          </Button>
        </div>
      )}

      <div className="space-y-1">
        <Label htmlFor="ex-note">Not (opsiyonel)</Label>
        <textarea
          id="ex-note"
          value={note}
          onChange={(e) => setNote(e.target.value)}
          maxLength={500}
          rows={2}
          placeholder="Deneme hakkında kısa not..."
          className="w-full px-3 py-2 border border-border rounded-md text-sm bg-background focus:outline-none focus:ring-2 focus:ring-ring/30 resize-y"
        />
      </div>

      <div className="rounded-md bg-muted px-3 py-2 text-sm flex items-center justify-between">
        <span className="text-muted-foreground">Hesaplanan net</span>
        <span className="text-lg font-semibold tabular-nums">
          {previewNet.toFixed(2)}
        </span>
      </div>

      {error ? (
        <p className="text-sm text-destructive" role="alert">
          {error}
        </p>
      ) : null}

      {dupWarn ? (
        <div
          role="alert"
          className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900"
        >
          <p>
            <b>Mükerrer olabilir:</b> {dupWarn} Aynı denemeyse kaydetme; listedeki
            kaydı düzenle. Gerçekten ayrı bir denemeyse yine de kaydedebilirsin.
          </p>
          <Button
            type="button"
            size="sm"
            variant="outline"
            className="mt-2"
            disabled={busy}
            onClick={submitForce}
          >
            Ayrı deneme olarak yine de kaydet
          </Button>
        </div>
      ) : null}

      <div className="flex items-center justify-end gap-2 pt-1">
        <Button type="button" variant="ghost" onClick={onDone} disabled={busy}>
          İptal
        </Button>
        <Button type="submit" disabled={busy}>
          {busy ? <Loader2 className="size-4 animate-spin" aria-hidden /> : null}
          {editRow ? "Güncelle" : "Kaydet"}
        </Button>
      </div>
    </form>
  );
}


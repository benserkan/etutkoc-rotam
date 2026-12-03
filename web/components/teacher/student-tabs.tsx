"use client";

import * as React from "react";
import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowUpCircle,
  BarChart3,
  BookX,
  CalendarRange,
  CheckCircle2,
  ChevronDown,
  ClipboardList,
  GraduationCap,
  HeartHandshake,
  LayoutDashboard,
  Gauge,
  History,
  Library,
  ListChecks,
  Loader2,
  type LucideIcon,
  MessageSquare,
  MoreHorizontal,
  PauseCircle,
  Pencil,
  Percent,
  PlayCircle,
  RefreshCw,
  Sparkles,
  Target,
  Users,
  Video,
} from "lucide-react";

import { teacherKeys } from "@/lib/api/teacher";
import { enterFocus, useFocusStudent } from "@/lib/hooks/use-focus-student";
import { useTeacherStudent } from "@/lib/hooks/use-teacher-queries";
import {
  useSetWeekAnchor,
  usePatchStudent,
  usePauseStudent,
  useResumeStudent,
} from "@/lib/hooks/use-teacher-mutations";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import type {
  GorevBreakdown,
  GraduateMode,
  StudentBriefProfile,
  StudentPatchBody,
  TeacherStudentDetailResponse,
  WarningItem,
  Track,
} from "@/lib/types/teacher";
import {
  GRADUATE_MODE_LABELS_TR,
  TRACK_LABELS_TR,
} from "@/lib/types/teacher";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { StudentAiCard } from "@/components/teacher/student-ai-card";
import { GradePeriodsCard } from "@/components/teacher/grade-periods-card";
import { StudentBooksPanel } from "@/components/teacher/student-books-panel";
import { StudentAnalyticsPanel } from "@/components/teacher/student-analytics-panel";
import { StudentExamsPanel } from "@/components/teacher/student-exams-panel";
import { StudentSessionsPanel } from "@/components/teacher/student-sessions-panel";
import { StudentSurveysPanel } from "@/components/teacher/student-surveys-panel";
import { StudentWrongsPanel } from "@/components/teacher/student-wrongs-panel";
import { StudentParentsPanel } from "@/components/teacher/student-parents-panel";
import { WaSendDialog } from "@/components/messaging/wa-send-dialog";
import { TopicPerformancePanel } from "@/components/shared/topic-performance-panel";
import { CurriculumPanel } from "@/components/teacher/curriculum-panel";
import { ProgramHistoryPanel } from "@/components/teacher/program-history-panel";
import { StudentDevHub } from "@/components/teacher/student-dev-hub";
import { StudentDevelopmentReportTab } from "@/components/teacher/student-development-report";
import { StudentWeeklyProgress } from "@/components/teacher/student-weekly-progress";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

type TabKey =
  | "summary"
  | "analytics"
  | "curriculum"
  | "history"
  | "topics"
  | "exams"
  | "program-exams"
  | "exams-report"
  | "exams-target"
  | "wrongs"
  | "sessions"
  | "surveys"
  | "books"
  | "parents"
  | "report"
  | "dev";

/**
 * Sekmeler GRUPLU (2026-09-08): koç "üst menü ve alt kısım sıkışık, amatörce"
 * dedi — on düz sekme yerine beş küçük kategori (Genel · Program · Akademik ·
 * Koçluk · Aile), her sekmede simge. "Gelişim" YENİ: başlıktaki dört renkli
 * düğme (Hedefler/Tekrar/DNA/Odak) buraya, kart + özet ölçü olarak taşındı.
 */
/** Görüşme modunda gizlenen sekmeler: koç notları / yapay zekâ içgörüsü, anket yorumları, veli bağları. */
const FOCUS_HIDDEN_TABS = new Set<string>(["sessions", "surveys", "parents"]);

const TAB_GROUPS: Array<{
  label: string | null;
  tabs: Array<{ key: TabKey; label: string; icon: LucideIcon }>;
}> = [
  {
    label: null,
    tabs: [
      { key: "summary", label: "Genel", icon: LayoutDashboard },
      // 2026-10-27: 360° rapor Denemeler'in alt sekmesiydi; program + deneme + aksiyon planını
      // birlikte anlattığı için öğrencinin bütününe ait → Genel'in yanında kendi sekmesi.
      { key: "report", label: "Dönem Raporu", icon: Gauge },
    ],
  },
  {
    label: "Program",
    tabs: [
      { key: "curriculum", label: "Müfredat", icon: ListChecks },
      { key: "books", label: "Kitaplar", icon: Library },
    ],
  },
  {
    label: "Akademik",
    tabs: [
      { key: "analytics", label: "Analitik", icon: BarChart3 },
      { key: "topics", label: "Konular", icon: Percent },
      { key: "exams", label: "Denemeler", icon: GraduationCap },
      { key: "wrongs", label: "Yanlışlar", icon: BookX },
    ],
  },
  {
    label: "Koçluk",
    tabs: [
      { key: "sessions", label: "Seanslar", icon: Video },
      { key: "surveys", label: "Anketler", icon: ClipboardList },
      { key: "dev", label: "Alışkanlıklar", icon: Sparkles },
    ],
  },
  { label: "Aile", tabs: [{ key: "parents", label: "Veliler", icon: HeartHandshake }] },
];

function isValidTab(v: string): v is TabKey {
  return (
    v === "summary" ||
    v === "analytics" ||
    v === "curriculum" ||
    v === "history" ||
    v === "topics" ||
    v === "exams" ||
    v === "exams-report" ||
    v === "exams-target" ||
    v === "program-exams" ||
    v === "wrongs" ||
    v === "sessions" ||
    v === "surveys" ||
    v === "books" ||
    v === "parents" ||
    v === "report" ||
    v === "dev"
  );
}

interface Props {
  studentId: number;
  initial: TeacherStudentDetailResponse;
  /** `?mola=1` ile gelindi (mola önerisi kartı) — molaya alma penceresi açık gelir. */
  openBreak?: boolean;
}

/**
 * Öğrenci detay paneli — Jinja `student_detail.html` parite.
 *
 * Header: ad + worst-warning nokta + zengin badge şeridi (track/curriculum/
 * exam/graduate/alan-eksik/academic year/active phase) + 7 quick-action.
 * Tab şeridi: Genel / Analitik / Kitaplar / Veliler.
 * Genel tab: 5 KPI + uyarı listesi + hızlı bilgi + Koçluk Takvimi (anchor edit).
 *
 * Hash-bazlı tab kontrol (#summary default). React 19 useSyncExternalStore ile
 * dış kaynak senkron.
 */
export function StudentTabs({ studentId, initial, openBreak = false }: Props) {
  const q = useTeacherStudent(studentId, initial);
  const data = q.data ?? initial;
  // "#program-exams" ayrı sekme DEĞİL (2026-10-20, kullanıcı: menüyü iki satıra itiyordu):
  // Denemeler sekmesi içinde "Branş denemeleri" görünümünü açar; bağlantılar bozulmasın diye
  // hash geçerli kalır, sekme şeridinde "Denemeler" seçili görünür.
  const rawActive = useHashTab();
  // "#exams-report" / "#exams-target" (2026-11-14): Denemeler → Rapor & Puan alt sekmesi
  // (hedefte hedef penceresi açık) — "Hedefi düzenle" gibi bağlantılar doğrudan yerine gitsin.
  // Görüşme modu: öğrenci ekranı görüyor → koça özel sekmeler ve kartlar gizlenir.
  const focus = useFocusStudent();
  const inFocus = focus?.id === studentId;
  const active: TabKey =
    rawActive === "program-exams" || rawActive === "exams-report" || rawActive === "exams-target"
      ? "exams"
      : inFocus && FOCUS_HIDDEN_TABS.has(rawActive)
        ? "summary"
        : rawActive;
  const qc = useQueryClient();
  // Sayfanın aşağısındaki bir bağlantıyla sekme değişince yeni içerik ekranın dışında kalmasın.
  const prevTab = React.useRef(rawActive);
  React.useEffect(() => {
    if (prevTab.current === rawActive) return;
    prevTab.current = rawActive;
    if (window.scrollY > 300) window.scrollTo({ top: 0, behavior: "smooth" });
  }, [rawActive]);

  function selectTab(key: TabKey) {
    if (typeof window !== "undefined") {
      const url = `${window.location.pathname}${window.location.search}#${key}`;
      window.history.replaceState(null, "", url);
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    }
  }

  function refreshAll() {
    qc.invalidateQueries({ queryKey: teacherKeys.student(studentId) });
    qc.invalidateQueries({ queryKey: teacherKeys.studentSummary(studentId) });
    qc.invalidateQueries({ queryKey: teacherKeys.studentWeek(studentId, "") });
  }

  const s = data.student;

  return (
    <div className="space-y-6">
      {/* === Header (v2, 2026-09-08) ===
          Koç: "üst menü sıkışık, amatörce". Eski: dokuz farklı renkli düğme +
          dar kimlik sütununda alt alta rozetler + kırpılmış ad ("Emir A…").
          Yeni: kimlik bloğu tam genişlik (baş harf avatarı · ad KIRPILMAZ ·
          durum yazıyla · tek satır rozetler) — sağda yalnız iki birincil
          eylem (Haftalık Program, WhatsApp) + "İşlemler" menüsü. Gelişim
          araçları "Gelişim" sekmesine taşındı. */}
      <header className="rounded-xl border border-border bg-card px-4 py-3 sm:px-5" data-student-header>
        {inFocus ? null : (
        <p className="text-[11px] uppercase tracking-wide text-muted-foreground">
          <Link href="/teacher/students" className="hover:underline">
            ← Öğrenciler
          </Link>
          {" · "}
          {s.is_active ? "Aktif" : "Pasif"}
        </p>
        )}
        <div className="mt-1.5 flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
          <div className="flex min-w-0 flex-1 items-start gap-3">
            <Avatar name={s.full_name} level={data.worst_warning_level} />
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <h1 className="break-words font-display text-2xl font-semibold leading-tight tracking-tight">
                  {s.full_name}
                </h1>
                {inFocus ? null : (
                <StatusPill
                  level={data.worst_warning_level}
                  onClick={() => selectTab("summary")}
                />
                )}
                {s.is_paused && !inFocus ? (
                  <span className="inline-flex items-center gap-1 rounded-full border border-amber-300 bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-800">
                    <PauseCircle className="size-3.5" aria-hidden /> Molada{s.pause_label && s.pause_label !== "Mola" ? ` · ${s.pause_label.toLocaleLowerCase("tr")}` : ""}
                  </span>
                ) : null}
              </div>
              <BadgeRow profile={s} activePhase={data.active_phase ?? null} />
            </div>
          </div>

          <QuickActions
            studentId={studentId}
            studentName={s.full_name}
            isGraduate={s.is_graduate}
            isPaused={s.is_paused ?? false}
            openBreak={openBreak && !(s.is_paused ?? false)}
            focusMode={inFocus}
            profile={s}
            onRefresh={refreshAll}
            isRefreshing={q.isFetching}
          />
        </div>
      </header>

      {/* === Tab şeridi — gruplu (Genel · Program · Akademik · Koçluk · Aile) === */}
      <div
        role="tablist"
        aria-label="Öğrenci paneli sekmeleri"
        className={cn(
          "flex flex-wrap items-end gap-x-1 gap-y-1.5 border-b border-border",
          // Görüşme modunda sekme sayısı az: menü sayfanın iki kenarına yayılır, sıkışmaz.
          inFocus && "justify-between",
        )}
        data-tab-groups
      >
        {(inFocus
          ? TAB_GROUPS.map((g) => ({ ...g, tabs: g.tabs.filter((t) => !FOCUS_HIDDEN_TABS.has(t.key)) })).filter((g) => g.tabs.length > 0)
          : TAB_GROUPS
        ).map((g, gi) => (
          <div
            key={gi}
            className={cn(
              // dar ekranda tek grup (Akademik: 4 sekme) 390px'i aşıyordu →
              // grup ekrandan geniş olamaz, sekmeleri alt satıra sarar
              "flex min-w-0 max-w-full shrink-0 flex-col",
              gi > 0 && "ml-1 border-l border-border pl-1",
            )}
            data-tab-group={g.label ?? "genel"}
          >
            <span className="px-2 text-[9.5px] font-semibold uppercase leading-none tracking-wider text-muted-foreground/70">
              {g.label ?? "\u00a0"}
            </span>
            <div className={cn("-mb-px flex flex-wrap items-center", inFocus ? "gap-0.5 sm:gap-2" : "gap-0.5")}>
              {g.tabs.map((t) => {
                const isActive = active === t.key;
                const Icon = t.icon;
                return (
                  <button
                    key={t.key}
                    type="button"
                    role="tab"
                    aria-selected={isActive}
                    aria-controls={`tab-panel-${t.key}`}
                    id={`tab-${t.key}`}
                    onClick={() => selectTab(t.key)}
                    className={cn(
                      "flex items-center gap-1.5 whitespace-nowrap border-b-2 py-1.5 transition-colors",
                      inFocus ? "px-1.5 text-[13px] sm:px-2.5 sm:text-[15px]" : "px-1.5 text-[13px]",
                      isActive
                        ? "border-foreground font-medium text-foreground"
                        : "border-transparent text-muted-foreground hover:text-foreground",
                    )}
                  >
                    <Icon className="size-3.5 shrink-0" aria-hidden />
                    {t.label}
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </div>

      {active === "report" ? (
        <div role="tabpanel" id="tab-panel-report" aria-labelledby="tab-report">
          <StudentDevelopmentReportTab studentId={studentId} />
        </div>
      ) : null}

      {active === "dev" ? (
        <div role="tabpanel" id="tab-panel-dev" aria-labelledby="tab-dev">
          <StudentDevHub studentId={studentId} />
        </div>
      ) : null}

      {active === "summary" ? (
        <div
          role="tabpanel"
          id="tab-panel-summary"
          aria-labelledby="tab-summary"
          className="space-y-10"
        >
          {/* 2026-10-20: haftalık ilerleme (manşet + gidişat + önlemler + 13 başlık + deneme).
              Eski üst özet şeridi kaldırıldı; uyarı ve ayar kartları en altta katlı. */}
          <StudentWeeklyProgress studentId={studentId} studentName={s.full_name} />

          <details hidden={inFocus} className="group rounded-2xl border border-border bg-card px-5 py-4">
            <summary className="flex min-h-[28px] cursor-pointer list-none items-center justify-between gap-3 text-[15px] font-bold">
              Diğer sinyaller ve öğrenci kartları
              <span className="text-xs font-normal text-muted-foreground group-open:hidden">
                uyarı özeti · görev/test dökümü · dönemler · yapay zekâ · talepler
              </span>
            </summary>
            <div className="mt-4 space-y-4">
          <StatusSummary studentId={studentId} data={data} />

          <GorevBreakdownCard
            today={data.gorev_today ?? null}
            week={data.gorev_week ?? null}
            poolMode={!!data.program_summary.pool}
          />

          {/* Sınıf dönemleri — sınır yanlışsa koç düzeltir (tek dönemde gizli) */}
          <GradePeriodsCard studentId={studentId} />

          {/* Yapay zekâ erişimi — öğrenci/veli AI harcamasını kişi bazında yönet */}
          <StudentAiCard studentId={studentId} />

          {/* Hafta Anchor'ı yalnız aktif (explicit) program YOKKEN anlamlı —
              fallback hizalama mekanizması. Aktif program varsa kart gizlenir
              ("yeni program oluştur" akışı anchor'ı geçersiz kılar). */}
          {!data.has_active_program ? (
            <AnchorEditCard
              studentId={studentId}
              weekAnchor={data.week_anchor ?? null}
              isManual={data.anchor_is_manual ?? false}
            />
          ) : null}

          <section className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
            <Card>
              <CardContent className="p-4">
                <p className="font-medium">Talepler</p>
                <p className="text-xs text-muted-foreground mt-1">
                  {data.pending_request_count > 0
                    ? `${data.pending_request_count} bekleyen talep var.`
                    : "Bekleyen talep yok."}
                </p>
                <Link
                  href={`/teacher/requests?student_id=${studentId}`}
                  className="mt-2 inline-block text-xs underline-offset-4 hover:underline text-foreground"
                >
                  Tüm taleplere git →
                </Link>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="p-4">
                <p className="font-medium">Haftalık plan</p>
                <p className="text-xs text-muted-foreground mt-1">
                  7 günlük programı düzenle, görev ekle, ders bazlı görünümü
                  incele.
                </p>
                <Link
                  href={`/teacher/students/${studentId}/week`}
                  className="mt-2 inline-block text-xs underline-offset-4 hover:underline text-foreground"
                >
                  Haftalık plana git →
                </Link>
              </CardContent>
            </Card>
          </section>
            </div>
          </details>
        </div>
      ) : null}

      {active === "analytics" ? (
        <div
          role="tabpanel"
          id="tab-panel-analytics"
          aria-labelledby="tab-analytics"
        >
          <StudentAnalyticsPanel studentId={studentId} />
        </div>
      ) : null}

      {active === "history" ? (
        <div role="tabpanel" id="tab-panel-history" aria-labelledby="tab-history">
          <ProgramHistoryPanel studentId={studentId} />
        </div>
      ) : null}

      {active === "curriculum" ? (
        <div role="tabpanel" id="tab-panel-curriculum" aria-labelledby="tab-curriculum">
          <CurriculumPanel studentId={studentId} />
        </div>
      ) : null}

      {active === "topics" ? (
        <div role="tabpanel" id="tab-panel-topics" aria-labelledby="tab-topics">
          <TopicPerformancePanel source="teacher" studentId={studentId} />
        </div>
      ) : null}

      {active === "exams" ? (
        <div role="tabpanel" id="tab-panel-exams" aria-labelledby="tab-exams">
          <StudentExamsPanel
            key={rawActive}
            focus={rawActive === "exams-target" ? "target" : rawActive === "exams-report" ? "report" : null}
            studentId={studentId}
            studentName={s.full_name}
            branchView={rawActive === "program-exams"}
            onBranchView={(open) => selectTab(open ? "program-exams" : "exams")}
          />
        </div>
      ) : null}

      {active === "wrongs" ? (
        <div role="tabpanel" id="tab-panel-wrongs" aria-labelledby="tab-wrongs">
          <StudentWrongsPanel studentId={studentId} />
        </div>
      ) : null}

      {active === "sessions" ? (
        <div role="tabpanel" id="tab-panel-sessions" aria-labelledby="tab-sessions">
          <StudentSessionsPanel studentId={studentId} />
        </div>
      ) : null}

      {active === "surveys" ? (
        <div role="tabpanel" id="tab-panel-surveys" aria-labelledby="tab-surveys">
          <StudentSurveysPanel studentId={studentId} />
        </div>
      ) : null}

      {active === "books" ? (
        <div role="tabpanel" id="tab-panel-books" aria-labelledby="tab-books">
          <StudentBooksPanel studentId={studentId} />
        </div>
      ) : null}

      {active === "parents" ? (
        <div role="tabpanel" id="tab-panel-parents" aria-labelledby="tab-parents">
          <StudentParentsPanel studentId={studentId} />
        </div>
      ) : null}
    </div>
  );
}

// =============================================================================
// Header parçaları
// =============================================================================

type WarnLevel = "green" | "amber" | "red";

const LEVEL_TEXT: Record<WarnLevel, string> = {
  red: "Kritik uyarı",
  amber: "Dikkat gerekiyor",
  green: "Yolunda",
};

/** Durum: renkli nokta + YAZI (eski: yalnız nokta — "turuncu nokta ne?"). Tıkla → Genel'deki Durum Özeti. */
function StatusPill({ level, onClick }: { level: WarnLevel; onClick: () => void }) {
  const cls: Record<WarnLevel, string> = {
    red: "border-rose-300 bg-rose-50 text-rose-800",
    amber: "border-amber-300 bg-amber-50 text-amber-800",
    green: "border-emerald-300 bg-emerald-50 text-emerald-800",
  };
  const dot: Record<WarnLevel, string> = {
    red: "bg-rose-500",
    amber: "bg-amber-500",
    green: "bg-emerald-500",
  };
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium transition hover:brightness-95",
        cls[level],
      )}
      title="Durum özetine git"
      data-status-pill={level}
    >
      <span className={cn("size-2 rounded-full", dot[level])} aria-hidden />
      {LEVEL_TEXT[level]}
    </button>
  );
}

/** Baş harf avatarı — durum rengiyle halka (ad kırpılmaz, avatar tanınırlık verir). */
function Avatar({ name, level }: { name: string; level: WarnLevel }) {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  const initials = (parts[0]?.[0] ?? "") + (parts.length > 1 ? parts[parts.length - 1][0] ?? "" : "");
  const ring: Record<WarnLevel, string> = {
    red: "ring-rose-400",
    amber: "ring-amber-400",
    green: "ring-emerald-400",
  };
  return (
    <span
      className={cn(
        "flex size-12 shrink-0 select-none items-center justify-center rounded-full bg-muted text-base font-semibold text-foreground ring-2 ring-offset-2 ring-offset-card",
        ring[level],
      )}
      aria-hidden
    >
      {initials.toLocaleUpperCase("tr")}
    </span>
  );
}

function BadgeRow({
  profile,
  activePhase,
}: {
  profile: TeacherStudentDetailResponse["student"];
  activePhase: TeacherStudentDetailResponse["active_phase"];
}) {
  const phaseTone: Record<string, string> = {
    winter_break: "border-sky-200 bg-sky-50 text-sky-700",
    summer_camp: "border-amber-200 bg-amber-50 text-amber-800",
    exam_prep: "border-rose-200 bg-rose-50 text-rose-700",
    regular: "border-border bg-muted text-muted-foreground",
  };
  const curriculumTone: Record<string, string> = {
    lgs: "border-sky-200 bg-sky-50 text-sky-700",
    klasik_lise: "border-amber-200 bg-amber-50 text-amber-800",
    maarif_lise: "border-emerald-200 bg-emerald-50 text-emerald-700",
  };
  return (
    <div className="text-sm text-muted-foreground mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1.5">
      <span className="font-mono text-xs">{profile.email}</span>
      {profile.display_grade_label ? (
        <>
          <span className="text-muted-foreground/40">·</span>
          <span>{profile.display_grade_label}</span>
        </>
      ) : null}
      {profile.class_group ? (
        <span className="rounded bg-slate-700 px-1.5 py-0.5 text-[11px] font-medium text-white">
          Şube {profile.class_group}
        </span>
      ) : null}

      {profile.track_label ? (
        <Pill tone="indigo">{profile.track_label}</Pill>
      ) : null}

      {profile.curriculum_label && profile.curriculum_model ? (
        <span
          className={cn(
            "inline-flex items-center text-[10px] px-1.5 py-0.5 rounded border",
            curriculumTone[profile.curriculum_model] ??
              "border-border bg-muted text-muted-foreground",
          )}
        >
          {profile.curriculum_label}
        </span>
      ) : null}

      {profile.exam_target ? (
        <Pill tone="violet">
          <Target className="size-3" aria-hidden />
          {profile.exam_target}
        </Pill>
      ) : null}

      {profile.is_graduate && profile.graduate_mode ? (
        <Pill tone="rose">
          {profile.graduate_mode === "full_time" ? "Tam-zamanlı" : "Dershane"}
        </Pill>
      ) : null}

      {profile.track_required && profile.track_missing ? (
        <Pill tone="amber">
          <AlertTriangle className="size-3" aria-hidden />
          Alan eksik
        </Pill>
      ) : null}

      {profile.academic_year_name ? (
        <>
          <span className="text-muted-foreground/40">·</span>
          <span>
            {profile.academic_year_name}
            {profile.exam_date ? (
              <>
                {" "}
                <span className="text-muted-foreground/70">
                  ({profile.exam_label}: {formatTRDate(profile.exam_date)})
                </span>
              </>
            ) : null}
          </span>
        </>
      ) : null}

      {activePhase && activePhase.kind !== "regular" ? (
        <span
          className={cn(
            "inline-flex items-center text-[10px] px-1.5 py-0.5 rounded border",
            phaseTone[activePhase.kind] ?? phaseTone.regular,
          )}
          title={`${activePhase.name}: ${formatTRDate(activePhase.start_date)} – ${formatTRDate(activePhase.end_date)}`}
        >
          {activePhase.kind_badge} · {activePhase.name}
        </span>
      ) : null}
    </div>
  );
}

type PillTone = "indigo" | "violet" | "rose" | "amber" | "emerald" | "muted";

function Pill({
  tone,
  children,
}: {
  tone: PillTone;
  children: React.ReactNode;
}) {
  const toneClass: Record<PillTone, string> = {
    indigo: "border-indigo-200 bg-indigo-50 text-indigo-700",
    violet: "border-violet-200 bg-violet-50 text-violet-700",
    rose: "border-rose-200 bg-rose-50 text-rose-700",
    amber: "border-amber-200 bg-amber-50 text-amber-800",
    emerald: "border-emerald-200 bg-emerald-50 text-emerald-700",
    muted: "border-border bg-muted text-muted-foreground",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 rounded border",
        toneClass[tone],
      )}
    >
      {children}
    </span>
  );
}

function QuickActions({
  studentId,
  studentName,
  isGraduate,
  isPaused,
  openBreak = false,
  focusMode = false,
  profile,
  onRefresh,
  isRefreshing,
}: {
  studentId: number;
  studentName: string;
  isGraduate: boolean;
  isPaused: boolean;
  openBreak?: boolean;
  focusMode?: boolean;
  profile: StudentBriefProfile;
  onRefresh: () => void;
  isRefreshing: boolean;
}) {
  const [waOpen, setWaOpen] = React.useState(false);
  const [editOpen, setEditOpen] = React.useState(false);
  const [breakOpen, setBreakOpen] = React.useState(openBreak);
  const [breakReason, setBreakReason] = React.useState("break");
  const pauseMut = usePauseStudent(studentId);
  const resumeMut = useResumeStudent(studentId);
  const busy = pauseMut.isPending || resumeMut.isPending;

  function togglePause() {
    if (isPaused) {
      resumeMut.mutate();
      return;
    }
    setBreakOpen(true);
  }

  return (
    <div className="flex shrink-0 flex-wrap items-center gap-2" data-quick-actions>
      <Dialog open={breakOpen} onOpenChange={setBreakOpen}>
        <DialogContent className="max-w-md" data-section="student:break-dialog">
          <DialogHeader>
            <DialogTitle>{studentName} molaya alınsın mı?</DialogTitle>
          </DialogHeader>
          <div className="space-y-3 text-sm">
            <p className="text-muted-foreground">
              Mola, koçluğu sonlandırmak değildir: hesap açık kalır, hiçbir veri silinmez, öğrenci paketindeki
              yerini korur. Yalnız koçluk uyarıları ve veli bildirimleri durur; bugüne kadar yapılmamış
              görevlerin rezervi serbest kalır.
            </p>
            <fieldset className="space-y-1.5">
              <legend className="mb-1 text-xs font-medium text-muted-foreground">Gerekçe</legend>
              {[
                ["break", "Koçluğa ara verdi", "şu an destek almıyor, ileride dönebilir"],
                ["not_started", "Henüz başlamadı", "kaydı var, çalışmaya sonra başlanacak"],
                ["summer_break", "Yaz molası", "tatil dönemi"],
                ["other_break", "Diğer", ""],
              ].map(([v, l, h]) => (
                <label key={v} className={cn("flex cursor-pointer items-start gap-2 rounded-md border p-2",
                  breakReason === v ? "border-amber-500 bg-amber-500/10" : "border-border")}>
                  <input type="radio" name="break-reason" className="mt-1" value={v}
                    checked={breakReason === v} onChange={() => setBreakReason(v)} />
                  <span>
                    <span className="font-medium">{l}</span>
                    {h ? <span className="block text-xs text-muted-foreground">{h}</span> : null}
                  </span>
                </label>
              ))}
            </fieldset>
            <p className="text-xs text-muted-foreground">
              Öğrenciye program yayınladığında ya da havuz dönemi açtığında mola kendiliğinden biter.
              İstediğin an İşlemler → “Takibe devam” ile de bitirebilirsin.
            </p>
          </div>
          <DialogFooter>
            <button type="button" className="rounded-md border px-3 py-2 text-sm" onClick={() => setBreakOpen(false)}>
              Vazgeç
            </button>
            <button type="button" disabled={busy}
              className="rounded-md bg-amber-700 px-3 py-2 text-sm font-medium text-white hover:bg-amber-800 disabled:opacity-60"
              onClick={() => pauseMut.mutate(breakReason, { onSuccess: () => setBreakOpen(false) })}>
              Molaya al
            </button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      <Link
        href={`/teacher/students/${studentId}/${profile.program_mode === "havuz" ? "pool" : "week"}`}
        className="inline-flex items-center gap-1.5 rounded-md bg-foreground px-3 py-2 text-sm font-medium text-background transition hover:bg-foreground/90"
      >
        <CalendarRange className="size-4" aria-hidden />
        {profile.program_mode === "havuz" ? "Haftalık Havuz" : "Haftalık Program"}
      </Link>
      {/* Program geçmişi sekme şeridinde DEĞİL (2026-10-22, kullanıcı: menüyü iki satıra itiyordu);
          #history hash'i geçerli, panel aynı sayfada açılır. */}
      <a
        href="#history"
        title="Önceki gün gün haftalar ve havuz dönemleri (salt okunur)"
        className="inline-flex items-center gap-1.5 rounded-md border border-border bg-card px-3 py-2 text-sm text-foreground transition hover:bg-muted"
        data-testid="student-program-history-link"
      >
        <History className="size-4" aria-hidden />
        Program geçmişi
      </a>
      {focusMode ? null : (
        <>
      <button
        type="button"
        onClick={() => enterFocus({ id: studentId, name: studentName })}
        title="Öğrenciyle birlikte bakarken: menü, öğrenci listesi ve koça özel uyarılar gizlenir"
        className="inline-flex items-center gap-1.5 rounded-md border border-cyan-700 px-3 py-2 text-sm font-medium text-cyan-800 transition hover:bg-cyan-700 hover:text-white"
        data-testid="enter-focus"
      >
        <Users className="size-4" aria-hidden />
        Görüşme modu
      </button>
      <button
        type="button"
        onClick={() => setWaOpen(true)}
        title="Öğrenciye WhatsApp gönder"
        className="inline-flex items-center gap-1.5 rounded-md border border-emerald-300 bg-emerald-50 px-3 py-2 text-sm text-emerald-800 transition hover:bg-emerald-100"
      >
        <MessageSquare className="size-4" aria-hidden />
        WhatsApp
      </button>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <button
            type="button"
            className="inline-flex items-center gap-1.5 rounded-md border border-border bg-card px-3 py-2 text-sm transition hover:bg-muted data-[state=open]:bg-muted"
            data-actions-menu
          >
            <MoreHorizontal className="size-4" aria-hidden />
            İşlemler
            <ChevronDown className="size-3.5 text-muted-foreground" aria-hidden />
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-64">
          <DropdownMenuLabel>Öğrenci</DropdownMenuLabel>
          <DropdownMenuItem onSelect={() => setEditOpen(true)}>
            <Pencil aria-hidden />
            <span className="flex flex-col">
              <span>Profili düzenle</span>
              <span className="text-[11px] text-muted-foreground">ad · e-posta · sınıf · alan</span>
            </span>
          </DropdownMenuItem>
          <DropdownMenuItem asChild>
            <Link href={`/teacher/students/${studentId}/promote`}>
              <ArrowUpCircle aria-hidden />
              <span className="flex flex-col">
                <span>{isGraduate ? "Yeni yıl" : "Sınıf yükselt"}</span>
                <span className="text-[11px] text-muted-foreground">
                  {isGraduate
                    ? "akademik yıl, alan ve çalışma şekli"
                    : "yıl başında bir sonraki sınıfa taşı"}
                </span>
              </span>
            </Link>
          </DropdownMenuItem>
          <DropdownMenuItem asChild>
            <Link href={`/teacher/students/${studentId}/pool`}>
              <CalendarRange aria-hidden />
              <span className="flex flex-col">
                <span>
                  {profile.program_mode === "havuz" ? "Program modu: havuz" : "Haftalık havuz modu"}
                </span>
                <span className="text-[11px] text-muted-foreground">
                  {profile.program_mode === "havuz"
                    ? "dershane modu açık · gün gün programa dönmek buradan"
                    : "dershane öğrencisi için: haftanın görevleri tek havuzda"}
                </span>
              </span>
            </Link>
          </DropdownMenuItem>
          <DropdownMenuItem onSelect={togglePause} disabled={busy}>
            {isPaused ? <PlayCircle aria-hidden /> : <PauseCircle aria-hidden />}
            <span className="flex flex-col">
              <span>{isPaused ? "Takibe devam" : "Molaya al"}</span>
              <span className="text-[11px] text-muted-foreground">
                {isPaused
                  ? "molayı bitir, koçluk takibi sürsün"
                  : "şu an koçluk almıyor ama dönebilir · veriler silinmez"}
              </span>
            </span>
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuLabel>Veri</DropdownMenuLabel>
          <DropdownMenuItem onSelect={onRefresh} disabled={isRefreshing}>
            {isRefreshing ? (
              <Loader2 className="animate-spin" aria-hidden />
            ) : (
              <RefreshCw aria-hidden />
            )}
            Yenile
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
        </>
      )}

      <EditStudentProfileDialog
        open={editOpen}
        onClose={() => setEditOpen(false)}
        studentId={studentId}
        profile={profile}
      />
      <WaSendDialog
        open={waOpen}
        onOpenChange={setWaOpen}
        targetUserId={studentId}
        targetNameFallback={studentName}
        title={`${studentName} (Öğrenci) — WhatsApp Mesajı`}
        defaultCategory="ogrenci"
      />
    </div>
  );
}

// =============================================================================
// Durum Özeti — bir bakışta program durumu + linkli uyarılar (kanıt sayfaları)
// =============================================================================

// Açık-zemin ton sınıfları (koyu temada da okunur — explicit, purge-safe)
const SUMMARY_TONE: Record<string, { card: string; title: string; text: string; icon: string }> = {
  red: { card: "border-rose-300 bg-rose-50 hover:bg-rose-100", title: "text-rose-900", text: "text-rose-800", icon: "text-rose-600" },
  amber: { card: "border-amber-300 bg-amber-50 hover:bg-amber-100", title: "text-amber-900", text: "text-amber-800", icon: "text-amber-600" },
  green: { card: "border-emerald-300 bg-emerald-50 hover:bg-emerald-100", title: "text-emerald-900", text: "text-emerald-800", icon: "text-emerald-600" },
};

interface SummaryRow {
  tone: "red" | "amber" | "green";
  title: string;
  detail: string;
  link: string;
  linkLabel: string;
  good?: boolean;
  evidence?: { label: string; value: string }[];
}

function StatusSummary({
  studentId,
  data,
}: {
  studentId: number;
  data: TeacherStudentDetailResponse;
}) {
  const ps = data.program_summary;
  const base = `/teacher/students/${studentId}`;
  // GÖREV-BAZLI (etkinlik/"Diğer" dahil) — "X/Y görev" tamamlanan/toplam görev.
  const todayTotal = ps.today_tasks_total ?? 0;
  const todayDone = ps.today_tasks_done ?? 0;
  const weekTotal = ps.week_tasks_total ?? 0;
  const weekDone = ps.week_tasks_done ?? 0;
  const todayPct = todayTotal > 0 ? Math.round((ps.today_task_pct ?? 0) * 100) : null;
  const weekPct = weekTotal > 0 ? Math.round((ps.week_task_pct ?? 0) * 100) : null;
  const consistency = Math.round((ps.consistency_7d ?? 0) * 100);
  const hitRate = Math.round((ps.hit_rate_7d ?? 0) * 100);
  // Havuz öğrencisi: görev = kaba alınan kalem (yapılmayan kap gece silinir) → görev sayıları
  // hep %100'e yapışır; dönem birimi ve havuz günü katılımı gösterilir.
  const pool = ps.pool ?? null;
  const items = data.warning_items ?? [];
  const lvl = data.worst_warning_level;
  const paused = data.student.is_paused ?? false;

  // İyi giden (başarı) sinyalleri — program_summary'den türetilir, linkli.
  const positives: SummaryRow[] = [];
  if (todayTotal > 0 && todayDone >= todayTotal) {
    positives.push({ tone: "green", title: "Bugünkü programı tamamladı",
      detail: `${todayDone}/${todayTotal} görev bitti`,
      link: `${base}/day`, linkLabel: "Günü gör", good: true });
  } else if (todayTotal > 0 && (todayPct ?? 0) >= 50) {
    positives.push({ tone: "green", title: "Bugün iyi gidiyor",
      detail: `${todayDone}/${todayTotal} görev (%${todayPct})`,
      link: `${base}/day`, linkLabel: "Günü gör", good: true });
  }
  // İyi gidenler artık bayrak motorundan (tek kaynak: student_flags G katmanı).
  for (const g of data.good_items ?? []) {
    positives.push({ tone: "green", title: g.title, detail: g.detail, link: g.link,
      linkLabel: g.link_label, good: true, evidence: g.evidence ?? [] });
  }
  void hitRate;

  const toRow = (w: WarningItem): SummaryRow => ({
    tone: (w.level === "red" ? "red" : w.level === "amber" ? "amber" : "green"),
    title: w.title, detail: w.detail, link: w.link, linkLabel: w.link_label,
    evidence: w.evidence ?? [],
  });
  // En çok 3 ana kart; fazlası + motorun ek sinyalleri açılır bölümde.
  const warnings: SummaryRow[] = items.slice(0, 3).map(toRow);
  const extras: SummaryRow[] = [...items.slice(3), ...(data.extra_items ?? [])].map(toRow);

  const verdict = {
    red: { cls: "border-rose-300 bg-rose-50 text-rose-900", title: "Acil müdahale gerekiyor" },
    amber: { cls: "border-amber-300 bg-amber-50 text-amber-900", title: "Dikkat gerekiyor" },
    green: { cls: "border-emerald-300 bg-emerald-50 text-emerald-900", title: "Program yolunda" },
  }[lvl] ?? { cls: "border-slate-300 bg-slate-50 text-slate-900", title: "Durum" };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Durum Özeti</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {paused ? (
          <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-amber-900">
            <p className="font-semibold flex items-center gap-1.5">
              <PauseCircle className="size-4" aria-hidden /> Molada
              {data.student.pause_label && data.student.pause_label !== "Mola" ? ` · ${data.student.pause_label.toLocaleLowerCase("tr")}` : ""} — takip duraklatıldı
            </p>
            <p className="mt-0.5 text-sm opacity-90">
              Koçluk uyarıları ve veli bildirimleri bu öğrenci için durduruldu.
              Program yayınladığında ya da havuz dönemi açtığında mola kendiliğinden biter;
              İşlemler → <strong>“Takibe devam”</strong> ile de bitirebilirsin.
            </p>
          </div>
        ) : (
          <div className={cn("rounded-lg border p-3", verdict.cls)}>
            <p className="font-semibold" data-testid="status-headline">
              {data.headline || verdict.title}
            </p>
            <p className="mt-0.5 text-sm opacity-90">
              {pool ? (
                <span data-testid="status-pool-line">
                  {pool.is_open ? `Bu dönem (${pool.day_no}. gün)` : "Son dönem"}{" "}
                  <strong>%{pool.pct}</strong> · {pool.done_units}/{pool.total_units} birim ·{" "}
                  son 7 günde <strong>{pool.active_days_7}/{pool.pool_days_7}</strong> havuz gününde işaret
                  {pool.idle_streak >= 2 ? (
                    <> · <strong>{pool.idle_streak} gündür dokunmadı</strong></>
                  ) : null}
                </span>
              ) : (
                <>
                  {todayTotal > 0 ? (
                    <>
                      Bugün <strong>{todayDone}/{todayTotal}</strong> görev
                      {todayPct != null ? ` (%${todayPct})` : ""}
                    </>
                  ) : (
                    <>Bugün programı yok</>
                  )}{" "}·{" "}
                  Son 7 gün <strong>{weekDone}/{weekTotal}</strong> görev
                  {weekPct != null ? ` (%${weekPct})` : ""} ·{" "}
                  Tutarlılık %{consistency}
                </>
              )}
            </p>
            {pool ? (
              <dl className="mt-2 grid grid-cols-1 gap-x-3 gap-y-0.5 text-xs opacity-90 sm:grid-cols-[auto_1fr]">
                <dt className="font-semibold">Dönem yüzdesi</dt>
                <dd>
                  Havuza yazılan birimin (test; etkinlik 1 birim) kaçı yapıldı — öğrenci kaydı ve seans
                  işareti birlikte. Havuzda görev yalnız kaba alınınca oluştuğu için görev sayısı kullanılmaz.
                </dd>
                <dt className="font-semibold">Havuz günü</dt>
                <dd>
                  Dönem içindeki her gün havuz günüdür; en az bir işaret atılan gün sayılır. Henüz
                  işaret atılmamış bugün paydaya girmez.
                </dd>
              </dl>
            ) : (
              <dl className="mt-2 grid grid-cols-1 gap-x-3 gap-y-0.5 text-xs opacity-90 sm:grid-cols-[auto_1fr]">
                <dt className="font-semibold">Son 7 gün görev</dt>
                <dd>
                  Son 7 günde verilen görevlerin kaçı tamamlandı. Bugünün henüz
                  yapılmamış görevleri sayılmaz (gün sürüyor).
                </dd>
                <dt className="font-semibold">Tutarlılık</dt>
                <dd>
                  Son 7 günde görev verilen günlerin kaçında en az bir görev
                  tamamlandı. Programsız günler ve henüz tik atılmamış bugün sayılmaz.
                </dd>
              </dl>
            )}
          </div>
        )}

        {!paused && warnings.length > 0 ? (
          <div>
            <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              Dikkat gerektirenler
            </p>
            <div className="grid gap-2 sm:grid-cols-2">
              {warnings.map((w, i) => <SummaryCard key={`w-${i}`} row={w} />)}
            </div>
          </div>
        ) : null}

        {!paused && extras.length > 0 ? (
          <details className="rounded-lg border border-border px-3 py-2" data-testid="status-extras">
            <summary className="cursor-pointer text-sm font-medium">
              Ek sinyaller ({extras.length}) — ana kartlara bağlı belirtiler ve bilgiler
            </summary>
            <div className="mt-2 grid gap-2 sm:grid-cols-2">
              {extras.map((w, i) => <SummaryCard key={`x-${i}`} row={w} />)}
            </div>
          </details>
        ) : null}

        {!paused && positives.length > 0 ? (
          <div>
            <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              İyi giden
            </p>
            <div className="grid gap-2 sm:grid-cols-2">
              {positives.map((p, i) => <SummaryCard key={`p-${i}`} row={p} />)}
            </div>
          </div>
        ) : null}

        {!paused && warnings.length === 0 && positives.length === 0 ? (
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm text-slate-700">
            Henüz yeterli veri yok — program oluşturuldukça durum burada özetlenir.{" "}
            <Link href={`${base}/week`} className="font-medium underline underline-offset-4">
              Haftalık planı aç →
            </Link>
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}

function SummaryCard({ row }: { row: SummaryRow }) {
  const t = SUMMARY_TONE[row.tone] ?? SUMMARY_TONE.amber;
  const Icon = row.good ? CheckCircle2 : AlertTriangle;
  return (
    <Link href={row.link} className={cn("block rounded-lg border p-3 transition", t.card)}>
      <div className="flex items-start gap-2">
        <Icon className={cn("mt-0.5 size-4 shrink-0", t.icon)} aria-hidden />
        <div className="min-w-0">
          <p className={cn("text-sm font-semibold", t.title)}>{row.title}</p>
          <p className={cn("mt-0.5 text-xs", t.text)}>{row.detail}</p>
          {row.evidence && row.evidence.length > 0 ? (
            <dl className={cn("mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-[11px]", t.text)}>
              {row.evidence.map((e) => (
                <React.Fragment key={e.label}>
                  <dt className="font-medium">{e.label}</dt>
                  <dd className="break-words">{e.value}</dd>
                </React.Fragment>
              ))}
            </dl>
          ) : null}
          <p className={cn("mt-1.5 text-xs font-medium", t.title)}>{row.linkLabel} →</p>
        </div>
      </div>
    </Link>
  );
}

// =============================================================================
// Görev / Test / Deneme dağılımı — gorev_stats çekirdeğinden
// Görev birincil (manşet); test (soru bankası) ile deneme AYRI; etkinlik ayrı.
// =============================================================================

function GorevBreakdownCard({
  today,
  week,
  poolMode = false,
}: {
  today: GorevBreakdown | null;
  week: GorevBreakdown | null;
  poolMode?: boolean;
}) {
  const [scope, setScope] = React.useState<"today" | "week">("today");
  const g = scope === "today" ? today : week;
  if (!g) return null;

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between gap-2 space-y-0">
        <CardTitle className="text-base">Görev / Test / Deneme</CardTitle>
        <div className="inline-flex rounded-md border border-border overflow-hidden text-xs">
          <button
            type="button"
            onClick={() => setScope("today")}
            className={cn(
              "px-2.5 py-1",
              scope === "today"
                ? "bg-[#117A86] text-white"
                : "bg-background text-muted-foreground hover:bg-muted",
            )}
          >
            Bugün
          </button>
          <button
            type="button"
            onClick={() => setScope("week")}
            className={cn(
              "px-2.5 py-1 border-l border-border",
              scope === "week"
                ? "bg-[#117A86] text-white"
                : "bg-background text-muted-foreground hover:bg-muted",
            )}
          >
            Son 7 gün
          </button>
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        {poolMode ? (
          <p className="rounded-md border border-cyan-200 bg-cyan-50 px-3 py-2 text-xs text-cyan-900" data-testid="gorev-pool-note">
            Havuz öğrencisi: burada yalnız kaba alınan görevler sayılır, yapılmayan kap gece havuza döner.
            Tamamlama için Durum Özeti&apos;ndeki dönem yüzdesine bak.
          </p>
        ) : null}
        {/* Manşet — GÖREV (etkinlik dahil) */}
        <div className="rounded-lg border border-border bg-muted/30 p-3">
          <p className="text-sm">
            <strong className="tabular-nums">
              {g.gorev_done}/{g.gorev_total}
            </strong>{" "}
            görev tamamlandı{" "}
            <span className="text-muted-foreground">(%{g.gorev_pct})</span>
          </p>
          <p className="mt-1 text-xs text-muted-foreground">
            <strong className="text-foreground tabular-nums">
              {g.test_completed}/{g.test_planned}
            </strong>{" "}
            test çözüldü
            {g.deneme_count > 0 && (
              <>
                {" · "}
                <strong className="text-foreground tabular-nums">
                  {g.deneme_done}/{g.deneme_count}
                </strong>{" "}
                deneme
              </>
            )}
            {g.etkinlik_count > 0 && (
              <>
                {" · "}
                <strong className="text-foreground tabular-nums">
                  {g.etkinlik_done}/{g.etkinlik_count}
                </strong>{" "}
                etkinlik
              </>
            )}
          </p>
        </div>

        {/* Ders bazında TEST görevleri */}
        {g.subjects.length > 0 && (
          <div>
            <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              Ders bazında (test görevleri)
            </p>
            <ul className="space-y-1">
              {g.subjects.map((s) => (
                <li
                  key={s.subject_name}
                  className="flex items-center justify-between gap-2 text-sm"
                >
                  <span className="truncate">{s.subject_name}</span>
                  <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
                    <strong
                      className={cn(
                        s.pct >= 70
                          ? "text-emerald-700"
                          : s.pct >= 40
                            ? "text-amber-700"
                            : "text-rose-700",
                      )}
                    >
                      {s.gorev_done}/{s.gorev_total} görev
                    </strong>{" "}
                    · {s.test_completed}/{s.test_planned} test
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Denemeler — AYRI başlık (testlerle karışmaz) */}
        {g.denemeler.length > 0 && (
          <div>
            <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              Denemeler
            </p>
            <ul className="space-y-1">
              {g.denemeler.map((d, i) => (
                <li
                  key={`${d.title}-${i}`}
                  className="flex items-center justify-between gap-2 text-sm"
                >
                  <span className="truncate">
                    {d.done ? "✓ " : ""}
                    {d.title}
                    {d.subject ? (
                      <span className="text-muted-foreground"> · {d.subject}</span>
                    ) : null}
                  </span>
                  <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
                    {d.completed}/{d.planned}{" "}
                    {d.category === "tam_deneme" ? "soru" : "deneme"}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {g.gorev_total === 0 && (
          <p className="text-sm text-muted-foreground italic">
            {scope === "today"
              ? "Bugün için planlanmış görev yok."
              : "Son 7 günde planlanmış görev yok."}
          </p>
        )}
      </CardContent>
    </Card>
  );
}

// =============================================================================
// Koçluk Takvimi — Anchor edit kartı
// =============================================================================

function AnchorEditCard({
  studentId,
  weekAnchor,
  isManual,
}: {
  studentId: number;
  weekAnchor: string | null;
  isManual: boolean;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base inline-flex items-center gap-2">
          <CalendarRange className="size-4 text-muted-foreground" aria-hidden />
          Koçluk Takvimi — Hafta Anchor&apos;ı
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="text-xs text-muted-foreground leading-relaxed">
          Öğrencinin 7 günlük programı bu tarihten itibaren her hafta tekrar
          başlar. Koçluk gününüz değiştiyse buradan güncelleyin — haftalık
          görünüm bir sonraki açılışta otomatik yeni güne hizalanır.
        </p>
        {weekAnchor ? (
          <p className="text-sm">
            <span className="text-muted-foreground">Mevcut:</span>{" "}
            <b>{formatTRDate(weekAnchor)}</b>{" "}
            <span className="text-muted-foreground">
              ({TR_WEEKDAYS[weekdayFromIso(weekAnchor)]})
            </span>
            {isManual ? (
              <Pill tone="indigo">manuel ayarlı</Pill>
            ) : (
              <Pill tone="muted">otomatik</Pill>
            )}
          </p>
        ) : (
          <p className="text-sm italic text-muted-foreground">
            Henüz görev yok — anchor da yok.
          </p>
        )}
        {/* Sıfır mount: AnchorEditForm yalnızca aktif kart açıkken state taşır */}
        <AnchorEditForm
          key={weekAnchor ?? "empty"}
          studentId={studentId}
          weekAnchor={weekAnchor}
          isManual={isManual}
        />
      </CardContent>
    </Card>
  );
}

function AnchorEditForm({
  studentId,
  weekAnchor,
  isManual,
}: {
  studentId: number;
  weekAnchor: string | null;
  isManual: boolean;
}) {
  const [date, setDate] = React.useState(weekAnchor ?? "");
  const mut = useSetWeekAnchor(studentId);

  function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!date) return;
    if (
      !window.confirm(
        `Hafta anchor'ı ${formatTRDate(date)} olarak ayarlansın? Tüm haftalık bloklar buradan itibaren yeniden hesaplanır.`,
      )
    ) {
      return;
    }
    mut.mutate({ body: { anchor: date } });
  }
  function onClear() {
    if (
      !window.confirm(
        "Manuel anchor silinsin? Otomatik (en eski görev tarihi) fallback devreye girer.",
      )
    ) {
      return;
    }
    mut.mutate({ body: { anchor: "clear" } });
  }

  return (
    <div className="flex flex-wrap items-end gap-2">
      <form onSubmit={onSubmit} className="flex flex-wrap items-end gap-2">
        <div>
          <label className="block text-[11px] text-muted-foreground mb-0.5">
            Yeni anchor tarihi
          </label>
          <input
            type="date"
            value={date}
            onChange={(e) => setDate(e.target.value)}
            required
            className="px-2.5 py-1.5 border border-input bg-background rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-ring"
          />
        </div>
        <button
          type="submit"
          disabled={mut.isPending || !date}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-foreground text-background text-xs font-medium hover:bg-foreground/90 disabled:opacity-50 transition"
        >
          {mut.isPending ? (
            <Loader2 className="size-3.5 animate-spin" aria-hidden />
          ) : null}
          Anchor&apos;ı bu tarihe ayarla
        </button>
      </form>
      {isManual ? (
        <button
          type="button"
          onClick={onClear}
          disabled={mut.isPending}
          className="px-3 py-1.5 rounded-md border border-border text-xs text-muted-foreground hover:bg-muted disabled:opacity-50 transition"
        >
          Sıfırla
        </button>
      ) : null}
    </div>
  );
}

// =============================================================================
// Yardımcı: hash tab + tarih
// =============================================================================

// Next.js <Link href="/teacher/students/1#exams"> aynı sayfada adresi history.pushState ile
// değiştirir; tarayıcı bu durumda "hashchange" ATMAZ → sekme açılmıyor, ikinci tıklamada
// açılıyordu (2026-11-09, "Branş denemeleri" önlem düğmesi). pushState/replaceState bir kez
// sarılır ve "locationchange" olayı atılır; sekme dinleyicisi onu da dinler.
const LOCATION_EVENT = "rotam:locationchange";

function patchHistoryOnce() {
  const w = window as Window & { __rotamHistoryPatched?: boolean };
  if (w.__rotamHistoryPatched) return;
  w.__rotamHistoryPatched = true;
  for (const name of ["pushState", "replaceState"] as const) {
    const orig = window.history[name].bind(window.history);
    window.history[name] = (...args: Parameters<History["pushState"]>) => {
      orig(...args);
      window.dispatchEvent(new Event(LOCATION_EVENT));
    };
  }
}

function subscribeHash(callback: () => void): () => void {
  patchHistoryOnce();
  window.addEventListener("hashchange", callback);
  window.addEventListener("popstate", callback);
  window.addEventListener(LOCATION_EVENT, callback);
  return () => {
    window.removeEventListener("hashchange", callback);
    window.removeEventListener("popstate", callback);
    window.removeEventListener(LOCATION_EVENT, callback);
  };
}

function getHashTab(): TabKey {
  // "#report#exams" gibi üst üste eklenmiş hash'te sonuncusu geçerli.
  const h = window.location.hash.split("#").filter(Boolean).pop() ?? "";
  return isValidTab(h) ? h : "summary";
}

function useHashTab(): TabKey {
  return React.useSyncExternalStore(subscribeHash, getHashTab, () => "summary");
}

const TR_WEEKDAYS = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"];

function formatTRDate(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  if (!y || !m || !d) return iso;
  return `${String(d).padStart(2, "0")}.${String(m).padStart(2, "0")}.${y}`;
}

function weekdayFromIso(iso: string): number {
  const [y, m, d] = iso.split("-").map(Number);
  if (!y || !m || !d) return 0;
  // JS getDay: 0=Sun..6=Sat → istediğimiz 0=Mon..6=Sun
  const jsDow = new Date(Date.UTC(y, m - 1, d)).getUTCDay();
  return jsDow === 0 ? 6 : jsDow - 1;
}

// =============================================================================
// EditStudentProfileDialog — koç ad + e-posta + sınıf/alan düzenleme
// (M2: e-posta; 2026-08-11: sınıf/alan/mezun eklendi — koç yanlış girilen
// sınıfı düzeltemiyordu, "sil + yeniden ekle" çıkmazına düşüyordu)
// =============================================================================

function EditStudentProfileDialog({
  open,
  onClose,
  studentId,
  profile,
}: {
  open: boolean;
  onClose: () => void;
  studentId: number;
  profile: StudentBriefProfile;
}) {
  if (!open) return null;
  return (
    <EditStudentProfileDialogInner
      onClose={onClose}
      studentId={studentId}
      profile={profile}
    />
  );
}

function EditStudentProfileDialogInner({
  onClose,
  studentId,
  profile,
}: {
  onClose: () => void;
  studentId: number;
  profile: StudentBriefProfile;
}) {
  const initialFullName = profile.full_name;
  const initialEmail = profile.email;
  // "mezun" özel değeri sınıf seçicide sınıflarla birlikte sunulur
  const initialGradeValue = profile.is_graduate
    ? "mezun"
    : String(profile.grade_level ?? "");
  const [fullName, setFullName] = React.useState(initialFullName);
  const [email, setEmail] = React.useState(initialEmail);
  const [gradeValue, setGradeValue] = React.useState(initialGradeValue);
  const [track, setTrack] = React.useState<string>(profile.track ?? "");
  const [gradMode, setGradMode] = React.useState<string>(
    profile.graduate_mode ?? "",
  );
  const [classGroup, setClassGroup] = React.useState(profile.class_group ?? "");
  const mut = usePatchStudent(studentId);

  const isGraduate = gradeValue === "mezun";
  const gradeNum = isGraduate ? null : Number(gradeValue) || null;
  const trackRequired = isGraduate || (gradeNum !== null && gradeNum >= 11);

  function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    const body: StudentPatchBody = {};
    const trimmedName = fullName.trim();
    const trimmedEmail = email.trim();
    if (trimmedName !== initialFullName.trim()) body.full_name = trimmedName;
    if (trimmedEmail.toLowerCase() !== initialEmail.toLowerCase())
      body.email = trimmedEmail;
    if (gradeValue !== initialGradeValue) {
      body.is_graduate = isGraduate;
      if (!isGraduate && gradeNum !== null) body.grade_level = gradeNum;
    }
    if (trackRequired && track && track !== (profile.track ?? ""))
      body.track = track as Track;
    if (isGraduate && gradMode && gradMode !== (profile.graduate_mode ?? ""))
      body.graduate_mode = gradMode as GraduateMode;
    if (classGroup.trim() !== (profile.class_group ?? ""))
      body.class_group = classGroup.trim();
    if (Object.keys(body).length === 0) {
      onClose();
      return;
    }
    mut.mutate(
      { body },
      {
        onSuccess: () => onClose(),
      },
    );
  }

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Profili Düzenle</DialogTitle>
        </DialogHeader>
        <form onSubmit={onSubmit} className="space-y-4">
          <div>
            <label className="block text-xs uppercase tracking-wider text-muted-foreground font-medium mb-1.5">
              Ad Soyad
            </label>
            <input
              type="text"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="w-full px-3 py-2 border border-input bg-background rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-ring"
              required
            />
          </div>
          <div>
            <label className="block text-xs uppercase tracking-wider text-muted-foreground font-medium mb-1.5">
              E-posta
            </label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full px-3 py-2 border border-input bg-background rounded-md text-sm font-mono focus:outline-none focus:ring-2 focus:ring-ring"
              required
            />
            <p className="text-[11px] text-muted-foreground mt-1.5">
              E-posta değişirse öğrencinin yeni adresi sistem tarafından
              doğrulanmamış sayılır. Şifre değişmez, oturum kesilmez.
            </p>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs uppercase tracking-wider text-muted-foreground font-medium mb-1.5">
                Sınıf
              </label>
              <select
                value={gradeValue}
                onChange={(e) => setGradeValue(e.target.value)}
                className="w-full px-3 py-2 border border-input bg-background rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-ring"
              >
                <option value="">— seçilmedi —</option>
                {[5, 6, 7, 8, 9, 10, 11, 12].map((g) => (
                  <option key={g} value={String(g)}>
                    {g}. sınıf
                  </option>
                ))}
                <option value="mezun">Mezun</option>
              </select>
            </div>
            {trackRequired ? (
              <div>
                <label className="block text-xs uppercase tracking-wider text-muted-foreground font-medium mb-1.5">
                  Alan
                </label>
                <select
                  value={track}
                  onChange={(e) => setTrack(e.target.value)}
                  className="w-full px-3 py-2 border border-input bg-background rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-ring"
                  required
                >
                  <option value="">— seç —</option>
                  {(Object.keys(TRACK_LABELS_TR) as Track[]).map((t) => (
                    <option key={t} value={t}>
                      {TRACK_LABELS_TR[t]}
                    </option>
                  ))}
                </select>
              </div>
            ) : null}
            {isGraduate ? (
              <div className={trackRequired ? "col-span-2" : ""}>
                <label className="block text-xs uppercase tracking-wider text-muted-foreground font-medium mb-1.5">
                  Çalışma şekli
                </label>
                <select
                  value={gradMode}
                  onChange={(e) => setGradMode(e.target.value)}
                  className="w-full px-3 py-2 border border-input bg-background rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-ring"
                  required
                >
                  <option value="">— seç —</option>
                  {(Object.keys(GRADUATE_MODE_LABELS_TR) as GraduateMode[]).map(
                    (m) => (
                      <option key={m} value={m}>
                        {GRADUATE_MODE_LABELS_TR[m]}
                      </option>
                    ),
                  )}
                </select>
              </div>
            ) : null}
          </div>
          <div>
            <label className="block text-xs uppercase tracking-wider text-muted-foreground font-medium mb-1.5">
              Şube / grup
            </label>
            <input
              type="text"
              value={classGroup}
              maxLength={60}
              onChange={(e) => setClassGroup(e.target.value)}
              placeholder="örn. 10-A (boş bırakılabilir)"
              className="w-full px-3 py-2 border border-input bg-background rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-ring"
            />
            <p className="text-[11px] text-muted-foreground mt-1.5">
              Öğrenci listesinde şubeye göre süzmek ve kitap seti / iskelet
              kopyalarken şubeyi topluca seçmek için.
            </p>
          </div>
          {gradeValue !== initialGradeValue ? (
            <p className="text-[11px] text-amber-700">
              Sınıf değişince müfredat görünümü ve öneriler yeni sınıfa göre
              hesaplanır; kitaplar ve ilerleme aynen korunur.
            </p>
          ) : null}
          <DialogFooter>
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 text-sm rounded-md border border-border hover:bg-muted transition"
            >
              Vazgeç
            </button>
            <button
              type="submit"
              disabled={mut.isPending}
              className="px-4 py-2 text-sm rounded-md bg-foreground text-background font-medium hover:bg-foreground/90 disabled:opacity-40 transition inline-flex items-center gap-2"
            >
              {mut.isPending ? (
                <Loader2 className="size-3.5 animate-spin" aria-hidden />
              ) : null}
              Kaydet
            </button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

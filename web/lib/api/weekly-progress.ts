/**
 * Öğrenci detayı — haftalık ilerleme (backend app/services/weekly_progress.py).
 * Kıyas: geçmiş program haftalarının AYNI GÜNÜNE KADAR; "genelde" = taban haftaların
 * çeyrekler arası bandı (ortalama değil).
 */
import { api } from "@/lib/api";
import type { DenemeAnalysisResponse } from "@/lib/api/deneme";

/** info: kıyas yapılmayan bilgi kartı (talep/devir, yanlış arşivi, dengeli ders dağılımı) */
export type WPStatus = "insufficient" | "normal" | "below" | "critical" | "above" | "high" | "low" | "info";

export interface WPCard {
  key: string;
  name: string;
  hint: string;
  group: "gelisim" | "ilerleme" | "risk";
  unit: string;
  /** +1 yüksek iyi · -1 düşük iyi · 0 nötr (yük) */
  direction: number;
  value: number | null;
  value_label: string;
  prev: number | null;
  prev_label: string;
  status: WPStatus;
  low: number | null;
  high: number | null;
  /** Taban haftaların aynı noktadaki değerleri (cetveldeki gri noktalar) */
  baseline: number[];
  trend_run: number;
  trend: boolean;
  verdict: string;
  recovered?: boolean;
}

export interface WPDay {
  date: string;
  day: string;
  label: string;
  state: "future" | "today" | "pending" | "none" | "done" | "partial" | "missed";
  total: number;
  done: number;
  missing: { title: string; tests: number | null }[];
  first_tick: string | null;
  /** Seans günü: önceki dönemin kalemleriyle işaretlenen görevler (önceki döneme sayılır). */
  prev_period?: { total: number; done: number; titles: string[] } | null;
  /** Rehberin mazeretli saydığı gün (teknik sorun / hastalık …) */
  excused?: { reason: string; label: string; note: string | null } | null;
}

export interface WPLoadDay {
  date: string;
  day: string;
  day_long: string;
  label: string;
  state: "past" | "today" | "future";
  awaiting: boolean;
  planned: number;
  /** Gün başında önceki günlerden açık olan görev */
  carried: number;
  own_closed: number;
  carried_closed: number;
  open_end: number;
  own_groups: {
    kind: "same" | "morning" | "late";
    days_late: number;
    /** İşaretlendiği gün (kısa / uzun ad) */
    day: string;
    day_long: string;
    label: string;
    time: string | null;
    count: number;
    titles: string[];
  }[];
  own_open: { title: string; moved: boolean }[];
  closed_from: { date: string; label: string; own: boolean; count: number; titles: string[] }[];
}

/** Günlük yük ve kalanlar (yalnız koç; havuzda null) */
export interface WPDayLoad {
  text: string;
  insights: string[];
  has_backlog: boolean;
  carried_open: number;
  today_open: number;
  late_closed: number;
  peak_day: string;
  marks_next_day: boolean;
  days: WPLoadDay[];
}

export interface WeeklyProgressResponse {
  has_program: boolean;
  week: {
    program_id: number;
    /** program | takvim (programsız görev günleri) | donem (havuz dönemi) */
    kind?: "program" | "takvim" | "donem";
    start: string;
    end: string;
    label: string;
    day_index: number;
    days: number;
    ended: boolean;
    /** Hafta bittiyse sıradaki programın başlangıcı (yoksa null) */
    next_start?: string | null;
    today_label: string;
    compare_days: number;
    usual_start: string;
    marks_next_day?: boolean;
    next_day_mark_time?: string | null;
    /** Ertesi gün işaretleyen öğrencide olağan saat gelmeden 'bitmemiş' sayılan dün (ISO). */
    awaiting_mark?: string | null;
  } | null;
  headline: Record<string, WPCard>;
  projection: {
    same_point_pct: number | null;
    projected_pct: number | null;
    band_low: number | null;
    band_high: number | null;
    position: "below" | "within" | "above" | null;
    last4: number[];
    slope_per_week: number | null;
    load: number;
  } | null;
  days: WPDay[];
  chart: { label: string; range: string; value: number | null; current: boolean; in_baseline: boolean }[];
  period_summary: {
    weeks: number;
    median: number | null;
    best: { value: number; label: string } | null;
    worst: { value: number; label: string } | null;
    band_low: number | null;
    band_high: number | null;
    decline_run: number;
  } | null;
  groups: { key: string; name: string; desc: string }[];
  cards: WPCard[];
  actions: { key: string; title: string; why: string; cta_label: string; cta_href: string; agenda: string; tone?: string }[];
  deneme: DenemeAnalysisResponse | null;
  /** Haftanın 1. günü (kıyas yok): geçen haftanın tam sonucu, aynı kartlar. */
  last_week?: { label: string; start: string; end: string; kind?: string; cards: WPCard[] } | null;
  /** Genel sekmesinin üstü — yalnız koç görür. */
  overview?: WPOverview | null;
  day_load?: WPDayLoad | null;
}

export type WPTone = "warn" | "info" | "ok" | "good";

export interface WPExamTrend {
  series_key?: string | null;
  series_label: string;
  count: number;
  last_net: number;
  last_date: string;
  prev_net: number | null;
  diff: number | null;
  slope: number | null;
  slope_window: number;
  avg_last3: number;
  tone: WPTone;
  text: string;
}

export interface WPTargetCheck {
  series_key?: string | null;
  series_label?: string | null;
  target_net: number;
  target_date: string | null;
  gap: number;
  weeks_left: number | null;
  per_week_needed: number | null;
  pace_per_week: number | null;
  realistic: boolean | null;
  tone: WPTone;
  text: string;
  agenda: string | null;
}

export interface WPOverview {
  reliability: { key: string; tone: WPTone; title: string; text: string; agenda: string | null }[];
  /** Geriye uyum: ilk seri. */
  exam: WPExamTrend | null;
  target: WPTargetCheck | null;
  /** Öğrencinin girdiği her sınav türü (TYT, AYT…) ayrı satır. */
  exams?: WPExamTrend[];
  targets?: WPTargetCheck[];
  /** Türüne uymayan denemeler gidişata katılmadı. */
  exam_note?: string | null;
}

export const weeklyProgressKeys = {
  detail: (studentId: number) =>
    ["teacher", "me", "students", String(studentId), "weekly-progress"] as const,
};

export function getWeeklyProgress(studentId: number): Promise<WeeklyProgressResponse> {
  return api<WeeklyProgressResponse>(
    `/api/v2/teacher/students/${encodeURIComponent(String(studentId))}/weekly-progress`,
  );
}

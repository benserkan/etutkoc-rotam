"use client";

/**
 * Günlük yük ve kalanlar — her gün bir satır, her görev bir kutu.
 * Kutu: ✓ aynı gün kapandı · gün adı = o gün kapandı (geç) · boş = hâlâ açık.
 * Yanındaki cümle aynı bilgiyi yazıyla verir; satıra dokununca görev adları açılır.
 * Veri: weekly-progress `day_load` (app/services/day_load.py). Ölçü işaretleme anıdır.
 */
import * as React from "react";
import { Check, ChevronDown } from "lucide-react";

import type { WPDayLoad, WPLoadDay } from "@/lib/api/weekly-progress";
import { cn } from "@/lib/utils";

type Tone = "same" | "late" | "open" | "wait";
interface Group {
  tone: Tone;
  count: number;
  /** Kutunun içi (geç kapanan görevde gün adı) */
  tile?: string;
  /** "N'i …" cümlesinin devamı */
  text: string;
  time?: string | null;
  items: { title: string; moved?: boolean }[];
}

const TILE: Record<Tone, string> = {
  same: "bg-[#0077A3] text-white",
  late: "bg-[#D97706] text-slate-950",
  open: "border-2 border-rose-600 bg-white",
  wait: "border-2 border-dashed border-slate-400 bg-white",
};
const WORD: Record<Tone, string> = {
  same: "text-foreground",
  late: "font-semibold text-amber-900",
  open: "font-semibold text-rose-700",
  wait: "text-muted-foreground",
};

/** 5 → "5'i", 3 → "3'ü", 10 → "10'u" */
function some(n: number) {
  const ones = ["", "'i", "'si", "'ü", "'ü", "'i", "'sı", "'si", "'i", "'u"];
  const tens = ["", "'u", "'si", "'u", "'ı", "'si", "'ı", "'i", "'i", "'ı"];
  return `${n}${n % 10 ? ones[n % 10] : tens[Math.floor(n / 10) % 10] || "'ü"}`;
}

function groupsOf(d: WPLoadDay): Group[] {
  const out: Group[] = d.own_groups.map((g) => ({
    tone: g.kind === "late" ? "late" : "same",
    count: g.count,
    tile: g.kind === "late" ? g.day : undefined,
    text: g.kind === "late"
      ? `${g.day_long.toLocaleLowerCase("tr")} kapandı`
      : g.kind === "morning" ? "ertesi sabah işaretlendi" : "aynı gün kapandı",
    time: g.time,
    items: g.titles.map((title) => ({ title })),
  }));
  if (d.own_open.length) {
    const wait = d.state !== "past" || d.awaiting;
    out.push({
      tone: wait ? "wait" : "open",
      count: d.own_open.length,
      text: d.state === "future" ? "planlı" : d.state === "today" ? "bekliyor" : d.awaiting ? "işaret bekliyor" : "hâlâ açık",
      items: d.own_open,
    });
  }
  return out;
}

function Tile({ tone, children, title }: { tone: Tone; children?: React.ReactNode; title?: string }) {
  return (
    <span
      title={title}
      className={cn("flex h-7 w-9 shrink-0 items-center justify-center rounded-md text-xs font-bold", TILE[tone])}
    >
      {children}
    </span>
  );
}

function DayRow({ d, open, onToggle }: { d: WPLoadDay; open: boolean; onToggle: () => void }) {
  const groups = groupsOf(d);
  const today = d.state === "today";
  return (
    <li className={cn("border-t border-border", today && "bg-cyan-50")}>
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={open}
        className="grid w-full items-center gap-x-5 gap-y-2 px-2 py-3 text-left hover:bg-slate-100 sm:px-3 md:grid-cols-[7.5rem_minmax(0,25rem)_minmax(0,1fr)_1.25rem]"
      >
        <span className="flex items-baseline gap-2 md:flex-col md:gap-0">
          <span className="text-[15px] font-bold">{today ? "Bugün" : d.day_long}</span>
          <span className="text-xs text-muted-foreground">{d.label} · {d.planned} görev</span>
        </span>
        <span className="flex flex-wrap gap-1">
          {groups.flatMap((g, gi) =>
            g.items.map((it, i) => (
              <Tile key={`${gi}-${i}`} tone={g.tone} title={it.title}>
                {g.tone === "same" ? <Check className="size-4" aria-hidden /> : g.tile}
              </Tile>
            )),
          )}
          {groups.length === 0 ? <span className="text-sm text-muted-foreground">Görev verilmemiş</span> : null}
        </span>
        <span className="text-sm leading-relaxed">
          {groups.map((g, i) => (
            <React.Fragment key={i}>
              {i ? ", " : ""}
              <span className={WORD[g.tone]}>
                {groups.length === 1 ? (g.count === 1 ? "Görev" : "Tamamı") : some(g.count)} {g.text}
              </span>
            </React.Fragment>
          ))}
          {d.state !== "future" && d.carried > 0 ? (
            <span className="block text-xs text-muted-foreground">
              {today ? "Bugün önünde" : "O gün önünde"} {d.planned + d.carried} görev {today ? "var" : "vardı"}: {d.planned} yeni + {d.carried} kalan
            </span>
          ) : null}
        </span>
        <ChevronDown className={cn("hidden size-4 text-muted-foreground md:block", open && "rotate-180")} aria-hidden />
      </button>
      {open && groups.length ? (
        <div className="grid gap-4 px-2 pb-4 sm:px-3 md:grid-cols-2" data-testid="day-load-detail">
          {groups.map((g, i) => (
            <div key={i}>
              <div className={cn("text-sm", WORD[g.tone])}>
                {g.count} görev {g.text}
                {g.time ? <span className="font-normal text-muted-foreground"> · işaret saati {g.time}</span> : null}
              </div>
              <ul className="mt-1 list-disc space-y-0.5 pl-5 text-[13px] leading-relaxed">
                {g.items.map((t, j) => (
                  <li key={j} className="break-words">
                    {t.title}
                    {t.moved ? <b> · sonraki programa taşındı</b> : null}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      ) : null}
    </li>
  );
}

export function DayLoadChart({ data }: { data: WPDayLoad }) {
  const [open, setOpen] = React.useState<string | null>(null);
  const today = data.days.find((d) => d.state === "today");
  const total = data.today_open + data.carried_open;
  return (
    <div className="flex flex-col gap-4 rounded-xl border border-border bg-card p-4" data-section="weekly:day-load">
      <div className="text-[15px] font-extrabold">Görevler hangi gün kapandı?</div>

      <div className="flex flex-wrap items-center gap-x-8 gap-y-3">
        {today && data.carried_open ? (
          <div className="flex items-center gap-3">
            <span className="text-5xl font-extrabold leading-none text-rose-700">{total}</span>
            <span className="text-sm leading-snug">
              <b className="block text-base">görev bugün bekliyor</b>
              {data.today_open} bugünün görevi + {data.carried_open} önceki günlerden kalan
            </span>
          </div>
        ) : (
          <p className="text-base font-bold">{data.text}</p>
        )}
        {data.insights.length ? (
          <ul className="min-w-0 flex-1 basis-80 list-disc space-y-1 pl-5 text-sm leading-relaxed">
            {data.insights.map((t) => <li key={t}>{t}</li>)}
          </ul>
        ) : null}
      </div>

      <div>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2 pb-3 text-xs">
          <span className="text-muted-foreground">Her kutu bir görev:</span>
          <span className="flex items-center gap-1.5"><Tile tone="same"><Check className="size-4" aria-hidden /></Tile> aynı gün kapandı</span>
          <span className="flex items-center gap-1.5"><Tile tone="late">Per</Tile> geç, yazan gün kapandı</span>
          <span className="flex items-center gap-1.5"><Tile tone="open" /> hâlâ açık</span>
        </div>
        <ul className="border-b border-border">
          {data.days.map((d) => (
            <DayRow key={d.date} d={d} open={open === d.date} onToggle={() => setOpen((v) => (v === d.date ? null : d.date))} />
          ))}
        </ul>
        <p className="pt-2 text-xs text-muted-foreground">
          Öğrencinin işaretlediği zamana göre; gece 05:00’e kadarki işaret önceki günden sayılır. Görev adları için satıra dokun.
        </p>
      </div>
    </div>
  );
}

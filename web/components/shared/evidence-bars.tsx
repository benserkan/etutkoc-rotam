"use client";

/**
 * Kanıt kutusu — deneme deneme DOĞRU / YANLIŞ / BOŞ yığılmış çubuklar (2026-12-07).
 *
 * Bir sayının (konu doğruluğu, ders neti, net fırsatı, unutulma işareti) NEREDEN çıktığını
 * gösterir: her çubuk bir deneme; yeşil doğru, kırmızı yanlış, gri boş. Üzerine gelince
 * (klavye odağı ya da dokunmatikte dokununca) açılır.
 */
import * as React from "react";
import * as TooltipPrimitive from "@radix-ui/react-tooltip";

import { cn } from "@/lib/utils";

export interface EvidenceBar {
  label: string;
  correct: number;
  wrong: number;
  blank: number;
  /** Bu denemede hiç sorulmadı / ders yoktu. */
  missing?: boolean;
  /** Vurgulanacak çubuk (üzerine gelinen hücre). */
  active?: boolean;
  /** Çubuğun altına yazılacak ek değer (ör. ders neti). */
  note?: string;
}

export function EvidenceBars({ bars, height = 84 }: { bars: EvidenceBar[]; height?: number }) {
  const max = Math.max(1, ...bars.map((b) => b.correct + b.wrong + b.blank));
  return (
    <div className="flex items-end gap-2 overflow-x-auto pb-1" role="img"
         aria-label={bars.map((b) => (b.missing ? `${b.label}: sorulmadı` : `${b.label}: ${b.correct} doğru ${b.wrong} yanlış ${b.blank} boş`)).join("; ")}>
      {bars.map((b, i) => {
        const tot = b.correct + b.wrong + b.blank;
        const h = (n: number) => `${(n / max) * height}px`;
        return (
          <div key={i} className={cn("flex w-11 shrink-0 flex-col items-center gap-1 rounded-md px-0.5 pt-1", b.active && "bg-cyan-500/15 ring-1 ring-cyan-600")}>
            <div className="flex w-7 flex-col justify-end overflow-hidden rounded-sm" style={{ height }}>
              {b.missing || tot === 0 ? (
                <div className="h-1 w-full rounded-sm bg-border" />
              ) : (
                <>
                  {b.blank > 0 ? <div className="w-full bg-slate-400" style={{ height: h(b.blank) }} /> : null}
                  {b.wrong > 0 ? <div className="w-full bg-rose-600" style={{ height: h(b.wrong) }} /> : null}
                  {b.correct > 0 ? <div className="w-full bg-emerald-600" style={{ height: h(b.correct) }} /> : null}
                </>
              )}
            </div>
            <div className="text-center text-[10.5px] font-semibold leading-tight tabular-nums">
              {b.missing || tot === 0 ? (
                <span className="text-muted-foreground">yok</span>
              ) : (
                <>
                  {b.correct > 0 ? <span className="text-emerald-700">{b.correct}D </span> : null}
                  {b.wrong > 0 ? <span className="text-rose-700">{b.wrong}Y </span> : null}
                  {b.blank > 0 ? <span className="text-slate-600">{b.blank}B</span> : null}
                </>
              )}
            </div>
            {b.note ? <div className="text-[10.5px] font-bold tabular-nums text-foreground">{b.note}</div> : null}
            <div className="pb-1 text-center text-[10px] leading-tight text-muted-foreground">{b.label}</div>
          </div>
        );
      })}
    </div>
  );
}

/** Tetikleyicinin üzerine gelince / dokununca kanıt kutusunu açar. */
export function EvidencePop({
  title,
  summary,
  bars,
  footer,
  children,
  className,
  as = "button",
}: {
  title: string;
  summary?: string;
  bars: EvidenceBar[];
  footer?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  as?: "button" | "span";
}) {
  const [open, setOpen] = React.useState(false);
  const tot = bars.reduce((a, b) => (b.missing ? a : { c: a.c + b.correct, w: a.w + b.wrong, b: a.b + b.blank }), { c: 0, w: 0, b: 0 });
  const Trigger = as;
  return (
    <TooltipPrimitive.Provider delayDuration={150}>
      <TooltipPrimitive.Root open={open} onOpenChange={setOpen}>
        <TooltipPrimitive.Trigger asChild>
          <Trigger
            {...(as === "button" ? { type: "button" as const } : { tabIndex: 0, role: "button" })}
            onClick={(e: React.MouseEvent) => {
              e.preventDefault();
              setOpen((v) => !v);
            }}
            data-evidence
            className={cn("cursor-help text-inherit focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring", className)}
          >
            {children}
          </Trigger>
        </TooltipPrimitive.Trigger>
        <TooltipPrimitive.Portal>
          <TooltipPrimitive.Content
            side="bottom"
            align="start"
            sideOffset={6}
            collisionPadding={12}
            className="z-50 max-w-[min(92vw,34rem)] rounded-xl border border-border bg-popover p-3 text-left text-popover-foreground shadow-lg animate-in fade-in-0 zoom-in-95"
          >
            <p className="text-sm font-bold leading-snug">{title}</p>
            <p className="mt-0.5 text-xs text-muted-foreground">
              {summary ? `${summary} · ` : ""}
              Toplam {tot.c} doğru · {tot.w} yanlış · {tot.b} boş
            </p>
            <div className="mt-2 border-t border-border pt-2">
              <EvidenceBars bars={bars} />
            </div>
            <div className="mt-1.5 flex flex-wrap gap-x-3 text-[10.5px] text-muted-foreground">
              <span className="inline-flex items-center gap-1"><span className="size-2 rounded-sm bg-emerald-600" /> doğru</span>
              <span className="inline-flex items-center gap-1"><span className="size-2 rounded-sm bg-rose-600" /> yanlış</span>
              <span className="inline-flex items-center gap-1"><span className="size-2 rounded-sm bg-slate-400" /> boş</span>
              <span>her çubuk bir deneme</span>
            </div>
            {footer ? <div className="mt-1.5 text-xs text-foreground">{footer}</div> : null}
          </TooltipPrimitive.Content>
        </TooltipPrimitive.Portal>
      </TooltipPrimitive.Root>
    </TooltipPrimitive.Provider>
  );
}

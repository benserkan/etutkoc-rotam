/** 7 günden uzun programda ızgara satırlarının hangi hafta olduğunu gösterir
 *  (1. hafta / 2. hafta). 7 gün ve altında hiç çizilmez. */
export function WeekDivider({ index, days }: { index: number; days: { date: string }[] }) {
  if (days.length <= 7 || index % 7 !== 0) return null;
  const fmt = (iso: string) =>
    new Date(iso + "T00:00:00").toLocaleDateString("tr-TR", { day: "numeric", month: "short" });
  const last = days[Math.min(index + 6, days.length - 1)];
  return (
    <div
      data-testid="week-divider"
      className="col-span-full flex items-center gap-2 pt-1 text-[11px] font-semibold text-foreground"
    >
      <span className="rounded bg-cyan-700 px-1.5 py-0.5 text-white">{index / 7 + 1}. hafta</span>
      <span className="font-medium text-muted-foreground">
        {fmt(days[index].date)} – {fmt(last.date)}
      </span>
      <span className="h-px flex-1 bg-border" aria-hidden />
    </div>
  );
}

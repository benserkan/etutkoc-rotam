"use client";

/**
 * Ders ders gidişat tablosu — TEK bileşen (Gelişim Raporu + Dönem Raporu).
 *
 * "İlk deneme → son deneme" tek uç değere bağlı olduğu için yanıltıyordu (2026-12-07).
 * Burada her ders için: deneme deneme seyir çizgisi, tüm denemelerin ortalaması,
 * ilk denemelerin ortalaması → son denemelerin ortalaması (6+ denemede 3'er, 4–5'te 2'şer)
 * ve son denemenin neti gösterilir. 4'ten az denemede kıyas yapılmaz.
 */
import { cn } from "@/lib/utils";

export interface SubjectTrendRow {
  name: string;
  nets: (number | null)[];
  last: number | null;
  avg?: number | null;
  phase?: { k: number; start_avg: number; recent_avg: number; change: number } | null;
  target?: number | null;
  gap?: number | null;
}

function f(n: number | null | undefined): string {
  return n == null || Number.isNaN(n) ? "—" : n.toLocaleString("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
function signed(n: number): string {
  return `${n > 0 ? "+" : n < 0 ? "−" : ""}${f(Math.abs(n))}`;
}

function phaseOf(vals: number[]) {
  const k = vals.length >= 6 ? 3 : vals.length >= 4 ? 2 : 0;
  if (!k) return null;
  const avg = (a: number[]) => a.reduce((p, c) => p + c, 0) / a.length;
  const s = avg(vals.slice(0, k));
  const r = avg(vals.slice(-k));
  return { k, start_avg: s, recent_avg: r, change: r - s };
}

function Spark({ nets, name }: { nets: (number | null)[]; name: string }) {
  const pts = nets.map((v, i) => ({ v, i })).filter((p): p is { v: number; i: number } => p.v != null);
  if (pts.length < 2) return <span className="text-muted-foreground">—</span>;
  const W = 96;
  const H = 26;
  const lo = Math.min(...pts.map((p) => p.v));
  const hi = Math.max(...pts.map((p) => p.v));
  const span = hi - lo || 1;
  const n = nets.length;
  const x = (i: number) => 3 + (i * (W - 6)) / Math.max(1, n - 1);
  const y = (v: number) => 3 + (1 - (v - lo) / span) * (H - 6);
  const avg = pts.reduce((p, c) => p + c.v, 0) / pts.length;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} role="img"
         aria-label={`${name} netleri: ${pts.map((p) => f(p.v)).join(", ")}`}>
      <line x1={0} x2={W} y1={y(avg)} y2={y(avg)} className="stroke-border" strokeDasharray="3 3" strokeWidth={1} />
      <polyline points={pts.map((p) => `${x(p.i)},${y(p.v)}`).join(" ")} fill="none" className="stroke-cyan-700" strokeWidth={1.75} />
      {pts.map((p) => (
        <circle key={p.i} cx={x(p.i)} cy={y(p.v)} r={p.i === pts[pts.length - 1].i ? 3 : 1.75}
                className={p.v < avg ? "fill-rose-600" : "fill-cyan-700"}>
          <title>{`${p.i + 1}. deneme: ${f(p.v)} net`}</title>
        </circle>
      ))}
    </svg>
  );
}

export function SubjectTrendTable({ subjects, withTarget = false, compact = false }: {
  subjects: SubjectTrendRow[];
  withTarget?: boolean;
  compact?: boolean;
}) {
  const py = compact ? "py-1" : "py-2";
  const rows = subjects.map((s) => {
    const vals = s.nets.filter((v): v is number => v != null);
    const avg = s.avg ?? (vals.length ? vals.reduce((p, c) => p + c, 0) / vals.length : null);
    return { s, vals, avg, ph: s.phase ?? phaseOf(vals) };
  });
  const k = rows.find((r) => r.ph)?.ph?.k;
  return (
    <div className="relative overflow-x-auto" data-testid="subject-trend-table">
      <table className="w-full min-w-[560px] text-sm">
        <thead>
          <tr className="border-b border-border text-left text-xs text-muted-foreground">
            <th className="py-1.5 pr-3 font-medium">Ders</th>
            <th className="py-1.5 pr-3 font-medium" title="Deneme deneme net; kesik çizgi dersin ortalaması, kırmızı nokta ortalamanın altında kalan deneme">Seyir</th>
            <th className="py-1.5 pr-3 text-right font-medium" title="Dersin tüm denemelerdeki ortalama neti">Ortalama</th>
            <th className="py-1.5 pr-3 text-right font-medium" title="İlk denemelerin ortalaması → son denemelerin ortalaması">
              {k ? `İlk ${k} → son ${k} ort.` : "Dönem kıyası"}
            </th>
            <th className="py-1.5 pr-3 text-right font-medium">Fark</th>
            <th className="py-1.5 pr-3 text-right font-medium">Son deneme</th>
            {withTarget ? (
              <>
                <th className="py-1.5 pr-3 text-right font-medium">Hedef</th>
                <th className="py-1.5 text-right font-medium">Kalan</th>
              </>
            ) : null}
          </tr>
        </thead>
        <tbody>
          {rows.map(({ s, avg, ph }) => {
            const lastVsAvg = s.last != null && avg != null ? s.last - avg : null;
            return (
              <tr key={s.name} className="border-b border-border last:border-0">
                <td className={cn(py, "pr-3")}>{s.name}</td>
                <td className={cn(py, "pr-3")}><Spark nets={s.nets} name={s.name} /></td>
                <td className={cn(py, "pr-3 text-right font-semibold tabular-nums")}>{f(avg)}</td>
                <td className={cn(py, "whitespace-nowrap pr-3 text-right tabular-nums")}>
                  {ph ? `${f(ph.start_avg)} → ${f(ph.recent_avg)}` : <span className="text-muted-foreground">en az 4 deneme</span>}
                </td>
                <td className={cn(py, "pr-3 text-right font-semibold tabular-nums",
                  ph && ph.change >= 1 && "text-emerald-700", ph && ph.change <= -1 && "text-rose-700")}>
                  {ph ? signed(ph.change) : "—"}
                </td>
                <td className={cn(py, "whitespace-nowrap pr-3 text-right tabular-nums")}
                    title={lastVsAvg == null ? undefined : `Dersin ortalamasına göre ${signed(lastVsAvg)}`}>
                  {f(s.last)}
                  {lastVsAvg != null && Math.abs(lastVsAvg) >= 1 ? (
                    <span className={cn("ml-1 text-[11px]", lastVsAvg > 0 ? "text-emerald-700" : "text-rose-700")}>
                      {lastVsAvg > 0 ? "ort. üstü" : "ort. altı"}
                    </span>
                  ) : null}
                </td>
                {withTarget ? (
                  <>
                    <td className={cn(py, "pr-3 text-right tabular-nums")}>{s.target == null ? "—" : f(s.target)}</td>
                    <td className={cn(py, "text-right tabular-nums",
                      s.gap != null && s.gap <= 0 && "text-emerald-700", s.gap != null && s.gap > 0 && "text-amber-700")}>
                      {s.gap == null ? "—" : s.gap <= 0 ? "tuttu" : f(s.gap)}
                    </td>
                  </>
                ) : null}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

"use client";

import { useQuery } from "@tanstack/react-query";
import { GraduationCap, Loader2 } from "lucide-react";

import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

interface ReadinessBook {
  name: string;
  remaining: number;
}
interface ReadinessSubject {
  subject_id: number;
  subject_name: string;
  status: "ok" | "late" | "stalled" | "early" | "done";
  goal?: string;
  active_books: ReadinessBook[];
  dropped_books: string[];
  finished_books: string[];
  remaining_tests: number;
  remaining_topics: number;
  pace: number;
  pace_days: number;
  solved_window: number;
  finish_date: string | null;
  target_date: string | null;
  days_late: number | null;
  required_pace: number | null;
}
interface ReadinessResponse {
  exam_date: string | null;
  target_date: string | null;
  days_to_exam: number | null;
  subjects: ReadinessSubject[];
}

const MONTHS = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"];
function fmt(iso: string | null): string {
  if (!iso) return "—";
  const [y, m, d] = iso.split("-").map(Number);
  return `${d} ${MONTHS[(m ?? 1) - 1]} ${y}`;
}

const STATUS: Record<ReadinessSubject["status"], { label: string; cls: string }> = {
  late: { label: "Geride", cls: "bg-rose-600 text-white" },
  stalled: { label: "İlerlemiyor", cls: "bg-amber-500 text-slate-950" },
  ok: { label: "Yetişiyor", cls: "bg-emerald-600 text-white" },
  early: { label: "Tahmin için erken", cls: "bg-slate-500 text-white" },
  done: { label: "Aktif kaynaklar bitti", cls: "bg-cyan-700 text-white" },
};

/**
 * Sınava hazırlık — ders bazlı, AKTİF kaynak modeli. Kalan iş yalnız son 21 günde
 * (ya da önümüzdeki 14 günde) görev verilen kaynaklardan; hiç kullanılmayan ya da
 * bırakılan kaynak hesaba girmez.
 */
export function ExamReadinessCard({ studentId }: { studentId: number }) {
  const q = useQuery<ReadinessResponse>({
    queryKey: ["teacher", "me", "students", String(studentId), "exam-readiness"],
    queryFn: () => api<ReadinessResponse>(`/api/v2/teacher/students/${studentId}/exam-readiness`),
    staleTime: 60_000,
  });

  return (
    <section className="rounded-xl border border-border bg-card p-5" data-testid="exam-readiness">
      <h3 className="inline-flex items-center gap-2 text-base font-semibold">
        <GraduationCap className="size-4 text-indigo-500" aria-hidden />
        Sınava hazırlık — ders bazlı
      </h3>
      {q.data?.exam_date ? (
        <p className="mt-0.5 text-sm text-muted-foreground">
          Sınav {fmt(q.data.exam_date)} ({q.data.days_to_exam} gün) · hedef {fmt(q.data.target_date)}:
          aktif kaynakların sınavdan 6 hafta önce bitmesi (son haftalar deneme ve tekrar).
        </p>
      ) : null}
      <p className="mt-2 rounded-lg bg-muted/60 px-3 py-2 text-xs text-muted-foreground">
        Kalan iş yalnız öğrencinin şu an ilerlediği kaynaklardan hesaplanır: son 21 günde ya da
        önümüzdeki 14 günde görev verilen kitaplar. Hiç kullanılmayan ya da bırakılan kaynak ve
        kapattığın konular sayılmaz. Hız, o dersin son 21 günde gerçekten çözülen testidir.
      </p>

      {q.isLoading ? (
        <p className="mt-3 inline-flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-4 animate-spin" aria-hidden /> Yükleniyor…
        </p>
      ) : !q.data || !q.data.exam_date ? (
        <p className="mt-3 text-sm text-muted-foreground">Sınav tarihi belirlenemedi.</p>
      ) : q.data.subjects.length === 0 ? (
        <p className="mt-3 text-sm text-muted-foreground">
          Son 21 günde görev verilen test kaynağı yok — tahmin için önce program gerekiyor.
        </p>
      ) : (
        <ReadinessCards subjects={q.data.subjects} />
      )}
    </section>
  );
}

/** Ders kartları yan yana, sağa-sola kaydırılır; her kartta tüm ayrıntı görünür (açılır menü yok). */
function ReadinessCards({ subjects }: { subjects: ReadinessSubject[] }) {
  const counts = subjects.reduce<Record<string, number>>((m, s) => ({ ...m, [s.status]: (m[s.status] ?? 0) + 1 }), {});
  const order: ReadinessSubject["status"][] = ["late", "stalled", "ok", "early", "done"];
  const RAIL: Record<ReadinessSubject["status"], string> = {
    late: "border-t-rose-600",
    stalled: "border-t-amber-500",
    ok: "border-t-emerald-600",
    early: "border-t-slate-500",
    done: "border-t-cyan-700",
  };
  return (
    <div className="mt-3">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        {order.filter((k) => counts[k]).map((k) => (
          <span key={k} className={cn("rounded-full px-2 py-0.5 font-semibold", STATUS[k].cls)}>
            {counts[k]} ders · {STATUS[k].label}
          </span>
        ))}
        {subjects.length > 2 ? <span className="ml-auto text-muted-foreground">{subjects.length} ders — sağa kaydır →</span> : null}
      </div>
      <ul
        className="mt-2 flex snap-x snap-mandatory gap-3 overflow-x-auto pb-2"
        aria-label="Derslere göre sınava hazırlık"
        tabIndex={0}
      >
        {subjects.map((s) => {
          const st = STATUS[s.status];
          const paceOk = s.required_pace == null || s.pace >= s.required_pace;
          return (
            <li
              key={s.subject_id}
              data-testid="readiness-row"
              className={cn("w-[19rem] shrink-0 snap-start rounded-lg border border-border border-t-4 bg-background p-3", RAIL[s.status])}
            >
              <div className="flex items-start justify-between gap-2">
                <p className="text-sm font-semibold leading-tight">{s.subject_name}</p>
                <span className={cn("shrink-0 rounded-full px-2 py-0.5 text-[11px] font-semibold", st.cls)}>
                  {st.label}
                  {s.status === "late" && s.days_late ? ` · ${s.days_late} gün` : ""}
                </span>
              </div>
              <div className="mt-2 grid grid-cols-3 gap-1.5 text-center">
                <div className="rounded-md bg-muted/70 px-1 py-1.5">
                  <p className="text-base font-bold tabular-nums">{s.remaining_tests}</p>
                  <p className="text-[10.5px] text-muted-foreground">kalan test{s.remaining_topics ? ` · ${s.remaining_topics} konu` : ""}</p>
                </div>
                <div className="rounded-md bg-muted/70 px-1 py-1.5">
                  <p className={cn("text-base font-bold tabular-nums", paceOk ? "text-emerald-700" : "text-rose-700")}>{s.pace.toFixed(1)}</p>
                  <p className="text-[10.5px] text-muted-foreground">test/gün şu an (son {s.pace_days} günde {s.solved_window})</p>
                </div>
                <div className="rounded-md bg-muted/70 px-1 py-1.5">
                  <p className="text-base font-bold tabular-nums">{s.required_pace != null ? s.required_pace.toFixed(1) : "—"}</p>
                  <p className="text-[10.5px] text-muted-foreground">test/gün gereken</p>
                </div>
              </div>
              {s.finish_date ? (
                <p className="mt-2 text-xs">
                  <span className="text-muted-foreground">Tahmini bitiş</span>{" "}
                  <strong className={s.status === "late" ? "text-rose-700" : ""}>{fmt(s.finish_date)}</strong>
                  <span className="text-muted-foreground"> · hedef {fmt(s.target_date)}</span>
                </p>
              ) : null}
              <dl className="mt-2 space-y-1.5 text-xs">
                <div>
                  <dt className="font-medium text-muted-foreground">Aktif kaynak</dt>
                  <dd className="break-words">
                    {s.active_books.length > 0 ? (
                      <ul className="mt-0.5 space-y-0.5">
                        {s.active_books.map((b) => (
                          <li key={b.name} className="flex justify-between gap-2">
                            <span>{b.name}</span>
                            <span className="shrink-0 tabular-nums text-muted-foreground">kalan {b.remaining}</span>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      "—"
                    )}
                  </dd>
                </div>
                {s.finished_books.length > 0 ? (
                  <div>
                    <dt className="font-medium text-muted-foreground">Biten</dt>
                    <dd className="break-words">{s.finished_books.join(" · ")}</dd>
                  </div>
                ) : null}
                {s.dropped_books.length > 0 ? (
                  <div>
                    <dt className="font-medium text-muted-foreground">Bırakılan (21+ gündür görev yok)</dt>
                    <dd className="break-words">{s.dropped_books.join(" · ")}</dd>
                  </div>
                ) : null}
                {s.goal ? (
                  <div>
                    <dt className="font-medium text-muted-foreground">Hedef</dt>
                    <dd className="break-words">{s.goal}</dd>
                  </div>
                ) : null}
              </dl>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

"use client";

/**
 * Gün şeridinde seçilen gün için rehber işlemleri (2026-12-19, Taha #84 giriş sorunu):
 *  · "Bu güne kayıt ekle": öğrenci adına o güne yapılmış kayıt (kağıttan çalıştı, uygulamaya giremedi)
 *  · "Mazeretli say": teknik sorun / hastalık — o gün boş gün, düzenlilik ve sessizlik uyarısına girmez
 * Yalnız açık dönemin bugün ya da önceki günlerinde görünür.
 */
import * as React from "react";
import { CalendarCheck2, ShieldCheck } from "lucide-react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import {
  EXCUSE_REASONS, UNIT_LABELS, useClearExcusedDay, useRecordDoneOn, useSetExcusedDay,
  type PoolItemOut, type PoolPeriodDay,
} from "@/lib/api/pool";

function itemTitle(i: PoolItemOut): string {
  if (i.section_label && i.book_name) return `${i.book_name} — ${i.section_label}`;
  if (i.topic_name) return i.topic_name + (i.book_name ? ` (${i.book_name})` : "");
  return i.label ?? "—";
}

const chip = (on: boolean) =>
  cn("rounded-full border px-3 py-1 text-xs font-semibold", on ? "border-cyan-700 bg-cyan-700 text-white" : "text-foreground hover:bg-accent");

export function PoolDayActions({ studentId, day, items }: { studentId: number; day: PoolPeriodDay; items: PoolItemOut[] }) {
  const [mode, setMode] = React.useState<"none" | "record" | "excuse">("none");
  const excused = !!day.excused_reason;
  const clear = useClearExcusedDay(studentId);
  return (
    <div className="mt-3 space-y-2 border-t pt-3" data-section="pool:days:actions">
      {excused ? (
        <div className="flex flex-wrap items-center gap-2 rounded-md bg-slate-100 px-3 py-2 text-xs text-slate-800">
          <ShieldCheck className="size-4 text-slate-600" aria-hidden />
          <span className="font-semibold">Mazeretli gün · {day.excused_label}</span>
          {day.excused_note ? <span className="break-words">— {day.excused_note}</span> : null}
          <span className="text-slate-600">Boş gün, düzenlilik ve sessizlik uyarısına girmez.</span>
          <button type="button" onClick={() => clear.mutate({ day: day.date })} disabled={clear.isPending}
                  className="ml-auto font-semibold text-slate-800 underline" data-testid="pool-excuse-clear">
            Mazereti kaldır
          </button>
        </div>
      ) : null}
      {mode === "none" && (
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" onClick={() => setMode("record")} data-testid="pool-day-record">
            <CalendarCheck2 className="size-4" aria-hidden /> Bu güne kayıt ekle
          </Button>
          {!excused && (
            <Button size="sm" variant="outline" onClick={() => setMode("excuse")} data-testid="pool-day-excuse">
              <ShieldCheck className="size-4" aria-hidden /> Mazeretli say
            </Button>
          )}
        </div>
      )}
      {mode === "record" && <RecordForm studentId={studentId} day={day.date} items={items} onDone={() => setMode("none")} />}
      {mode === "excuse" && <ExcuseForm studentId={studentId} day={day.date} onDone={() => setMode("none")} />}
    </div>
  );
}

function RecordForm({ studentId, day, items, onDone }: { studentId: number; day: string; items: PoolItemOut[]; onDone: () => void }) {
  const open = items.filter((i) => i.counts && i.remaining > 0);
  const [itemId, setItemId] = React.useState<number | null>(open[0]?.id ?? null);
  const it = open.find((i) => i.id === itemId) ?? null;
  const [count, setCount] = React.useState<string>("");
  const [correct, setCorrect] = React.useState("");
  const [wrong, setWrong] = React.useState("");
  const [note, setNote] = React.useState("");
  const mut = useRecordDoneOn(studentId);
  if (open.length === 0) {
    return <p className="text-xs text-muted-foreground">Havuzda kalanı olan kalem yok.</p>;
  }
  const counts = it?.unit !== "etkinlik";
  const showDy = it?.unit === "test" || it?.unit === "soru";
  const n = Number(count);
  const valid = !!it && (!counts || (Number.isInteger(n) && n >= 1 && n <= it.remaining));
  return (
    <div className="space-y-2 rounded-md border p-3" data-section="pool:days:record">
      <p className="text-xs text-muted-foreground">
        Öğrenci o gün çalıştı ama kaydedemediyse buradan yaz. Görev o güne yazılır; notunda rehber kaydı olduğu görünür.
      </p>
      <label className="block text-xs font-semibold text-foreground">
        Kalem
        <select value={itemId ?? ""} onChange={(e) => { setItemId(Number(e.target.value)); setCount(""); }}
                className="mt-1 block w-full rounded-md border bg-background px-2 py-1.5 text-sm font-normal">
          {open.map((i) => (
            <option key={i.id} value={i.id}>{i.subject_name} · {itemTitle(i)} · kalan {i.remaining} {UNIT_LABELS[i.unit]}</option>
          ))}
        </select>
      </label>
      <div className="flex flex-wrap gap-2">
        {counts && (
          <label className="text-xs font-semibold text-foreground">
            Kaç {it ? UNIT_LABELS[it.unit] : ""}?
            <input type="number" min={1} max={it?.remaining} inputMode="numeric" value={count} onChange={(e) => setCount(e.target.value)}
                   className="mt-1 block w-20 rounded-md border bg-background px-2 py-1.5 text-sm font-normal" aria-label="Miktar" />
          </label>
        )}
        {showDy && (
          <>
            <label className="text-xs font-semibold text-foreground">
              Doğru
              <input type="number" min={0} inputMode="numeric" value={correct} onChange={(e) => setCorrect(e.target.value)}
                     className="mt-1 block w-20 rounded-md border bg-background px-2 py-1.5 text-sm font-normal" />
            </label>
            <label className="text-xs font-semibold text-foreground">
              Yanlış
              <input type="number" min={0} inputMode="numeric" value={wrong} onChange={(e) => setWrong(e.target.value)}
                     className="mt-1 block w-20 rounded-md border bg-background px-2 py-1.5 text-sm font-normal" />
            </label>
          </>
        )}
      </div>
      <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={200} placeholder="Not (ör. giriş sorunu, kağıttan çalıştı)"
             className="block w-full rounded-md border bg-background px-2 py-1.5 text-sm" aria-label="Not" />
      <div className="flex flex-wrap gap-2">
        <Button size="sm" disabled={!valid || mut.isPending} className="bg-cyan-700 text-white hover:bg-cyan-800 hover:text-white"
                onClick={() => it && mut.mutate({
                  item_id: it.id, day, count: counts ? n : null,
                  correct: correct === "" ? null : Number(correct), wrong: wrong === "" ? null : Number(wrong),
                  note: note || null,
                }, { onSuccess: onDone })}
                data-testid="pool-day-record-save">
          O güne kaydet
        </Button>
        <Button size="sm" variant="ghost" onClick={onDone}>Vazgeç</Button>
      </div>
    </div>
  );
}

function ExcuseForm({ studentId, day, onDone }: { studentId: number; day: string; onDone: () => void }) {
  const [reason, setReason] = React.useState("teknik");
  const [note, setNote] = React.useState("");
  const mut = useSetExcusedDay(studentId);
  return (
    <div className="space-y-2 rounded-md border p-3" data-section="pool:days:excuse">
      <p className="text-xs text-muted-foreground">
        Öğrenci bu gün çalışamadıysa (giriş sorunu, hastalık…) mazeretli say. O gün boş gün, düzenlilik ve sessizlik
        uyarısına girmez. Havuz değişmez: kalan iş kalan günlere bölünür.
      </p>
      <div className="flex flex-wrap gap-1.5">
        {EXCUSE_REASONS.map((r) => (
          <button key={r.code} type="button" onClick={() => setReason(r.code)} aria-pressed={reason === r.code} className={chip(reason === r.code)}>
            {r.label}
          </button>
        ))}
      </div>
      <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} placeholder="Not (isteğe bağlı)"
             className="block w-full rounded-md border bg-background px-2 py-1.5 text-sm" aria-label="Mazeret notu" />
      <div className="flex flex-wrap gap-2">
        <Button size="sm" disabled={mut.isPending} className="bg-cyan-700 text-white hover:bg-cyan-800 hover:text-white"
                onClick={() => mut.mutate({ day, reason, note: note || null }, { onSuccess: onDone })}
                data-testid="pool-day-excuse-save">
          Mazeretli say
        </Button>
        <Button size="sm" variant="ghost" onClick={onDone}>Vazgeç</Button>
      </div>
    </div>
  );
}

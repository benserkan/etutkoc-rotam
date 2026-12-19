"use client";

/**
 * "Dün kabın boş kaldı" kartı (2026-12-19, Taha #84: giriş sorunu yüzünden kap kuramadı).
 *
 * Havuz modunda yapılamayan iş kaybolmaz; asıl soru işin HANGİ GÜNE yazıldığıdır. Öğrenci dünkü
 * işi bugünün kabına alırsa dün boş görünür. Kart, geriye yazılabilir günlerden (en çok 2 gün)
 * kabı boş kalanı söyler: çalıştıysa o güne yazsın ("Daha önce yaptım"), çalışmadıysa geçsin.
 * "Geç" yalnız bu tarayıcıda o gün için kartı kapatır.
 */
import * as React from "react";
import Link from "next/link";
import { CalendarClock, X } from "lucide-react";

import { Button } from "@/components/ui/button";
import type { StudentPoolResponse } from "@/lib/api/pool-student";

const KEY = (d: string) => `rotam:pool:missed-skip:${d}`;

function dayName(iso: string, today: string): string {
  const d = new Date(`${iso}T00:00:00`);
  const t = new Date(`${today}T00:00:00`);
  const diff = Math.round((t.getTime() - d.getTime()) / 86_400_000);
  const name = d.toLocaleDateString("tr-TR", { weekday: "long", day: "numeric", month: "long" });
  return diff === 1 ? `Dün (${name})` : `${name}`;
}

function useSkipped(day: string | null): [boolean, () => void] {
  const subscribe = React.useCallback((cb: () => void) => {
    window.addEventListener("storage", cb);
    window.addEventListener("rotam:missed-skip", cb);
    return () => {
      window.removeEventListener("storage", cb);
      window.removeEventListener("rotam:missed-skip", cb);
    };
  }, []);
  const skipped = React.useSyncExternalStore(
    subscribe,
    () => (day ? window.localStorage.getItem(KEY(day)) === "1" : true),
    () => true,
  );
  const skip = React.useCallback(() => {
    if (!day) return;
    try {
      window.localStorage.setItem(KEY(day), "1");
    } catch {
      /* depolama kapalı */
    }
    window.dispatchEvent(new Event("rotam:missed-skip"));
  }, [day]);
  return [skipped, skip];
}

export function MissedDayCard({
  data,
  onWrite,
  where,
}: {
  data: StudentPoolResponse;
  /** Havuzum'da: kartın altındaki kalem listesini gösterir. Verilmezse Havuzum'a bağlantı. */
  onWrite?: () => void;
  where: "pool" | "day";
}) {
  const day = data.mode === "havuz" && data.summary ? (data.missed_days ?? [])[0] ?? null : null;
  const [skipped, skip] = useSkipped(day);
  if (!day || skipped) return null;
  const left = data.items.filter((i) => i.counts && i.remaining > 0).length;
  if (left === 0) return null;
  const label = dayName(day, data.today);
  return (
    <section
      className="flex flex-wrap items-start gap-3 rounded-xl border border-amber-300 bg-amber-50 p-4 text-amber-950"
      data-section={`student:missed-day:${where}`}
      data-day={day}
    >
      <CalendarClock className="mt-0.5 size-5 shrink-0 text-amber-700" aria-hidden />
      <div className="min-w-0 flex-1">
        <p className="font-semibold">{label} kabın boş kaldı.</p>
        <p className="mt-0.5 text-sm">
          O gün çalıştıysan yaptıklarını o güne yaz; böylece programında doğru günde görünür. Çalışmadıysan geç.
          Bugün yapacaklarını her zamanki gibi kabına al.
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          {onWrite ? (
            <Button onClick={onWrite} className="bg-amber-700 text-white hover:bg-amber-800 hover:text-white" data-testid="missed-day-write">
              Yaptıklarımı o güne yaz
            </Button>
          ) : (
            <Button asChild className="bg-amber-700 text-white hover:bg-amber-800 hover:text-white">
              <Link href={`/student/pool?telafi=${day}`} data-testid="missed-day-write">Yaptıklarımı o güne yaz</Link>
            </Button>
          )}
          <Button variant="outline" onClick={skip} className="border-amber-400 bg-white text-amber-950 hover:bg-amber-100 hover:text-amber-950" data-testid="missed-day-skip">
            O gün çalışmadım, geç
          </Button>
        </div>
      </div>
      <button type="button" onClick={skip} aria-label="Kartı kapat" className="rounded p-1 text-amber-800 hover:bg-amber-100">
        <X className="size-4" aria-hidden />
      </button>
    </section>
  );
}

"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { MessageCircle } from "lucide-react";

import { Button } from "@/components/ui/button";
import { StudentReportShareDialog } from "@/components/shared/exam-report-share-dialog";
import { getStudentReportWeeks, type ReportWeekOption } from "@/lib/api/teacher";
import { firstNameOf, trGenitive } from "@/lib/tr-genitive";

/** "9–12 Aralık 2026" → yılsız (mesaj ve seçenek metni için). */
function shortLabel(w: ReportWeekOption): string {
  return w.label.replace(/ \d{4}$/, "");
}

function optionText(w: ReportWeekOption, index: number): string {
  const tag = w.ends_today ? " · bugün bitiyor" : index === 0 ? " · son biten" : "";
  return `${shortLabel(w)} · ${w.days} gün, ${w.task_count} görev${tag}`;
}

/**
 * Koçun program raporunu veliye WhatsApp'tan göndermesi (bağlantı + Rota sesi + PDF).
 *
 * Haftalar öğrencinin verisinden gelir: bu sayfanın üstündeki "haftalık ilerleme" ile aynı
 * program haftaları. Görevi olmayan ya da kayıttan önceki tarihler listelenmez (2026-12-16).
 */
export function ParentWeeklyShareBar({ studentId, studentName }: { studentId: number; studentName?: string | null }) {
  const q = useQuery({
    // "weekly-progress" öneki: görev/işaret değişince haftalık ilerlemeyle birlikte tazelenir
    queryKey: ["teacher", "me", "students", String(studentId), "weekly-progress", "report-weeks"],
    queryFn: () => getStudentReportWeeks(studentId),
  });
  const weeks = q.data?.weeks ?? [];
  const [picked, setPicked] = React.useState<string | null>(null);
  const [open, setOpen] = React.useState(false);
  const week = weeks.find((w) => w.start === picked) ?? weeks[0] ?? null;
  const label = week ? shortLabel(week) : "";
  const message = `Merhaba,
${trGenitive(firstNameOf(studentName))} ${label} ${week?.kind === "program" ? "programının" : "haftasının"} raporunu hazırladım: programa uyumu, ders ders çalışmaları ve sırada ne olduğu.
Ayrıntılar raporda; sesli olarak da dinleyebilirsiniz.`;

  return (
    <section className="flex flex-col gap-4 rounded-2xl border border-emerald-300 bg-emerald-50 p-5" data-section="student:parent-weekly">
      <div className="flex flex-col gap-1">
        <div className="text-xs font-extrabold tracking-[.08em] text-emerald-800">VELİYLE PAYLAŞ</div>
        <h2 className="text-xl font-extrabold text-emerald-950 sm:text-[22px]">Veliye program raporu</h2>
        <p className="text-sm leading-relaxed text-emerald-950">
          Biten programın veli için hazırlanmış özeti. Günler ve sayılar bu sayfadaki program haftasıyla
          aynıdır; koça özel uyarılar (toplu işaretleme, veri güvenilirliği gibi) veliye gitmez.
        </p>
      </div>
      <div className="grid gap-3 text-sm text-emerald-950 md:grid-cols-3">
        <div className="rounded-xl border border-emerald-200 bg-white p-3">
          <p className="font-bold">Raporda ne var?</p>
          <p className="mt-1 text-[13px] leading-relaxed">
            Görev uyumu, önceki programlara göre gidiş, ders ders ve gün gün durum, denemeler, sıradaki
            program ve evde nasıl destek olunacağı.
          </p>
        </div>
        <div className="rounded-xl border border-emerald-200 bg-white p-3">
          <p className="font-bold">Veli ne yapar?</p>
          <p className="mt-1 text-[13px] leading-relaxed">
            Bağlantıyı giriş yapmadan açar, raporu Rota&apos;nın sesiyle dinler, isterse PDF indirir.
            Bağlantı 60 gün açık kalır.
          </p>
        </div>
        <div className="rounded-xl border border-emerald-200 bg-white p-3">
          <p className="font-bold">Nasıl gönderilir?</p>
          <p className="mt-1 text-[13px] leading-relaxed">
            Programı seç, &quot;Veliye WhatsApp&quot;a bas: veliyi seçersin, mesaj hazır gelir, kendi
            WhatsApp&apos;ından gönderirsin. Velilere program bittikten sonraki akşam 19.00&apos;da
            e-postayla da gider.
          </p>
        </div>
      </div>
      {q.isLoading ? (
        <p className="text-sm text-emerald-950">Programlar yükleniyor…</p>
      ) : q.isError ? (
        <p className="text-sm text-rose-800">Program listesi alınamadı. Sayfayı yenileyip tekrar dene.</p>
      ) : !week ? (
        <p className="text-sm font-medium text-emerald-950" data-testid="weekly-share-empty">
          Henüz biten bir program yok. İlk program bitince raporu buradan gönderebilirsin.
        </p>
      ) : (
        <div className="flex flex-wrap items-center gap-3">
          <select
            value={week.start}
            onChange={(e) => setPicked(e.target.value)}
            aria-label="Rapor programı"
            className="h-10 max-w-full rounded-md border border-emerald-400 bg-white px-2 text-sm text-slate-900"
          >
            {weeks.map((w, i) => (
              <option key={w.start} value={w.start}>
                {optionText(w, i)}
              </option>
            ))}
          </select>
          <Button
            onClick={() => setOpen(true)}
            className="bg-emerald-700 text-white hover:bg-emerald-800 hover:text-white"
            data-testid="weekly-share-parent"
          >
            <MessageCircle className="size-4" aria-hidden />
            Veliye WhatsApp
          </Button>
        </div>
      )}
      {week ? (
        <StudentReportShareDialog
          key={week.start}
          open={open}
          onClose={() => setOpen(false)}
          studentId={studentId}
          kind="weekly"
          weekStart={week.start}
          title={`${label} raporu`}
          message={message}
        />
      ) : null}
    </section>
  );
}

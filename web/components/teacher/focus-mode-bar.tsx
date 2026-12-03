"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeftRight, LogOut, Search, Users } from "lucide-react";

import { getTeacherStudents } from "@/lib/api/teacher";
import { enterFocus, exitFocus, type FocusStudent } from "@/lib/hooks/use-focus-student";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";

/**
 * Görüşme modunun üst çubuğu: kimle çalışıldığı + öğrenci değiştir + çık.
 * Öğrenci değiştirirken LİSTE açılmaz: yalnız yazılan ada uyan öğrenciler görünür.
 */
export function FocusModeBar({ focus }: { focus: FocusStudent }) {
  const router = useRouter();
  const [open, setOpen] = React.useState(false);
  const [q, setQ] = React.useState("");
  const term = q.trim();
  const results = useQuery({
    queryKey: ["teacher", "me", "focus-search", term],
    queryFn: () => getTeacherStudents({ q: term, status: "tum", page: 1, page_size: 6 }),
    enabled: open && term.length >= 2,
    staleTime: 30_000,
  });

  React.useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen(true);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  function pick(id: number, name: string) {
    enterFocus({ id, name });
    setOpen(false);
    setQ("");
    router.push(`/teacher/students/${id}`);
  }

  function leave() {
    exitFocus();
    router.push(`/teacher/students/${focus.id}`);
  }

  const rows = (results.data?.items ?? []).filter((s) => s.is_active);

  return (
    <div
      className="sticky top-0 z-30 border-b border-cyan-800 bg-cyan-700 text-white"
      data-section="focus-mode-bar"
    >
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-3 gap-y-1.5 px-4 py-2">
        <Users className="size-4 shrink-0" aria-hidden />
        <span className="text-sm">
          <span className="font-semibold">{focus.name}</span>
          <span className="opacity-85"> · görüşme modu</span>
        </span>
        <div className="flex-1" />
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="inline-flex items-center gap-1.5 rounded-md border border-white/40 px-2.5 py-1 text-xs font-medium hover:bg-white/10"
        >
          <ArrowLeftRight className="size-3.5" aria-hidden /> Öğrenci değiştir
        </button>
        <button
          type="button"
          onClick={leave}
          className="inline-flex items-center gap-1.5 rounded-md bg-white px-2.5 py-1 text-xs font-semibold text-cyan-900 hover:bg-cyan-50"
        >
          <LogOut className="size-3.5" aria-hidden /> Çık
        </button>
      </div>

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-md" data-section="focus-switch">
          <DialogHeader>
            <DialogTitle>Öğrenci değiştir</DialogTitle>
          </DialogHeader>
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted-foreground" aria-hidden />
            <Input
              autoFocus
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Öğrencinin adını yaz"
              aria-label="Öğrenci adı"
              className="pl-8"
            />
          </div>
          <div className="min-h-[3rem] space-y-1">
            {term.length < 2 ? (
              <p className="text-xs text-muted-foreground">
                Adın en az iki harfini yaz. Liste gösterilmez; yalnız yazdığın ada uyan öğrenci çıkar.
              </p>
            ) : results.isLoading ? (
              <p className="text-xs text-muted-foreground">Aranıyor…</p>
            ) : rows.length === 0 ? (
              <p className="text-xs text-muted-foreground">Bu ada uyan öğrenci yok.</p>
            ) : (
              rows.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => pick(s.id, s.full_name)}
                  className="flex w-full items-center justify-between gap-2 rounded-md border border-border px-3 py-2 text-left text-sm hover:bg-muted"
                >
                  <span className="font-medium">{s.full_name}</span>
                  <span className="text-xs text-muted-foreground">
                    {s.grade_level ? `${s.grade_level}. sınıf` : s.is_graduate ? "Mezun" : ""}
                  </span>
                </button>
              ))
            )}
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}

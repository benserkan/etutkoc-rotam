"use client";

import * as React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  FileUp,
  Loader2,
  RefreshCw,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { toast } from "sonner";

import { ArchiveExamWrongsButton } from "@/components/shared/archive-exam-wrongs-button";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { ApiError } from "@/lib/api";
import {
  aiJobAction,
  aiJobsKey,
  createExamImportJob,
  examImportQuotaKey,
  getAiJob,
  getExamImportQuota,
  getExamImportRows,
  studentConfirmExamImport,
  teacherConfirmExamImport,
  updateExamImportRows,
} from "@/lib/api/exam-import";
import { applyInvalidate } from "@/lib/invalidate";
import type {
  ConfirmRow,
  ExamImportConfirmResult,
  ExamImportDraft,
  ImportDraftRow,
  ImportDuplicate,
  ImportResultValue,
} from "@/lib/types/exam-import";
import { cn } from "@/lib/utils";

/**
 * Deneme PDF içe aktarma akışı — yükle → (arka planda) çift okuma →
 * önizleme/düzelt → kaydet. Koç (studentId verilir) + öğrenci (verilmez) aynı
 * bileşeni kullanır. Okuma 2-5 dk sürdüğü için arka plan işi olarak koşar
 * (2026-10-29): pencere kapatılabilir; bitince her sayfadaki bilgilendirme
 * kutusundan (AiJobsTracker) ya da Denemeler'deki banttan önizlemeye dönülür.
 *
 * Uydurma önleme UI'ı: şüpheli hücreler sarı; başarısız iç tutarlılık
 * kontrolleri banner; koç her satırın konu/DC/ÖC/sonucunu düzeltebilir
 * (düzeltme öğrenen sözlüğe yazılır → sonraki denemeler otomatik doğru çözülür).
 */

const RESULT_LABELS: Record<ImportResultValue, string> = {
  dogru: "Doğru",
  yanlis: "Yanlış",
  bos: "Boş",
};

const RESULT_TONE: Record<ImportResultValue, string> = {
  dogru: "text-emerald-700",
  yanlis: "text-rose-700",
  bos: "text-slate-500",
};

const SOURCE_LABELS: Record<string, string> = {
  alias: "sözlük",
  auto: "otomatik",
  ai: "AI",
  none: "eşleşmedi",
  kayitli: "kayıtlı",
};

type FlagKind = "suspect" | "none" | "ai";

interface FlagEntry {
  idx: number;
  row: EditRow;
  gname: string;
  topicName: string | null;
}

/** Önizleme satır vurgusu: sarı = şüpheli okuma · kırmızı = konu eşleşmedi ·
 * mor = konuyu yapay zekâ seçti. Rozet, liste ve satır aynı tabloyu kullanır. */
const FLAG_META: Record<
  FlagKind,
  { chipLabel: string; title: string; chip: string; chipOn: string; panel: string; row: string; stripe: string }
> = {
  suspect: {
    chipLabel: "şüpheli satır",
    title: "Şüpheli okunan satırlar — belgeyle karşılaştır",
    chip: "bg-amber-50 text-amber-800",
    chipOn: "bg-amber-600 text-white",
    panel: "border-amber-300 bg-amber-50 text-amber-950",
    row: "bg-amber-50",
    stripe: "border-l-amber-500",
  },
  none: {
    chipLabel: "eşleşmedi — elle seç",
    title: "Konusu eşleşmeyen satırlar — konuyu elle seç",
    chip: "bg-rose-50 text-rose-800",
    chipOn: "bg-rose-600 text-white",
    panel: "border-rose-300 bg-rose-50 text-rose-950",
    row: "bg-rose-50",
    stripe: "border-l-rose-500",
  },
  ai: {
    chipLabel: "yapay zekâ eşledi",
    title: "Konusunu yapay zekânın seçtiği satırlar — doğru mu, göz at",
    chip: "bg-violet-50 text-violet-800",
    chipOn: "bg-violet-600 text-white",
    panel: "border-violet-300 bg-violet-50 text-violet-950",
    row: "bg-violet-50",
    stripe: "border-l-violet-500",
  },
};

function rowFlagKind(row: EditRow): FlagKind | null {
  if (row.is_suspect) return "suspect";
  if (row.topic_id == null) return "none";
  if (row.topic_source === "ai" && !row.manually_edited) return "ai";
  return null;
}

interface EditRow extends ImportDraftRow {
  manually_edited: boolean;
}

type Step = "pick" | "analyzing" | "preview" | "saving" | "done";

// Beyan seçicileri (BEYAN ESAS — tespit bekçiye döner): sınıfa göre tür listesi
const GRADE_CHOICES: { value: string; label: string }[] = [
  { value: "", label: "Otomatik tespit" },
  ...[5, 6, 7, 8, 9, 10, 11, 12].map((g) => ({
    value: String(g),
    label: `${g}. Sınıf`,
  })),
  { value: "mezun", label: "Mezun" },
];

export type SectionGroup = { group: string | null; options: { value: string; label: string }[] };

const YKS_OPTIONS = [
  { value: "tyt", label: "TYT" },
  { value: "ayt_say", label: "AYT (Sayısal)" },
  { value: "ayt_ea", label: "AYT (Eşit Ağırlık)" },
  { value: "ayt_soz", label: "AYT (Sözel)" },
  { value: "ayt_dil", label: "AYT (Dil)" },
];
const OKUL_OPTION = { value: "okul", label: "Okul Sınavı / Yazılı" }; // yalnız ortaokul

/**
 * Beyan listesi — sınıfa göre (2026-10-27, koç + yayınevi takvimleri):
 * 9 → 9. Sınıf Gelişim İzleme · 10 → 10. Sınıf Gelişim İzleme + Maarif 1. Aşama (TYT,
 * 9-10 konuları) · 11 (Maarif) → Maarif 1. Aşama + 11. Sınıf Gelişim İzleme ·
 * 12 (bu yıl Klasik) / mezun → TYT, AYT + 12. Sınıf Gelişim İzleme (işlenen AYT konuları).
 * Gelişim izleme sınavlarında soru sayısı değişkendir. "Okul Sınavı" yalnız ortaokulda.
 */
export function sectionChoicesFor(grade: string): SectionGroup[] {
  const auto: SectionGroup = { group: null, options: [{ value: "", label: "Otomatik tespit" }] };
  if (!grade) return [auto];
  const g = grade === "mezun" ? 13 : Number(grade);
  if (g >= 5 && g <= 8) {
    return [auto, { group: null, options: [{ value: "lgs", label: "LGS" }, OKUL_OPTION] }];
  }
  if (g === 9) {
    return [auto, { group: "Gelişim İzleme", options: [{ value: "maarif_9", label: "9. Sınıf Gelişim İzleme" }] }];
  }
  if (g === 10) {
    return [
      auto,
      { group: "Gelişim İzleme", options: [{ value: "maarif_10", label: "10. Sınıf Gelişim İzleme" }] },
      { group: "Maarif", options: [{ value: "maarif_1", label: "Maarif 1. Aşama (TYT)" }] },
    ];
  }
  if (g === 11) {
    return [
      auto,
      { group: "Maarif", options: [{ value: "maarif_1", label: "Maarif 1. Aşama (TYT)" }] },
      { group: "Gelişim İzleme", options: [{ value: "maarif_11", label: "11. Sınıf Gelişim İzleme" }] },
    ];
  }
  return [
    auto,
    { group: "YKS", options: YKS_OPTIONS },
    { group: "Gelişim İzleme", options: [{ value: "gis_12", label: "12. Sınıf Gelişim İzleme (AYT konuları)" }] },
  ];
}

export function ExamImportDialog({
  open,
  onOpenChange,
  studentId,
  editExamId,
  initialFile,
  jobId,
}: {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  /** Verilirse arka planda okunmuş (ya da okunan) işin taslağı açılır. */
  jobId?: number;
  /** Panelde sürükle-bırak ile gelen dosya: seçim adımında hazır bekler. */
  initialFile?: File | null;
  /** Verilirse koç yüzeyi (o öğrenci adına); verilmezse öğrenci kendi adına. */
  studentId?: number;
  /** Verilirse DÜZENLEME modu: kayıtlı içe-aktarım satır satır açılır (PDF
   *  yeniden okunmaz, kredi düşmez); kaydet → mevcut kayıt güncellenir. */
  editExamId?: number;
}) {
  // Dialog yalnız açıkken mount edilir → kapatınca state sıfırlanır
  if (!open) return null;
  return (
    <ImportFlow
      onClose={() => onOpenChange(false)}
      studentId={studentId}
      editExamId={editExamId}
      initialFile={initialFile ?? null}
      initialJobId={jobId ?? null}
    />
  );
}

function ImportFlow({
  onClose,
  studentId,
  editExamId,
  initialFile,
  initialJobId,
}: {
  onClose: () => void;
  studentId?: number;
  editExamId?: number;
  initialFile: File | null;
  initialJobId: number | null;
}) {
  const qc = useQueryClient();
  const editMode = editExamId != null;
  const [step, setStep] = React.useState<Step>(
    editMode || initialJobId != null ? "analyzing" : "pick",
  );
  // Arka plan okuma işi: kimliği + sunucunun bildirdiği aşama metni
  const [jobId, setJobId] = React.useState<number | null>(initialJobId);
  const [jobStage, setJobStage] = React.useState<string | null>(null);
  const aliveRef = React.useRef(true);
  React.useEffect(() => {
    aliveRef.current = true;
    return () => {
      aliveRef.current = false;
    };
  }, []);
  // Beyan (kullanıcı seçimi — boş = otomatik tespit)
  const [declGrade, setDeclGrade] = React.useState("");
  const [declSection, setDeclSection] = React.useState("");
  const [file, setFile] = React.useState<File | null>(null);
  const [draft, setDraft] = React.useState<ExamImportDraft | null>(null);
  const [rows, setRows] = React.useState<EditRow[]>([]);
  const [title, setTitle] = React.useState("");
  const [titleTouched, setTitleTouched] = React.useState(false);
  const [examDate, setExamDate] = React.useState("");
  const [section, setSection] = React.useState("");
  // Karne puanı — okuma şüpheliyse (nete eşit / aralık dışı) BOŞ başlar, koç düzeltir ya da boş bırakır.
  const [scoreText, setScoreText] = React.useState("");
  // Birleşik belge (TG kitapçığı): seçili oturum — yalnız o oturumun soruları
  // kaydedilir; koç ikinci oturum için tekrar "kaydet" yapar (analiz tek, kredi tek).
  const [selectedPart, setSelectedPart] = React.useState<string | null>(null);
  const [result, setResult] = React.useState<ExamImportConfirmResult | null>(null);
  // Mükerrer durumu (sunucu TEK MERKEZ karar verir): önizlemede taslaktan ya da
  // kayıt anındaki 409'dan gelir. exact → "yerine yaz" tek yol; likely → koç seçer.
  const [dup, setDup] = React.useState<ImportDuplicate | null>(null);
  // Analiz adımında yakalanan "aynı PDF" (Gemini'ye gidilmedi, kredi yok).
  const [analyzeDup, setAnalyzeDup] = React.useState<ImportDuplicate | null>(null);
  const [replaced, setReplaced] = React.useState(false);
  const fileRef = React.useRef<HTMLInputElement>(null);

  const multi = (draft?.parts.length ?? 0) > 1;

  function autoTitle(base: string | null, d: ExamImportDraft, part: string | null): string {
    // Birleşik belgede oturum adı eklenir — iki oturum ayrı kayıt olduğundan
    // aynı ad+tarih mükerrer uyarısına takılmasın.
    const t = base ?? "";
    if (d.parts.length <= 1) return t;
    const p = d.parts.find((x) => x.part === part);
    return p ? `${t} — ${p.section_label}` : t;
  }

  function applyDraft(d: ExamImportDraft) {
    const firstPart = d.parts[0]?.part ?? null;
    setDraft(d);
    setRows(d.rows.map((r) => ({ ...r, manually_edited: false })));
    setSelectedPart(firstPart);
    setTitle(autoTitle(d.title, d, firstPart));
    setTitleTouched(false);
    setExamDate(d.exam_date ?? "");
    {
      const si = d.score_info as { score?: unknown; score_issue?: string } | null;
      const raw = si && si.score != null && !si.score_issue ? String(si.score).replace(".", ",") : "";
      setScoreText(raw);
    }
    setSection(d.parts[0]?.section ?? d.section);
    setDup(d.duplicate ?? null);
    setStep("preview");
  }

  function failToPick(e: unknown) {
    if (e instanceof ApiError && e.detail?.code === "duplicate_exam") {
      // Aynı PDF daha önce aktarılmış — okumaya gidilmedi, kredi harcanmadı.
      setAnalyzeDup((e.detail.details as unknown as ImportDuplicate) ?? null);
      setStep("pick");
      return;
    }
    if (e instanceof ApiError && e.detail?.code === "free_exam_quota_exhausted") {
      void qc.invalidateQueries({ queryKey: examImportQuotaKey(studentId) });
      toast.error("Ücretsiz PDF analizi hakkı doldu", {
        description: e.message,
        ...(studentId != null
          ? { action: { label: "Paketi gör", onClick: () => { window.location.href = "/teacher/plan"; } } }
          : {}),
      });
      setStep("pick");
      return;
    }
    const msg = e instanceof ApiError ? e.message : "Belge analiz edilemedi.";
    toast.error("Analiz başarısız", { description: msg });
    setStep("pick");
  }

  /** İş bitene kadar 2,5 sn'de bir yokla; pencere kapanırsa yoklama durur
   *  (okuma sunucuda sürer, bitince her sayfadaki kutu haber verir). */
  async function pollJob(id: number) {
    for (;;) {
      if (!aliveRef.current) return;
      let d;
      try {
        d = await getAiJob(id);
      } catch (e) {
        if (!aliveRef.current) return;
        if (e instanceof ApiError && e.status === 404) {
          toast.error("Bu karne artık bulunamadı.");
          onClose();
          return;
        }
        await new Promise((r) => setTimeout(r, 4000)); // geçici ağ hatası
        continue;
      }
      if (!aliveRef.current) return;
      setJobStage(d.job.stage);
      if (d.job.status === "done" && d.draft) {
        void qc.invalidateQueries({ queryKey: examImportQuotaKey(studentId) });
        void qc.invalidateQueries({ queryKey: aiJobsKey() });
        void aiJobAction(id, "ack").catch(() => undefined); // ekranda gördü
        applyDraft(d.draft);
        return;
      }
      if (d.job.status === "failed") {
        void qc.invalidateQueries({ queryKey: aiJobsKey() });
        void aiJobAction(id, "ack").catch(() => undefined);
        failToPick(new ApiError(422, {
          error: "validation",
          code: d.job.error_code ?? "failed",
          message: d.job.error_message ?? "Karne okunamadı.",
          details: d.job.error_details ?? undefined,
        }));
        setJobId(null);
        return;
      }
      if (d.job.status !== "queued" && d.job.status !== "running") {
        toast.message("Bu karne zaten kaydedilmiş ya da vazgeçilmiş.");
        onClose();
        return;
      }
      await new Promise((r) => setTimeout(r, 2500));
    }
  }

  async function analyze(f: File) {
    setFile(f);
    setAnalyzeDup(null);
    setStep("analyzing");
    setJobStage("Karne yükleniyor");
    const decl = {
      declaredSection: declSection || null,
      declaredGrade:
        declGrade && declGrade !== "mezun" ? Number(declGrade) : null,
    };
    try {
      const job = await createExamImportJob(studentId, f, decl);
      setJobId(job.id);
      setJobStage(job.stage);
      void qc.invalidateQueries({ queryKey: aiJobsKey() });
      await pollJob(job.id);
    } catch (e) {
      if (e instanceof ApiError && e.detail?.code === "job_exists") {
        // Aynı karne zaten okunuyor/okundu — o işe bağlan (yeniden ücret yok)
        const existing = Number((e.detail.details as { job_id?: number } | undefined)?.job_id);
        if (existing) {
          setJobId(existing);
          await pollJob(existing);
          return;
        }
      }
      failToPick(e);
    }
  }

  // Arka plan işinden açıldıysa: taslağı (ya da süren okumayı) yükle
  React.useEffect(() => {
    if (initialJobId == null) return;
    // Zamanlayıcı: StrictMode'daki çift mount'ta tek yoklama başlasın
    const t = window.setTimeout(() => void pollJob(initialJobId), 0);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- yalnız mount'ta (dialog açıkken remount edilir)
  }, []);

  // Düzenleme modu: mount'ta kayıtlı denemeyi taslak olarak yükle (PDF okunmaz)
  React.useEffect(() => {
    if (editExamId == null) return;
    let alive = true;
    getExamImportRows(editExamId)
      .then((d) => { if (alive) applyDraft(d); })
      .catch((e) => {
        if (!alive) return;
        const msg = e instanceof ApiError ? e.message : "Deneme yüklenemedi.";
        toast.error("Düzenleme açılamadı", { description: msg });
        onClose();
      });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- yalnız mount'ta (dialog açıkken remount edilir)
  }, []);

  function switchPart(part: string | null) {
    if (!draft) return;
    setSelectedPart(part);
    const p = draft.parts.find((x) => x.part === part);
    if (p) setSection(p.section);
    if (!titleTouched) setTitle(autoTitle(draft.title, draft, part));
  }

  function editRow(idx: number, patch: Partial<EditRow>) {
    setRows((prev) => prev.map((r, i) =>
      i === idx
        ? { ...r, ...patch, manually_edited: true, is_suspect: false }
        : r,
    ));
  }

  // Birleşik belgede yalnız SEÇİLİ oturumun satırları görünür/kaydedilir
  const activeRows = React.useMemo(
    () => (multi ? rows.filter((r) => r.exam_part === selectedPart) : rows),
    [rows, multi, selectedPart],
  );

  type SaveMode = "normal" | "force" | "replace";

  async function save(mode: SaveMode) {
    if (!draft) return;
    const missing = activeRows.filter((r) => r.result == null).length;
    if (missing > 0) {
      toast.error(`${missing} sorunun sonucu boş`, {
        description: "Sarı işaretli satırlarda Doğru/Yanlış/Boş seçimi yapın.",
      });
      return;
    }
    if (!title.trim() || !examDate) {
      toast.error("Deneme adı ve tarihi zorunlu.");
      return;
    }
    setStep("saving");
    const body = {
      title: title.trim(),
      exam_date: examDate,
      section,
      scope: draft.scope,
      grade_hint: draft.grade_hint,
      score_info: buildScoreInfo(draft.score_info, scoreText),
      force: mode === "force",
      replace_exam_id: mode === "replace" ? (dup?.exam_id ?? null) : null,
      rows: activeRows.map((r): ConfirmRow => ({
        subject_raw: r.subject_raw,
        question_no: r.question_no,
        topic_raw: r.topic_raw,
        topic_id: r.topic_id,
        correct_answer: r.correct_answer,
        student_answer: r.student_answer,
        result: r.result as ImportResultValue,
        is_suspect: r.is_suspect,
        manually_edited: r.manually_edited,
      })),
    };
    try {
      const res = editExamId != null
        ? await updateExamImportRows(editExamId, body)
        : studentId != null
          ? await teacherConfirmExamImport(studentId, body, file, jobId)
          : await studentConfirmExamImport(body, file, jobId);
      applyInvalidate(qc, res.invalidate);
      void qc.invalidateQueries({ queryKey: aiJobsKey() });
      setResult(res.data);
      setReplaced(mode === "replace");
      setStep("done");
    } catch (e) {
      if (e instanceof ApiError && e.detail?.code === "duplicate_exam") {
        // Sunucu karar verdi: exact → yalnız "yerine yaz"; likely → koç seçer.
        setDup((e.detail.details as unknown as ImportDuplicate) ?? dup);
        setStep("preview");
        return;
      }
      const msg = e instanceof ApiError ? e.message : "Kaydedilemedi.";
      toast.error("Kayıt başarısız", { description: msg });
      setStep("preview");
    }
  }

  // canlı toplamlar (düzeltmeler anında yansır; birleşik belgede seçili oturum)
  const tally = React.useMemo(() => {
    const t = { dogru: 0, yanlis: 0, bos: 0, eksik: 0 };
    for (const r of activeRows) {
      if (r.result) t[r.result] += 1;
      else t.eksik += 1;
    }
    const penalty = section === "lgs" ? 3 : 4;
    const net = Math.max(t.dogru - t.yanlis / penalty, 0);
    return { ...t, net: Math.round(net * 100) / 100 };
  }, [activeRows, section]);

  return (
    <Dialog open onOpenChange={(v) => { if (!v && step !== "saving" && (step !== "analyzing" || !editMode)) onClose(); }}>
      <DialogContent
        className="flex max-h-[92vh] max-w-4xl flex-col overflow-hidden p-0"
        // Pencere dışına tıklamak kapatmaz — analiz sonucu kaybolup yeniden
        // okutmak (kredi + dakikalar) gerekiyordu. Kapatma yalnız × ya da Vazgeç.
        onInteractOutside={(e) => e.preventDefault()}
        // Önizlemede Esc de kapatmaz (yanlışlıkla basılınca aynı kayıp)
        onEscapeKeyDown={(e) => {
          if (step !== "pick" && step !== "done" && step !== "analyzing") e.preventDefault();
        }}
      >
        <DialogHeader className="shrink-0 border-b border-border px-5 py-4">
          <DialogTitle className="flex items-center gap-2 text-base">
            <FileUp className="size-4 text-violet-600" aria-hidden />
            {editMode ? "İçe aktarılan denemeyi düzenle" : "Deneme sonucunu PDF'ten aktar"}
            {draft ? (
              <span className="text-xs font-normal text-muted-foreground">
                {draft.section_label}
                {draft.session
                  ? ` · ${draft.session === "sozel" ? "Sözel" : "Sayısal"} oturumu`
                  : draft.scope === "brans" ? " · branş" : ""}
              </span>
            ) : null}
          </DialogTitle>
        </DialogHeader>

        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
          {step === "pick" ? (
            <PickStep
              fileRef={fileRef}
              onPick={(f) => void analyze(f)}
              pendingFile={analyzeDup ? null : initialFile}
              analyzeDup={analyzeDup}
              declGrade={declGrade}
              declSection={declSection}
              onDeclGrade={(v) => {
                setDeclGrade(v);
                setDeclSection("");
              }}
              onDeclSection={setDeclSection}
            />
          ) : null}

          {step === "analyzing" ? (
            <div className="flex flex-col items-center gap-3 py-14 text-center">
              <Loader2 className="size-8 animate-spin text-violet-600" aria-hidden />
              <div className="text-sm font-medium text-foreground">
                {editMode ? "Kayıtlı deneme açılıyor…" : "Karne okunuyor…"}
              </div>
              {!editMode && jobStage ? (
                <div className="text-xs font-medium text-violet-700">{jobStage}</div>
              ) : null}
              <p className="max-w-sm text-xs text-muted-foreground">
                {editMode ? (
                  <>
                    PDF yeniden okunmaz, <b>kredi düşmez</b> — eşleşmemiş konular
                    güncel müfredat sözlüğüyle yeniden denenir.
                  </>
                ) : (
                  <>
                    Uydurmayı önlemek için belge <b>iki kez bağımsız</b> okunur ve
                    sonuçlar karşılaştırılır; 100+ soruluk karnelerde <b>2-5 dakika</b>{" "}
                    sürer. Beklemek zorunda değilsin: pencereyi kapatıp çalışmaya devam
                    edebilir, başka bir karne yükleyebilirsin. Okuma bitince ekranının
                    köşesinde haber vereceğiz.
                  </>
                )}
              </p>
              {!editMode && jobId != null ? (
                <Button variant="outline" className="mt-2" onClick={onClose}>
                  Kapat, arkada okunmaya devam etsin
                </Button>
              ) : null}
            </div>
          ) : null}

          {(step === "preview" || step === "saving") && draft ? (
            <PreviewStep
              draft={draft}
              rows={rows}
              selectedPart={selectedPart}
              multi={multi}
              title={title}
              examDate={examDate}
              section={section}
              dup={dup}
              onTitle={(v) => { setTitle(v); setTitleTouched(true); }}
              onDate={setExamDate}
              scoreText={scoreText}
              onScore={setScoreText}
              onSection={setSection}
              onSwitchPart={switchPart}
              onEditRow={editRow}
            />
          ) : null}

          {step === "done" && result ? (
            <DoneStep result={result} updated={editMode || replaced} studentId={studentId} />
          ) : null}
        </div>

        {/* Sabit alt aksiyon çubuğu */}
        <div className="shrink-0 border-t border-border bg-card px-5 py-3">
          {step === "preview" || step === "saving" ? (
            <div className="flex flex-wrap items-center gap-3">
              <div className="text-xs text-muted-foreground">
                <b className="text-foreground tabular-nums">{tally.net}</b> net ·{" "}
                <span className="text-emerald-700">{tally.dogru}D</span>{" "}
                <span className="text-rose-700">{tally.yanlis}Y</span>{" "}
                <span>{tally.bos}B</span>
                {tally.eksik > 0 ? (
                  <span className="ml-1 text-amber-700">
                    · {tally.eksik} sonuç eksik
                  </span>
                ) : null}
              </div>
              <div className="ml-auto flex flex-wrap gap-2">
                <Button variant="outline" onClick={onClose} disabled={step === "saving"}>
                  Vazgeç
                </Button>
                {dup && !editMode ? (
                  <>
                    {/* Mükerrer: exact → yalnız "yerine yaz" (zorlama YOK);
                        likely → koç "yerine yaz" ya da "ayrı kaydet" seçer. */}
                    <Button
                      onClick={() => void save("replace")}
                      disabled={step === "saving"}
                      className="gap-1.5 bg-amber-600 hover:bg-amber-700"
                    >
                      {step === "saving" ? (
                        <Loader2 className="size-4 animate-spin" aria-hidden />
                      ) : (
                        <RefreshCw className="size-4" aria-hidden />
                      )}
                      Var olanın yerine yaz
                    </Button>
                    {dup.level === "likely" ? (
                      <Button
                        variant="outline"
                        onClick={() => void save("force")}
                        disabled={step === "saving"}
                        className="gap-1.5"
                      >
                        Ayrı deneme olarak kaydet
                      </Button>
                    ) : null}
                  </>
                ) : (
                  <Button
                    onClick={() => void save("normal")}
                    disabled={step === "saving"}
                    className="gap-1.5"
                  >
                    {step === "saving" ? (
                      <Loader2 className="size-4 animate-spin" aria-hidden />
                    ) : (
                      <CheckCircle2 className="size-4" aria-hidden />
                    )}
                    Kontrol ettim, kaydet
                  </Button>
                )}
              </div>
            </div>
          ) : step === "done" ? (
            <div className="flex justify-end">
              <Button onClick={onClose}>Kapat</Button>
            </div>
          ) : (
            <QuotaNote studentId={studentId} />
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}

function PickStep({
  fileRef,
  onPick,
  pendingFile,
  analyzeDup,
  declGrade,
  declSection,
  onDeclGrade,
  onDeclSection,
}: {
  fileRef: React.RefObject<HTMLInputElement | null>;
  onPick: (f: File) => void;
  pendingFile: File | null;
  analyzeDup: ImportDuplicate | null;
  declGrade: string;
  declSection: string;
  onDeclGrade: (v: string) => void;
  onDeclSection: (v: string) => void;
}) {
  const sectionChoices = sectionChoicesFor(declGrade);
  return (
    <div className="space-y-4">
      {analyzeDup ? (
        <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-900">
          <AlertTriangle className="mr-1 inline size-3.5" aria-hidden />
          <b>Bu PDF zaten aktarılmış:</b> <i>{analyzeDup.title}</i> (
          {new Date(analyzeDup.exam_date).toLocaleDateString("tr-TR")}). Belge yeniden
          okunmadı, kredi harcanmadı. Kayıt deneme listesinde duruyor; satırlarını
          düzeltmek için oradaki &quot;Satırları düzelt&quot;i kullan. Başka bir belge
          yüklemek istiyorsan farklı bir dosya seç.
        </div>
      ) : null}
      {/* BEYAN ESAS: sınıf + tür seçilirse tespit bekçiye döner (çelişkide uyarır) */}
      <div className="rounded-md border border-border bg-muted/30 p-3">
        <p className="mb-2 text-xs font-medium text-foreground">
          Denemenin sınıfı ve türünü biliyorsan seç — yanlış tür ihtimali
          sıfırlanır. Bilmiyorsan &quot;Otomatik tespit&quot; bırak.
        </p>
        <div className="grid gap-2 sm:grid-cols-2">
          <label className="text-xs text-muted-foreground">
            Sınıf
            <select
              value={declGrade}
              onChange={(e) => onDeclGrade(e.target.value)}
              className="mt-1 h-9 w-full rounded-md border border-border bg-card px-2 text-sm text-foreground"
            >
              {GRADE_CHOICES.map((c) => (
                <option key={c.value} value={c.value}>{c.label}</option>
              ))}
            </select>
          </label>
          <label className="text-xs text-muted-foreground">
            Sınav türü
            <select
              value={declSection}
              onChange={(e) => onDeclSection(e.target.value)}
              disabled={!declGrade}
              className="mt-1 h-9 w-full rounded-md border border-border bg-card px-2 text-sm text-foreground disabled:opacity-60"
            >
              {sectionChoices.map((grp, i) =>
                grp.group ? (
                  <optgroup key={grp.group} label={grp.group}>
                    {grp.options.map((c) => (
                      <option key={c.value} value={c.value}>{c.label}</option>
                    ))}
                  </optgroup>
                ) : (
                  grp.options.map((c) => (
                    <option key={c.value || `auto-${i}`} value={c.value}>{c.label}</option>
                  ))
                ),
              )}
            </select>
          </label>
        </div>
      </div>
      <input
        ref={fileRef}
        type="file"
        accept="application/pdf"
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) onPick(f);
          e.target.value = "";
        }}
      />
      {pendingFile ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border-2 border-violet-500 bg-violet-600 px-4 py-3 text-white">
          <span className="min-w-0 break-words text-sm">
            <FileUp className="mr-1.5 inline size-4" aria-hidden />
            <b>{pendingFile.name}</b> hazır
          </span>
          <Button
            type="button"
            size="sm"
            className="bg-white text-violet-800 hover:bg-violet-50"
            onClick={() => onPick(pendingFile)}
          >
            Okumaya başla
          </Button>
        </div>
      ) : null}
      <button
        type="button"
        onClick={() => fileRef.current?.click()}
        className="flex w-full flex-col items-center gap-2 rounded-lg border-2 border-dashed border-border bg-muted/30 px-4 py-10 text-sm text-muted-foreground transition hover:border-violet-400 hover:text-foreground"
      >
        <FileUp className="size-8" aria-hidden />
        <span className="font-medium">Deneme sonuç PDF&apos;ini seç</span>
        <span className="text-xs">
          Yayınevi/okul sisteminden aldığın konu analizli sonuç belgesi (≤10 MB)
        </span>
      </button>
      <ul className="space-y-1.5 text-xs text-muted-foreground">
        <li>• Sınav türü (TYT/AYT/LGS/okul) otomatik tanınır — yanlışsa önizlemede değiştirirsin.</li>
        <li>• Yayınevi konu adları <b>senin müfredatına</b> otomatik çevrilir (örn. &quot;İşlem Yeteneği&quot; → &quot;Temel Kavramlar&quot;).</li>
        <li>• Okuma şüpheli olan hücreler <b>sarı</b> işaretlenir; kaydetmeden düzeltebilirsin.</li>
      </ul>
    </div>
  );
}

function PreviewStep({
  draft,
  rows,
  selectedPart,
  multi,
  title,
  examDate,
  section,
  dup,
  onTitle,
  onDate,
  scoreText,
  onScore,
  onSection,
  onSwitchPart,
  onEditRow,
}: {
  scoreText: string;
  onScore: (v: string) => void;
  draft: ExamImportDraft;
  rows: EditRow[];
  selectedPart: string | null;
  multi: boolean;
  title: string;
  examDate: string;
  section: string;
  dup: ImportDuplicate | null;
  onTitle: (v: string) => void;
  onDate: (v: string) => void;
  onSection: (v: string) => void;
  onSwitchPart: (part: string | null) => void;
  onEditRow: (idx: number, patch: Partial<EditRow>) => void;
}) {
  const failing = draft.checks.filter((c) => !c.ok);
  // bilgi: sistemin karne özetine bakarak kendisi düzelttikleri
  const fixedInfo = draft.checks.filter(
    (c) => c.ok && (c.code === "blank_answer_restored" || c.code === "date_from_filename"),
  );
  const stats = draft.match_stats;

  // satırlar ders grubuna göre (orijinal indeks korunur — düzenleme için);
  // birleşik belgede yalnız seçili oturumun satırları
  const groups = React.useMemo(() => {
    const out = new Map<string, { idx: number; row: EditRow }[]>();
    rows.forEach((row, idx) => {
      if (multi && row.exam_part !== selectedPart) return;
      // okul-müfredat sınavında sunum = sınıf dersinin adı (display_subject)
      const key = row.display_subject ?? row.subject_name ?? row.subject_raw ?? "Diğer";
      if (!out.has(key)) out.set(key, []);
      out.get(key)!.push({ idx, row });
    });
    return Array.from(out.entries());
  }, [rows, multi, selectedPart]);

  // Kontrol edilecek satırlar — rozetler bu listeleri açar, satıra götürür.
  // Canlı hesap: koç satırı düzeltince listeden düşer.
  const flagged = React.useMemo(() => {
    const tname = new Map(draft.topic_choices.map((t) => [t.id, t.name]));
    const out: Record<FlagKind, FlagEntry[]> = { suspect: [], none: [], ai: [] };
    for (const [gname, items] of groups) {
      for (const { idx, row } of items) {
        const entry: FlagEntry = {
          idx,
          row,
          gname,
          topicName:
            row.topic_id != null ? (tname.get(row.topic_id) ?? row.topic_name ?? "") : null,
        };
        if (row.is_suspect) out.suspect.push(entry);
        if (row.topic_id == null) out.none.push(entry);
        else if (row.topic_source === "ai" && !row.manually_edited) out.ai.push(entry);
      }
    }
    return out;
  }, [groups, draft.topic_choices]);

  const [pickedKind, setPickedKind] = React.useState<FlagKind | "closed" | null>(null);
  const defaultKind: FlagKind | null =
    flagged.suspect.length > 0 ? "suspect" : flagged.none.length > 0 ? "none" : null;
  const shownKind: FlagKind | null =
    pickedKind === "closed" ? null : (pickedKind ?? defaultKind);
  const toggleKind = (k: FlagKind) => setPickedKind(shownKind === k ? "closed" : k);

  const [jumpIdx, setJumpIdx] = React.useState<number | null>(null);
  const jumpToRow = (idx: number) => {
    document
      .getElementById(`imp-row-${idx}`)
      ?.scrollIntoView({ behavior: "smooth", block: "center" });
    setJumpIdx(idx);
    window.setTimeout(() => setJumpIdx((cur) => (cur === idx ? null : cur)), 2500);
  };

  // konu seçici — ders adına göre gruplu optgroup
  const topicGroups = React.useMemo(() => {
    const m = new Map<string, { id: number; name: string }[]>();
    for (const t of draft.topic_choices) {
      if (!m.has(t.subject_name)) m.set(t.subject_name, []);
      m.get(t.subject_name)!.push({ id: t.id, name: t.name });
    }
    return Array.from(m.entries());
  }, [draft.topic_choices]);

  return (
    <div className="space-y-4">
      {/* Birleşik belge (TG kitapçığı) — oturum seçici */}
      {multi ? (
        <div className="rounded-md border border-cyan-200 bg-cyan-50 px-3 py-2.5">
          <div className="text-xs font-medium text-cyan-900">
            Bu belgede <b>{draft.parts.length} sınav oturumu</b> var — hangisini
            kaydedeceğini seç (diğerini sonra aynı belgeyi seçip tekrar
            kaydedebilirsin; analiz tek yapıldı, tekrar kredi düşmez):
          </div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {draft.parts.map((p) => (
              <button
                key={p.part ?? "tek"}
                type="button"
                onClick={() => onSwitchPart(p.part)}
                className={cn(
                  "rounded-full border px-3 py-1 text-xs font-semibold transition",
                  selectedPart === p.part
                    ? "border-cyan-600 bg-cyan-600 text-white"
                    : "border-cyan-300 bg-card text-cyan-800 hover:bg-cyan-500/10",
                )}
              >
                {p.section_label} · {p.question_count} soru
              </button>
            ))}
          </div>
        </div>
      ) : null}

      {/* Kimlik + tür */}
      <div className="grid gap-2 sm:grid-cols-[1fr_auto_auto]">
        <input
          value={title}
          onChange={(e) => onTitle(e.target.value)}
          placeholder="Deneme adı"
          className="h-9 rounded-md border border-border bg-card px-3 text-sm text-foreground"
          aria-label="Deneme adı"
        />
        <input
          type="date"
          value={examDate}
          onChange={(e) => onDate(e.target.value)}
          className="h-9 rounded-md border border-border bg-card px-2 text-sm text-foreground"
          aria-label="Sınav tarihi"
        />
        <select
          value={section}
          onChange={(e) => onSection(e.target.value)}
          className={cn(
            "h-9 rounded-md border bg-card px-2 text-sm text-foreground",
            draft.confidence === "high" ? "border-border" : "border-amber-400",
          )}
          aria-label="Sınav türü"
        >
          {draft.section_choices.map((c) => (
            <option key={c.value} value={c.value}>{c.label}</option>
          ))}
        </select>
      </div>
      <ScoreField draft={draft} value={scoreText} onChange={onScore} />
      {draft.confidence !== "high" ? (
        <p className="text-xs text-amber-800">
          <AlertTriangle className="mr-1 inline size-3.5" aria-hidden />
          Sınav türünden tam emin olamadım — üstteki seçiciden kontrol et.
        </p>
      ) : null}

      {/* Mükerrer / kontrol uyarıları */}
      {dup ? (
        dup.level === "exact" ? (
          <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-900">
            <AlertTriangle className="mr-1 inline size-3.5" aria-hidden />
            <b>Bu deneme zaten kayıtlı:</b> {dup.reason_label} —{" "}
            <i>{dup.title}</i> ({new Date(dup.exam_date).toLocaleDateString("tr-TR")}).
            İkinci bir kayıt açılmaz; analiz iki kez saymasın. Bu okumayı mevcut
            kaydın <b>yerine yazabilirsin</b> ya da listeden o kaydı düzeltebilirsin.
          </div>
        ) : (
          <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
            <AlertTriangle className="mr-1 inline size-3.5" aria-hidden />
            <b>Bu deneme kayıtlı olabilir:</b> {dup.reason_label} —{" "}
            <i>{dup.title}</i> ({new Date(dup.exam_date).toLocaleDateString("tr-TR")}
            {dup.reason === "near_answers" ? `, cevapların %${Math.round(dup.similarity * 100)}'i aynı` : ""}).
            Aynı denemeyse <b>yerine yaz</b>; gerçekten farklı bir denemeyse ayrı kaydet.
          </div>
        )
      ) : null}
      {failing.length > 0 ? (
        <div className="space-y-2 rounded-lg border border-amber-200 bg-amber-50 p-3">
          <p className="text-xs font-semibold text-amber-950">
            <AlertTriangle className="mr-1 inline size-3.5" aria-hidden />
            Kaydetmeden önce {failing.length === 1 ? "şuna" : `şu ${failing.length} noktaya`} bak:
          </p>
          <ul className="space-y-1.5">
            {failing.map((c) => (
              <li
                key={c.code}
                className="rounded-md bg-white/70 px-2.5 py-1.5 text-xs leading-relaxed text-amber-950"
              >
                <b>{c.label}.</b> {c.detail}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {!draft.exam_date ? (
        <div className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-950">
          <b>Tarih:</b> karnede sınav tarihi yazmıyor — kaydetmeden önce yukarıdaki tarih
          alanına sınavın tarihini gir.
        </div>
      ) : null}
      {fixedInfo.map((c) => (
        <div
          key={c.code}
          className="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-950"
        >
          <CheckCircle2 className="mr-1 inline size-3.5" aria-hidden />
          <b>{c.label}:</b> {c.detail}
        </div>
      ))}

      {/* Eşleşme istatistiği */}
      <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
        <Sparkles className="size-3.5 text-violet-600" aria-hidden />
        <Chip tone="emerald">{stats.alias + stats.auto} otomatik eşleşti</Chip>
        {(["suspect", "none", "ai"] as FlagKind[]).map((k) =>
          flagged[k].length > 0 ? (
            <button
              key={k}
              type="button"
              onClick={() => toggleKind(k)}
              aria-pressed={shownKind === k}
              className={cn(
                "rounded-full px-2 py-0.5 font-medium underline-offset-2 hover:underline",
                shownKind === k ? FLAG_META[k].chipOn : FLAG_META[k].chip,
              )}
            >
              {flagged[k].length} {FLAG_META[k].chipLabel}
            </button>
          ) : null,
        )}
      </div>

      {/* Seçili rozetin satırları — hangi soru, hangi konu; tıkla → satıra git */}
      {shownKind && flagged[shownKind].length > 0 ? (
        <div
          data-section="import:flagged"
          className={cn("rounded-md border px-3 py-2 text-xs", FLAG_META[shownKind].panel)}
        >
          <p className="mb-1.5 font-semibold">{FLAG_META[shownKind].title}</p>
          <ul className="space-y-1">
            {flagged[shownKind].map((e) => (
              <li key={e.idx}>
                <button
                  type="button"
                  onClick={() => jumpToRow(e.idx)}
                  className="flex w-full flex-wrap items-baseline gap-x-1.5 gap-y-0.5 rounded px-1 py-0.5 text-left hover:bg-white/70"
                >
                  <span className="font-semibold tabular-nums">
                    {e.gname} · Soru {e.row.question_no ?? "—"}
                  </span>
                  <span>
                    {shownKind === "suspect" ? (
                      <>
                        {e.row.result == null
                          ? "sonuç okunamadı — doğru/yanlış/boş seç"
                          : "iki okuma birbirini tutmadı — cevapları ve konuyu belgeyle karşılaştır"}
                        {" · "}
                        belgedeki konu: {e.row.topic_raw || "—"}
                        {e.topicName ? ` → ${e.topicName}` : " → eşleşmedi"}
                      </>
                    ) : shownKind === "ai" ? (
                      <>
                        belgede: {e.row.topic_raw || "—"} → <b>{e.topicName}</b>
                      </>
                    ) : (
                      <>belgede: {e.row.topic_raw || "—"} → konu seçilmedi</>
                    )}
                  </span>
                  <span className="underline">satıra git</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {/* Ders grupları — soru tabloları */}
      {groups.map(([gname, items]) => (
        <section key={gname}>
          <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            {gname} <span className="font-normal">({items.length} soru)</span>
          </h4>
          <div className="overflow-x-auto rounded-md border border-border">
            <table className="w-full min-w-[560px] text-xs">
              <thead>
                <tr className="border-b border-border bg-muted/40 text-left text-muted-foreground">
                  <th className="px-2 py-1.5 w-8">No</th>
                  <th className="px-2 py-1.5">Konu (belgede → müfredatta)</th>
                  <th className="px-2 py-1.5 w-14">DC</th>
                  <th className="px-2 py-1.5 w-14">ÖC</th>
                  <th className="px-2 py-1.5 w-28">Sonuç</th>
                </tr>
              </thead>
              <tbody>
                {items.map(({ idx, row }) => {
                  const kind = rowFlagKind(row);
                  return (
                  <tr
                    key={idx}
                    id={`imp-row-${idx}`}
                    data-flag={kind ?? undefined}
                    className={cn(
                      "border-b border-border last:border-0",
                      kind && FLAG_META[kind].row,
                      jumpIdx === idx && "outline outline-2 -outline-offset-2 outline-cyan-600",
                    )}
                  >
                    <td
                      className={cn(
                        "border-l-4 px-2 py-1 tabular-nums text-muted-foreground",
                        kind ? FLAG_META[kind].stripe : "border-l-transparent",
                      )}
                    >
                      {row.question_no ?? "—"}
                    </td>
                    <td className="px-2 py-1">
                      <div className="flex flex-col gap-0.5">
                        <span className="text-muted-foreground">
                          {row.topic_raw || "—"}
                          {row.topic_source && row.topic_source !== "none" ? (
                            <span
                              className={cn(
                                "ml-1 rounded px-1 text-[9px] uppercase",
                                kind === "ai"
                                  ? "bg-violet-600 font-semibold text-white"
                                  : "bg-muted",
                              )}
                            >
                              {SOURCE_LABELS[row.topic_source]}
                            </span>
                          ) : null}
                          {row.is_suspect ? (
                            <span className="ml-1 rounded bg-amber-600 px-1 text-[9px] font-semibold uppercase text-white">
                              şüpheli
                            </span>
                          ) : null}
                        </span>
                        <select
                          value={row.topic_id ?? ""}
                          onChange={(e) =>
                            onEditRow(idx, {
                              topic_id: e.target.value ? Number(e.target.value) : null,
                            })
                          }
                          className={cn(
                            "h-7 w-full max-w-72 rounded border bg-card px-1 text-xs text-foreground",
                            row.topic_id == null
                              ? "border-rose-400"
                              : "border-border",
                          )}
                          aria-label="Müfredat konusu"
                        >
                          <option value="">— eşleşmedi (birikime girmez) —</option>
                          {topicGroups.map(([sname, topics]) => (
                            <optgroup key={sname} label={sname}>
                              {topics.map((t) => (
                                <option key={t.id} value={t.id}>{t.name}</option>
                              ))}
                            </optgroup>
                          ))}
                        </select>
                      </div>
                    </td>
                    <td className="px-2 py-1">
                      <AnswerInput
                        value={row.correct_answer}
                        onChange={(v) => onEditRow(idx, { correct_answer: v })}
                        label="Doğru cevap"
                      />
                    </td>
                    <td className="px-2 py-1">
                      <AnswerInput
                        value={row.student_answer}
                        onChange={(v) => onEditRow(idx, { student_answer: v })}
                        label="Öğrenci cevabı"
                      />
                    </td>
                    <td className="px-2 py-1">
                      <select
                        value={row.result ?? ""}
                        onChange={(e) =>
                          onEditRow(idx, {
                            result: (e.target.value || null) as ImportResultValue | null,
                          })
                        }
                        className={cn(
                          "h-7 w-full rounded border bg-card px-1 text-xs font-medium",
                          row.result ? RESULT_TONE[row.result] : "border-amber-400 text-amber-700",
                          "border-border",
                        )}
                        aria-label="Sonuç"
                      >
                        <option value="">— seç —</option>
                        {(Object.keys(RESULT_LABELS) as ImportResultValue[]).map((k) => (
                          <option key={k} value={k}>{RESULT_LABELS[k]}</option>
                        ))}
                      </select>
                    </td>
                  </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      ))}

      <p className="text-[11px] text-muted-foreground">
        <b>Sarı</b> satır: iki okuma birbirini tutmadı ya da sonuç okunamadı —
        belgeyle karşılaştırıp düzelt. <b>Kırmızı</b> satır: konu eşleşmedi, elle seç.{" "}
        <b>Mor</b> satır: konuyu yapay zekâ seçti, göz at. Konu düzeltmelerin <b>öğrenilir</b>:
        aynı yayınevi etiketi bir daha geldiğinde otomatik doğru eşleşir.
      </p>
    </div>
  );
}

function AnswerInput({
  value,
  onChange,
  label,
}: {
  value: string | null;
  onChange: (v: string | null) => void;
  label: string;
}) {
  return (
    <input
      value={value ?? ""}
      onChange={(e) => {
        const v = e.target.value.trim().toUpperCase().slice(0, 2);
        onChange(v || null);
      }}
      placeholder="—"
      maxLength={2}
      className="h-7 w-10 rounded border border-border bg-card px-1 text-center text-xs font-semibold text-foreground uppercase"
      aria-label={label}
    />
  );
}

function DoneStep({
  result,
  updated,
  studentId,
}: {
  result: ExamImportConfirmResult;
  updated?: boolean;
  studentId?: number;
}) {
  return (
    <div className="py-6 text-center">
      <CheckCircle2 className="mx-auto size-10 text-emerald-500" aria-hidden />
      <h3 className="mt-3 text-base font-semibold text-foreground">
        {updated ? "Deneme güncellendi" : "Deneme kaydedildi"}
      </h3>
      <p className="mt-1 text-sm text-muted-foreground">
        {result.title} · {result.section_label} ·{" "}
        {new Date(result.exam_date).toLocaleDateString("tr-TR")}
      </p>
      <div className="mx-auto mt-4 grid max-w-md grid-cols-4 gap-3">
        <Stat label="Net" value={String(result.net)} tone="cyan" />
        <Stat label="Doğru" value={String(result.total_correct)} tone="emerald" />
        <Stat label="Yanlış" value={String(result.total_wrong)} tone="rose" />
        <Stat label="Boş" value={String(result.total_blank)} tone="slate" />
      </div>
      <p className="mx-auto mt-4 max-w-md text-xs text-muted-foreground">
        {result.question_count} sorunun {result.matched_topic_count}&apos;i müfredat
        konusuna bağlandı — konu bazlı hata birikimi bu denemeyle güncellendi.
        {result.wrong_topic_ids.length > 0
          ? ` ${result.wrong_topic_ids.length} konuda yanlış var.`
          : ""}
      </p>
      {result.total_wrong > 0 ? (
        <div className="mt-4 flex flex-col items-center gap-1.5">
          <ArchiveExamWrongsButton
            examId={result.exam_id}
            studentId={studentId}
            wrongCount={result.total_wrong}
          />
          <p className="text-[11px] text-muted-foreground">
            Yanlışlar arşive girer ve aralıklı tekrar kuyruğunda yeniden çözülür.
          </p>
        </div>
      ) : null}
    </div>
  );
}

function Chip({
  tone,
  children,
}: {
  tone: "emerald" | "violet" | "amber";
  children: React.ReactNode;
}) {
  const cls = {
    emerald: "bg-emerald-50 text-emerald-800",
    violet: "bg-violet-50 text-violet-800",
    amber: "bg-amber-50 text-amber-800",
  }[tone];
  return (
    <span className={cn("rounded-full px-2 py-0.5 font-medium", cls)}>{children}</span>
  );
}

function Stat({
  label,
  value,
  tone,
}: {
  label: string;
  value: string;
  tone: "cyan" | "emerald" | "rose" | "slate";
}) {
  const cls = {
    cyan: "text-cyan-700",
    emerald: "text-emerald-700",
    rose: "text-rose-700",
    slate: "text-foreground",
  }[tone];
  return (
    <div className="rounded-md border border-border bg-card px-2 py-2">
      <div className={cn("text-xl font-semibold tabular-nums", cls)}>{value}</div>
      <div className="text-[11px] text-muted-foreground">{label}</div>
    </div>
  );
}


/** Alt bilgi: ücretsiz pakette kalan PDF analizi hakkı / ücretli pakette kredi. */
function QuotaNote({ studentId }: { studentId?: number }) {
  const { data } = useQuery({
    queryKey: examImportQuotaKey(studentId),
    queryFn: () => getExamImportQuota(studentId),
    staleTime: 30_000,
  });
  if (data?.free_mode) {
    const coach = studentId != null;
    return (
      <div
        className={cn(
          "rounded-lg border px-3 py-2 text-xs",
          data.left > 0
            ? "border-cyan-200 bg-cyan-50 text-cyan-900"
            : "border-amber-200 bg-amber-50 text-amber-900",
        )}
      >
        {data.left > 0 ? (
          <>
            <b>Ücretsiz paket:</b> {data.quota} PDF analizi hakkının{" "}
            <b>{data.left}</b> tanesi kaldı. Kredi düşmez.
          </>
        ) : (
          <>
            {coach ? "Ücretsiz paketteki" : "Koçunun ücretsiz paketindeki"} {data.quota} PDF
            analizi hakkı doldu.{" "}
            {coach ? (
              <a href="/teacher/plan" className="font-semibold underline">
                Paketini yükselt
              </a>
            ) : (
              "Deneme sonucunu elle girebilirsin."
            )}
          </>
        )}
      </div>
    );
  }
  return (
    <p className="text-[11px] text-muted-foreground">
      <ShieldCheck className="mr-1 inline size-3.5" aria-hidden />
      Belge yapay zekâ ile işlenir (Google Gemini) · analiz{" "}
      <b>{data?.credits_per_import ?? 6} kredi</b> (koç havuzundan) · kayıttan önce her
      satırı kontrol edip düzeltebilirsin.
    </p>
  );
}


/** Karne puanı (2026-11-11): şüpheli okumada kırmızı çerçeve + neden + "boş bırakabilirsin". */
function ScoreField({ draft, value, onChange }: {
  draft: ExamImportDraft; value: string; onChange: (v: string) => void;
}) {
  const si = draft.score_info as { score?: unknown; score_issue?: string; score_read?: unknown } | null;
  const issue = si?.score_issue ?? null;
  if (!si || (si.score == null && !issue)) return null;
  const bad = issue != null && value.trim() === String(si.score_read ?? "").replace(".", ",");
  return (
    <div className={cn("rounded-md border px-3 py-2", issue ? "border-rose-300 bg-rose-50" : "border-border bg-card")}>
      <label className="flex flex-wrap items-center gap-2 text-sm">
        <span className={cn("font-medium", issue ? "text-rose-900" : "text-foreground")}>Karnedeki puan</span>
        <input
          value={value}
          onChange={(e) => onChange(e.target.value)}
          inputMode="decimal"
          placeholder={issue ? "karnede puan yoksa boş bırak" : "ör. 465,63"}
          aria-label="Karnedeki puan"
          aria-invalid={bad || undefined}
          className={cn(
            "h-8 w-44 rounded-md border bg-card px-2 text-sm text-foreground",
            issue ? "border-rose-500 ring-1 ring-rose-300" : "border-border",
          )}
        />
      </label>
      {issue ? (
        <p className="mt-1 text-xs text-rose-900">
          <AlertTriangle className="mr-1 inline size-3.5" aria-hidden />
          {issue} Karnede puan yazıyorsa buraya gir; yazmıyorsa boş bırak — deneme yine kaydedilir.
        </p>
      ) : null}
    </div>
  );
}

function buildScoreInfo(info: unknown, text: string): Record<string, unknown> | null {
  const base = { ...((info as Record<string, unknown> | null) ?? {}) };
  delete base.score_issue;
  delete base.score_read;
  const t = text.trim().replace(",", ".");
  const n = t ? Number(t) : NaN;
  if (Number.isFinite(n)) base.score = n;
  else {
    base.score = null;
    base.rank_overall = base.rank_overall ?? null;
  }
  return Object.keys(base).length ? base : null;
}

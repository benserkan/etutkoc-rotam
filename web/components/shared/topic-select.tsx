"use client";

import * as React from "react";
import { ChevronDown, Search } from "lucide-react";
import { Popover } from "radix-ui";

import { cn } from "@/lib/utils";

/**
 * Aramalı konu seçici (deneme karnesi önizlemesi + "Satırları düzelt").
 * Konular ders içinde A'dan Z'ye; satırın kendi dersi en üstte. Arama Türkçe
 * harf duyarsız ve sözcük bazlı ("musa", "din musa"). Konu adı kırpılmaz.
 */
export interface TopicOption {
  id: number;
  name: string;
  subject_name: string;
  grade_level?: number | null;
}

interface TopicGroup {
  subject: string;
  topics: TopicOption[];
  /** Derste birden çok sınıfın konusu varsa satırda sınıf yazılır. */
  showGrade: boolean;
}

const FOLD: Record<string, string> = {
  ç: "c", ğ: "g", ı: "i", ö: "o", ş: "s", ü: "u", â: "a", î: "i", û: "u",
};

function fold(s: string): string {
  return s
    .toLocaleLowerCase("tr")
    .replace(/[çğıöşüâîû]/g, (c) => FOLD[c] ?? c)
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
}

/** Ders gruplarını bir kez kur (tablodaki bütün satırlar paylaşır). */
export function buildTopicGroups(options: TopicOption[]): TopicGroup[] {
  const m = new Map<string, TopicOption[]>();
  for (const t of options) {
    const list = m.get(t.subject_name);
    if (list) list.push(t);
    else m.set(t.subject_name, [t]);
  }
  return Array.from(m.entries()).map(([subject, topics]) => ({
    subject,
    topics: [...topics].sort(
      (a, b) => a.name.localeCompare(b.name, "tr", { numeric: true })
        || (b.grade_level ?? 0) - (a.grade_level ?? 0),
    ),
    showGrade: new Set(topics.map((t) => t.grade_level ?? 0)).size > 1,
  }));
}

export function TopicSelect({
  groups, value, subjectName, onChange,
}: {
  groups: TopicGroup[];
  value: number | null;
  /** Satırın dersi — listede en üste alınır. */
  subjectName: string | null;
  onChange: (id: number | null) => void;
}) {
  const [open, setOpen] = React.useState(false);
  const selected = React.useMemo(() => {
    for (const g of groups) {
      const t = g.topics.find((x) => x.id === value);
      if (t) return t;
    }
    return null;
  }, [groups, value]);

  return (
    // modal: pencere (Dialog) içindeyken listede tekerlekle kaydırma çalışsın
    <Popover.Root open={open} onOpenChange={setOpen} modal>
      <Popover.Trigger asChild>
        <button
          type="button"
          aria-label="Müfredat konusu"
          className={cn(
            "flex min-h-7 w-full max-w-72 items-center justify-between gap-1 rounded border bg-card px-1.5 py-0.5 text-left text-xs text-foreground",
            "focus-visible:outline-2 focus-visible:outline-cyan-600",
            selected ? "border-border" : "border-rose-400",
          )}
        >
          <span className="break-words">
            {selected ? selected.name : "— eşleşmedi · konu seç —"}
          </span>
          <ChevronDown className="size-3.5 shrink-0 text-muted-foreground" aria-hidden />
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          align="start"
          sideOffset={4}
          collisionPadding={12}
          className="z-[60] w-[min(24rem,calc(100vw-1.5rem))] rounded-md border border-border bg-popover text-popover-foreground shadow-lg"
        >
          <TopicList
            groups={groups}
            value={value}
            firstSubject={selected?.subject_name ?? subjectName}
            onPick={(id) => {
              if (id !== value) onChange(id);
              setOpen(false);
            }}
          />
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

function TopicList({
  groups, value, firstSubject, onPick,
}: {
  groups: TopicGroup[];
  value: number | null;
  firstSubject: string | null;
  onPick: (id: number | null) => void;
}) {
  const listId = React.useId();
  const [query, setQuery] = React.useState("");
  const listRef = React.useRef<HTMLDivElement>(null);

  const visible = React.useMemo(() => {
    const words = fold(query).split(" ").filter(Boolean);
    const ordered = [...groups].sort(
      (a, b) => Number(b.subject === firstSubject) - Number(a.subject === firstSubject),
    );
    if (words.length === 0) return ordered;
    return ordered
      .map((g) => {
        const subj = fold(g.subject);
        return {
          ...g,
          topics: g.topics.filter((t) => {
            const hay = ` ${fold(t.name)} ${subj}`;
            return words.every((w) => hay.includes(` ${w}`))
              // sözcük başı tutmazsa ad içinde ara ("kürsi" → "el-Kürsi" gibi)
              || fold(t.name).includes(words.join(" "));
          }),
        };
      })
      .filter((g) => g.topics.length > 0);
  }, [groups, query, firstSubject]);

  const flat = React.useMemo(() => visible.flatMap((g) => g.topics), [visible]);
  const [active, setActive] = React.useState<number | null>(value);
  const activeId = flat.some((t) => t.id === active)
    ? active
    : query ? (flat[0]?.id ?? null) : null;

  // açılışta seçili konu, gezerken vurgulu konu görünür kalsın
  React.useEffect(() => {
    if (activeId == null) return;
    listRef.current
      ?.querySelector(`[data-topic-id="${activeId}"]`)
      ?.scrollIntoView({ block: "nearest" });
  }, [activeId]);

  function onKeyDown(e: React.KeyboardEvent) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (flat.length === 0) return;
      const i = flat.findIndex((t) => t.id === activeId);
      const next = e.key === "ArrowDown"
        ? Math.min(i + 1, flat.length - 1)
        : Math.max(i - 1, 0);
      setActive(flat[next].id);
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (activeId != null) onPick(activeId);
    }
  }

  return (
    <div>
      <div className="flex items-center gap-2 border-b border-border px-2">
        <Search className="size-4 shrink-0 text-muted-foreground" aria-hidden />
        <input
          autoFocus
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder="Konu ara (ör. musa)"
          aria-label="Konu ara"
          role="combobox"
          aria-expanded
          aria-controls={listId}
          aria-activedescendant={activeId != null ? `${listId}-${activeId}` : undefined}
          className="h-10 w-full bg-transparent text-base outline-none placeholder:text-muted-foreground sm:text-sm"
        />
      </div>
      <div
        ref={listRef}
        id={listId}
        role="listbox"
        aria-label="Konular"
        className="max-h-72 overflow-y-auto overscroll-contain pb-1"
      >
        {visible.map((g) => (
          <div key={g.subject} role="group" aria-label={g.subject}>
            <div className="sticky top-0 bg-muted px-2 py-1 text-xs font-semibold text-foreground">
              {g.subject}
            </div>
            {g.topics.map((t) => (
              <button
                key={t.id}
                type="button"
                id={`${listId}-${t.id}`}
                data-topic-id={t.id}
                role="option"
                aria-selected={t.id === value}
                tabIndex={-1}
                onMouseMove={() => setActive(t.id)}
                onClick={() => onPick(t.id)}
                className={cn(
                  "flex w-full items-baseline justify-between gap-2 px-2 py-1.5 text-left text-sm",
                  t.id === activeId && "bg-accent text-accent-foreground",
                  t.id === value && "font-semibold",
                )}
              >
                <span className="break-words">{t.name}</span>
                {g.showGrade && t.grade_level ? (
                  <span className="shrink-0 text-xs font-normal text-muted-foreground">
                    {t.grade_level}. sınıf
                  </span>
                ) : null}
              </button>
            ))}
          </div>
        ))}
        {flat.length === 0 ? (
          <p className="px-3 py-4 text-sm text-muted-foreground">
            Bu aramaya uyan konu yok. Daha kısa bir sözcük dene.
          </p>
        ) : null}
      </div>
      <button
        type="button"
        onClick={() => onPick(null)}
        className="w-full border-t border-border px-2 py-2 text-left text-xs text-muted-foreground hover:bg-accent hover:text-accent-foreground"
      >
        Konusuz bırak (nete sayılır, konu analizine girmez)
      </button>
    </div>
  );
}

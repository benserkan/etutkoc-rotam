"""Tür tür çalışma özeti — TEK MERKEZ (2026-12-07).

Sorun: analitik yüzeyler yalnız TEST sayıyordu. Beril'in son 30 gününde 53 görevin 15'i
testti; soru sayılı görevler, denemeler, videolar ve diğer etkinlikler ekranda yoktu,
"7 günde 0 test" satırı çalışmayan öğrenci izlenimi veriyordu.

Kural (koç onayı): türler TEK SAYIYA ÇEVRİLMEZ (1 test ≠ N soru). Üç katman:
  1. Ortak ölçü GÖREV: yapılan / verilen görev (her türü kapsar).
  2. Her tür KENDİ BİRİMİYLE: test · soru · sayfa · deneme · video · etkinlik.
     Yalnız o dönemde VERİLMİŞ türler listelenir.
  3. Ders kırılımı aynı türlerle.

Sınıflama `gorev_stats.classify_gorev` üstüne kurulur (DENEME≠TEST korunur).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy.orm import Session, joinedload

from app.models import Task, TaskBookItem, TaskType, User
from app.services import gorev_stats

# anahtar → (etiket, birim)
KIND_META: dict[str, tuple[str, str]] = {
    "test": ("Test", "test"),
    "soru": ("Soru sayılı görev", "soru"),
    "sayfa": ("Sayfa sayılı görev", "sayfa"),
    "deneme": ("Deneme", "deneme"),
    "video": ("Video", "video"),
    "etkinlik": ("Diğer etkinlik", "etkinlik"),
}
KIND_ORDER = ["test", "soru", "sayfa", "deneme", "video", "etkinlik"]


@dataclass
class KindTotal:
    key: str
    label: str
    unit: str
    planned: int = 0        # birim cinsinden verilen
    done: int = 0           # birim cinsinden yapılan
    tasks: int = 0          # bu türdeki görev sayısı
    tasks_done: int = 0

    @property
    def pct(self) -> int | None:
        return round(100 * min(self.done, self.planned) / self.planned) if self.planned else None


@dataclass
class WorkBucket:
    gorev_total: int = 0
    gorev_done: int = 0
    kinds: dict[str, KindTotal] = field(default_factory=dict)
    extra_questions: int = 0   # kalemsiz göreve öğrencinin yazdığı "çözdüğüm soru"

    @property
    def gorev_pct(self) -> int | None:
        return round(100 * self.gorev_done / self.gorev_total) if self.gorev_total else None

    def kind_list(self) -> list[KindTotal]:
        return [self.kinds[k] for k in KIND_ORDER if k in self.kinds]

    def _k(self, key: str) -> KindTotal:
        if key not in self.kinds:
            label, unit = KIND_META[key]
            self.kinds[key] = KindTotal(key=key, label=label, unit=unit)
        return self.kinds[key]

    def add(self, key: str, planned: int, done: int, task_done: bool) -> None:
        k = self._k(key)
        k.planned += planned
        k.done += done
        k.tasks += 1
        k.tasks_done += 1 if task_done else 0


@dataclass
class SubjectWorkRow:
    subject_id: int          # 0 = derse bağlanamayan görevler
    name: str
    bucket: WorkBucket = field(default_factory=WorkBucket)


@dataclass
class WorkSummary:
    window_days: int
    total: WorkBucket
    subjects: list[SubjectWorkRow]

    @property
    def dominant(self) -> KindTotal | None:
        """Öğrencinin bu dönemde en çok GÖREV aldığı tür (kısa okuma bununla konuşur)."""
        ks = self.total.kind_list()
        return max(ks, key=lambda k: (k.tasks, -KIND_ORDER.index(k.key))) if ks else None


def task_kind(task: Task) -> str:
    """Görevin türü: test | soru | sayfa | deneme | video | etkinlik."""
    cat = gorev_stats.classify_gorev(task)
    if cat == "test":
        return "test"
    if cat in ("deneme", "tam_deneme"):
        return "deneme"
    units = {gorev_stats.item_unit(it) for it in (task.book_items or [])
             if getattr(it, "unit", None) in ("soru", "sayfa")}
    if "soru" in units:
        return "soru"
    if "sayfa" in units:
        return "sayfa"
    if task.type == TaskType.VIDEO:
        return "video"
    return "etkinlik"


def task_amounts(task: Task, kind: str) -> tuple[int, int]:
    """(verilen, yapılan) — türün kendi biriminde."""
    if kind in ("test", "soru", "sayfa"):
        want = kind
        p = d = 0
        for it in task.book_items or []:
            if kind == "test":
                if not gorev_stats.item_is_test(it):
                    continue
            elif gorev_stats.item_unit(it) != want:
                continue
            p += int(it.planned_count or 0)
            d += int(it.completed_count or 0)
        return p, d
    if kind == "deneme":
        return gorev_stats.deneme_units(task)
    return 1, (1 if gorev_stats.gorev_done(task) else 0)


def _norm(s: str) -> str:
    return " ".join((s or "").replace("İ", "i").replace("I", "ı").lower().split())


def _title_subject_name(task: Task) -> str | None:
    t = (task.title or "").strip()
    for sep in (" · ", "·"):
        if sep in t:
            head = t.split(sep, 1)[0].strip()
            return head or None
    return None


def summarize_tasks(tasks: list[Task], *, window_days: int,
                    name_index: dict[str, tuple[int, str]] | None = None) -> WorkSummary:
    """Saf özet. `name_index`: normalize ders adı → (id, ad) — başlık önekinden ders çözmek için."""
    total = WorkBucket()
    rows: dict[int, SubjectWorkRow] = {}
    name_index = dict(name_index or {})

    # önce kesin dersleri tanı (başlık öneki bunlara bağlanabilsin)
    firm: dict[int, tuple[int, str]] = {}
    for t in tasks:
        s = gorev_stats.primary_subject(t) or (t.topic.subject if getattr(t, "topic", None) is not None else None)
        if s is not None:
            firm[t.id] = (s.id, s.name)
            name_index.setdefault(_norm(s.name), (s.id, s.name))

    for t in tasks:
        kind = task_kind(t)
        planned, done = task_amounts(t, kind)
        tdone = gorev_stats.gorev_done(t)
        subj = firm.get(t.id)
        if subj is None:
            head = _title_subject_name(t)
            subj = name_index.get(_norm(head)) if head else None
        sid, sname = subj if subj else (0, "Derse bağlı olmayan görevler")
        row = rows.setdefault(sid, SubjectWorkRow(subject_id=sid, name=sname))
        for b in (total, row.bucket):
            b.gorev_total += 1
            b.gorev_done += 1 if tdone else 0
            b.add(kind, planned, done, tdone)
            if not t.book_items:
                b.extra_questions += int(getattr(t, "solved_count", 0) or 0)

    ordered = sorted(rows.values(), key=lambda r: (r.subject_id == 0, -r.bucket.gorev_total, r.name.lower()))
    return WorkSummary(window_days=window_days, total=total, subjects=ordered)


def compute_work(db: Session, student: User, *, today: date | None = None, days: int = 30,
                 settle_today: bool = True) -> WorkSummary:
    """Son `days` günün (bugün dahil) yayınlanmış görevlerinden tür tür özet.

    `settle_today`: bugünün henüz yapılmamış görevleri paydaya girmez (gün sürüyor).
    """
    today = today or date.today()
    start = today - timedelta(days=days - 1)
    tasks = (
        db.query(Task)
        .options(
            joinedload(Task.book_items).joinedload(TaskBookItem.book),
            joinedload(Task.book_items).joinedload(TaskBookItem.topic),
        )
        .filter(Task.student_id == student.id, Task.date >= start, Task.date <= today,
                Task.is_draft.is_(False))
        .all()
    )
    if settle_today:
        tasks = gorev_stats.settled_tasks(tasks, today)
    index: dict[str, tuple[int, str]] = {}
    try:
        from app.services.curriculum_progress import _applicable_subjects

        for s in _applicable_subjects(db, student, student.teacher_id):
            index.setdefault(_norm(s.name), (s.id, s.name))
    except Exception:  # noqa: BLE001 — ders listesi best-effort
        pass
    return summarize_tasks(tasks, window_days=days, name_index=index)


def headline(ws: WorkSummary) -> str:
    """Tek cümle: "42/53 görev · 19/31 test · 90/180 soru · 4/4 deneme"."""
    t = ws.total
    if not t.gorev_total:
        return f"Son {ws.window_days} günde verilmiş görev yok."
    parts = [f"{t.gorev_done}/{t.gorev_total} görev"]
    for k in t.kind_list():
        parts.append(f"{k.done}/{k.planned} {k.unit}")
    return " · ".join(parts)

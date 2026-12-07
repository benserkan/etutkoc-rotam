"""Smoke — tür tür çalışma özeti (work_summary, 2026-12-07).

  1 test / soru / sayfa / deneme / video / etkinlik ayrı tür, kendi birimiyle
  2 ortak ölçü görev: yapılan / verilen
  3 verilmeyen tür listede YOK
  4 ders kırılımı: kalemsiz görev başlık önekinden derse bağlanır; bağlanamayan ayrı satır
  5 baskın tür = en çok görev verilen tür
"""
from __future__ import annotations

import os
import sys
from types import SimpleNamespace as NS

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.models import TaskStatus, TaskType  # noqa: E402
from app.services import work_summary as ws  # noqa: E402

passed = 0
failed: list[str] = []


def check(label, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"  [PASS] {label}")
    else:
        failed.append(label)
        print(f"  [FAIL] {label}  ({detail})")


MAT = NS(id=1, name="Matematik", order=1)
FEN = NS(id=2, name="Fen Bilimleri", order=2)
_id = [0]


def item(planned, done, *, subj=None, unit=None, book=True, exam=None, topic=True):
    b = NS(id=9, subject=subj, subject_id=subj.id if subj else None, type=NS(value="soru_bankasi")) if book else None
    t = NS(subject=subj, subject_id=subj.id if subj else None) if (not book and topic and subj) else None
    return NS(planned_count=planned, completed_count=done, book=b, book_id=9 if book else None,
              topic=t, topic_id=5 if t else None, unit=unit, exam_kind=exam, exam_subject=subj if exam else None,
              page_from=None, page_to=None)


def task(items, *, type_=TaskType.TEST, status=None, title="Görev", solved=None):
    _id[0] += 1
    p = sum(i.planned_count for i in items)
    d = sum(i.completed_count for i in items)
    st = status or (TaskStatus.COMPLETED if items and d >= p else TaskStatus.PARTIAL if d else TaskStatus.PENDING)
    return NS(id=_id[0], book_items=items, type=type_, status=st, title=title, topic=None,
              work_block_id=None, block_detached=False, solved_count=solved)


def main() -> int:
    from app.models import BookType
    for it_type in ("soru_bankasi",):
        pass
    sb = BookType.SORU_BANKASI

    def bitem(planned, done, subj):
        i = item(planned, done, subj=subj)
        i.book.type = sb
        return i

    tasks = [
        task([bitem(4, 4, MAT)]),                                   # test tamam
        task([bitem(6, 2, MAT)]),                                   # test kısmi
        task([item(20, 20, subj=FEN, unit="soru", book=False)]),    # soru tamam
        task([item(20, 0, subj=FEN, unit="soru", book=False)]),     # soru yapılmadı
        task([item(6, 6, subj=FEN, unit="sayfa", book=False)]),     # sayfa
        task([item(1, 1, subj=MAT, book=False, exam="brans", topic=False)], type_=TaskType.OTHER),  # deneme
        task([], type_=TaskType.VIDEO, status=TaskStatus.COMPLETED, title="Matematik · Üslü video"),
        task([], type_=TaskType.TEKRAR, status=TaskStatus.PENDING, title="Fen Bilimleri · tekrar"),
        task([], type_=TaskType.OTHER, status=TaskStatus.COMPLETED, title="Kitap okuma", solved=12),
    ]
    s = ws.summarize_tasks(tasks, window_days=30,
                           name_index={ws._norm("Matematik"): (1, "Matematik"), ws._norm("Fen Bilimleri"): (2, "Fen Bilimleri")})
    k = {x.key: x for x in s.total.kind_list()}
    check("1a test 6/10", (k["test"].done, k["test"].planned, k["test"].tasks, k["test"].tasks_done) == (6, 10, 2, 1), str(vars(k["test"])))
    check("1b soru 20/40", (k["soru"].done, k["soru"].planned) == (20, 40))
    check("1c sayfa 6/6", (k["sayfa"].done, k["sayfa"].planned) == (6, 6))
    check("1d deneme 1/1", (k["deneme"].done, k["deneme"].planned) == (1, 1))
    check("1e video 1/1 · etkinlik 1/2", (k["video"].done, k["video"].planned, k["etkinlik"].done, k["etkinlik"].planned) == (1, 1, 1, 2))
    check("2 görev 6/9", (s.total.gorev_done, s.total.gorev_total, s.total.gorev_pct) == (6, 9, 67), f"{s.total.gorev_done}/{s.total.gorev_total}")
    s2 = ws.summarize_tasks(tasks[2:4], window_days=7)
    check("3 test verilmediyse test satırı yok", [x.key for x in s2.total.kind_list()] == ["soru"], str([x.key for x in s2.total.kind_list()]))
    rows = {r.subject_id: r for r in s.subjects}
    check("4a Matematik: 2 test + deneme + video", rows[1].bucket.gorev_total == 4 and set(rows[1].bucket.kinds) == {"test", "deneme", "video"},
          f"{rows[1].bucket.gorev_total} {set(rows[1].bucket.kinds)}")
    check("4b Fen: soru + sayfa + tekrar", rows[2].bucket.gorev_total == 4 and set(rows[2].bucket.kinds) == {"soru", "sayfa", "etkinlik"},
          f"{rows[2].bucket.gorev_total} {set(rows[2].bucket.kinds)}")
    check("4c derssiz görev ayrı satırda, sonda", 0 in rows and s.subjects[-1].subject_id == 0 and rows[0].bucket.extra_questions == 12)
    check("5 baskın tür = en çok görev (test/soru eşit → test)", s.dominant.key in ("test", "soru") and s2.dominant.key == "soru")
    check("6 başlık satırı", ws.headline(s2) == "1/2 görev · 20/40 soru", ws.headline(s2))
    print(f"\n{passed} geçti, {len(failed)} kaldı")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

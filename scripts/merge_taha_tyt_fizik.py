"""Taha #84 — elle açılmış "345 TYT Fizik" (#223) → katalogdan gelen "345 TYT Fizik Soru Bankası" (#353).

Kuru çalışma varsayılan; `--apply` yazar. (2026-12-07, koç kararı)

Kural:
  · Görev kalemleri konusu uyuşan katalog bölümüne, sırayla taşınır (geçmiş korunur).
  · Katalog bölümünde koç daha önce "çözüldü" (elle) işaretlemişse ÇİFT SAYILMAZ:
    çözülen = max(mevcut, taşınan görev toplamı); elle kısım = çözülen − görev toplamı.
    Görev toplamı bölüm sayısını aşarsa aşım görünür kalır (ör. 10/7).
  · "Hareket ve Kuvvet" → Hareket · "İş, Güç ve Enerji" → Enerji · "Isı ve Sıcaklık" → aynı ad.
  · Dalgalar (10 çözülen): Yay Dalgaları 6 → Su Dalgaları 4 (görev kalemi bölünür).
    Havuz kalemi #92 Su Dalgaları'na bağlanır (kalan 5 oradan işaretlenir).
  · Eski kitabın ataması, ilerlemesi, bağımsız çalışma kaydı ve (başka kullanan yoksa) kendisi silinir.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.models import (  # noqa: E402
    Book, BookSection, PoolItem, SectionProgress, StudentBook, Task, TaskBookItem,
)
from app.services import task_titles  # noqa: E402

STUDENT, OLD, NEW = 84, 223, 353
MAP = {
    "Fizik Bilimine Giriş": "Fizik Bilimine Giriş",
    "Madde ve Özellikleri": "Madde ve Özellikleri",
    "Hareket ve Kuvvet": "Hareket",
    "İş, Güç ve Enerji": "Enerji",
    "Isı ve Sıcaklık": "Isı ve Sıcaklık",
}
WAVES = ["Yay Dalgaları", "Su Dalgaları", "Ses ve Deprem Dalgası"]


def main() -> int:
    apply = "--apply" in sys.argv
    db = SessionLocal()
    old_sb = db.query(StudentBook).filter_by(student_id=STUDENT, book_id=OLD).one()
    new_sb = db.query(StudentBook).filter_by(student_id=STUDENT, book_id=NEW).one()
    old_secs = {s.id: s for s in db.query(BookSection).filter_by(book_id=OLD)}
    new_by = {s.label: s for s in db.query(BookSection).filter_by(book_id=NEW)}
    for lab in list(MAP.values()) + WAVES:
        assert lab in new_by, lab

    items = (db.query(TaskBookItem).join(Task)
             .filter(Task.student_id == STUDENT, TaskBookItem.book_id == OLD)
             .order_by(Task.date, TaskBookItem.id).all())
    moved: dict[int, int] = {}          # yeni bölüm → taşınan çözülen
    touched_tasks: set[int] = set()
    wave_room = [new_by[w].test_count for w in WAVES]
    wave_i = 0
    for it in items:
        osec = old_secs[it.book_section_id]
        assert it.completed_count == it.planned_count, ("tamamlanmamış kalem", it.id)
        touched_tasks.add(it.task_id)
        if osec.label in MAP:
            ns = new_by[MAP[osec.label]]
            print(f"  kalem {it.id} ({it.task.date}) {osec.label} {it.completed_count} → {ns.label}")
            it.book_id, it.book_section_id = NEW, ns.id
            moved[ns.id] = moved.get(ns.id, 0) + it.completed_count
            continue
        assert osec.label == "Dalgalar", osec.label
        left = it.completed_count
        first = True
        while left > 0:
            while wave_i < len(WAVES) - 1 and wave_room[wave_i] == 0:
                wave_i += 1
            take = left if wave_i == len(WAVES) - 1 else min(left, wave_room[wave_i])
            ns = new_by[WAVES[wave_i]]
            wave_room[wave_i] = max(0, wave_room[wave_i] - take)
            print(f"  kalem {it.id} ({it.task.date}) Dalgalar {take} → {ns.label}")
            if first:
                it.book_id, it.book_section_id = NEW, ns.id
                it.planned_count = it.completed_count = take
                first = False
            else:
                db.add(TaskBookItem(task_id=it.task_id, book_id=NEW, book_section_id=ns.id,
                                    planned_count=take, completed_count=take,
                                    reservation_released_at=it.reservation_released_at))
            moved[ns.id] = moved.get(ns.id, 0) + take
            left -= take

    print("\nKatalog kitabında bölüm sayaçları:")
    for sid, n in moved.items():
        sec = db.get(BookSection, sid)
        sp = (db.query(SectionProgress)
              .filter_by(student_book_id=new_sb.id, book_section_id=sid).first())
        if sp is None:
            sp = SectionProgress(student_book_id=new_sb.id, book_section_id=sid,
                                 reserved_count=0, completed_count=0, manual_count=0)
            db.add(sp)
        before = (sp.completed_count, sp.manual_count)
        sp.completed_count = max(int(sp.completed_count or 0), n)
        sp.manual_count = sp.completed_count - n
        print(f"  {sec.label}: görevle {n} · çözülen {before[0]} → {sp.completed_count}/{sec.test_count} "
              f"(elle {before[1]} → {sp.manual_count})")

    pool = db.get(PoolItem, 92)
    if pool is not None and pool.book_id == OLD:
        pool.book_id, pool.book_section_id = NEW, new_by["Su Dalgaları"].id
        print(f"\nHavuz kalemi #92 → Su Dalgaları (miktar {pool.quantity}, yapılan {pool.completed})")

    db.flush()
    db.expire_all()
    for tid in sorted(touched_tasks):
        t = db.get(Task, tid)
        old_title = t.title
        if task_titles.refresh_auto_title(t):
            print(f"  başlık #{tid}: {old_title!r} → {t.title!r}")

    # eski kitap
    db.execute(text("DELETE FROM self_study_entries WHERE student_book_id = :sb"), {"sb": old_sb.id})
    db.query(SectionProgress).filter_by(student_book_id=old_sb.id).delete()
    db.delete(db.get(StudentBook, old_sb.id))
    db.flush()
    refs = db.query(TaskBookItem).filter(TaskBookItem.book_id == OLD).count()
    others = db.query(StudentBook).filter_by(book_id=OLD).count()
    pools = db.query(PoolItem).filter(PoolItem.book_id == OLD).count()
    print(f"\nEski kitap: kalan kalem {refs} · başka atama {others} · havuz {pools}")
    if refs == 0 and others == 0 and pools == 0:
        db.query(BookSection).filter_by(book_id=OLD).delete()
        db.delete(db.get(Book, OLD))
        print("Eski kitap kütüphaneden silinecek.")
    if apply:
        db.commit()
        print("\nUYGULANDI.")
    else:
        db.rollback()
        print("\nKuru çalışma — yazılmadı (--apply ile yazılır).")
    return 0


if __name__ == "__main__":
    sys.exit(main())

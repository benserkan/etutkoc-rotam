"""Kitap sayacı aşımı — öğrencinin işaretlediği test, bölümün tanımlı test sayısını geçti.

Kitabın test sayısı yardımcıdır (P1, 2026-09-07): koç fazlasını verebilir, öğrenci de
çözdüğünü her zaman kaydeder (2026-12-07, Taha vakası). Aşım genellikle kitap kaydındaki
bölüm sayısının yanlış (ör. varsayılan 10) girildiğini gösterir; koça bilgi olarak söylenir.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import Book, BookSection, SectionProgress, StudentBook


def overflow_rows(db: Session, student_id: int) -> list[dict]:
    """Arşivsiz kitaplarda çözülen > bölüm test sayısı olan bölümler."""
    q = (
        db.query(SectionProgress, BookSection, Book)
        .join(StudentBook, StudentBook.id == SectionProgress.student_book_id)
        .join(BookSection, BookSection.id == SectionProgress.book_section_id)
        .join(Book, Book.id == BookSection.book_id)
        .filter(
            StudentBook.student_id == student_id,
            StudentBook.archived_at.is_(None),
            SectionProgress.completed_count > BookSection.test_count,
        )
        .order_by(Book.name, BookSection.id)
    )
    return [
        {
            "book_id": b.id,
            "book_name": b.name,
            "section_label": s.label,
            "defined": s.test_count,
            "completed": sp.completed_count,
        }
        for sp, s, b in q.all()
    ]


def overflow_flag(db: Session, student_id: int) -> tuple[str, str, list[tuple[str, str]]] | None:
    """(başlık, ayrıntı, kanıt) ya da None."""
    rows = overflow_rows(db, student_id)
    if not rows:
        return None
    first = rows[0]
    title = "Kitaptaki test sayısı düşük girilmiş olabilir"
    detail = (
        f"{first['book_name']} — {first['section_label']}: bölüm {first['defined']} test tanımlı, "
        f"öğrenci {first['completed']} test işaretledi."
    )
    if len(rows) > 1:
        detail += f" Aynı durum {len(rows) - 1} bölümde daha var."
    detail += " Kitabın bölüm test sayılarını kontrol et."
    evidence = [
        (f"{r['book_name']} · {r['section_label']}", f"{r['completed']} işaretlendi / {r['defined']} tanımlı")
        for r in rows[:6]
    ]
    evidence.append(("Görünürlük", "yalnız koç — veliye gitmez"))
    return title, detail, evidence

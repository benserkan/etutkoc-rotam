"""Seed müfredatı (LGS + Klasik Lise + Maarif Modeli) ve isteğe bağlı demo öğretmen.

Kullanım:
    python -m scripts.seed                    # tüm müfredatları ekle (idempotent)
    python -m scripts.seed --teacher          # ek olarak demo öğretmen oluştur
    python -m scripts.seed --only LGS         # sadece belirli modeli seed et

Idempotency:
- Subject: (teacher_id=None, name, curriculum_model) tek olmalı; varsa güncelleme,
  yoksa ekleme yapar.
- Topic: (subject_id, name, grade_level) eşleşirse atlanır, yoksa eklenir.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Proje kökünü path'e ekle
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import (
    CronSchedule,
    CurriculumModel,
    ExamSection,
    Subject,
    Topic,
    User,
    UserRole,
)
from app.services.security import hash_password
from scripts.curriculum_data import ALL_CURRICULA, EXAM_CURRICULUM


def _enum_or_none(enum_cls, value: str | None):
    """String'i enum'a çevir; None veya geçersizse None döndür."""
    if value is None:
        return None
    try:
        return enum_cls[value]
    except KeyError:
        return None


def seed_curriculum(db: Session, *, only_model: str | None = None) -> dict[str, int]:
    """Tüm müfredat modellerini idempotent şekilde seed et.

    Returns: {model_name: yeni_eklenen_topic_sayısı}
    """
    counts: dict[str, int] = {}

    for model_name, curriculum in ALL_CURRICULA.items():
        if only_model and model_name != only_model:
            continue
        if not curriculum:
            print(f"  ({model_name}): boş, atlandı")
            continue

        cm_enum = CurriculumModel[model_name]
        added_topics = 0

        print(f"  [{model_name}]")
        for order, (subject_name, spec) in enumerate(curriculum.items()):
            exam_section_enum = _enum_or_none(ExamSection, spec.get("exam_section"))

            # Subject — (teacher_id=None, name, curriculum_model) ile ara
            subject = (
                db.query(Subject)
                .filter(
                    Subject.is_builtin.is_(True),
                    Subject.teacher_id.is_(None),
                    Subject.name == subject_name,
                    Subject.curriculum_model == cm_enum,
                )
                .first()
            )
            if not subject:
                subject = Subject(
                    name=subject_name,
                    order=order,
                    is_builtin=True,
                    teacher_id=None,
                    min_grade_level=spec.get("min_grade"),
                    max_grade_level=spec.get("max_grade"),
                    available_for_graduate=spec.get("available_for_graduate", False),
                    exam_section=exam_section_enum,
                    curriculum_model=cm_enum,
                )
                db.add(subject)
                db.flush()
                print(f"    + Ders: {subject_name} ({spec.get('min_grade')}-{spec.get('max_grade')})")
            else:
                # Mevcut subject — alanları güncelle (config drift'i önle)
                subject.order = order
                subject.min_grade_level = spec.get("min_grade")
                subject.max_grade_level = spec.get("max_grade")
                subject.available_for_graduate = spec.get("available_for_graduate", False)
                subject.exam_section = exam_section_enum
                subject.curriculum_model = cm_enum

            # Topics — iki format DESTEKLENİR + aynı derste BİRLİKTE olabilir:
            #   1) "topics": [(name, grade), ...]  → düz konu (LGS 8, Klasik)
            #   2) "units":  [(no, name, grade, [alt_başlık, ...]), ...]
            #      → her ünite/tema PARENT Topic, alt başlıklar parent_id ile CHILD
            #        (Maarif + LGS 5-7; test kitapları alt başlıkla düzenlenir). Sıralama:
            #        order = grade*10000 + unit_no*100 (+ alt sırası) → sınıf→ünite→alt.
            # NOT: bir derste hem "topics" (örn. LGS 8 düz) hem "units" (LGS 5-7 tema+
            # alt başlık) bulunabilir → ikisi de işlenir.
            existing_keys = {(t.name, t.grade_level, t.parent_id) for t in subject.topics}
            units = spec.get("units")
            if units:
                default_term = spec.get("unit_term", "Ünite")
                for unit in units:
                    unit_no, unit_name, grade, subtopics = unit[:4]
                    opts = unit[4] if len(unit) > 4 else {}
                    term = opts.get("term", default_term)
                    parent_name = f"{unit_no}. {term}: {unit_name}"
                    parent_order = grade * 10000 + unit_no * 100
                    parent = next(
                        (t for t in subject.topics
                         if t.name == parent_name and t.grade_level == grade
                         and t.parent_id is None),
                        None,
                    )
                    if parent is None and opts.get("renumbered_from"):
                        # Resmî programda ünite numarası değişti: üst başlık + alt
                        # konular aynı satırlarla (id) yeni numaraya geçer.
                        old_parent_name = f"{opts['renumbered_from']}. {term}: {unit_name}"
                        parent = next(
                            (t for t in subject.topics
                             if t.name == old_parent_name and t.grade_level == grade
                             and t.parent_id is None),
                            None,
                        )
                        if parent is not None:
                            print(f"    ~ {subject_name}: {old_parent_name} → {parent_name}")
                            parent.name = parent_name
                            parent.order = parent_order
                            db.flush()
                    if parent is None:
                        parent = Topic(
                            subject_id=subject.id, name=parent_name, order=parent_order,
                            grade_level=grade, is_builtin=True, teacher_id=None,
                            curriculum_model=cm_enum, parent_id=None,
                        )
                        db.add(parent); db.flush()
                        added_topics += 1
                    adopt = opts.get("adopt")
                    if adopt:
                        # Eski DÜZ konu (aynı id) "<ad> (Karma)" alt konusu olur: bağlı
                        # kitap bölümü / deneme sorusu / görev kalemi korunur. İdempotent.
                        karma_name = f"{adopt} (Karma)"
                        karma = db.query(Topic).filter(
                            Topic.subject_id == subject.id, Topic.grade_level == grade,
                            Topic.is_builtin.is_(True), Topic.name == karma_name,
                        ).first()
                        if karma is None:
                            karma = db.query(Topic).filter(
                                Topic.subject_id == subject.id, Topic.grade_level == grade,
                                Topic.is_builtin.is_(True), Topic.name == adopt,
                                Topic.parent_id.is_(None), Topic.id != parent.id,
                            ).first()
                            if karma is not None:
                                print(f"    ~ {subject_name}: {adopt} → {karma_name}")
                                karma.name = karma_name
                            else:
                                karma = Topic(
                                    subject_id=subject.id, name=karma_name,
                                    grade_level=grade, is_builtin=True, teacher_id=None,
                                    curriculum_model=cm_enum,
                                )
                                db.add(karma)
                                added_topics += 1
                        karma.parent_id = parent.id
                        karma.order = parent_order + 99
                        db.flush()
                    # Bölünen birleşik alt konu: satır (id) korunur, adı ilk parçaya
                    # çevrilir; bağlı kayıtları ayrı betik doğru parçaya taşır.
                    for old_name, new_name in (opts.get("renames") or {}).items():
                        if (new_name, grade, parent.id) in existing_keys:
                            continue
                        old = db.query(Topic).filter(
                            Topic.subject_id == subject.id, Topic.parent_id == parent.id,
                            Topic.is_builtin.is_(True), Topic.name == old_name,
                        ).first()
                        if old is not None:
                            print(f"    ~ {subject_name}: {old_name} → {new_name}")
                            old.name = new_name
                            existing_keys.add((new_name, grade, parent.id))
                    # Resmî programda sınıf değiştiren konu: satır (id) korunarak yeni
                    # ünitesine alınır → görev/kitap/deneme/kapatma bağları bozulmaz.
                    old_parent_ids: set[int | None] = set()
                    for mv_name, old_grade in (opts.get("moved_from_grade") or {}).items():
                        if (mv_name, grade, parent.id) in existing_keys:
                            continue
                        mv = db.query(Topic).filter(
                            Topic.subject_id == subject.id, Topic.name == mv_name,
                            Topic.grade_level == old_grade, Topic.is_builtin.is_(True),
                        ).first()
                        if mv is not None:
                            old_parent_ids.add(mv.parent_id)
                            print(f"    ~ {subject_name}: {mv_name} {old_grade}. → {grade}. sınıf")
                            mv.grade_level = grade
                            mv.parent_id = parent.id
                            existing_keys.add((mv_name, grade, parent.id))
                    if old_parent_ids:
                        # Bütün konuları taşınan eski ünite başlığı boş kalmasın.
                        db.flush()
                        for old_pid in old_parent_ids - {None, parent.id}:
                            if not db.query(Topic.id).filter(Topic.parent_id == old_pid).first():
                                gone = db.get(Topic, old_pid)
                                print(f"    - {subject_name}: boş ünite kaldırıldı: {gone.name}")
                                db.delete(gone)
                        db.flush()
                    if any(opts.get(k) for k in ("adopt", "moved_from_grade", "renumbered_from")):
                        # Araya alt konu eklenince mevcutların sırası da kayar.
                        db.flush()
                        for cur in db.query(Topic).filter(
                            Topic.subject_id == subject.id, Topic.parent_id == parent.id,
                            Topic.is_builtin.is_(True), Topic.name.in_(subtopics),
                        ):
                            want = parent_order + subtopics.index(cur.name) + 1
                            if cur.order != want:
                                cur.order = want
                    for sub_idx, sub_name in enumerate(subtopics):
                        if (sub_name, grade, parent.id) in existing_keys:
                            continue
                        db.add(Topic(
                            subject_id=subject.id, name=sub_name,
                            order=parent_order + sub_idx + 1, grade_level=grade,
                            is_builtin=True, teacher_id=None,
                            curriculum_model=cm_enum, parent_id=parent.id,
                        ))
                        added_topics += 1
            # "topics" (düz) — units'ten BAĞIMSIZ işlenir (ikisi bir arada olabilir)
            for topic_order, (topic_name, topic_grade) in enumerate(spec.get("topics", [])):
                if (topic_name, topic_grade, None) in existing_keys:
                    # Liste sırası = müfredat sırası (öneri motoru Topic.order okur);
                    # araya konu eklenince mevcutların sırası da kayar.
                    cur = db.query(Topic).filter(
                        Topic.subject_id == subject.id, Topic.name == topic_name,
                        Topic.grade_level == topic_grade, Topic.parent_id.is_(None),
                        Topic.is_builtin.is_(True),
                    ).first()
                    if cur is not None and cur.order != topic_order:
                        cur.order = topic_order
                    continue
                db.add(Topic(
                    subject_id=subject.id,
                    name=topic_name,
                    order=topic_order,
                    grade_level=topic_grade,
                    is_builtin=True,
                    teacher_id=None,
                    curriculum_model=cm_enum,
                ))
                added_topics += 1

        counts[model_name] = added_topics
        print(f"    Toplam yeni topic: {added_topics}")

    db.commit()
    return counts


# Alt konulara bölünen geniş başlıklar YENİDEN ADLANDIRILIR (silinmez): mevcut
# kitap bölümü / deneme sorusu / sözlük bağları aynı konu satırında (id) kalır,
# yalnız adı "(Karma)" olur. Alt konulara taşıma ayrı betikle yapılır
# (scripts/split_exam_topics.py). İdempotent: yeni ad varsa dokunulmaz.
EXAM_TOPIC_RENAMES: dict[str, dict[str, str]] = {
    "TYT Türkçe": {"Paragraf": "Paragraf (Karma)"},
    "AYT Edebiyat": {"Paragraf": "Paragraf (Karma)"},
    "TYT Geometri": {
        "Üçgenler": "Üçgenler (Karma)",
        "Çokgenler ve Dörtgenler": "Çokgenler ve Dörtgenler (Karma)",
    },
    "TYT Kimya": {
        "Atom ve Periyodik Sistem": "Atom ve Periyodik Sistem (Karma)",
        "Kimyasal Türler Arası Etkileşimler": "Kimyasal Türler Arası Etkileşimler (Karma)",
        "Maddenin Halleri": "Maddenin Halleri (Karma)",
        "Kimyanın Temel Kanunları ve Kimyasal Hesaplamalar":
            "Kimyanın Temel Kanunları ve Kimyasal Hesaplamalar (Karma)",
        "Karışımlar": "Karışımlar (Karma)",
    },
    "TYT Biyoloji": {
        "Canlıların Temel Bileşenleri": "Canlıların Temel Bileşenleri (Karma)",
        "Hücre ve Organelleri": "Hücre (Karma)",
        "Canlıların Sınıflandırılması": "Canlıların Sınıflandırılması (Karma)",
        "Hücre Bölünmeleri (Mitoz-Mayoz)": "Hücre Bölünmeleri (Karma)",
        "Kalıtımın Genel İlkeleri": "Kalıtımın Genel İlkeleri (Karma)",
        "Ekosistem Ekolojisi": "Ekosistem Ekolojisi (Karma)",
    },
    "TYT Fizik": {
        n: f"{n} (Karma)" for n in (
            "Madde ve Özellikleri", "Hareket ve Kuvvet", "İş, Güç ve Enerji",
            "Isı ve Sıcaklık", "Elektrik", "Basınç ve Kaldırma Kuvveti",
            "Dalgalar", "Optik")
    },
    "TYT Coğrafya": {
        "İklim Bilgisi": "İklim Bilgisi (Karma)",
        "Yerin Şekillenmesi (İç-Dış Kuvvetler)": "Yerin Şekillenmesi (Karma)",
    },
}


def seed_exam_curriculum(db: Session) -> int:
    """Sınav-bazlı kanonik taksonomi (TYT/AYT) — model-bağımsız, idempotent.

    Okul müfredatından (LGS/Maarif/Klasik) AYRI dersler: `curriculum_model=None`
    + `exam_section` set. Test kitapları + YKS koçluğu bu omurgayla eşleşir.
    Düz `topics` formatı (parent/child yok). Returns: yeni eklenen topic sayısı.
    """
    added = 0
    print("  [EXAM — TYT/AYT kanonik]")
    base_order = 900  # okul derslerinden sonra sırala
    for idx, (subject_name, spec) in enumerate(EXAM_CURRICULUM.items()):
        exam_section_enum = _enum_or_none(ExamSection, spec.get("exam_section"))
        subject = (
            db.query(Subject)
            .filter(
                Subject.is_builtin.is_(True),
                Subject.teacher_id.is_(None),
                Subject.name == subject_name,
                Subject.curriculum_model.is_(None),
            )
            .first()
        )
        if not subject:
            subject = Subject(
                name=subject_name, order=base_order + idx, is_builtin=True,
                teacher_id=None, min_grade_level=spec.get("min_grade"),
                max_grade_level=spec.get("max_grade"),
                available_for_graduate=spec.get("available_for_graduate", False),
                exam_section=exam_section_enum, curriculum_model=None,
            )
            db.add(subject); db.flush()
            print(f"    + Ders: {subject_name} ({spec.get('exam_section')})")
        else:
            subject.order = base_order + idx
            subject.min_grade_level = spec.get("min_grade")
            subject.max_grade_level = spec.get("max_grade")
            subject.available_for_graduate = spec.get("available_for_graduate", False)
            subject.exam_section = exam_section_enum

        renames = EXAM_TOPIC_RENAMES.get(subject_name) or {}
        if renames:
            names_now = {t.name for t in subject.topics}
            for t in subject.topics:
                new_name = renames.get(t.name)
                if new_name and new_name not in names_now:
                    print(f"    ~ {subject_name}: {t.name} → {new_name}")
                    t.name = new_name
                    names_now.add(new_name)
            db.flush()

        existing = {(t.name, t.grade_level): t for t in subject.topics}
        for topic_order, (topic_name, topic_grade) in enumerate(spec.get("topics", [])):
            cur = existing.get((topic_name, topic_grade))
            if cur is not None:
                # liste sırası = müfredat sırası (öneri motoru Topic.order okur);
                # listeye BAŞA konu eklenince mevcutların sırası da güncellenmeli
                if cur.order != topic_order:
                    cur.order = topic_order
                continue
            db.add(Topic(
                subject_id=subject.id, name=topic_name, order=topic_order,
                grade_level=topic_grade, is_builtin=True, teacher_id=None,
                curriculum_model=None,
            ))
            added += 1
    db.commit()
    print(f"    Toplam yeni topic: {added}")
    return added


def seed_cron_schedules(db: Session) -> int:
    """Bildirim cron job'larını idempotent olarak ekle.

    Production deploy sonrası bunlar olmadan veli bildirimleri tetiklenmez.
    job_key UniqueConstraint koruyor — varsa atlar, yoksa ekler.
    """
    schedules = [
        ("daily_summary", 9, 0, None,
         "Her gün 09:00 UTC (TR 12:00) — düne kadar 3+ gün üst üste boş geçen öğrencinin velisine uyarı"),
        ("weekly_backstop", 23, 55, None,
         "Her gece 23:55 UTC — haftalık rapor backstop"),
        ("exam_approaching", 8, 15, None,
         "Her gün 08:15 UTC — D-30/D-7/D-1 sınav yaklaşıyor"),
    ]
    added = 0
    for job_key, hour, minute, dow, desc in schedules:
        existing = (
            db.query(CronSchedule)
            .filter(CronSchedule.job_key == job_key)
            .first()
        )
        if existing:
            continue
        db.add(CronSchedule(
            job_key=job_key,
            description=desc,
            hour=hour,
            minute=minute,
            day_of_week=dow,
            enabled=True,
        ))
        added += 1
    db.commit()
    print(f"  + {added} yeni cron schedule eklendi (toplam {len(schedules)})")
    return added


def seed_demo_teacher(db: Session) -> None:
    email = "ogretmen@lgs.local"
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        print(f"  = Demo öğretmen zaten var: {email}")
        return
    teacher = User(
        email=email,
        password_hash=hash_password("ogretmen123"),
        full_name="Demo Öğretmen",
        role=UserRole.TEACHER,
    )
    db.add(teacher)
    db.commit()
    print(f"  + Demo öğretmen oluşturuldu: {email} / şifre: ogretmen123")


def seed_super_admin(
    db: Session, *, email: str, password: str, full_name: str = "Süper Admin"
) -> None:
    """İlk SUPER_ADMIN hesabını oluştur (idempotent — varsa atla)."""
    from app.models import UserRole
    existing = db.query(User).filter(User.email == email.lower().strip()).first()
    if existing:
        print(f"  = SUPER_ADMIN zaten var: {email}")
        return
    admin = User(
        email=email.lower().strip(),
        password_hash=hash_password(password),
        full_name=full_name,
        role=UserRole.SUPER_ADMIN,
    )
    db.add(admin)
    db.commit()
    print(f"  + SUPER_ADMIN oluşturuldu: {email}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--teacher", action="store_true", help="Demo öğretmen oluştur")
    parser.add_argument(
        "--only",
        choices=["LGS", "MAARIF_LISE", "KLASIK_LISE"],
        help="Sadece belirli müfredat modelini seed et",
    )
    parser.add_argument(
        "--super-admin",
        nargs=2,
        metavar=("EMAIL", "PASSWORD"),
        help="İlk SUPER_ADMIN hesabını oluştur (örn: --super-admin you@x.com pass123)",
    )
    args = parser.parse_args()

    db = SessionLocal()
    try:
        print("Müfredat seed başlıyor...")
        counts = seed_curriculum(db, only_model=args.only)
        print(f"Özet: {counts}")
        if not args.only:
            print("Sınav-bazlı kanonik taksonomi (TYT/AYT) seed...")
            seed_exam_curriculum(db)
        print("Cron schedules seed...")
        seed_cron_schedules(db)
        if args.teacher:
            seed_demo_teacher(db)
        if args.super_admin:
            email, password = args.super_admin
            seed_super_admin(db, email=email, password=password)
        print("Tamamlandı.")
    finally:
        db.close()


if __name__ == "__main__":
    main()

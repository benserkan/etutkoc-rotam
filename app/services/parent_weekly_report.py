"""Veli Haftalık Rapor — doyurucu analiz (web + mobil paylaşır).

Bir velinin "çocuğum bu hafta nasıldı?" sorusuna tek ekranda yanıt:
  - bu program haftasının özeti (görev tamamlama % + çözülen test + çalışılan gün)
  - ÖNCEKİ PROGRAMA KIYAS (düzeldi mi / düştü mü — manşet)
  - ders kırılımı (en çok çözülen / en çok aksatılan)
  - deneme performansı (son net + önceki aynı tür denemeye göre trend)
  - gün gün tamamlama (net etiketli — "%Z · X/Y görev · N test")
  - koç notları (son 14 gün)
  - sade-dil genel değerlendirme (verdict)

HAFTA = öğrencinin PROGRAM haftası (1–14 gün; `report_weeks`, 2026-12-16). Uzunlukları farklı
iki programın test SAYISI kıyaslanmaz (yüzde kıyaslanır); olağan test aralığı gün başına
hesaplanıp bu programın gün sayısına ölçeklenir.

TEK KAYNAK: `gorev_stats.summarize` (görev/test/deneme ayrımı) + ExamResult.
Bu servis JSON-serializable dict döner; `WeeklyReportResponse` şemasıyla birebir.

GİZLİLİK (KVKK): veli görev tamamlama metriklerini + ders kırılımını + deneme
net/doğru/yanlış (paylaşım kararı 2026-06-01: varsayılan AÇIK) + veliye iletilmiş
koç notlarını görür. Konu bazında doğru/yanlış, öğrenci-öğretmen mesajları,
AI iç işleyiş PAYLAŞILMAZ.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session, joinedload

from app.models import (
    Book,
    Task,
    TaskBookItem,
    TeacherNoteToParent,
    User,
)
from app.models.curriculum import EXAM_SECTION_LABELS, ExamSection
from app.models.exam_result import ExamResult
from app.services import gorev_stats, report_weeks
from app.services.parent_view import ParentAccessDenied, assert_parent_can_view
from app.services.weekly_progress import MIN_WEEK_DAYS, Week


# Pencere ayarları
EXAM_LOOKBACK_DAYS = 60      # "son denemeler" + net trend penceresi
EXAM_LIMIT = 8
NOTE_LOOKBACK_DAYS = 14      # koç notu penceresi


def _section_label(section: Any) -> str:
    """ExamSection enum → TR etiket (LGS / TYT / AYT (...))."""
    if section is None:
        return "Deneme"
    if isinstance(section, ExamSection):
        return EXAM_SECTION_LABELS.get(section, section.value.upper())
    # str gelirse enum'a çevirmeyi dene
    try:
        return EXAM_SECTION_LABELS.get(ExamSection(section), str(section).upper())
    except (ValueError, KeyError):
        return str(section).upper()


def _section_value(section: Any) -> str | None:
    if section is None:
        return None
    return section.value if hasattr(section, "value") else str(section)


def _week_tasks(db: Session, student_id: int, start: date, end: date) -> list[Task]:
    """[start, end] aralığındaki yayınlanmış görevler (book+subject joinli)."""
    return (
        db.query(Task)
        .options(
            joinedload(Task.book_items).joinedload(TaskBookItem.book).joinedload(Book.subject),
        )
        .filter(
            Task.student_id == student_id,
            Task.date >= start,
            Task.date <= end,
            Task.is_draft.is_(False),
        )
        .all()
    )


def _verdict(level: str, direction: str, gorev_total: int) -> tuple[str, str]:
    """(verdict_level, verdict_text) — sade Türkçe, tek cümle."""
    if gorev_total == 0:
        return ("warn", "Bu hafta için yayınlanmış bir program görünmüyor. Koçunuzla iletişime geçebilirsiniz.")

    # level: "good" | "warn" | "bad"; direction: up | down | flat | none
    table: dict[tuple[str, str], str] = {
        ("good", "up"): "Harika bir hafta! Geçen haftaya göre belirgin bir yükseliş var.",
        ("good", "flat"): "İstikrarlı ve güçlü bir hafta — tempo korunuyor.",
        ("good", "down"): "Tamamlama yüksek; yine de geçen haftaya göre hafif bir düşüş var.",
        ("good", "none"): "Güçlü bir hafta — programın büyük kısmı tamamlandı.",
        ("warn", "up"): "Bu hafta geçen haftaya göre yükselişte; tempo artıyor.",
        ("warn", "flat"): "Geçen haftayla benzer bir tempo — biraz daha desteklenebilir.",
        ("warn", "down"): "Geçen haftaya göre bir düşüş var; bu haftaya dikkat etmekte fayda var.",
        ("warn", "none"): "Orta seviyede bir hafta — tamamlama biraz daha yükseltilebilir.",
        ("bad", "up"): "Geçen haftaya göre toparlanma başladı, ama tamamlama hâlâ düşük.",
        ("bad", "flat"): "Tamamlama düşük seyrediyor; koçla görüşmek faydalı olabilir.",
        ("bad", "down"): "Bu hafta düşüşte ve tamamlama düşük; koçunuzla iletişime geçmenizi öneririz.",
        ("bad", "none"): "Tamamlama bu hafta düşük; koçunuzla iletişime geçmenizi öneririz.",
    }
    return (level, table.get((level, direction), "Bu haftanın özeti aşağıda."))


NORMAL_WEEKS = 8            # olağan aralık: önceki 8 hafta (programlı haftalar)
NORMAL_MIN_WEEKS = 4        # daha azında aralık hesaplanmaz
NORMAL_MAX_PCT_SPAN = 50    # görev uyumu aralığı bundan genişse "olağan" denmez
NORMAL_MAX_TEST_RATIO = 3   # test aralığının üst ucu alt ucunun 3 katını aşarsa "olağan" denmez


def _quartiles(vals: list[float]) -> tuple[float, float]:
    from statistics import median
    s = sorted(vals)
    n = len(s)
    return float(median(s[: n // 2])), float(median(s[(n + 1) // 2:]))


def _normal_band(db: Session, student_id: int, week: Week, past: list[Week]) -> dict[str, Any]:
    """Önceki 8 program haftasının orta yarısı (çeyrekler arası) — görev uyumu ve test.
    Öğrencinin KENDİ olağanı; sınıf/kurum ortalaması değil. 4 günden kısa ya da mod
    geçişiyle kesilmiş haftalar aralığa girmez (grafikte görünür)."""
    past = past[-NORMAL_WEEKS:]
    tasks = _week_tasks(db, student_id, past[0].start, past[-1].end) if past else []
    weeks: list[dict[str, Any]] = []
    base: list[tuple[float, float]] = []
    for w in past:
        s = gorev_stats.summarize([t for t in tasks if w.start <= t.date <= w.end])
        if s.gorev_total == 0:
            continue
        weeks.append({"start": w.start.isoformat(), "end": w.end.isoformat(), "days": w.days,
                      "pct": s.gorev_pct, "tests": s.test_completed,
                      "gorev_done": s.gorev_done, "gorev_total": s.gorev_total})
        if w.days >= MIN_WEEK_DAYS and not w.cut:
            base.append((s.gorev_pct, s.test_completed / w.days))
    if len(base) < NORMAL_MIN_WEEKS:
        return {"weeks": weeks, "pct_low": None, "pct_high": None, "tests_low": None, "tests_high": None}
    pl, ph = _quartiles([b[0] for b in base])
    tl, th = _quartiles([b[1] for b in base])
    pct_low, pct_high = round(pl), round(ph)
    tests_low, tests_high = round(tl * week.days), round(th * week.days)
    # 2026-12-16: "olağanı 0–33 test" hiçbir şey söylemez → çok geniş aralık gösterilmez, kıyasa da girmez
    if pct_high - pct_low > NORMAL_MAX_PCT_SPAN:
        pct_low = pct_high = None
    if tests_low <= 0 or tests_high > tests_low * NORMAL_MAX_TEST_RATIO:
        tests_low = tests_high = None
    return {"weeks": weeks, "pct_low": pct_low, "pct_high": pct_high,
            "tests_low": tests_low, "tests_high": tests_high}


def _position(v: float | None, lo: float | None, hi: float | None) -> str | None:
    if v is None or lo is None or hi is None:
        return None
    if v < lo:
        return "below"
    if v > hi:
        return "above"
    return "within"


def _verdict_v2(name: str, *, gorev_total: int, gorev_done: int, pct: int, active_days: int,
                tests: int, last_tests: int | None, last_pct: int | None,
                normal: dict | None, planned_days: int | None = None,
                terms: dict[str, str] | None = None, no_marks: bool = False) -> tuple[str, str]:
    """Kendi olağanıyla kıyaslayan, sayı uydurmayan değerlendirme (2026-11-12).

    Eski tablo yalnız tamamlama yüzdesine bakıyordu: test sayısı 121 → 92 düşmüşken
    "İstikrarlı ve güçlü bir hafta" diyordu (Emir, 2–8 Kas)."""
    tr = terms or report_weeks.terms("takvim")
    first = (name or "").split()[0] if name else "Öğrenci"
    if gorev_total == 0:
        return ("warn", "Bu tarihler için yayınlanmış bir program görünmüyor. Koçunuzla iletişime geçebilirsiniz.")
    if no_marks:
        # Bildiğimiz yalnız İŞARETLEME olmadığı; "hiç çalışmadı" demek haksızlık olabilir.
        return ("warn", f"{first} için {tr['this']} {gorev_total} görev verildi; tamamlandı olarak işaretlenen "
                        "görev yok. Çalışıp işaretlemeyi unutmuş da olabilir.")
    worked = (f"görev verilen {planned_days} günün {active_days} tanesinde çalıştı" if planned_days
              else f"{active_days} gün çalıştı")
    parts = [f"{first} {tr['this']} {worked} ve {gorev_total} görevin {gorev_done} tanesini "
             f"tamamladı (görev uyumu %{pct})."]
    pos_p = _position(pct, (normal or {}).get("pct_low"), (normal or {}).get("pct_high"))
    pos_t = _position(tests, (normal or {}).get("tests_low"), (normal or {}).get("tests_high"))
    if pos_p == "within":
        parts.append(f"Bu, kendi olağan aralığı olan %{normal['pct_low']}–{normal['pct_high']} içinde.")
    elif pos_p == "above":
        parts.append(f"Bu, kendi olağan aralığının (%{normal['pct_low']}–{normal['pct_high']}) üstünde.")
    elif pos_p == "below":
        parts.append(f"Bu, kendi olağan aralığının (%{normal['pct_low']}–{normal['pct_high']}) altında.")
    elif last_pct is not None:
        parts.append(f"{tr['prev'][0].upper() + tr['prev'][1:]} %{last_pct} idi.")
    if last_tests is not None and tests != last_tests:
        diff = tests - last_tests
        t = f"Çözdüğü test sayısı {tests}; {tr['prev']} {last_tests} idi"
        last_pos = _position(last_tests, (normal or {}).get("tests_low"), (normal or {}).get("tests_high"))
        if diff < 0 and last_pos == "above" and pos_t != "below":
            t += f", ancak {tr['prev']} zaten olağanın üstünde yoğun çalışmıştı"
        elif diff < 0 and pos_t == "below":
            t += f"; bu, olağan aralığının ({normal['tests_low']}–{normal['tests_high']}) altında"
        parts.append(t + ".")
    if pct >= 70 and pos_p != "below" and pos_t != "below":
        level = "good"
    elif pct < 40 or (pos_p == "below" and pos_t == "below"):
        level = "bad"
    else:
        level = "warn"
    return level, " ".join(parts)


def build_weekly_report(
    db: Session,
    parent: User,
    student_id: int,
    week_start: date | None = None,
    *,
    today: date | None = None,
    week: Week | None = None,
    weeks: list[Week] | None = None,
) -> dict[str, Any]:
    """Veliye doyurucu haftalık rapor verisi. `WeeklyReportResponse` ile birebir.

    Raises ParentAccessDenied if parent not linked (router 404'e çevirir).
    """
    student = assert_parent_can_view(db, parent, student_id)
    return build_weekly_report_for_student(db, student, week_start, today=today, week=week, weeks=weeks)


def build_weekly_report_for_student(
    db: Session,
    student: User,
    week_start: date | None = None,
    *,
    today: date | None = None,
    week: Week | None = None,
    weeks: list[Week] | None = None,
) -> dict[str, Any]:
    """Erişim denetimi YAPILMIŞ öğrenci için haftalık rapor (koçun veli bağlantısı, 2026-11-14).

    `week_start`: haftanın içindeki herhangi bir gün → o günün program haftası; boşsa son biten
    program. `week`/`weeks`: çağıran haftayı çözdüyse tekrar sorgulanmaz."""
    today = today or date.today()

    if weeks is None:
        weeks = report_weeks.list_weeks(db, student, today)
    if week is None:
        week = report_weeks.resolve(weeks, week_start) if week_start else report_weeks.default_week(weeks, today)
    tr = report_weeks.terms(week.kind)
    mon, sun = week.start, week.end
    past = [w for w in weeks if w.end < mon]
    nav_prev, nav_next = report_weeks.before(weeks, week), report_weeks.after(weeks, week)
    if nav_next is not None and nav_next.start > today:
        nav_next = None  # başlamamış programın raporu olmaz
    # "Önceki" ancak gerçekten bitişikse (≤7 gün ara) kıyaslanır; aylar önceki hafta değil
    prev = past[-1] if past and (mon - past[-1].end).days <= 7 else None

    # Bu hafta + önceki hafta görevlerini tek query'de çek
    all_tasks = _week_tasks(db, student.id, prev.start if prev else mon, sun)
    this_tasks = [t for t in all_tasks if mon <= t.date <= sun]
    last_tasks = [t for t in all_tasks if prev and prev.start <= t.date <= prev.end]

    this_sum = gorev_stats.summarize(this_tasks)
    last_sum = gorev_stats.summarize(last_tasks)

    # --- Gün gün (programın günleri: 1–14) ---
    by_day: dict[date, list[Task]] = {mon + timedelta(days=i): [] for i in range(week.days)}
    for t in this_tasks:
        if t.date in by_day:
            by_day[t.date].append(t)

    daily: list[dict[str, Any]] = []
    active_days = planned_days = 0
    for i in range(week.days):
        d = mon + timedelta(days=i)
        ds = gorev_stats.summarize(by_day[d])
        if ds.gorev_total > 0:
            planned_days += 1
        if ds.gorev_done > 0:
            active_days += 1
        daily.append({
            "date": d.isoformat(),
            "weekday": d.weekday(),
            "gorev_done": ds.gorev_done,
            "gorev_total": ds.gorev_total,
            "pct": ds.gorev_pct,
            "test_completed": ds.test_completed,
            "test_planned": ds.test_planned,
            "question_completed": ds.question_completed,
        })

    # --- Ders kırılımı (bu hafta, TEST görevleri) ---
    subjects: list[dict[str, Any]] = []
    most_completed_subject: str | None = None
    most_completed_val = -1
    most_neglected_subject: str | None = None
    most_neglected_pct: int | None = None
    for sg in this_sum.subjects:
        planned = sg.test_planned
        completed = sg.test_completed
        pct = round(100 * completed / planned) if planned > 0 else 0
        subjects.append({
            "subject_name": sg.subject_name,
            "planned": planned,
            "completed": completed,
            "pct": pct,
        })
        # En çok çözülen = hacimce en yüksek tamamlanan test
        if completed > most_completed_val:
            most_completed_val = completed
            most_completed_subject = sg.subject_name
        # En çok aksatılan = planlandı ama oranı en düşük (eksik iş var)
        if planned > 0 and pct < 100:
            if most_neglected_pct is None or pct < most_neglected_pct:
                most_neglected_pct = pct
                most_neglected_subject = sg.subject_name
    # completed=0 her yerde ise "en çok çözülen" anlamsız → gizle
    if most_completed_val <= 0:
        most_completed_subject = None
    # completed desc sırala (vitrin)
    subjects.sort(key=lambda s: (-s["completed"], -s["planned"]))

    # --- Geçen haftaya kıyas ---
    this_pct = this_sum.gorev_pct
    last_pct = last_sum.gorev_pct if last_sum.gorev_total > 0 else None
    completion_delta = (this_pct - last_pct) if last_pct is not None else None
    if completion_delta is None:
        direction = "none"
    elif completion_delta >= 5:
        direction = "up"
    elif completion_delta <= -5:
        direction = "down"
    else:
        direction = "flat"
    comparison = {
        "this_completion_pct": this_pct,
        "last_completion_pct": last_pct,
        "completion_delta": completion_delta,
        "this_test_completed": this_sum.test_completed,
        "last_test_completed": (last_sum.test_completed if last_sum.gorev_total > 0 else None),
        "test_delta": (
            this_sum.test_completed - last_sum.test_completed
            if last_sum.gorev_total > 0 and prev is not None and prev.days == week.days else None
        ),
        "this_gorev_done": this_sum.gorev_done,
        "last_gorev_done": (last_sum.gorev_done if last_sum.gorev_total > 0 else None),
        "direction": direction,
        # uzunluk farklıysa test sayısı yan yana "4 günde 12 · önceki 7 günde 30" diye gösterilir
        "this_days": week.days,
        "last_days": prev.days if prev is not None and last_sum.gorev_total > 0 else None,
    }

    # --- Deneme performansı (son 60 gün; net trendi aynı türe göre) ---
    exam_cutoff = today - timedelta(days=EXAM_LOOKBACK_DAYS)
    exam_rows = (
        db.query(ExamResult)
        .filter(
            ExamResult.student_id == student.id,
            ExamResult.exam_date >= exam_cutoff,
        )
        .order_by(ExamResult.exam_date.desc(), ExamResult.created_at.desc())
        .limit(EXAM_LIMIT)
        .all()
    )
    exams: list[dict[str, Any]] = []
    from app.services import exam_scope as _es
    for r in exam_rows:
        _sc = _es.exam_scope(r)
        exams.append({
            "series_label": _sc.series_label,
            "is_general": _sc.kind == "genel",
            "title": r.title,
            "exam_date": r.exam_date.isoformat() if r.exam_date else None,
            "section_label": _section_label(r.section),
            "net": float(r.net) if r.net is not None else 0.0,
            "total_correct": int(r.total_correct or 0),
            "total_wrong": int(r.total_wrong or 0),
            "total_blank": int(r.total_blank or 0),
        })

    # Net trendi: en yeni denemenin türündeki bir önceki denemeyle kıyas
    exam_trend_delta: float | None = None
    exam_trend_section: str | None = None
    if exam_rows:
        # aynı SERİ (tür + genel/branş) — exam_scope, 2026-10-06.
        # 2026-11-12: önce TAM deneme serisi (son deneme branş olsa bile gidişat tam
        # denemeden okunur — branş netiyle "düşüş" denmesin).
        from app.services import exam_scope
        primary = exam_scope.primary_general_key(exam_rows)
        latest = next((r for r in exam_rows if exam_scope.series_key(r) == primary), exam_rows[0])             if primary else exam_rows[0]
        latest_key = exam_scope.series_key(latest)
        prev_same = None
        for r in exam_rows[exam_rows.index(latest) + 1:]:
            if exam_scope.series_key(r) == latest_key:
                prev_same = r
                break
        if prev_same is not None and latest.net is not None and prev_same.net is not None:
            exam_trend_delta = round(float(latest.net) - float(prev_same.net), 2)
            exam_trend_section = exam_scope.exam_scope(latest).series_label

    # --- Koç notları (son 14 gün, veliye iletilmiş) ---
    note_cutoff = datetime.now(timezone.utc) - timedelta(days=NOTE_LOOKBACK_DAYS)
    note_rows = (
        db.query(TeacherNoteToParent)
        .options(joinedload(TeacherNoteToParent.teacher))
        .filter(
            TeacherNoteToParent.student_id == student.id,
            TeacherNoteToParent.created_at >= note_cutoff,
        )
        .order_by(TeacherNoteToParent.created_at.desc())
        .limit(10)
        .all()
    )
    teacher_notes = [
        {
            "body": n.body,
            "teacher_name": n.teacher.full_name if n.teacher else None,
            "created_at": n.created_at.isoformat() if n.created_at else None,
        }
        for n in note_rows
    ]

    # --- Genel değerlendirme (öğrencinin kendi olağanıyla) ---
    normal = _normal_band(db, student.id, week, past)
    no_marks = bool(this_sum.gorev_total and not this_sum.gorev_done and not this_sum.test_completed
                    and not this_sum.question_completed and not this_sum.deneme_completed)
    if no_marks:  # "en çok aksatılan ders" da çalışmadığını varsayar
        most_neglected_subject = most_neglected_pct = None
    verdict_level, verdict_text = _verdict_v2(
        student.full_name, gorev_total=this_sum.gorev_total, gorev_done=this_sum.gorev_done,
        pct=this_pct, active_days=active_days, tests=this_sum.test_completed,
        last_tests=(comparison["last_test_completed"] if comparison["test_delta"] is not None else None),
        last_pct=last_pct, normal=normal, planned_days=planned_days, terms=tr, no_marks=no_marks)

    return {
        "student": {"id": student.id, "full_name": student.full_name},
        "start": mon.isoformat(),
        "end": sun.isoformat(),
        "days": week.days,
        "kind": week.kind,
        "terms": tr,
        "planned_days": planned_days,
        # gidilecek hafta yoksa kendi başlangıcı döner (eski uygulama sürümü boş haftaya düşmesin)
        "prev_start": (nav_prev or week).start.isoformat(),
        "next_start": (nav_next or week).start.isoformat(),
        "has_prev": nav_prev is not None,
        "has_next": nav_next is not None,
        "gorev_done": this_sum.gorev_done,
        "gorev_total": this_sum.gorev_total,
        "completion_pct": this_pct,
        "test_completed": this_sum.test_completed,
        "test_planned": this_sum.test_planned,
        "question_completed": this_sum.question_completed,
        "active_days": active_days,
        "no_marks": no_marks,
        "daily": daily,
        "subjects": subjects,
        "most_completed_subject": most_completed_subject,
        "most_neglected_subject": most_neglected_subject,
        "most_neglected_pct": most_neglected_pct,
        "comparison": comparison,
        "exams": exams,
        "exam_trend_delta": exam_trend_delta,
        "exam_trend_section": exam_trend_section,
        "teacher_notes": teacher_notes,
        "verdict_level": verdict_level,
        "verdict_text": verdict_text,
        "normal": normal,
    }

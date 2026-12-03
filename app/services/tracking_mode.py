"""Takip biçimi (2026-12-03) — koçun öğrenciyle fiilen ne yaptığından çıkarılır, ayar yok.

  · program : geçerli program var (bugün/ileri yayınlanmış görev ya da açık havuz dönemi) VEYA son
              PROGRAM_FRESH_DAYS günde program vardı VEYA (deneme/seans yokken) son WINDOW_DAYS günde vardı.
  · deneme  : PROGRAM_FRESH_DAYS gündür program yok ama son WINDOW_DAYS günde deneme girilmiş
              → program/katılım uyarıları üretilmez, yalnız deneme uyarıları.
  · seans   : program ve deneme yok ama seans kaydı var → koçluk sürüyor, program uyarısı yok.
  · yok     : WINDOW_DAYS gündür program, deneme, seans yok → kırmızı değil, "molaya al?" önerisi.

Program hazırlanmaması tek başına mola ya da alarm nedeni değildir: bazı koçlar sistemi yalnız
deneme analizi için kullanır.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import Task, User
from app.models.exam_result import ExamResult, analysis_exam_filter

WINDOW_DAYS = 45
PROGRAM_FRESH_DAYS = 14

MODE_PROGRAM = "program"
MODE_EXAM = "deneme"
MODE_SESSION = "seans"
MODE_NONE = "yok"


@dataclass
class Tracking:
    mode: str
    has_current_program: bool
    last_program_on: date | None
    last_exam_on: date | None
    last_session_on: date | None

    @property
    def last_any(self) -> date | None:
        ds = [d for d in (self.last_program_on, self.last_exam_on, self.last_session_on) if d]
        return max(ds) if ds else None


def resolve(db: Session, student: User, today: date) -> Tracking:
    sid = student.id
    current = db.query(Task.id).filter(Task.student_id == sid, Task.is_draft.is_(False),
                                       Task.date >= today).first() is not None
    last_prog = (db.query(func.max(Task.date))
                 .filter(Task.student_id == sid, Task.is_draft.is_(False), Task.date < today).scalar())
    if True:  # havuz dönemleri mod ne olursa olsun program sayılır (gün güne yeni geçen öğrenci dahil)
        from app.models import StudyPeriod
        from app.models.pool import PERIOD_OPEN
        if getattr(student, "program_mode", "gun_gun") == "havuz" and db.query(StudyPeriod.id).filter(StudyPeriod.student_id == sid,
                                           StudyPeriod.status == PERIOD_OPEN).first() is not None:
            current = True
        pend = (db.query(func.max(StudyPeriod.closed_on))
                .filter(StudyPeriod.student_id == sid, StudyPeriod.closed_on.isnot(None)).scalar())
        if pend is not None and (last_prog is None or pend > last_prog):
            last_prog = min(pend, today)
    last_exam = (db.query(func.max(ExamResult.exam_date))
                 .filter(ExamResult.student_id == sid, analysis_exam_filter(),
                         ExamResult.exam_date <= today).scalar())
    last_sess = None
    try:
        from app.models.coaching_session import CoachingSession, CoachingSessionStatus
        last_sess = (db.query(func.max(CoachingSession.session_date))
                     .filter(CoachingSession.student_id == sid,
                             CoachingSession.status == CoachingSessionStatus.DONE,
                             CoachingSession.session_date <= today).scalar())
    except Exception:  # noqa: BLE001
        last_sess = None

    def within(d: date | None, days: int) -> bool:
        return d is not None and (today - d).days <= days

    if current or within(last_prog, PROGRAM_FRESH_DAYS):
        mode = MODE_PROGRAM
    elif within(last_exam, WINDOW_DAYS):
        mode = MODE_EXAM
    elif within(last_sess, WINDOW_DAYS):
        mode = MODE_SESSION
    elif within(last_prog, WINDOW_DAYS):
        mode = MODE_PROGRAM
    else:
        mode = MODE_NONE
    return Tracking(mode=mode, has_current_program=current, last_program_on=last_prog,
                    last_exam_on=last_exam, last_session_on=last_sess)

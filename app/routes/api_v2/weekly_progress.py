"""Öğrenci detay sayfası — haftalık ilerleme ucu (servis: app/services/weekly_progress.py)."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.deps import get_db
from app.models import User
from app.routes.api_v2.deneme_tasks import DenemeAnalysisResponse
from app.routes.api_v2.teacher import _get_owned_student, _require_teacher

router = APIRouter(prefix="/teacher", tags=["v2-weekly-progress"])


class WPWeek(BaseModel):
    program_id: int
    kind: str = "program"  # program | takvim | donem
    start: str
    end: str
    label: str
    day_index: int
    days: int
    ended: bool
    next_start: str | None = None
    today_label: str
    compare_days: int
    usual_start: str
    marks_next_day: bool = False
    next_day_mark_time: str | None = None
    awaiting_mark: str | None = None


class WPCard(BaseModel):
    key: str
    name: str
    hint: str
    group: Literal["gelisim", "ilerleme", "risk"]
    unit: str
    direction: int
    value: float | None = None
    value_label: str
    prev: float | None = None
    prev_label: str
    status: Literal["insufficient", "normal", "below", "critical", "above", "high", "low", "info"]
    low: float | None = None
    high: float | None = None
    baseline: list[float] = []
    trend_run: int = 0
    trend: bool = False
    verdict: str
    recovered: bool = False  # ders dengesi: geride kalmıştı, son hafta toparladı


class WPMissing(BaseModel):
    title: str
    tests: int | None = None


class WPPrevPeriod(BaseModel):
    """Seans günü: o gün önceki dönemin kalemleriyle işaretlenen kap görevleri (önceki döneme sayılır)."""
    total: int
    done: int
    titles: list[str] = []


class WPExcused(BaseModel):
    """Rehberin mazeretli saydığı gün (teknik sorun / hastalık …)."""
    reason: str
    label: str
    note: str | None = None


class WPDay(BaseModel):
    date: str
    day: str
    label: str
    state: Literal["future", "today", "pending", "none", "done", "partial", "missed"]
    total: int
    done: int
    missing: list[WPMissing]
    first_tick: str | None = None
    prev_period: WPPrevPeriod | None = None
    excused: WPExcused | None = None


class WPChartPoint(BaseModel):
    label: str
    range: str
    value: float | None = None
    current: bool
    in_baseline: bool


class WPExtreme(BaseModel):
    value: float
    label: str


class WPPeriodSummary(BaseModel):
    weeks: int
    median: float | None = None
    best: WPExtreme | None = None
    worst: WPExtreme | None = None
    band_low: float | None = None
    band_high: float | None = None
    decline_run: int = 0


class WPProjection(BaseModel):
    same_point_pct: float | None = None
    projected_pct: float | None = None
    band_low: float | None = None
    band_high: float | None = None
    position: Literal["below", "within", "above"] | None = None
    last4: list[float] = []
    slope_per_week: float | None = None
    load: int = 0


class WPGroup(BaseModel):
    key: str
    name: str
    desc: str


class WPAction(BaseModel):
    key: str
    title: str
    why: str
    cta_label: str
    cta_href: str
    agenda: str
    tone: str = "warn"   # "info" = yalnız bilgi (ör. geride kalan ders toparladı)


class WPLastWeek(BaseModel):
    """Haftanın 1. günü: geçen haftanın tam sonucu (13 başlık kartları, tam haftalar tabanı)."""
    label: str
    start: str
    end: str
    kind: str = "program"
    cards: list[WPCard] = []


class WPReliabilityItem(BaseModel):
    key: str
    tone: Literal["warn", "info", "ok"]
    title: str
    text: str
    agenda: str | None = None


class WPExamTrend(BaseModel):
    series_key: str | None = None
    series_label: str
    count: int
    last_net: float
    last_date: str
    prev_net: float | None = None
    diff: float | None = None
    slope: float | None = None
    slope_window: int = 0
    avg_last3: float
    tone: Literal["warn", "info", "good"]
    text: str


class WPTargetCheck(BaseModel):
    series_key: str | None = None
    series_label: str | None = None
    target_net: float
    target_date: str | None = None
    gap: float
    weeks_left: int | None = None
    per_week_needed: float | None = None
    pace_per_week: float | None = None
    realistic: bool | None = None
    tone: Literal["warn", "info", "good"]
    text: str
    agenda: str | None = None


class WPOverview(BaseModel):
    """Genel sekmesinin üstü — yalnız koç görür."""
    reliability: list[WPReliabilityItem] = []
    exam: WPExamTrend | None = None          # geriye uyum: ilk seri
    target: WPTargetCheck | None = None
    exams: list[WPExamTrend] = []             # öğrencinin her sınav türü (TYT, AYT…)
    targets: list[WPTargetCheck] = []
    exam_note: str | None = None              # türüne uymayan denemeler gidişata katılmadı


class WPLoadGroup(BaseModel):
    kind: Literal["same", "morning", "late"]
    days_late: int
    day: str
    day_long: str
    label: str
    time: str | None = None
    count: int
    titles: list[str] = []


class WPLoadOpen(BaseModel):
    title: str
    moved: bool = False  # koç sonraki programa taşıdı


class WPLoadSource(BaseModel):
    date: str
    label: str
    own: bool
    count: int
    titles: list[str] = []


class WPLoadDay(BaseModel):
    date: str
    day: str
    day_long: str
    label: str
    state: Literal["past", "today", "future"]
    awaiting: bool = False
    planned: int
    carried: int
    own_closed: int
    carried_closed: int
    open_end: int
    own_groups: list[WPLoadGroup] = []
    own_open: list[WPLoadOpen] = []
    closed_from: list[WPLoadSource] = []


class WPDayLoad(BaseModel):
    """Günlük yük ve kalanlar (app/services/day_load.py) — yalnız koç görür."""
    text: str
    insights: list[str] = []
    has_backlog: bool
    carried_open: int
    today_open: int
    late_closed: int
    peak_day: str
    marks_next_day: bool
    days: list[WPLoadDay] = []


class WeeklyProgressResponse(BaseModel):
    has_program: bool
    week: WPWeek | None = None
    headline: dict[str, WPCard] = {}
    projection: WPProjection | None = None
    days: list[WPDay] = []
    chart: list[WPChartPoint] = []
    period_summary: WPPeriodSummary | None = None
    groups: list[WPGroup] = []
    cards: list[WPCard] = []
    actions: list[WPAction] = []
    deneme: DenemeAnalysisResponse | None = None
    last_week: WPLastWeek | None = None
    overview: WPOverview | None = None
    day_load: WPDayLoad | None = None


@router.get("/students/{student_id}/weekly-progress", response_model=WeeklyProgressResponse)
def weekly_progress(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Bu hafta (aynı güne kadar kıyas) + haftalar arası gidişat + 13 başlık + önlemler (salt okuma)."""
    from app.services.weekly_progress import build_weekly_progress

    student = _get_owned_student(db, student_id, user.id)
    return build_weekly_progress(db, student)

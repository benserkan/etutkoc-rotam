"""API v2 — Öğretmen paneli endpoint'leri (Dalga 3 Paket 1 + 2).

Paket 1 (okuma):
  GET  /api/v2/teacher/dashboard               → TeacherDashboardResponse
  GET  /api/v2/teacher/students                → TeacherStudentListResponse
  GET  /api/v2/teacher/students/{id}           → TeacherStudentDetailResponse
  GET  /api/v2/teacher/badges                  → TeacherBadgesResponse (60s polling)
  GET  /api/v2/teacher/me                      → TeacherMeResponse

Paket 2 (program CRUD):
  GET  /api/v2/teacher/students/{id}/day       → TeacherStudentDayResponse
  GET  /api/v2/teacher/students/{id}/week      → TeacherStudentWeekResponse
  POST /api/v2/teacher/students/{id}/tasks     → MutationResponse[TeacherTask]
  PATCH /api/v2/teacher/tasks/{task_id}        → MutationResponse[TeacherTask]
  DELETE /api/v2/teacher/tasks/{task_id}       → MutationResponse[{deleted}]
  POST /api/v2/teacher/tasks/{task_id}/items   → MutationResponse[TeacherTask]
  PATCH /api/v2/teacher/tasks/{task_id}/items/{item_id}
                                                → MutationResponse[TeacherTask]
  POST /api/v2/teacher/students/{id}/bulk-tasks → MutationResponse[BulkResult]

Paket 3 (talep yanıtlama):
  GET  /api/v2/teacher/requests                → TeacherRequestListResponse
  GET  /api/v2/teacher/requests/{id}           → TeacherRequestDetail
  POST /api/v2/teacher/requests/{id}/approve   → MutationResponse[TeacherRequestDetail]
  POST /api/v2/teacher/requests/{id}/reject    → MutationResponse[TeacherRequestDetail]
  POST /api/v2/teacher/requests/{id}/respond   → MutationResponse[TeacherRequestDetail]

Paket 4 destek:
  GET  /api/v2/teacher/books                        → TeacherBookListResponse

Paket 4 (öğrenci yönetimi):
  POST   /api/v2/teacher/students                   → MutationResponse[StudentCreateResult]
  PATCH  /api/v2/teacher/students/{id}              → MutationResponse[StudentBriefProfile]
  POST   /api/v2/teacher/students/{id}/deactivate   → MutationResponse[StudentBriefProfile]
  POST   /api/v2/teacher/students/{id}/reactivate   → MutationResponse[StudentBriefProfile]
  DELETE /api/v2/teacher/students/{id}              → MutationResponse[{deleted}]
  GET    /api/v2/teacher/students/{id}/books        → StudentBookListResponse
  POST   /api/v2/teacher/students/{id}/books        → MutationResponse[StudentBookListItem]
  DELETE /api/v2/teacher/students/{id}/books/{book_id}
                                                     → MutationResponse[{unassigned}]
  GET    /api/v2/teacher/students/{id}/parents      → StudentParentsResponse
  POST   /api/v2/teacher/students/{id}/parents      → MutationResponse[ParentInviteResult]
  DELETE /api/v2/teacher/students/{id}/parents/{link_id}
                                                     → MutationResponse[{unlinked}]

Auth: dual-channel (BFF cookie + Bearer + Session). _require_teacher dependency'si
get_current_user_v2 üzerinden — Jinja /teacher/* dokunulmaz, kontrat ayrı.

Çift sahiplik kontrolü:
  - student.teacher_id == user.id (öğrenci yetkisi)
  - task.student_id → öğrencinin sahibi user.id mi (görev yetkisi)
Cross-tenant erişimde 404 (öğrenciyi/görevi yok say) — tenant isolation
29/29 regresyon kontrolünü korumak için.
"""
from __future__ import annotations

import calendar
import json
import logging
import secrets
from html import escape
import string as _string_mod
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session, joinedload, selectinload

from app.deps import get_db
from app.models import (
    AcademicYear,
    AuditAction,
    Book,
    BookSection,
    COACH_PAYMENT_METHOD_LABELS,
    COACHING_CHANNEL_LABELS,
    COACHING_STATUS_LABELS,
    CoachPayment,
    CoachPaymentMethod,
    CoachStudentRate,
    CoachingChannel,
    CoachingInsight,
    CoachingSession,
    CoachingSessionStatus,
    SessionCaptureSource,
    EXAM_SECTION_LABELS,
    ExamResult,
    ExamSection,
    GraduateMode,
    NotificationChannel,
    NotificationKind,
    NotificationLog,
    NotificationStatus,
    PARENT_RELATION_LABELS,
    ParentInvitation,
    ParentRelation,
    ParentStudentLink,
    RequestStatus,
    RequestType,
    SectionProgress,
    StudentBook,
    StudentGradePeriod,
    Task,
    TaskBookItem,
    TaskRequest,
    TaskStatus,
    TaskType,
    Track,
    User,
    UserRole,
    WeekNote,
    compute_net,
    subject_net,
)
from app.models.exam_result import section_penalty
from app.services.exam_import_service import rebuild_subject_nets
from app.routes.api_v2.dependencies import _auth_error, assert_active_coaching, get_current_user_v2
from app.routes.api_v2.schemas.student import DenemeResultsBody
from app.routes.api_v2.schemas.common import task_video_refs, MutationResponse
from app.routes.api_v2.schemas.teacher import (
    pool_status_out,
    ExamNotifyParentsBody,
    ExamNotifyParentsResult,
    ExamParentPreviewGoal,
    ExamParentPreviewHistory,
    ExamParentPreviewHistoryExam,
    ExamParentPreviewHistoryRow,
    ExamParentPreviewOpportunity,
    ExamParentPreviewRecipient,
    ExamParentPreviewResponse,
    ExamParentPreviewSubject,
    TransitionPreviewResponse,
    ArchiveCandidateItem,
    ArchiveCandidatesResponse,
    BookArchiveBody,
    BookArchiveResult,
    GradePeriodItem,
    GradePeriodListResponse,
    GradePeriodUpdateBody,
    BulkResult,
    BulkTasksBody,
    BurnoutSignalRow,
    DashboardRequest,
    DnaNotifyParentBody,
    DnaNotifyParentResult,
    DnaSubjectRow,
    ExamCreateBody,
    ExamScopeBody,
    ExamSectionBody,
    ExamListSummary,
    ExamQuestionItem,
    ExamQuestionsResponse,
    ExamResultRow,
    ExamScoreInfo,
    ExamSectionOption,
    ExamSubjectRow,
    StudentExamListResponse,
    TopicPerformanceResponse,
    build_topic_performance_response,
    CoachingSessionCreateBody,
    CoachingSessionRow,
    CoachingSessionSummary,
    StudentSessionListResponse,
    SessionPrefillResponse,
    SessionPrefillSubject,
    SessionCoveredUnit,
    SessionPrefillExam,
    RateUpdateBody,
    PaymentCreateBody,
    PaymentRow,
    StudentPaymentsResponse,
    BillingStudentRow,
    BillingTotals,
    BillingMonthResponse,
    AiConsentResponse,
    AiTogglesBody,
    AiTogglesResponse,
    AiUsageEventRow,
    AiUsageKindRow,
    AiUsagePersonRow,
    AiUsageResponse,
    CoachingInsightCacheResponse,
    CoachingInsightResponse,
    ParsePhotoBody,
    ParseVoiceBody,
    SessionDraftResponse,
    SubscriptionCancelBody,
    SubscriptionRequestBody,
    SubscriptionRequestResult,
    TranscribeResponse,
    TeacherPlanOption,
    TeacherPlanResponse,
    TrialStatusResponse,
    DnaTrendInfo,
    FocusBadge,
    FocusSessionRow,
    GoalNodeRow,
    GoalSubjectProgressRow,
    GoalSummaryInfo,
    GoalTopicProgressRow,
    ParentInviteBody,
    ParentInviteResult,
    ParentLinkItem,
    PendingParentInvitation,
    PromoteBody,
    PromoteChoice,
    PromoteFormResponse,
    PromoteResult,
    PromoteYearOption,
    RequestApproveBody,
    RequestRejectBody,
    RequestRespondBody,
    ReviewBreakdownInfo,
    ReviewCardRow,
    ReviewCandidateRow,
    ReviewCandidatesResponse,
    ReviewCardIdsBody,
    ReviewCardsActionResult,
    ReviewSeedBody,
    ReviewSeedResult,
    ReviewSubjectOption,
    RiskRow,
    StruggleCardRow,
    StruggleSectionOption,
    SectionCompletedBaselineBody,
    StudentBookAssignBody,
    StudentBookBulkAssignBody,
    StudentBookBulkAssignResult,
    StudentBookListItem,
    StudentBookListResponse,
    StudentBookSectionProgressRow,
    StudentBriefProfile,
    StudentDataDeleteBody,
    StudentDataDeleteStatus,
    StudentCreateBody,
    StudentCreateResult,
    StudentParentsResponse,
    StudentPauseBody,
    StudentPauseResult,
    StudentPatchBody,
    StudentProgramSummary,
    ApplyTaskTemplateBody,
    CarryoverBody,
    CarryoverCandidate,
    CarryoverCandidatesResponse,
    CarryoverItemlessItem,
    CarryoverResult,
    CarryoverSectionItem,
    CurriculumExtraItem,
    CurriculumGradeItem,
    CurriculumPoolUnlinkedItem,
    CurriculumProgressResponse,
    CurriculumProjectionItem,
    CurriculumSubjectItem,
    CurriculumTopicItem,
    CurriculumTopicSource,
    NextUnitItem,
    NextUnitSectionItem,
    NextUnitsResponse,
    TaskCreateBody,
    TaskItemBody,
    TaskTemplateCreateBody,
    TaskTemplateFromTaskBody,
    TaskTemplateItemModel,
    TaskTemplateListResponse,
    TaskTemplateModel,
    SetWeekAnchorBody,
    TaskItemPatchBody,
    TaskItemResultBody,
    WeeklyProgramCreateBody,
    WeeklyProgramDeleteBody,
    WeeklyProgramItem,
    WeeklyProgramListResponse,
    WeeklyProgramOverlapItem,
    WeeklyProgramUpdateBody,
    WeeklyProgramWrapLegacyBody,
    WorkBlockCreateBody,
    WorkBlockItem,
    WorkBlockListResponse,
    WorkBlockUpdateBody,
    TaskPatchBody,
    TaskSpreadBody,
    TaskSpreadResult,
    TaskSpreadSkip,
    BoardSourceItem,
    BoardSubjectItem,
    BoardSubjectOptionItem,
    BoardUnmappedSectionItem,
    BoardTopicItem,
    PickerGroupItem,
    PickerSourceItem,
    PickerTopicItem,
    TaskPickerResponse,
    TopicBoardResponse,
    TaskQuantityResponse,
    PageLastRange,
    PageSuggestionResponse,
    TaskSingleItemEditBody,
    TopicCloseBody,
    TeacherBadgesResponse,
    TeacherBookListItem,
    TeacherBookListResponse,
    TeacherDashboardResponse,
    TeacherDnaResponse,
    TeacherFocusResponse,
    TeacherGoalActionResult,
    TeacherGoalCreateBody,
    TeacherGoalUpdateBody,
    TeacherGoalsResponse,
    TeacherMeResponse,
    TeacherRequestDetail,
    TeacherRequestListItem,
    TeacherRequestListResponse,
    AnalyticsDayFlag,
    AnalyticsDow,
    AnalyticsExamPoint,
    AnalyticsProjection,
    AnalyticsSubjectRow,
    AnalyticsSummary,
    AnalyticsTrendPoint,
    AnalyticsWarningItem,
    AnalyticsWeekPoint,
    DashboardWarningRow,
    DashboardWarningsFeedResponse,
    ParentNoteBody,
    ParentNoteResult,
    WarningAckBody,
    WarningUnackBody,
    StudentResetPasswordResult,
    TeacherBurnoutFleetResponse,
    TeacherBurnoutFleetRow,
    TeacherReviewFleetResponse,
    TeacherReviewFleetRow,
    TeacherReviewResponse,
    TeacherStudentAnalyticsResponse,
    AnalyticsCurriculum,
    AnalyticsDowAll,
    AnalyticsMix,
    AnalyticsSubjectWork,
    AnalyticsWork,
    AnalyticsWorkKind,
    TeacherStudentDayResponse,
    TeacherStudentDetailResponse,
    TeacherStudentListItem,
    TeacherStudentListResponse,
    StudentListSummary,
    ClassGroupCount,
    StudentClassGroupBody,
    StudentClassGroupResult,
    TeacherActivePhase,
    TeacherDaySubjectSummary,
    TeacherStudentWeekDay,
    TeacherStudentWeekResponse,
    TeacherSuggestionInline,
    TeacherTask,
    TeacherTaskItem,
    TeacherWeekNote,
)
from app.services.gorev_stats import primary_subject
from app.services import book_archive, grade_period_service, grade_transition
from app.services.analytics import student_snapshot
from app.services.request_service import (
    RequestError,
    approve_request as svc_approve_request,
    pending_count_for_teacher,
    open_question_count_for_teacher,
    acknowledge_question as svc_acknowledge_question,
    notify_question_seen as svc_notify_question_seen,
    notify_request_resolved as svc_notify_request_resolved,
    reject_request as svc_reject_request,
    respond_question as svc_respond_question,
)
from app.services.risk_analysis import (
    bulk_risk_assessment,
    filter_at_risk,
    get_active_mutes,
)
from app.services import task_picker, task_quantity, task_titles, topic_board, topic_closure
from app.services.task_links import effective_link_url, extract_url, normalize_link
from app.services.task_service import (
    ReservationError,
    _get_progress,
    release_item,
    release_task_items,
    remaining_for,
    reserve_item,
    set_item_completion as svc_set_item_completion,
    uncomplete_task as svc_uncomplete_task,
)


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/teacher", tags=["v2-teacher"])


# =============================================================================
# Auth kapısı
# =============================================================================


def _require_teacher(user: User = Depends(get_current_user_v2)) -> User:
    """Sadece TEACHER rolüne izin ver."""
    if user.role != UserRole.TEACHER:
        raise _auth_error(
            "Bu uç nokta öğretmen hesabı bekler",
            "role_required",
            http_status=status.HTTP_403_FORBIDDEN,
        )
    return user


def _ai_credit_exhausted_error(user: User, exc_message: str) -> HTTPException:
    """402 ai_credit_exhausted — koçu /teacher/plan'a yönlendiren zenginleştirilmiş hata.

    Frontend toast'una `details.upgrade_url` + `details.upgrade_to_plan_label` ekler
    → "Solo Başlangıç paketini al → /teacher/plan" gibi link yönlendirir.
    """
    from app.services.plans import PLAN_CATALOG
    post_plan = user.post_trial_plan or "solo_pro"
    pti = PLAN_CATALOG.get(post_plan)
    upgrade_label = pti.label if pti else "Patika"
    return HTTPException(
        status_code=status.HTTP_402_PAYMENT_REQUIRED,
        detail={
            "error": "credit",
            "code": "ai_credit_exhausted",
            "message": exc_message,
            "details": {
                "upgrade_url": "/teacher/plan",
                "upgrade_to_plan": post_plan,
                "upgrade_to_plan_label": upgrade_label,
            },
        },
    )


def _get_owned_student(db: Session, student_id: int, teacher_id: int) -> User:
    """Öğretmenin kendi öğrencisini yükle, değilse 404.

    Cross-tenant erişimde de 404 — öğrencinin varlığı sızdırılmaz.
    """
    student = (
        db.query(User)
        .filter(
            User.id == student_id,
            User.teacher_id == teacher_id,
            User.role == UserRole.STUDENT,
        )
        .first()
    )
    if not student:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "not_found",
                "code": "student_not_found",
                "message": "Öğrenci bulunamadı.",
            },
        )
    return student


# =============================================================================
# Builder yardımcıları
# =============================================================================


def _has_pending_request_for_student(db: Session, student_id: int) -> bool:
    return (
        db.query(TaskRequest.id)
        .filter(
            TaskRequest.student_id == student_id,
            TaskRequest.status == RequestStatus.PENDING,
        )
        .first()
        is not None
    )


def _pending_request_count_for_student(db: Session, student_id: int) -> int:
    return (
        db.query(func.count(TaskRequest.id))
        .filter(
            TaskRequest.student_id == student_id,
            TaskRequest.status == RequestStatus.PENDING,
        )
        .scalar()
        or 0
    )


def _build_brief_profile(student: User) -> StudentBriefProfile:
    # Paket 3.5b — Jinja student_detail.html header parite için zenginleştirilmiş alanlar
    from app.models.user import TRACK_LABELS, GRADUATE_MODE_LABELS

    CURRICULUM_LABELS = {
        "lgs": "LGS Müfredatı",
        "klasik_lise": "Klasik Lise",
        "maarif_lise": "Maarif Modeli",
    }
    track_value = student.track.value if student.track else None
    track_lbl = TRACK_LABELS.get(student.track) if student.track else None
    cm = student.effective_curriculum_model
    cm_value = cm.value if cm else None
    cm_label = CURRICULUM_LABELS.get(cm_value) if cm_value else None
    exam_date = student.effective_exam_date
    grad_mode_value = (
        student.graduate_mode.value if (student.is_graduate and student.graduate_mode) else None
    )
    return StudentBriefProfile(
        id=student.id,
        full_name=student.full_name,
        email=student.email,
        grade_level=student.grade_level,
        is_active=bool(student.is_active),
        is_paused=_pause_silences(student),
        pause_label=_break_label(student),
        pause_reason=student.pause_reason if _pause_silences(student) else None,
        paused_at=student.paused_at if _pause_silences(student) else None,
        is_graduate=bool(getattr(student, "is_graduate", False)),
        class_group=student.class_group,
        institution_id=student.institution_id,
        teacher_id=student.teacher_id,
        last_login_at=student.last_active_at,
        created_at=student.created_at,
        display_grade_label=student.display_grade_label,
        track=track_value,
        track_label=track_lbl,
        track_required=bool(student.requires_track),
        track_missing=bool(student.requires_track and student.track is None),
        curriculum_model=cm_value,
        curriculum_label=cm_label,
        exam_target=student.effective_exam_target,
        exam_label=student.effective_exam_label,
        exam_date=exam_date.isoformat() if exam_date else None,
        graduate_mode=grad_mode_value,
        academic_year_name=(
            student.academic_year.name if student.academic_year else None
        ),
        program_mode=getattr(student, "program_mode", None) or "gun_gun",
    )


# =============================================================================
# 1) GET /teacher/dashboard
# =============================================================================


@router.get("/dashboard", response_model=TeacherDashboardResponse)
def teacher_dashboard_v2(
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğretmenin filo paneli — risk + bekleyen talep + KPI özetleri.

    Eşdeğer Jinja: app/routes/teacher_dashboard.py:23 (teacher_dashboard).
    """
    today = date.today()
    students = (
        db.query(User)
        .filter(User.teacher_id == user.id, User.role == UserRole.STUDENT)
        .order_by(User.full_name)
        .all()
    )
    active_students = [s for s in students if s.is_active]

    # StudentSnapshot toplu üretim — YALNIZ AKTİF öğrenci. Koçluğu sonlandırılan
    # (pasif) öğrenci filo özetine + tamamlama oranına GİRMEZ (koçun ortalamasını
    # düşürmez). student_count = toplam, active_student_count = aktif ayrı döner.
    snapshots = [student_snapshot(db, s, today=today) for s in active_students]

    # Öğrenci durumu (Yolunda/Uyarı/Kritik) — risk_assessments hesaplandıktan
    # SONRA aşağıda risk_analysis seviyesinden türetilir (worst_warning_level
    # DEĞİL — o, drilldown ?risk filtresiyle uyuşmuyor, "Kritik 1 ama liste boş"
    # bug'ı yaratıyordu).

    # Hafta + bugün toplamı (soru-bazlı — geriye uyum)
    week_planned = sum(sn.week.planned for sn in snapshots)
    week_completed = sum(sn.week.completed for sn in snapshots)
    today_planned = sum(sn.today.planned for sn in snapshots)
    today_completed = sum(sn.today.completed for sn in snapshots)
    week_rate = (week_completed / week_planned) if week_planned > 0 else 0.0

    # GÖREV-bazlı filo toplamı (görev/test/deneme AYRI) — "X test" şişmesini
    # önler: deneme'nin soruları test hacmine girmez. Tek batch sorgu (snapshot
    # döngüsünden verimli).
    from app.services import gorev_stats
    _wk_start = today - timedelta(days=6)
    _all_ids = [s.id for s in active_students]  # görev/test toplamı yalnız aktif
    gorev_week_total = gorev_week_done = 0
    gorev_today_total = gorev_today_done = 0
    test_week_planned = test_week_completed = 0
    if _all_ids:
        _wk_tasks = (
            db.query(Task)
            .options(joinedload(Task.book_items)
                     .joinedload(TaskBookItem.book).joinedload(Book.subject))
            .filter(Task.student_id.in_(_all_ids), Task.date >= _wk_start,
                    Task.date <= today, Task.is_draft.is_(False))
            .all()
        )
        _wk_by: dict[int, list] = {}
        _today_by: dict[int, list] = {}
        for _t in _wk_tasks:
            _wk_by.setdefault(_t.student_id, []).append(_t)
            if _t.date == today:
                _today_by.setdefault(_t.student_id, []).append(_t)
        for _sid in _all_ids:
            _gw = gorev_stats.summarize(gorev_stats.settled_tasks(_wk_by.get(_sid, []), today))
            gorev_week_total += _gw.gorev_total
            gorev_week_done += _gw.gorev_done
            test_week_planned += _gw.test_planned
            test_week_completed += _gw.test_completed
            _gt = gorev_stats.summarize(_today_by.get(_sid, []))
            gorev_today_total += _gt.gorev_total
            gorev_today_done += _gt.gorev_done
    gorev_week_rate = (gorev_week_done / gorev_week_total) if gorev_week_total > 0 else 0.0

    # Risk paneli — sadece aktif + mute'suz medium+
    muted_ids = get_active_mutes(db, user.id)
    risk_assessments = bulk_risk_assessment(db, students=active_students, today=today)
    visible_at_risk = [
        a for a in filter_at_risk(risk_assessments, min_level="medium")
        if a.student.id not in muted_ids and not _pause_silences(a.student)
    ]
    at_risk_count = len(visible_at_risk)
    at_risk_critical = sum(1 for a in visible_at_risk if a.level == "critical")

    # Öğrenci durumu kartı (Yolunda/Uyarı/Kritik) — risk_analysis seviyesinden,
    # drilldown (?risk=ok/medium/critical) + /institution/at-risk ile AYNI sistem.
    # muted→ok. Kritik=critical · Uyarı=medium+high · Yolunda=ok. Böylece kart
    # sayısı = tıklanan liste (eski worst_warning_level uyuşmazlığı giderildi).
    _risk_lv = {
        a.student.id: ("ok" if (a.student.id in muted_ids or _pause_silences(a.student))
                       else _silent_floor(a.student, a.level, db, today))
        for a in risk_assessments
    }
    fleet_red = sum(1 for lv in _risk_lv.values() if lv == "critical")
    fleet_amber = sum(1 for lv in _risk_lv.values() if lv in ("medium", "high"))
    fleet_green = sum(1 for lv in _risk_lv.values() if lv == "ok")

    top_5: list[RiskRow] = []
    for a in visible_at_risk[:5]:
        top_5.append(RiskRow(
            student_id=a.student.id,
            full_name=a.student.full_name,
            level=a.level,
            reasons=[ind.title for ind in a.indicators[:3]],
        ))

    # Bekleyen talepler — son 5
    pending = (
        db.query(TaskRequest)
        .options(joinedload(TaskRequest.student), joinedload(TaskRequest.task))
        .filter(
            TaskRequest.teacher_id == user.id,
            TaskRequest.status == RequestStatus.PENDING,
        )
        # Onay bekleyenler önce, soru/not mesajları sonra (onay beklemez)
        .order_by((TaskRequest.type == RequestType.QUESTION).asc(),
                  TaskRequest.created_at.desc())
        .limit(5)
        .all()
    )
    recent_requests = [
        DashboardRequest(
            id=r.id,
            student_id=r.student_id,
            student_name=r.student.full_name if r.student else "—",
            type=r.type.value,
            task_id=r.task_id,
            task_title=(r.task.title if r.task else None),
            created_at=r.created_at,
        )
        for r in pending
    ]
    pending_total = pending_count_for_teacher(db, user.id)
    open_questions = open_question_count_for_teacher(db, user.id)

    return TeacherDashboardResponse(
        student_count=len(students),
        active_student_count=len(active_students),
        at_risk_count=at_risk_count,
        at_risk_critical=at_risk_critical,
        pending_requests_count=pending_total,
        open_question_count=open_questions,
        today_planned=today_planned,
        today_completed=today_completed,
        week_planned=week_planned,
        week_completed=week_completed,
        week_completion_rate=week_rate,
        gorev_today_total=gorev_today_total,
        gorev_today_done=gorev_today_done,
        gorev_week_total=gorev_week_total,
        gorev_week_done=gorev_week_done,
        gorev_week_rate=gorev_week_rate,
        test_week_planned=test_week_planned,
        test_week_completed=test_week_completed,
        fleet_red=fleet_red,
        fleet_amber=fleet_amber,
        fleet_green=fleet_green,
        top_5_at_risk=top_5,
        recent_requests=recent_requests,
    )


# =============================================================================
# 2) GET /teacher/students — listele + filtre + sayfalama
# =============================================================================


_RiskFilter = Literal["all", "ok", "medium", "high", "critical", "at_risk"]


@router.get("/students", response_model=TeacherStudentListResponse)
def teacher_students_v2(
    q: str | None = Query(None, max_length=120, description="Ad/email arama"),
    grade_level: int | None = Query(None, ge=5, le=13),
    risk: str | None = Query(None, description="all / ok / medium / high / critical / at_risk"),
    status_filter: str | None = Query(
        None, alias="status", pattern="^(aktif|pasif|molada|tum)$",
        description="aktif (moladakiler hariç) / molada / pasif / tum (verilmezse tum — geriye uyum)",
    ),
    class_group: str | None = Query(
        None, max_length=60, description="Şube; '__none__' = şubesiz öğrenciler",
    ),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğretmenin tüm öğrencileri — filtreli + sayfalı.

    100+ öğrenci senaryosunda performans için:
      - DB-seviyesinde filtre (q, grade_level)
      - risk filtresi sayfalamadan ÖNCE değerlendirilir (snapshot listesini
        sayfalamak için iki aşamalı: filtre + sayfa kesiti)
    """
    # Risk filtresi parametre normalizasyonu
    risk_norm: _RiskFilter = "all"
    if risk in ("ok", "medium", "high", "critical", "at_risk"):
        risk_norm = risk  # type: ignore[assignment]

    # Temel sorgu
    base_q = (
        db.query(User)
        .filter(User.teacher_id == user.id, User.role == UserRole.STUDENT)
        # KVKK ile silinmiş (anonimleştirilmiş) hesaplar koç listesinde HİÇ
        # görünmez — kişi silinmek istedi, "(Silinen Kullanıcı)" hayalet satırı
        # hem listeyi kirletiyor hem KVKK'nın ruhuna aykırı (2026-08-11 saha
        # vakası). Kayıt DB'de durur (denetim), yalnız listelenmez.
        .filter(~User.email.like("anonymized-%@kvkk.local"))
    )
    # Durum filtresi: web varsayılanı "aktif" gönderir (pasifler gözden uzak —
    # pratik/eski kayıtlar listeyi kalabalıklaştırmasın); parametresiz = tum
    # (mobil + eski istemciler etkilenmez).
    _on_break = and_(User.is_paused.is_(True), func.coalesce(User.pause_reason, "") != "auto_inactivity")
    if status_filter == "aktif":
        # Moladaki öğrenciler varsayılan listede yer kaplamaz; "Molada" süzgecinde görünür.
        base_q = base_q.filter(User.is_active.is_(True), ~_on_break)
    elif status_filter == "molada":
        base_q = base_q.filter(User.is_active.is_(True), _on_break)
    elif status_filter == "pasif":
        base_q = base_q.filter(User.is_active.is_(False))
    # Şube seçicisi sayımı — şube/sınıf/arama süzgecinden ÖNCE (seçici daralmasın)
    group_counts = [
        ClassGroupCount(class_group=g, count=int(n))
        for g, n in (
            base_q.with_entities(User.class_group, func.count(User.id))
            .group_by(User.class_group)
            .all()
        )
    ]
    group_counts.sort(key=lambda x: (x.class_group is None, _group_sort_key(x.class_group)))
    if class_group == "__none__":
        base_q = base_q.filter(User.class_group.is_(None))
    elif class_group:
        base_q = base_q.filter(User.class_group == normalize_class_group(class_group))
    if grade_level is not None:
        base_q = base_q.filter(User.grade_level == grade_level)
    if q:
        like = f"%{q.strip().lower()}%"
        base_q = base_q.filter(
            or_(
                func.lower(User.full_name).like(like),
                func.lower(User.email).like(like),
            )
        )

    # Tam liste — risk filtresi snapshot gerektirdiği için önce hepsini çek
    students = base_q.order_by(User.full_name).all()
    today = date.today()

    # Risk seviyesi: özet kutuları + risk filtresi + satır işareti için HER
    # zaman hesaplanır (koç panosu da her açılışta aynı hesabı yapar).
    risk_levels_by_id: dict[int, str] = {}
    actives = [s for s in students if s.is_active]
    if actives:
        muted_ids = get_active_mutes(db, user.id)
        # bulk_risk_assessment yalnız aktiflere çalışır; pasifler "ok" sayılır
        assessments = bulk_risk_assessment(db, students=actives, today=today)
        for a in assessments:
            if a.student.id in muted_ids or _pause_silences(a.student):
                # mute VEYA koçun koyduğu mola → risk drilldown'da "ok" (uyarı susar)
                risk_levels_by_id[a.student.id] = "ok"
            else:
                risk_levels_by_id[a.student.id] = _silent_floor(a.student, a.level, db, today)

    # Bekleyen talebi olan öğrenciler — tek sorgu (satır başına sorgu yerine)
    _all_ids = [s.id for s in students]
    pending_ids: set[int] = set()
    if _all_ids:
        pending_ids = {
            sid for (sid,) in db.query(TaskRequest.student_id)
            .filter(TaskRequest.student_id.in_(_all_ids),
                    TaskRequest.status == RequestStatus.PENDING)
            .distinct()
            .all()
        }

    on_break_total = (
        db.query(func.count(User.id))
        .filter(User.teacher_id == user.id, User.role == UserRole.STUDENT, User.is_active.is_(True),
                User.is_paused.is_(True), func.coalesce(User.pause_reason, "") != "auto_inactivity")
        .scalar() or 0
    )
    # Özet — risk filtresinden ÖNCE (kutudaki sayı = tıklanınca açılan liste)
    summary = StudentListSummary(
        critical=sum(1 for s in actives if risk_levels_by_id.get(s.id, "ok") == "critical"),
        warning=sum(1 for s in actives if risk_levels_by_id.get(s.id, "ok") in ("medium", "high")),
        ok=sum(1 for s in actives if risk_levels_by_id.get(s.id, "ok") == "ok"),
        paused=on_break_total,
        inactive=sum(1 for s in students if not s.is_active),
        pending_requests=sum(1 for s in students if s.id in pending_ids),
    )

    if risk_norm != "all":
        # pasif olanlar zaten 'ok' kabul. "Uyarı" kartı (fleet_amber) medium+high
        # sayıyor → ?risk=medium drilldown'u da high'ı kapsamalı (kart=liste).
        # at_risk = panonun "Risk altı" kartı (medium+high+critical) — kart=liste.
        _match = (
            {"medium", "high"} if risk_norm == "medium"
            else {"medium", "high", "critical"} if risk_norm == "at_risk"
            else {risk_norm}
        )
        students = [
            s for s in students
            if risk_levels_by_id.get(s.id, "ok") in _match
        ]

    total = len(students)
    start = (page - 1) * page_size
    end = start + page_size
    page_students = students[start:end]

    # Sayfa içindekiler için snapshot toplu üret
    snapshots_by_id = {
        s.id: student_snapshot(db, s, today=today) for s in page_students
    }

    # Bugünün görev sayısı (görev-bazlı, tek batch sorgu) — "Bugün X/Y test"
    # yerine "X/Y görev". Yayınlanmış görevler.
    from app.services import gorev_stats
    _page_ids = [s.id for s in page_students]
    _today_by_student: dict[int, list] = {}
    # Son 7 gün (bugün dahil) — görev-bazlı tamamlama (etkinlik görevi dahil;
    # test hacmi olan week_pct kitapsız görevleri hiç saymıyordu).
    _week_by_student: dict[int, list] = {}
    if _page_ids:
        _all_week = (
            db.query(Task)
            .options(joinedload(Task.book_items).joinedload(TaskBookItem.book).joinedload(Book.subject))
            .filter(Task.student_id.in_(_page_ids),
                    Task.date >= today - timedelta(days=6), Task.date <= today,
                    Task.is_draft.is_(False))
            .all()
        )
        for _t in _all_week:
            _week_by_student.setdefault(_t.student_id, []).append(_t)
            if _t.date == today:
                _today_by_student.setdefault(_t.student_id, []).append(_t)

    _wrank = {"red": 0, "amber": 1, "green": 2}
    from app.services.kvkk import scheduled_deletion_at as _sched_del
    from app.services.kvkk import pending_delete_request as _pend_del
    _del_by_id = {s.id: _sched_del(db, user=s) for s in page_students}
    _req_ids = {s.id for s in page_students if _pend_del(db, target_id=s.id) is not None}
    items: list[TeacherStudentListItem] = []
    for s in page_students:
        sn = snapshots_by_id.get(s.id)
        week_pct = (
            (sn.week.completed / sn.week.planned)
            if sn and sn.week.planned > 0 else 0.0
        )
        # Satırın NEDEN kırmızı/sarı olduğunu göster: en kötü uyarının başlığı
        ww_title = ww_detail = None
        if sn and sn.warnings:
            ww = min(sn.warnings, key=lambda x: _wrank.get(x.level, 9))
            ww_title, ww_detail = ww.title, ww.detail
        _g = gorev_stats.summarize(_today_by_student.get(s.id, []))
        _gw = gorev_stats.summarize(gorev_stats.settled_tasks(_week_by_student.get(s.id, []), today))
        items.append(TeacherStudentListItem(
            id=s.id,
            full_name=s.full_name,
            email=s.email,
            grade_level=s.grade_level,
            is_active=bool(s.is_active),
            is_paused=_pause_silences(s),
            pause_label=_break_label(s),
            is_graduate=bool(getattr(s, "is_graduate", False)),
            last_login_at=s.last_active_at,
            class_group=s.class_group,
            worst_warning_level=(sn.worst_warning_level if sn else "green"),
            worst_warning_title=ww_title,
            worst_warning_detail=ww_detail,
            today_planned=(sn.today.planned if sn else 0),
            today_completed=(sn.today.completed if sn else 0),
            today_gorev_total=_g.gorev_total,
            today_gorev_done=_g.gorev_done,
            week_pct=week_pct,
            week_gorev_total=_gw.gorev_total,
            week_gorev_done=_gw.gorev_done,
            pool=pool_status_out(sn.pool) if sn else None,
            has_pending_request=s.id in pending_ids,
            deletion_scheduled_at=_del_by_id.get(s.id, (None, None))[0],
            deletion_source=_del_by_id.get(s.id, (None, None))[1],
            deletion_request_pending=s.id in _req_ids,
            risk_level=(
                None if not s.is_active else
                {"critical": "critical", "medium": "warning", "high": "warning"}.get(
                    risk_levels_by_id.get(s.id, "ok"), "ok")
            ),
        ))

    return TeacherStudentListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        has_next=end < total,
        class_groups=group_counts,
        summary=summary,
    )


_WARN_LINK = {
    "today_no_tick": ("day", "Bugünü incele"),
    "yesterday_no_tick": ("day", "Günü incele"),
    "inactive_3d": ("week", "Haftalık planı incele"),
    "weekly_miss": ("week", "Haftalık planı incele"),
    "weekly_zero": ("week", "Haftalık planı incele"),
    "projection_shortfall": ("dna", "Çalışma analizini gör"),
    "projection_tight": ("dna", "Çalışma analizini gör"),
    "projection_zero_rate": ("dna", "Çalışma analizini gör"),
    "subjects_unprogrammed": ("week", "Programa ekle"),
    "program_none": ("week", "Program oluştur"),
    "program_after_switch": ("week", "İlk programı hazırla"),
    "program_ending": ("week", "Yeni haftayı hazırla"),
    "draft_only": ("week", "Taslağı yayınla"),
    "empty_streak": ("week", "Günleri incele"),
    "completion_low": ("week", "Haftalık planı incele"),
    "completion_drop": ("week", "Haftalık planı incele"),
    "no_login": ("#overview", "Öğrenciyle iletişime geç"),
    "deneme_skipped": ("week", "Deneme görevlerini incele"),
    "exam_drop": ("#exams", "Denemeleri incele"),
    "bulk_marking": ("day", "Günü incele"),
    "dy_missing": ("day", "Günü incele"),
    "book_overflow": ("#books", "Kitabın test sayılarını düzelt"),
    "good_net_up": ("#exams", "Denemeleri gör"),
}



def _pool_exam_cross(db: Session, *, student: User, exam_id: int, actor: User) -> None:
    """K47 (havuz modu): yeni deneme → bu dönem çalışılan konuda yanlış varsa seans
    gündemine zorunlu ekle + rehbere push. Best-effort; deneme kaydını asla bozmaz."""
    try:
        if getattr(student, "program_mode", "gun_gun") != "havuz":
            return
        from app.services.pool_flags import exam_cross_check
        exam_cross_check(db, student=student, exam_id=exam_id, actor=actor)
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()
        import logging
        logging.getLogger(__name__).warning("pool exam cross-check failed", exc_info=True)


def _break_label(student) -> str | None:
    from app.services.pause import break_label
    return break_label(student)


def _pause_silences(student) -> bool:
    """Koçun elle koyduğu mola uyarıları susturur; sistemin hareketsizlik duraklatması SUSTURMAZ
    (öğrenci tam o anda ekrandan kaybolmasın — 2026-12-03)."""
    return bool(student.is_paused) and getattr(student, "pause_reason", None) != "auto_inactivity"


def _silent_floor(student, level: str, db=None, today=None) -> str:
    """Kartı olan ama risk puanı üretmeyen öğrenci en az 'Uyarı' kümesinde görünür:
    programı varken hareketsizlikten duraklatılan ya da uzun süredir hiçbir şey yapılmayan (mola önerisi)."""
    if level != "ok" or db is None:
        return level
    try:
        from app.services import tracking_mode as tm
        mode = tm.resolve(db, student, today or date.today()).mode
    except Exception:  # noqa: BLE001
        return level
    if mode == tm.MODE_NONE:
        return "medium"
    if mode == tm.MODE_PROGRAM and student.is_paused:
        return "medium"
    return level


def warning_link(student_id: int, code: str) -> tuple[str, str]:
    """Uyarı kodu → kanıt sayfası (tek merkez: durum özeti + uyarı akışı)."""
    if code == "break_suggest":
        return f"/teacher/students/{student_id}?mola=1", "Molaya al"
    if code in ("exam_gap", "tracking_light"):
        return f"/teacher/students/{student_id}#exams", "Denemeleri aç"
    suffix, label = _WARN_LINK.get(code, ("week", "Programı incele"))
    if code.startswith("subject_avoid_"):
        suffix, label = "week", "Bu dersin görevlerini incele"
    if code.startswith(("exam_behind_", "exam_stalled_")):
        suffix, label = "#analytics", "Sınava hazırlık tablosunu gör"
    # Havuz modu sinyalleri (pool_flags, Adım 4): dönem/havuz → editör, gerisi → seans ekranı
    if code in ("pool_no_period", "pool_empty", "pool_inactive_paused"):
        suffix, label = "pool", "Havuzu yaz"
    elif code.startswith("pool_"):
        suffix, label = "pool/session", "Seans ekranını aç"
    if suffix.startswith("#"):
        return f"/teacher/students/{student_id}{suffix}", label
    return f"/teacher/students/{student_id}/{suffix}", label


def warning_evidence(w) -> list:
    from app.routes.api_v2.schemas.teacher import WarningEvidence
    return [WarningEvidence(label=a, value=b) for a, b in (getattr(w, "evidence", None) or [])]


def _tr_upper(v: str) -> str:
    return v.replace("i", "İ").replace("ı", "I").upper()


def normalize_class_group(v: str | None) -> str | None:
    """Şube adının TEK biçimi (2026-09-29): sınıf + '-' + BÜYÜK harf/ad.
    '10 - a' / '10a' / '10A' → '10-A' · '12 mezun' / '12MEZUN' → '12-MEZUN' ·
    'mezun a' → 'Mezun-A' · yalnız sınıf '11' → '11'. Sınıf taşımayan eski serbest
    adlar yalnız boşluk sadeleştirilerek korunur. Boş → None."""
    import re as _re

    s = " ".join((v or "").split())[:60]
    if not s:
        return None
    m = _re.match(r"^(\d{1,2})(?!\d)\s*[-./_ ]*\s*(.*)$", s)
    if m and 5 <= int(m.group(1)) <= 12:
        rest = _tr_upper(m.group(2).strip(" -./_"))
        return f"{int(m.group(1))}-{rest}" if rest else str(int(m.group(1)))
    if s.lower().startswith("mezun"):
        rest = _tr_upper(s[5:].strip(" -./_"))
        return f"Mezun-{rest}" if rest else "Mezun"
    return s


def class_group_for_student(code: str, student: User) -> str | None:
    """Koçun yalnız harf/kısa ad yazdığı durumda ('A', 'Sayısal') sınıf öğrenciden
    eklenir: 10. sınıf → '10-A', mezun → 'Mezun-A', sınıfı yoksa 'A'."""
    code = _tr_upper(" ".join(code.split()).strip(" -./_"))[:40]
    if not code:
        return None
    if getattr(student, "is_graduate", False):
        return f"Mezun-{code}"
    if student.grade_level:
        return f"{student.grade_level}-{code}"
    return code


def class_group_grade(v: str | None) -> int | str | None:
    """Şube adının işaret ettiği sınıf: '12-A' / '12 Sayısal' / '9A' → 12/9;
    'Mezun ...' → 'mezun'; sınıf taşımayan ad ('Hafta sonu') → None.
    Yalnız 5-12 aralığı sınıf sayılır (başka sayılar grup numarasıdır)."""
    import re as _re

    s = " ".join((v or "").split()).lower()
    if not s:
        return None
    if s.startswith("mezun"):
        return "mezun"
    m = _re.match(r"^(\d{1,2})(?!\d)", s)
    if m and 5 <= int(m.group(1)) <= 12:
        return int(m.group(1))
    return None


def _group_sort_key(v: str | None) -> tuple:
    """'9-A' < '10-A' < '10-B' < 'Mezun' — sayı önekini sayı olarak sırala."""
    import re as _re

    s = v or ""
    m = _re.match(r"^(\d+)(.*)$", s)
    return (0, int(m.group(1)), m.group(2).lower()) if m else (1, 0, s.lower())


@router.post(
    "/students/class-group",
    response_model=MutationResponse[StudentClassGroupResult],
)
def teacher_students_class_group_v2(
    body: StudentClassGroupBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Seçili öğrencileri bir şubeye ata (boş = şubeyi kaldır). Yalnız koçun
    kendi öğrencileri; diğerleri skipped_invalid_ids."""
    ids = list(dict.fromkeys(int(x) for x in (body.student_ids or [])))
    if len(ids) > 500:
        raise _validation_error("too_many_students", "Tek seferde en fazla 500 öğrenci.")
    grp = normalize_class_group(body.class_group)
    rows = (
        db.query(User)
        .filter(User.teacher_id == user.id, User.role == UserRole.STUDENT,
                User.id.in_(ids or [0]))
        .all()
    )
    found = {u.id for u in rows}
    raw = " ".join((body.class_group or "").split())
    # Yalnız harf/kısa ad yazıldıysa (sınıf yok) sınıf öğrenciden eklenir →
    # uyuşmazlık imkânsız. Sınıf yazıldıysa ('12-A') tek biçime çevrilip korunur.
    per_student: dict[int, str | None] = {}
    if raw and class_group_grade(raw) is None and not raw.lower().startswith("mezun"):
        for u in rows:
            per_student[u.id] = class_group_for_student(raw, u)
    target = class_group_grade(grp) if not per_student else None
    if target is not None and not body.force:
        mism = []
        for u in rows:
            ok = u.is_graduate if target == "mezun" else (
                not u.is_graduate and u.grade_level == target)
            if not ok:
                mism.append({"id": u.id, "name": u.full_name,
                             "grade_label": u.display_grade_label})
        if mism:
            tl = "mezun" if target == "mezun" else f"{target}. sınıf"
            raise HTTPException(status_code=409, detail={
                "error": "conflict", "code": "grade_mismatch",
                "message": (f"“{grp}” adı {tl} şubesi gibi görünüyor ama seçtiğin "
                            f"{len(mism)} öğrenci {tl} değil. Şube yalnız bir etikettir; "
                            "öğrencinin sınıfını değiştirmez."),
                "details": {"group_grade_label": tl, "students": mism},
            })
    for u in rows:
        u.class_group = per_student.get(u.id, grp) if per_student else grp
    db.commit()
    assigned = sorted({per_student[u.id] for u in rows if per_student.get(u.id)}) if per_student else []
    keys = [f"teacher:{user.id}:students"]
    return MutationResponse[StudentClassGroupResult](
        data=StudentClassGroupResult(
            updated_count=len(rows),
            class_group=(", ".join(assigned) if assigned else grp),
            skipped_invalid_ids=[i for i in ids if i not in found],
        ),
        invalidate=keys,
    )


# =============================================================================
# 3) GET /teacher/students/{id} — 360 paneli
# =============================================================================


def _task_frac(t: Task) -> float:
    """Görev tamamlama oranı (0..1) — manşet/Durum Özeti için.

    COMPLETED görev → 1.0 (tip fark etmez; Diğer/Video/Özet/Tekrar dahil).
    Sayısal görev → çözülen/planlanan soru (max 1). Kalemsiz etkinlik
    tamamlanmamışsa 0. "Diğer" görevi tamamlanınca tamamlamaya SAYILIR.
    """
    if t.status == TaskStatus.COMPLETED:
        return 1.0
    p = sum(int(it.planned_count or 0) for it in t.book_items)
    if p <= 0:
        return 0.0
    c = sum(int(it.completed_count or 0) for it in t.book_items)
    return min(1.0, c / p)


def _task_based_summary(tasks: list[Task]) -> tuple[int, int, float]:
    """(tamamlanan_görev, toplam_görev, oran 0..1) — görev-bazlı (etkinlik dahil)."""
    total = len(tasks)
    if total == 0:
        return 0, 0, 0.0
    fracs = [_task_frac(t) for t in tasks]
    done = sum(1 for f in fracs if f >= 1.0)
    return done, total, sum(fracs) / total


def _build_gorev_breakdown(g):
    """gorev_stats.GorevSummary → API GorevBreakdown (360/gün/hafta ortak)."""
    from app.routes.api_v2.schemas.teacher import (
        GorevBreakdown, GorevSubjectItem, GorevDenemeItem,
    )
    return GorevBreakdown(
        gorev_total=g.gorev_total, gorev_done=g.gorev_done, gorev_pct=g.gorev_pct,
        test_planned=g.test_planned, test_completed=g.test_completed,
        deneme_planned=g.deneme_planned, deneme_completed=g.deneme_completed,
        deneme_count=g.deneme_units,
        deneme_done=g.cat_done["deneme"] + g.cat_done["tam_deneme"],
        etkinlik_count=g.cat_total["etkinlik"], etkinlik_done=g.cat_done["etkinlik"],
        subjects=[
            GorevSubjectItem(
                subject_name=x.subject_name, gorev_total=x.gorev_total,
                gorev_done=x.gorev_done, pct=x.pct,
                test_planned=x.test_planned, test_completed=x.test_completed,
            ) for x in g.subjects
        ],
        denemeler=[
            GorevDenemeItem(
                title=d.title, subject=d.subject_name, category=d.category,
                planned=d.planned, completed=d.completed, done=d.done,
            ) for d in g.denemeler
        ],
    )


@router.get(
    "/students/{student_id}",
    response_model=TeacherStudentDetailResponse,
)
def teacher_student_detail_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrenci 360 — profil + program özeti + uyarılar.

    Sahiplik 404: başkasının öğrencisi veya cross-tenant erişim.
    """
    from app.routes.teacher_program import _resolve_week_anchor
    from app.routes.api_v2.schemas.teacher import StudentActivePhase

    student = _get_owned_student(db, student_id, user.id)
    today = date.today()
    sn = student_snapshot(db, student, today=today)

    # GÖREV-BAZLI Durum Özeti (etkinlik/"Diğer" görevleri de sayılır).
    # Eski today_pct/week_pct soru-bazlıydı → tamamlanan "Diğer" görev manşete
    # girmiyordu ("Bugün 0/6 görev %0" yanlışı). Yayınlanmış (taslak olmayan)
    # görevler üzerinden, hafta-görünümü manşetiyle aynı _task_frac mantığı.
    _week_start = today - timedelta(days=6)
    _task_opts = joinedload(Task.book_items).joinedload(TaskBookItem.book).joinedload(Book.subject)
    _today_tasks = (
        db.query(Task).options(_task_opts)
        .filter(Task.student_id == student.id, Task.date == today, Task.is_draft.is_(False))
        .all()
    )
    _week_tasks = (
        db.query(Task).options(_task_opts)
        .filter(Task.student_id == student.id, Task.date >= _week_start,
                Task.date <= today, Task.is_draft.is_(False))
        .all()
    )
    # Görev/test/deneme ayrımlı özet (tek merkez: gorev_stats)
    from app.services import gorev_stats
    _today_g = gorev_stats.summarize(_today_tasks)
    _week_g = gorev_stats.summarize(gorev_stats.settled_tasks(_week_tasks, today))
    today_done, today_tasks_total = _today_g.gorev_done, _today_g.gorev_total
    today_task_pct = _today_g.gorev_pct / 100
    week_done, week_tasks_total = _week_g.gorev_done, _week_g.gorev_total
    week_task_pct = _week_g.gorev_pct / 100

    # Soru-bazlı (hacim) — geriye uyum için korunur; "8 test" gibi sayılar bunu kullanır.
    today_pct = (sn.today.completed / sn.today.planned) if sn.today.planned > 0 else 0.0
    week_pct = (sn.week.completed / sn.week.planned) if sn.week.planned > 0 else 0.0
    warnings_text = [f"{w.title}: {w.detail}" for w in sn.warnings]

    # Uyarı kodu → kanıt sayfası (koç tek tıkla detaya gitsin)
    from app.routes.api_v2.schemas.teacher import WarningItem
    warning_items: list[WarningItem] = []
    for w in sn.warnings:
        link, label = warning_link(student.id, w.code)
        warning_items.append(WarningItem(
            level=w.level, code=w.code, title=w.title, detail=w.detail,
            link=link, link_label=label, evidence=warning_evidence(w),
        ))

    # Paket 3.5b — anchor durumu + aktif dönem rozeti
    week_anchor = _resolve_week_anchor(db, student)
    anchor_is_manual = student.program_anchor_date is not None
    # Aktif (explicit) program varsa anchor fallback'i kullanılmıyor → UI kartı gizler.
    from app.services.weekly_program_service import get_active_program
    has_active_program = get_active_program(db, student_id=student.id, today=today) is not None

    active_phase: StudentActivePhase | None = None
    if student.academic_year is not None:
        ph = student.academic_year.active_phase_on(today)
        if ph is not None:
            active_phase = StudentActivePhase(
                kind=ph.kind.value if ph.kind else "regular",
                kind_label=ph.kind_label,
                kind_badge=ph.kind_badge,
                name=ph.name,
                start_date=ph.start_date.isoformat(),
                end_date=ph.end_date.isoformat(),
            )

    return TeacherStudentDetailResponse(
        student=_build_brief_profile(student),
        program_summary=StudentProgramSummary(
            today_planned=sn.today.planned,
            today_completed=sn.today.completed,
            today_pct=today_pct,
            week_planned=sn.week.planned,
            week_completed=sn.week.completed,
            week_pct=week_pct,
            consistency_7d=float(sn.consistency_7d),
            hit_rate_7d=float(sn.hit_rate_7d),
            rate_7d=float(sn.rate_7d),
            # Görev-bazlı (etkinlik dahil) — Durum Özeti "X/Y görev" için
            today_tasks_total=today_tasks_total,
            today_tasks_done=today_done,
            today_task_pct=today_task_pct,
            week_tasks_total=week_tasks_total,
            week_tasks_done=week_done,
            week_task_pct=week_task_pct,
            pool=pool_status_out(sn.pool),
        ),
        worst_warning_level=sn.worst_warning_level,
        warnings=warnings_text,
        warning_items=warning_items,
        extra_items=[
            WarningItem(level=w.level, code=w.code, title=w.title, detail=w.detail,
                        link=warning_link(student.id, w.code)[0],
                        link_label=warning_link(student.id, w.code)[1],
                        evidence=warning_evidence(w))
            for w in sn.extra_warnings
        ],
        good_items=[
            WarningItem(level="green", code=w.code, title=w.title, detail=w.detail,
                        link=warning_link(student.id, w.code)[0],
                        link_label=warning_link(student.id, w.code)[1],
                        evidence=warning_evidence(w))
            for w in sn.good_signals
        ],
        headline=sn.headline,
        pending_request_count=_pending_request_count_for_student(db, student.id),
        active_phase=active_phase,
        week_anchor=week_anchor.isoformat() if week_anchor else None,
        anchor_is_manual=anchor_is_manual,
        has_active_program=has_active_program,
        gorev_today=_build_gorev_breakdown(_today_g),
        gorev_week=_build_gorev_breakdown(_week_g),
    )


# =============================================================================
# POST /students/{id}/set-week-anchor — Koçluk takvimi anchor edit
# =============================================================================


@router.post(
    "/students/{student_id}/set-week-anchor",
    response_model=MutationResponse[dict],
)
def teacher_set_week_anchor_v2(
    student_id: int,
    body: SetWeekAnchorBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Manuel hafta anchor'ı set et veya temizle (Jinja teacher_program.py:518-552 parite).

    `anchor="clear"` ile manuel anchor silinir → fallback (en eski Task tarihi).
    Aksi halde ISO YYYY-MM-DD parse edilip `program_anchor_date` set edilir.
    """
    student = _get_owned_student(db, student_id, user.id)
    raw = (body.anchor or "").strip()
    if raw.lower() == "clear":
        student.program_anchor_date = None
    else:
        try:
            student.program_anchor_date = date.fromisoformat(raw)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error": "validation",
                    "code": "invalid_anchor_date",
                    "message": "Geçersiz tarih. YYYY-MM-DD veya 'clear' bekleniyor.",
                },
            )
    db.commit()
    db.refresh(student)
    new_anchor = student.program_anchor_date
    return MutationResponse[dict](
        data={
            "anchor": new_anchor.isoformat() if new_anchor else None,
            "is_manual": new_anchor is not None,
        },
        invalidate=[
            f"teacher:{user.id}:students:{student.id}",
            f"teacher:{user.id}:students:{student.id}:week",
        ],
    )


# =============================================================================
# KP4a — Deneme sınavı sonuçları (Akademik Çıktı / Deneme Takibi)
# =============================================================================


def _exam_section_options() -> list[ExamSectionOption]:
    return [
        ExamSectionOption(value=sec.value, label=EXAM_SECTION_LABELS[sec])
        for sec in ExamSection
    ]


def _get_owned_exam(db: Session, exam_id: int, teacher_id: int) -> ExamResult:
    """Öğretmenin kendi öğrencisine ait deneme kaydını yükle, değilse 404."""
    exam = (
        db.query(ExamResult)
        .join(User, User.id == ExamResult.student_id)
        .filter(ExamResult.id == exam_id, User.teacher_id == teacher_id)
        .first()
    )
    if not exam:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "not_found",
                "code": "exam_not_found",
                "message": "Deneme kaydı bulunamadı.",
            },
        )
    return exam


def split_program_exams(exams: list[ExamResult]) -> tuple[list[ExamResult], list[ExamResult]]:
    """(analiz denemeleri, program denemeleri) — sıra korunur.

    Program denemesi (görevden açılan, import_source="task") konu analizi taşımaz;
    Denemeler analiz listesine/özetine karışmaz (2026-10-20 kullanıcı kararı).
    """
    from app.models.exam_result import is_program_exam
    analysis = [e for e in exams if not is_program_exam(e)]
    program = [e for e in exams if is_program_exam(e)]
    # Aynı gündeki program denemeleri "1., 2. deneme" sırasıyla (kalem id) — yeni önce.
    program.sort(key=lambda e: (e.exam_date, e.task_book_item_id or 0, e.id), reverse=True)
    return analysis, program


def exam_list_summary(exams: list[ExamResult]) -> ExamListSummary:
    """Liste özeti — exams DESC sıralı (ilk = en yeni).

    Net istatistikleri yalnız ANA genel seriden: TYT (120 soru) ile AYT (80 soru)
    netleri aynı ortalamaya girerse "ortalama 91, gelişim −38" gibi anlamsız sayı
    çıkar (Emir #113, 2026-11-10). `count` tüm denemelerin sayısıdır.
    """
    from app.services import exam_scope

    key = exam_scope.primary_general_key(exams)
    general = key is not None
    if key is None:
        # Tam deneme yok (yalnız oturum/branş): en çok denemesi olan seri — sözel ile sayısal
        # oturum netleri ASLA birlikte ortalanmaz (2026-11-11).
        opts = [o for o in exam_scope.series_options(exams) if o["kind"] != "birlesik"]
        key = opts[0]["value"] if opts else None
    ser = [e for e in exams if exam_scope.series_key(e) == key] if key else list(exams)
    nets = [e.net for e in ser]
    n = len(nets)
    last_net = nets[0] if nets else None
    first_net = nets[-1] if nets else None
    return ExamListSummary(
        count=len(exams),
        avg_net=round(sum(nets) / n, 2) if n else 0.0,
        best_net=round(max(nets), 2) if nets else 0.0,
        last_net=last_net,
        first_net=first_net,
        trend_delta=round(last_net - first_net, 2) if n >= 2 else None,
        series_label=exam_scope.exam_scope(ser[0]).series_label if ser else None,
        series_count=n,
        subject_progress=([] if general else _subject_progress(exams)),
    )


def _subject_progress(exams: list[ExamResult]) -> list[dict]:
    """Ders bazlı ilerleme — tam deneme yokken (yalnız oturum/branş) özetin asıl ölçüsü.
    Her ders kendi içinde kıyaslanır (Türkçe yalnız sözel oturumda geçer, karışmaz).
    exams DESC sıralı; ilk = en yeni."""
    from app.services import exam_scope

    by: dict[str, list[tuple]] = {}
    label: dict[str, str] = {}
    for e in reversed(exams):            # eskiden yeniye
        try:
            rows = json.loads(e.subject_nets) if e.subject_nets else []
        except ValueError:
            rows = []
        for d in rows if isinstance(rows, list) else []:
            if not isinstance(d, dict) or not d.get("name"):
                continue
            q = int(d.get("correct") or 0) + int(d.get("wrong") or 0) + int(d.get("blank") or 0)
            if q <= 0:
                continue
            k = exam_scope.lgs_subject_key(d["name"]) or exam_scope._canon_subject(d["name"])
            label.setdefault(k, str(d["name"]))
            by.setdefault(k, []).append((e.exam_date.isoformat(), float(d.get("net") or 0), q))
    out = []
    for k, pts in by.items():
        first, last = pts[0], pts[-1]
        out.append({"name": label[k], "count": len(pts), "questions": last[2],
                    "first_net": round(first[1], 2), "last_net": round(last[1], 2),
                    "change": round(last[1] - first[1], 2) if len(pts) >= 2 else None,
                    "last_date": last[0]})
    return sorted(out, key=lambda x: x["name"])


def _build_exam_row(exam: ExamResult, *, created_by_name: str | None) -> ExamResultRow:
    subjects: list[ExamSubjectRow] = []
    if exam.subject_nets:
        try:
            for item in json.loads(exam.subject_nets):
                subjects.append(
                    ExamSubjectRow(
                        name=str(item.get("name", "")),
                        correct=int(item.get("correct", 0)),
                        wrong=int(item.get("wrong", 0)),
                        blank=int(item.get("blank", 0)),
                        net=float(item.get("net", 0.0)),
                        unmatched=bool(item.get("unmatched", False)),
                    )
                )
        except (ValueError, TypeError, AttributeError):
            subjects = []
    return ExamResultRow(
        id=exam.id,
        parent_notified_at=(
            exam.parent_notified_at.isoformat() if exam.parent_notified_at else None
        ),
        title=exam.title,
        exam_date=exam.exam_date.isoformat(),
        section=exam.section.value,
        section_label=EXAM_SECTION_LABELS[exam.section],
        total_correct=exam.total_correct,
        total_wrong=exam.total_wrong,
        total_blank=exam.total_blank,
        total_questions=exam.total_correct + exam.total_wrong + exam.total_blank,
        net=exam.net,
        subjects=subjects,
        note=exam.note,
        created_at=exam.created_at,
        created_by_name=created_by_name,
        import_source=exam.import_source,
        score=_exam_score(exam),
        averages=_exam_averages(exam),
        exam_count=_exam_count(exam),
        **_exam_scope_fields(exam),
    )


def _exam_count(exam: ExamResult) -> int:
    """Program denemesinde toplu sonuç kaç denemeyi kapsıyor (analysis_meta.exams)."""
    try:
        return max(1, int((json.loads(exam.analysis_meta or "{}") or {}).get("exams") or 1))
    except (ValueError, TypeError, AttributeError):
        return 1


def _exam_scope_fields(exam: ExamResult) -> dict:
    from app.services import exam_scope as _es
    sc = _es.exam_scope(exam)
    return {
        "scope": sc.kind, "scope_subject": sc.subject, "scope_session": sc.session,
        "scope_forced": _es._meta_scope(exam) is not None,
        "series_key": sc.series_key, "series_label": sc.series_label,
    }


def _exam_averages(exam: ExamResult) -> "ExamAverages | None":
    """Genel ortalama (Faz 3) — karne okuması ya da koç girişi; yoksa None."""
    from app.routes.api_v2.schemas.teacher import ExamAverages
    from app.services.exam_faz3 import averages_for_exam
    try:
        a = averages_for_exam(exam)
    except Exception:  # noqa: BLE001 — liste hiçbir zaman ortalama yüzünden düşmez
        return None
    return ExamAverages(**a) if a else None


def _exam_score(exam: ExamResult) -> "ExamScoreInfo | None":
    """analysis_meta.score_info → ExamScoreInfo (boş/bozuk → None)."""
    if not exam.analysis_meta:
        return None
    try:
        info = (json.loads(exam.analysis_meta) or {}).get("score_info") or {}
    except (ValueError, TypeError):
        return None
    if not isinstance(info, dict):
        return None

    def _num(v, cast):
        try:
            return cast(v) if v is not None and v != "" else None
        except (TypeError, ValueError):
            return None

    out = ExamScoreInfo(
        score=_num(info.get("score"), float),
        rank_overall=_num(info.get("rank_overall"), int),
        participants=_num(info.get("participants"), int),
        extra=(str(info["extra"])[:300] if info.get("extra") else None),
    )
    if out.score is None and out.rank_overall is None and out.participants is None and not out.extra:
        return None
    return out


def build_exam_questions(db: Session, exam: ExamResult) -> "ExamQuestionsResponse":
    """Denemenin soru satırları (salt okuma) — koç ve öğrenci uçları ortak."""
    from app.models.exam_result import ExamResultQuestion

    qs = (
        db.query(ExamResultQuestion)
        .filter(ExamResultQuestion.exam_result_id == exam.id)
        .order_by(ExamResultQuestion.id)
        .all()
    )
    return ExamQuestionsResponse(
        exam_id=exam.id,
        items=[
            ExamQuestionItem(
                subject=(q.subject_name_raw or (q.subject.name if q.subject else "") or "Diğer"),
                question_no=q.question_no,
                topic_label=q.topic_label_raw,
                topic_name=q.topic.name if q.topic else None,
                correct_answer=q.correct_answer,
                student_answer=q.student_answer,
                result=q.result,
            )
            for q in qs
        ],
    )


def _validate_and_compute_exam(body: "ExamCreateBody") -> dict:
    """ExamCreateBody doğrula + net/toplam hesapla — create + update ortak kullanır.

    Hata → HTTPException (422). Dönüş: title / exam_date / section / total_* / net /
    subject_payload (ders kırılımı varsa toplamlar ondan türetilir).
    """
    title = (body.title or "").strip()
    if not title:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "title_required",
                    "message": "Deneme adı zorunlu."},
        )
    try:
        exam_date = date.fromisoformat((body.exam_date or "").strip())
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "invalid_date",
                    "message": "Geçersiz tarih. YYYY-MM-DD bekleniyor."},
        )
    try:
        section = ExamSection(body.section)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "invalid_section",
                    "message": "Geçersiz sınav türü."},
        )

    subject_payload: list[dict] = []
    if body.subjects:
        tc = tw = tb = 0
        for subj in body.subjects:
            name = (subj.name or "").strip()
            if not name:
                continue
            c = max(int(subj.correct), 0)
            w = max(int(subj.wrong), 0)
            b = max(int(subj.blank), 0)
            tc += c
            tw += w
            tb += b
            subject_payload.append({
                "name": name, "correct": c, "wrong": w, "blank": b,
                "net": subject_net(c, w, section),  # ders neti negatif olabilir
            })
        total_correct, total_wrong, total_blank = tc, tw, tb
    else:
        total_correct = max(int(body.total_correct), 0)
        total_wrong = max(int(body.total_wrong), 0)
        total_blank = max(int(body.total_blank), 0)

    if total_correct + total_wrong + total_blank <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "empty_exam",
                    "message": "En az bir doğru/yanlış/boş değeri girilmeli."},
        )

    return {
        "title": title[:200],
        "exam_date": exam_date,
        "section": section,
        "total_correct": total_correct,
        "total_wrong": total_wrong,
        "total_blank": total_blank,
        "net": compute_net(total_correct, total_wrong, section),
        "subject_payload": subject_payload,
    }


@router.get(
    "/students/{student_id}/topic-performance",
    response_model=TopicPerformanceResponse,
)
def teacher_student_topic_performance_v2(
    student_id: int,
    period: str | None = None,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrencinin ders → konu test performansı (çözülen test + D/Y + doğruluk).

    Sahiplik 404. DENEME kitapları hariç (deneme ayrı yüzeyde).
    P3: varsayılan GÜNCEL DÖNEM — geçen yılın performansı bu yılın tablosuna
    karışmaz. `?period=all` tüm geçmiş, `?period=<id>` belirli dönem.
    """
    student = _get_owned_student(db, student_id, user.id)
    from app.services.topic_performance import compute_topic_performance

    win = grade_period_service.resolve_window(db, student.id, period)
    from app.services.topic_performance import loss_focus

    perf = compute_topic_performance(db, student.id, start=win.start, end=win.end)
    return build_topic_performance_response(
        perf,
        grade_period_service.build_filter_meta(db, student.id, win),
        focus=loss_focus(db, student.id, perf),
    )


@router.get("/students/{student_id}/topic-insights")
def teacher_student_topic_insights_v2(
    student_id: int,
    topic_ids: str = Query(..., max_length=600, description="Virgülle konu id'leri (en çok 60)"),
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Hafta ızgarası konu özeti: görevin konusunda ilerleme + kaynak kaynak çözülen/toplam
    + D/Y/B performansı. Müfredat sekmesi ve Konu Performansı ile aynı servisler. Sahiplik 404."""
    from app.services.topic_insight import build_topic_insights

    student = _get_owned_student(db, student_id, user.id)
    try:
        ids = sorted({int(x) for x in topic_ids.split(",") if x.strip()})[:60]
    except ValueError:
        raise HTTPException(status_code=422, detail="invalid_topic_ids")
    data = build_topic_insights(db, student, user.id, ids)
    return {"items": [data[i] for i in ids if i in data]}


@router.get(
    "/students/{student_id}/curriculum",
    response_model=CurriculumProgressResponse,
)
def teacher_student_curriculum_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrencinin müfredat ilerlemesi — hibrit omurga (resmi konu sırası + durum +
    tamamlama oranı + 'nerede'). Eşleşmemiş üniteler 'ekstra' grubunda. Sahiplik 404.
    + Deneme çapraz doğrulaması (Faz 3): işlenmiş görünen konuda son denemeler
    düşük doğruluk gösteriyorsa konu satırı işaretlenir (best-effort)."""
    from app.services import curriculum_progress as cp

    student = _get_owned_student(db, student_id, user.id)
    res = cp.compute_curriculum_progress(db, student, user.id)
    try:
        from app.services.exam_consistency import mismatch_map

        mismatches = mismatch_map(db, student.id)
    except Exception:  # noqa: BLE001 — rozet best-effort, panel bloklanmaz
        mismatches = {}

    def _mm(topic_id: int) -> dict:
        return mismatches.get(topic_id) or {}

    return CurriculumProgressResponse(
        curriculum_model=res.curriculum_model,
        grade_level=res.grade_level,
        overall_total_topics=res.overall_total_topics,
        overall_started_topics=res.overall_started_topics,
        overall_coverage_pct=res.overall_coverage_pct,
        subjects=[
            CurriculumSubjectItem(
                subject_id=s.subject_id, name=s.name, order=s.order,
                total_topics=s.total_topics, started_topics=s.started_topics,
                completed_topics=s.completed_topics, no_resource_topics=s.no_resource_topics,
                coverage_pct=s.coverage_pct, last_topic_name=s.last_topic_name,
                next_topic_name=s.next_topic_name,
                topics=[
                    CurriculumTopicItem(
                        topic_id=t.topic_id, name=t.name, order=t.order,
                        has_resource=t.has_resource, test_total=t.test_total,
                        completed=t.completed, reserved=t.reserved, status=t.status, pct=t.pct,
                        unit_name=t.unit_name, grade_level=t.grade_level, in_focus=t.in_focus,
                        closed=t.closed, closed_at=t.closed_at,
                        sourceless_completed=t.sourceless_completed,
                        pool_remaining=t.pool_remaining, pool_marked=t.pool_marked,
                        exam_mismatch=bool(_mm(t.topic_id)),
                        exam_accuracy_pct=_mm(t.topic_id).get("accuracy_pct"),
                        exam_answered=_mm(t.topic_id).get("answered"),
                        exam_manual_heavy=bool(_mm(t.topic_id).get("manual_heavy")),
                        sources=[
                            CurriculumTopicSource(book_name=bn, completed=c, total=tt)
                            for bn, c, tt in t.sources
                        ],
                    )
                    for t in s.topics
                ],
                pool_remaining=s.pool_remaining,
                prior_total_topics=s.prior_total_topics,
                prior_started_topics=s.prior_started_topics,
                prior_completed_topics=s.prior_completed_topics,
            )
            for s in res.subjects
        ],
        focus_grade=res.focus_grade,
        cumulative_total_topics=res.cumulative_total_topics,
        cumulative_started_topics=res.cumulative_started_topics,
        cumulative_coverage_pct=res.cumulative_coverage_pct,
        grades=[
            CurriculumGradeItem(
                grade=g.grade, total_topics=g.total_topics, started_topics=g.started_topics,
                completed_topics=g.completed_topics, coverage_pct=g.coverage_pct, is_focus=g.is_focus,
            )
            for g in res.grades
        ],
        extras=[
            CurriculumExtraItem(
                section_id=e.section_id, label=e.label, book_name=e.book_name,
                subject_name=e.subject_name, test_total=e.test_total, completed=e.completed,
            )
            for e in res.extras
        ],
        projection=(
            CurriculumProjectionItem(
                has_exam=res.projection.has_exam,
                days_to_exam=res.projection.days_to_exam,
                remaining_topics=res.projection.remaining_topics,
                pace_per_week=res.projection.pace_per_week,
                projected_coverage_pct=res.projection.projected_coverage_pct,
                verdict=res.projection.verdict,
                target_kind=res.projection.target_kind,
                target_date=res.projection.target_date,
                target_label=res.projection.target_label,
            )
            if res.projection else None
        ),
        program_mode=res.program_mode,
        pool_period_id=res.pool_period_id,
        pool_unlinked=[
            CurriculumPoolUnlinkedItem(item_id=u.item_id, subject_name=u.subject_name, title=u.title,
                                       quantity=u.quantity, done=u.done)
            for u in res.pool_unlinked
        ],
    )


def _next_units_payload(units) -> list[NextUnitItem]:
    return [
        NextUnitItem(
            subject_id=u.subject_id, subject_name=u.subject_name, topic_id=u.topic_id,
            topic_name=u.topic_name, order=u.order, status=u.status,
            completed=u.completed, test_total=u.test_total,
            sections=[
                NextUnitSectionItem(
                    book_id=s.book_id, section_id=s.section_id, book_name=s.book_name,
                    section_label=s.section_label, test_total=s.test_total,
                    completed=s.completed, reserved=s.reserved, remaining=s.remaining,
                )
                for s in u.sections
            ],
        )
        for u in units
    ]


@router.get(
    "/students/{student_id}/next-units",
    response_model=NextUnitsResponse,
)
def teacher_student_next_units_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Program yaparken SIRADAKİ atanabilir üniteler (resmi sırada, tamamlanmamış,
    kaynaklı) + atanabilir section'ları (tek-tık görev için). Deterministik, ücretsiz."""
    from app.services import curriculum_progress as cp

    student = _get_owned_student(db, student_id, user.id)
    units = cp.next_units_for_assignment(db, student, user.id, per_subject=2)
    return NextUnitsResponse(units=_next_units_payload(units), ai_used=False)


@router.post(
    "/students/{student_id}/next-units/ai-prioritize",
    response_model=NextUnitsResponse,
)
def teacher_student_next_units_ai_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Sıradaki üniteleri AI ile akıllı önceliklendir (perf + sınav + sıra). KREDİ DÜŞER.
    Ücretli paket + rıza gerekir."""
    from app.services import curriculum_progress as cp
    from app.services.ai_book_template import AIServiceUnavailable
    from app.services.credits import CreditBlocked, CreditOwner, consume_credits
    from app.services.topic_performance import compute_topic_performance

    student = _get_owned_student(db, student_id, user.id)
    _require_ai_premium(db, user)
    if user.ai_capture_consent_at is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error": "forbidden", "code": "consent_required",
                    "message": "AI özellikleri için önce açık rıza vermelisiniz."},
        )
    units = cp.next_units_for_assignment(db, student, user.id, per_subject=2)
    if not units:
        return NextUnitsResponse(units=[], ai_used=False)

    # Zayıf konular (doğruluk düşük) — topic_performance'tan
    weak: list[str] = []
    for sp in compute_topic_performance(db, student.id):
        for tp in sp.topics:
            if tp.accuracy_pct is not None and tp.accuracy_pct < 55:
                weak.append(tp.topic_name)
    days_to_exam = None
    ed = student.effective_exam_date
    if ed is not None:
        days_to_exam = max(0, (ed - date.today()).days)

    owner = CreditOwner.for_user(user)
    try:
        with consume_credits(
            db, owner=owner, kind=UsageKind.AI_CURRICULUM_PRIORITY,
            actor_user_id=user.id, autocommit=False,
        ) as ctx:
            result = cp.ai_prioritize_units(
                units, exam_label=student.effective_exam_label,
                days_to_exam=days_to_exam, weak_topics=weak,
            )
            ctx.set_metadata({"student_id": student_id, "units": len(units)})
    except CreditBlocked as e:
        db.rollback()
        raise _ai_credit_exhausted_error(user, e.message)
    except cp.AIUnavailable as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"error": "upstream_unavailable", "code": "ai_unavailable",
                    "message": f"AI servisi şu an kullanılamıyor: {e}"},
        )
    db.commit()

    pri = result.get("priorities", {})
    items = _next_units_payload(units)
    for it in items:
        hit = pri.get(it.topic_id)
        if hit:
            it.ai_priority, it.ai_reason = hit[0], hit[1]
    # AI önceliğine göre sırala (öncelik verilmemişler sona)
    items.sort(key=lambda x: (x.ai_priority if x.ai_priority is not None else 999, x.order))
    return NextUnitsResponse(units=items, ai_used=True, ai_summary=result.get("summary"))


@router.get(
    "/students/{student_id}/exams",
    response_model=StudentExamListResponse,
)
def teacher_student_exams_v2(
    student_id: int,
    period: str | None = None,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrencinin deneme sonuçları — özet (ortalama/en iyi/gelişim) + liste.

    Sahiplik 404: başkasının öğrencisi veya cross-tenant erişim.
    P3: varsayılan GÜNCEL DÖNEM. Geçen yılın denemeleri silinmez — `?period=<id>`
    veya `?period=all` ile görülür; ama "bu yılın gidişatı" tablosunu bozmaz.
    """
    student = _get_owned_student(db, student_id, user.id)
    win = grade_period_service.resolve_window(db, student.id, period)
    q = db.query(ExamResult).filter(ExamResult.student_id == student.id)
    if win.start is not None:
        q = q.filter(ExamResult.exam_date >= win.start)
    if win.end is not None:
        q = q.filter(ExamResult.exam_date <= win.end)
    exams = q.order_by(ExamResult.exam_date.desc(), ExamResult.id.desc()).all()
    # created_by isimleri (tek sorguda)
    creator_ids = {e.created_by_id for e in exams if e.created_by_id}
    names: dict[int, str] = {}
    if creator_ids:
        for uid, full_name in (
            db.query(User.id, User.full_name)
            .filter(User.id.in_(creator_ids))
            .all()
        ):
            names[uid] = full_name

    def _row(e: ExamResult) -> ExamResultRow:
        return _build_exam_row(e, created_by_name=names.get(e.created_by_id) if e.created_by_id else None)

    analysis, program = split_program_exams(exams)
    return StudentExamListResponse(
        summary=exam_list_summary(analysis),
        rows=[_row(e) for e in analysis],
        section_options=_exam_section_options(),
        period=grade_period_service.build_filter_meta(db, student.id, win),
        program_rows=[_row(e) for e in program],
        student_grade=("mezun" if student.is_graduate
                       else (str(student.grade_level) if student.grade_level else None)),
    )


@router.post(
    "/students/{student_id}/exams",
    response_model=MutationResponse[ExamResultRow],
)
def teacher_create_exam_v2(
    student_id: int,
    body: ExamCreateBody,
    background_tasks: BackgroundTasks,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrenciye deneme sonucu ekle. Net sınav türüne göre hesaplanır
    (LGS: D-Y/3, YKS: D-Y/4). Ders kırılımı verilirse toplamlar ondan türetilir.
    """
    student = _get_owned_student(db, student_id, user.id)
    f = _validate_and_compute_exam(body)
    # Mükerrer koruması (elle giriş): aynı ad + aynı/yakın tarih → uyarı;
    # koç bilinçli "yine de kaydet" (force) diyebilir. PDF akışıyla aynı merkez.
    if not body.force:
        from app.services import exam_duplicate

        dup = exam_duplicate.find_duplicate(
            db, student.id, section=f["section"],
            title=f["title"], exam_date=f["exam_date"],
            subjects={k for k in (exam_duplicate._subject_key(s.name)
                                  for s in (body.subjects or [])) if k},
        )
        if dup is not None:
            raise HTTPException(status_code=409, detail={
                "error": "conflict", "code": "duplicate_exam",
                "message": dup.message(), "details": dup.as_details()})
    exam = ExamResult(
        student_id=student.id,
        created_by_id=user.id,
        title=f["title"],
        exam_date=f["exam_date"],
        section=f["section"],
        total_correct=f["total_correct"],
        total_wrong=f["total_wrong"],
        total_blank=f["total_blank"],
        net=f["net"],
        subject_nets=(
            json.dumps(f["subject_payload"], ensure_ascii=False)
            if f["subject_payload"] else None
        ),
        note=(body.note or "").strip()[:500] or None,
    )
    _set_exam_scope(exam, body.scope)
    db.add(exam)
    db.commit()
    db.refresh(exam)
    # P4: yeni deneme → veliye "Rota yorumlamaya hazır" push'u (yanıt sonrası,
    # taze session; throttle + mute + Rota-kapısı fonksiyonun içinde).
    from app.services.push_notifications import notify_parents_rota_exam_ready_bg
    background_tasks.add_task(
        notify_parents_rota_exam_ready_bg, student.id, student.full_name)
    _pool_exam_cross(db, student=student, exam_id=exam.id, actor=user)
    return MutationResponse[ExamResultRow](
        data=_build_exam_row(exam, created_by_name=user.full_name),
        invalidate=[
            f"teacher:{user.id}:students:{student.id}:exams",
            f"teacher:{user.id}:students:{student.id}",
        ],
    )


def _set_exam_scope(exam: ExamResult, scope: str | None) -> None:
    """analysis_meta.scope — "auto"/None işareti kaldırır (sistem tanır)."""
    if scope is None:
        return
    try:
        meta = json.loads(exam.analysis_meta) if exam.analysis_meta else {}
    except ValueError:
        meta = {}
    if not isinstance(meta, dict):
        meta = {}
    if scope in ("genel", "brans"):
        meta["scope"] = scope
        meta["scope_by"] = "coach"
    else:
        meta.pop("scope", None)
        meta.pop("scope_by", None)
    exam.analysis_meta = json.dumps(meta, ensure_ascii=False) if meta else None


@router.post("/exams/{exam_id}/scope", response_model=MutationResponse[ExamResultRow])
def teacher_set_exam_scope_v2(
    exam_id: int,
    body: ExamScopeBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Denemeyi genel / branş olarak işaretle (ya da "auto" ile sisteme bırak).

    Netler yalnız aynı kapsamdaki denemeler arasında kıyaslanır (exam_scope);
    sistemin tanıması yanlışsa koç buradan düzeltir. Sahiplik 404.
    """
    exam = _get_owned_exam(db, exam_id, user.id)
    _set_exam_scope(exam, body.scope)
    db.commit()
    db.refresh(exam)
    creator_name = None
    if exam.created_by_id:
        creator = db.get(User, exam.created_by_id)
        creator_name = creator.full_name if creator else None
    return MutationResponse[ExamResultRow](
        data=_build_exam_row(exam, created_by_name=creator_name),
        invalidate=[
            f"teacher:{user.id}:students:{exam.student_id}:exams",
            f"teacher:{user.id}:students:{exam.student_id}",
        ],
    )


@router.post("/exams/{exam_id}/section", response_model=MutationResponse[ExamResultRow])
def teacher_set_exam_section_v2(
    exam_id: int,
    body: ExamSectionBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Deneme türünü değiştir (2026-10-27) — kayıt, soru satırları ve konu eşleşmeleri
    korunur; yanlış cezası değişirse (LGS 3 ↔ diğerleri 4) net yeniden hesaplanır.
    Sahiplik 404 · program görevinden gelen deneme 409."""
    exam = _get_owned_exam(db, exam_id, user.id)
    if exam.import_source == "task":
        raise HTTPException(status_code=409, detail={
            "code": "task_linked",
            "message": "Bu deneme programdaki görevden geldi — türü görevden belirlenir."})
    try:
        new_sec = ExamSection(body.section)
    except ValueError:
        raise HTTPException(status_code=422, detail={
            "code": "invalid_section", "message": "Geçersiz deneme türü."})
    if new_sec != exam.section:
        old_pen = section_penalty(exam.section)
        exam.section = new_sec
        if section_penalty(new_sec) != old_pen:
            exam.net = compute_net(exam.total_correct or 0, exam.total_wrong or 0, new_sec)
            if exam.import_source == "pdf_import":
                student = db.get(User, exam.student_id)
                if student is not None:
                    rebuild_subject_nets(db, exam, student)
        db.commit()
        db.refresh(exam)
    creator_name = None
    if exam.created_by_id:
        creator = db.get(User, exam.created_by_id)
        creator_name = creator.full_name if creator else None
    return MutationResponse[ExamResultRow](
        data=_build_exam_row(exam, created_by_name=creator_name),
        invalidate=[
            f"teacher:{user.id}:students:{exam.student_id}:exams",
            f"teacher:{user.id}:students:{exam.student_id}",
        ],
    )


@router.get("/exams/{exam_id}/questions", response_model=ExamQuestionsResponse)
def teacher_exam_questions_v2(
    exam_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Denemenin soru satırları (salt okuma) — deneme detayı ve karne çıktısı.

    Elle girilen denemede soru satırı yoktur → boş liste. Sahiplik 404.
    """
    exam = _get_owned_exam(db, exam_id, user.id)
    return build_exam_questions(db, exam)


@router.post(
    "/exams/{exam_id}",
    response_model=MutationResponse[ExamResultRow],
)
def teacher_update_exam_v2(
    exam_id: int,
    body: ExamCreateBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Deneme kaydını DÜZENLE (hatalı giriş düzeltme). Sahiplik 404.

    Net/toplamlar create ile aynı kuralla yeniden hesaplanır. created_by_id
    DEĞİŞMEZ (kaydı kim girdiyse o kalır)."""
    exam = _get_owned_exam(db, exam_id, user.id)
    if exam.import_source == "task":
        raise HTTPException(
            status_code=409,
            detail={"code": "task_linked",
                    "message": "Bu deneme programdaki görevden geldi — sonucu görevden düzelt "
                               "(haftalık programda denemenin sonuç rozeti)."},
        )
    f = _validate_and_compute_exam(body)
    exam.title = f["title"]
    exam.exam_date = f["exam_date"]
    exam.section = f["section"]
    exam.total_correct = f["total_correct"]
    exam.total_wrong = f["total_wrong"]
    exam.total_blank = f["total_blank"]
    exam.net = f["net"]
    exam.subject_nets = (
        json.dumps(f["subject_payload"], ensure_ascii=False)
        if f["subject_payload"] else None
    )
    exam.note = (body.note or "").strip()[:500] or None
    if body.scope is not None:
        _set_exam_scope(exam, body.scope)
    db.commit()
    db.refresh(exam)
    creator_name = None
    if exam.created_by_id:
        creator = db.get(User, exam.created_by_id)
        creator_name = creator.full_name if creator else None
    return MutationResponse[ExamResultRow](
        data=_build_exam_row(exam, created_by_name=creator_name),
        invalidate=[
            f"teacher:{user.id}:students:{exam.student_id}:exams",
            f"teacher:{user.id}:students:{exam.student_id}",
        ],
    )


@router.delete(
    "/exams/{exam_id}",
    response_model=MutationResponse[dict],
)
def teacher_delete_exam_v2(
    exam_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Deneme kaydını sil. Sahiplik 404."""
    exam = _get_owned_exam(db, exam_id, user.id)
    student_id = exam.student_id
    db.delete(exam)
    db.commit()
    return MutationResponse[dict](
        data={"deleted": True, "id": exam_id},
        invalidate=[
            f"teacher:{user.id}:students:{student_id}:exams",
            f"teacher:{user.id}:students:{student_id}",
        ],
    )


# =============================================================================
# KS1 — Koçluk seansı / değerlendirme kaydı
# =============================================================================


def _compute_session_prefill(db: Session, student: User) -> dict:
    """Seans formu 'Bu haftanın verisi' otomatik paneli (Kova 1).

    Mevcut analitik servislerden hesaplanır; create'te auto_snapshot olarak
    kaydedilir (sonradan veri değişse de o günkü form korunur).
    """
    from app.services import analytics as an

    today = date.today()
    week = an.week_stats_for(db, student.id, today)
    pct = int(round(100 * week.completed / week.planned)) if week.planned > 0 else None
    # "test/gün hız" → yalnız soru bankası (deneme test'e karışmaz; tutarlılık)
    rate = round(an.recent_rate(db, student.id, today, 7, tests_only=True), 1)

    behind = []
    for s in an.subject_breakdown(db, student.id):
        if s["total"] > 0 and s["percent_done"] < 100:
            behind.append({"name": s["name"], "percent_done": s["percent_done"]})
    behind.sort(key=lambda x: x["percent_done"])
    behind = behind[:3]

    latest_exam = None
    exam_count = (
        db.query(func.count(ExamResult.id))
        .filter(ExamResult.student_id == student.id).scalar() or 0
    )
    last = (
        db.query(ExamResult)
        .filter(ExamResult.student_id == student.id)
        .order_by(ExamResult.exam_date.desc(), ExamResult.id.desc())
        .first()
    )
    if last is not None:
        total_q = last.total_correct + last.total_wrong + last.total_blank
        latest_exam = {
            "title": last.title,
            "exam_date": last.exam_date.isoformat(),
            "section_label": EXAM_SECTION_LABELS[last.section],
            "net": last.net,
            "net_pct": int(round(100 * last.net / total_q)) if total_q > 0 else None,
        }

    # Faz 3: son 7 günde işlenen müfredat üniteleri (seans "geçen hafta" analizi).
    from app.services import curriculum_progress as _cp
    recent_units = [
        {"subject": c.subject_name, "topic": c.topic_name, "tests": c.tests_completed}
        for c in _cp.recently_covered_units(db, student, days=7)
    ]

    return {
        "week_planned": week.planned,
        "week_completed": week.completed,
        "week_completion_pct": pct,
        "recent_rate": rate,
        "behind_subjects": behind,
        "latest_exam": latest_exam,
        "exam_count": int(exam_count),
        "recent_units": recent_units,
    }


def _get_owned_session(db: Session, session_id: int, teacher_id: int) -> CoachingSession:
    s = (
        db.query(CoachingSession)
        .join(User, User.id == CoachingSession.student_id)
        .filter(CoachingSession.id == session_id, User.teacher_id == teacher_id)
        .first()
    )
    if not s:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "not_found", "code": "session_not_found",
                    "message": "Seans kaydı bulunamadı."},
        )
    return s


def _load_str_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        return [str(x) for x in json.loads(raw)]
    except (ValueError, TypeError):
        return []


def _build_session_row(s: CoachingSession) -> CoachingSessionRow:
    tags: list[str] = []
    if s.tags:
        try:
            tags = [str(t) for t in json.loads(s.tags)]
        except (ValueError, TypeError):
            tags = []
    snap = None
    if s.auto_snapshot:
        try:
            snap = json.loads(s.auto_snapshot)
        except (ValueError, TypeError):
            snap = None
    return CoachingSessionRow(
        id=s.id,
        session_date=s.session_date.isoformat(),
        status=s.status.value,
        status_label=COACHING_STATUS_LABELS[s.status],
        duration_min=s.duration_min,
        channel=s.channel.value if s.channel else None,
        channel_label=COACHING_CHANNEL_LABELS[s.channel] if s.channel else None,
        agenda=s.agenda,
        next_change=s.next_change,
        coach_note=s.coach_note,
        mood=s.mood,
        tags=tags,
        auto_snapshot=snap,
        capture_source=s.capture_source.value,
        report_id=s.report_id,
        agenda_items=_load_str_list(s.agenda_items),
        created_at=s.created_at,
    )


def _validate_session_body(body: CoachingSessionCreateBody) -> tuple[date, str]:
    agenda = (body.agenda or "").strip()
    if not agenda:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "agenda_required",
                    "message": "Gündem (konuşulacaklar) zorunlu."},
        )
    try:
        sd = date.fromisoformat((body.session_date or "").strip())
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "invalid_date",
                    "message": "Geçersiz tarih. YYYY-MM-DD bekleniyor."},
        )
    if body.mood is not None and not (1 <= body.mood <= 5):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "invalid_mood",
                    "message": "Ruh hali 1-5 arası olmalı."},
        )
    return sd, agenda


def _validate_session_report(db: Session, body: CoachingSessionCreateBody, student_id: int) -> None:
    """Seansa bağlanan haftalık rapor bu öğrencinin olmalı (yabancı rapor 422)."""
    if not body.report_id:
        return
    from app.models import CoachingReport
    r = db.get(CoachingReport, body.report_id)
    if r is None or r.student_id != student_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "report_mismatch",
                    "message": "Rapor bu öğrenciye ait değil."},
        )


def _apply_session_body(s: CoachingSession, body: CoachingSessionCreateBody, sd: date, agenda: str) -> None:
    s.session_date = sd
    s.status = CoachingSessionStatus(body.status)
    s.duration_min = body.duration_min
    s.channel = CoachingChannel(body.channel) if body.channel else None
    s.agenda = agenda[:5000]
    s.next_change = (body.next_change or "").strip()[:2000] or None
    s.coach_note = (body.coach_note or "").strip()[:8000] or None
    s.mood = body.mood
    clean_tags = [t.strip() for t in (body.tags or []) if t and t.strip()]
    s.tags = json.dumps(clean_tags, ensure_ascii=False) if clean_tags else None
    if body.capture_source:
        s.capture_source = SessionCaptureSource(body.capture_source)
    # Haftalık rapor köprüsü: rapor bağı yalnız pozitifse yazılır (edit'te korunur)
    if body.report_id is not None:
        s.report_id = body.report_id or None
    if body.agenda_items:
        clean = [str(a).strip() for a in body.agenda_items if a and str(a).strip()]
        s.agenda_items = json.dumps(clean, ensure_ascii=False) if clean else None


@router.get("/students/{student_id}/sessions", response_model=StudentSessionListResponse)
def teacher_student_sessions_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrencinin koçluk seansları — özet (durum sayıları) + zaman çizelgesi."""
    student = _get_owned_student(db, student_id, user.id)
    rows = (
        db.query(CoachingSession)
        .filter(CoachingSession.student_id == student.id)
        .order_by(CoachingSession.session_date.desc(), CoachingSession.id.desc())
        .all()
    )
    counts = {st: 0 for st in CoachingSessionStatus}
    for r in rows:
        counts[r.status] += 1
    last_date = rows[0].session_date.isoformat() if rows else None
    return StudentSessionListResponse(
        summary=CoachingSessionSummary(
            total=len(rows),
            done_count=counts[CoachingSessionStatus.DONE],
            postponed_count=counts[CoachingSessionStatus.POSTPONED],
            cancelled_count=counts[CoachingSessionStatus.CANCELLED],
            no_show_count=counts[CoachingSessionStatus.NO_SHOW],
            last_session_date=last_date,
        ),
        rows=[_build_session_row(r) for r in rows],
    )


@router.get("/students/{student_id}/sessions/prefill", response_model=SessionPrefillResponse)
def teacher_session_prefill_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Seans formu otomatik panel verisi (haftalık tamamlama + hız + zayıf ders + son deneme)."""
    student = _get_owned_student(db, student_id, user.id)
    d = _compute_session_prefill(db, student)
    return SessionPrefillResponse(
        week_planned=d["week_planned"],
        week_completed=d["week_completed"],
        week_completion_pct=d["week_completion_pct"],
        recent_rate=d["recent_rate"],
        behind_subjects=[SessionPrefillSubject(**s) for s in d["behind_subjects"]],
        latest_exam=SessionPrefillExam(**d["latest_exam"]) if d["latest_exam"] else None,
        exam_count=d["exam_count"],
        recent_units=[SessionCoveredUnit(**u) for u in d.get("recent_units", [])],
        **_latest_report_fields(db, student.id),
    )


def _latest_report_fields(db: Session, student_id: int) -> dict:
    """Seans formu için en güncel haftalık raporun gündemi (best-effort)."""
    try:
        from app.models import CoachingReport as _CR
        from app.services import weekly_coach_report as _wcr
        r = (db.query(_CR).filter(_CR.student_id == student_id)
             .order_by(_CR.week_end.desc(), _CR.version.desc()).first())
        if r is None:
            return {}
        agenda = _wcr.load_ai_agenda(r) or _wcr.load_agenda(r)
        return {
            "latest_report_id": r.id,
            "latest_report_week": f"{r.week_start.isoformat()}/{r.week_end.isoformat()}",
            "latest_report_agenda": [
                {"key": a.get("key"), "title": a.get("title"), "detail": a.get("detail"),
                 "severity": a.get("severity")} for a in agenda[:12]
            ],
        }
    except Exception:  # noqa: BLE001 — prefill rapor olmadan da çalışır
        return {}


@router.post("/students/{student_id}/sessions", response_model=MutationResponse[CoachingSessionRow])
def teacher_create_session_v2(
    student_id: int,
    body: CoachingSessionCreateBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Seans kaydı oluştur. Otomatik snapshot (Kova 1) seans anında hesaplanıp saklanır."""
    student = _get_owned_student(db, student_id, user.id)
    sd, agenda = _validate_session_body(body)
    _validate_session_report(db, body, student.id)
    s = CoachingSession(coach_id=user.id, student_id=student.id)
    _apply_session_body(s, body, sd, agenda)
    s.auto_snapshot = json.dumps(_compute_session_prefill(db, student), ensure_ascii=False)
    db.add(s)
    _mark_insight_stale(db, student.id)  # yeni seans → içgörü cache bayatlar (AI çağrısı yok)
    db.commit()
    db.refresh(s)
    return MutationResponse[CoachingSessionRow](
        data=_build_session_row(s),
        invalidate=[
            f"teacher:{user.id}:students:{student.id}:sessions",
            f"teacher:{user.id}:students:{student.id}",
        ],
    )


@router.get("/sessions/{session_id}", response_model=CoachingSessionRow)
def teacher_get_session_v2(
    session_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    return _build_session_row(_get_owned_session(db, session_id, user.id))


@router.post("/sessions/{session_id}", response_model=MutationResponse[CoachingSessionRow])
def teacher_update_session_v2(
    session_id: int,
    body: CoachingSessionCreateBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Seans kaydını düzenle (auto_snapshot dokunulmaz — o günün verisi sabit kalır)."""
    s = _get_owned_session(db, session_id, user.id)
    sd, agenda = _validate_session_body(body)
    _validate_session_report(db, body, s.student_id)
    _apply_session_body(s, body, sd, agenda)
    _mark_insight_stale(db, s.student_id)  # seans değişti → içgörü cache bayatlar
    db.commit()
    db.refresh(s)
    return MutationResponse[CoachingSessionRow](
        data=_build_session_row(s),
        invalidate=[
            f"teacher:{user.id}:students:{s.student_id}:sessions",
            f"teacher:{user.id}:students:{s.student_id}",
        ],
    )


@router.delete("/sessions/{session_id}", response_model=MutationResponse[dict])
def teacher_delete_session_v2(
    session_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    s = _get_owned_session(db, session_id, user.id)
    student_id = s.student_id
    db.delete(s)
    _mark_insight_stale(db, student_id)  # seans silindi → içgörü cache bayatlar
    db.commit()
    return MutationResponse[dict](
        data={"deleted": True, "id": session_id},
        invalidate=[
            f"teacher:{user.id}:students:{student_id}:sessions",
            f"teacher:{user.id}:students:{student_id}",
        ],
    )


# =============================================================================
# KS3a — AI yakalama (foto → metin)
# =============================================================================


def _require_ai_premium(db: Session, user: User) -> None:
    """AI premium kapısı — paylaşılan dependencies.assert_ai_premium'e delege eder
    (kitap-AI önerisiyle aynı kapı; tutarlılık için tek kaynak)."""
    from app.routes.api_v2.dependencies import assert_ai_premium
    assert_ai_premium(db, user)


@router.post("/ai-consent/revoke", response_model=MutationResponse[AiConsentResponse])
def teacher_ai_consent_revoke_v2(
    request: Request,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """AI açık rızasını GERİ AL — koçun toptan kapatma anahtarı.

    Etki: koçun kendi AI'ı + öğrencilerin AI tetiklemeleri + veli Rota AI'ı
    (hepsi consent_required'a düşer). Tekrar vermek için mevcut onay akışı
    (POST /ai-consent) yeterlidir.
    """
    from app.services.audit import log_action
    from app.services.plans import ai_premium_allowed, effective_plan_for_user

    if user.ai_capture_consent_at is not None:
        user.ai_capture_consent_at = None
        db.add(user)
        log_action(
            db, action=AuditAction.USER_UPDATE, actor_id=user.id,
            target_type="user", target_id=user.id, request=request,
            details={"op": "ai_consent_revoked"}, autocommit=False,
        )
        db.commit()
        db.refresh(user)
    return MutationResponse[AiConsentResponse](
        data=AiConsentResponse(
            consented=False, consent_at=None,
            ai_premium=ai_premium_allowed(db, user),
            plan_code=effective_plan_for_user(db, user),
        ),
        invalidate=["teacher:me:ai-consent"],
    )


@router.get("/students/{student_id}/ai-toggles", response_model=AiTogglesResponse)
def teacher_student_ai_toggles_get_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrencinin AI erişim anahtarları (koç görünümü)."""
    student = _get_owned_student(db, student_id, user.id)
    return AiTogglesResponse(
        student_ai_enabled=student.ai_self_disabled_at is None,
        parent_ai_enabled=student.ai_parent_disabled_at is None,
    )


@router.post(
    "/students/{student_id}/ai-toggles",
    response_model=MutationResponse[AiTogglesResponse],
)
def teacher_student_ai_toggles_set_v2(
    student_id: int,
    body: AiTogglesBody,
    request: Request,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrenci bazında AI erişimini aç/kapat (kısmi güncelleme, audit'li).

    student_ai_enabled=False → öğrencinin kendi tetiklediği AI durur (YSA
    etiketleme, deneme PDF okutma); koçun kendi tetiklemeleri sürer.
    parent_ai_enabled=False → bu öğrencinin velileri Rota AI kullanamaz.
    """
    from app.services.audit import log_action

    student = _get_owned_student(db, student_id, user.id)
    now = datetime.now(timezone.utc)
    changed: dict[str, bool] = {}
    if body.student_ai_enabled is not None:
        student.ai_self_disabled_at = None if body.student_ai_enabled else now
        changed["student_ai_enabled"] = body.student_ai_enabled
    if body.parent_ai_enabled is not None:
        student.ai_parent_disabled_at = None if body.parent_ai_enabled else now
        changed["parent_ai_enabled"] = body.parent_ai_enabled
    if changed:
        db.add(student)
        log_action(
            db, action=AuditAction.USER_UPDATE, actor_id=user.id,
            target_type="user", target_id=student.id, request=request,
            details={"op": "ai_toggles", **changed}, autocommit=False,
        )
        db.commit()
        db.refresh(student)
    return MutationResponse[AiTogglesResponse](
        data=AiTogglesResponse(
            student_ai_enabled=student.ai_self_disabled_at is None,
            parent_ai_enabled=student.ai_parent_disabled_at is None,
        ),
        invalidate=[f"teacher:{user.id}:students:{student.id}:ai-toggles"],
    )


@router.get("/ai-usage", response_model=AiUsageResponse)
def teacher_ai_usage_v2(
    days: int = Query(30, ge=7, le=120),
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Koçun AI kredi dökümü: tür + kişi (kim harcadı) kırılımı + son olaylar.

    Bağımsız koçta havuz kendisi (owner=user); kurum koçunda havuz kurumun —
    yalnız KENDİ alt-ağacının (kendisi + öğrencileri + o öğrencilerin velileri)
    olayları gösterilir, meslektaşların harcaması sızmaz.
    """
    from app.models.parent import ParentStudentLink
    from app.models.usage import (
        USAGE_KIND_LABELS_TR,
        UsageEvent,
        UsageOwnerType,
    )

    since = datetime.now(timezone.utc) - timedelta(days=days)

    student_ids = {
        sid for (sid,) in db.query(User.id).filter(
            User.role == UserRole.STUDENT, User.teacher_id == user.id,
        ).all()
    }
    parent_ids: set[int] = set()
    if student_ids:
        parent_ids = {
            pid for (pid,) in db.query(ParentStudentLink.parent_id).filter(
                ParentStudentLink.student_id.in_(student_ids),
            ).all()
        }

    if user.institution_id:
        owner_type, owner_id = UsageOwnerType.INSTITUTION, user.institution_id
        subtree = student_ids | parent_ids | {user.id}
    else:
        owner_type, owner_id = UsageOwnerType.USER, user.id
        subtree = None  # kendi havuzu — tüm olaylar zaten kendi alt-ağacı

    q = db.query(UsageEvent).filter(
        UsageEvent.owner_type == owner_type,
        UsageEvent.owner_id == owner_id,
        UsageEvent.occurred_at >= since,
    )
    if subtree is not None:
        q = q.filter(UsageEvent.actor_user_id.in_(subtree))
    rows = q.order_by(UsageEvent.occurred_at.desc()).all()

    def _kind_label(kind) -> str:
        try:
            return USAGE_KIND_LABELS_TR.get(kind, kind.value)
        except Exception:
            return str(kind)

    # Aktör adı + rol etiketi (tek sorgu, N+1 yok)
    actor_ids = sorted({e.actor_user_id for e in rows if e.actor_user_id})
    actors = {
        u.id: u for u in db.query(User).filter(User.id.in_(actor_ids)).all()
    } if actor_ids else {}

    def _role_label(uid: int | None) -> str:
        if uid is None:
            return "Sistem"
        if uid == user.id:
            return "Koç (sen)"
        a = actors.get(uid)
        if a is None:
            return "Silinmiş kullanıcı"
        if a.role == UserRole.STUDENT:
            return "Öğrenci"
        if a.role == UserRole.PARENT:
            return "Veli"
        return "Diğer"

    def _actor_name(uid: int | None) -> str:
        if uid is None:
            return "Otomatik (sistem)"
        a = actors.get(uid)
        return (a.full_name or a.email) if a else f"#{uid}"

    kind_agg: dict[str, dict] = {}
    person_agg: dict[int | None, dict] = {}
    for e in rows:
        kv = e.kind.value if hasattr(e.kind, "value") else str(e.kind)
        k = kind_agg.setdefault(
            kv, {"kind": kv, "label": _kind_label(e.kind), "credits": 0, "count": 0})
        k["credits"] += e.credits
        k["count"] += 1
        p = person_agg.setdefault(
            e.actor_user_id,
            {"user_id": e.actor_user_id, "name": _actor_name(e.actor_user_id),
             "role_label": _role_label(e.actor_user_id),
             "credits": 0, "count": 0, "last_at": None})
        p["credits"] += e.credits
        p["count"] += 1
        if p["last_at"] is None:  # rows DESC — ilk görülen en yenisi
            p["last_at"] = e.occurred_at.isoformat() if e.occurred_at else None

    return AiUsageResponse(
        days=days,
        total_credits=sum(e.credits for e in rows),
        total_count=len(rows),
        kinds=sorted(
            (AiUsageKindRow(**k) for k in kind_agg.values()),
            key=lambda r: -r.credits),
        persons=sorted(
            (AiUsagePersonRow(**p) for p in person_agg.values()),
            key=lambda r: -r.credits),
        events=[
            AiUsageEventRow(
                at=e.occurred_at.isoformat() if e.occurred_at else "",
                kind_label=_kind_label(e.kind),
                credits=e.credits,
                actor_name=_actor_name(e.actor_user_id),
            )
            for e in rows[:20]
        ],
    )


@router.get("/ai-consent", response_model=AiConsentResponse)
def teacher_ai_consent_get_v2(
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Koçun AI yakalama (ses/foto→metin) rıza durumu + ücretli paket erişimi."""
    from app.services.plans import ai_premium_allowed, effective_plan_for_user
    at = user.ai_capture_consent_at
    return AiConsentResponse(
        consented=at is not None,
        consent_at=at.isoformat() if at else None,
        ai_premium=ai_premium_allowed(db, user),
        plan_code=effective_plan_for_user(db, user),
    )


@router.post("/ai-consent", response_model=MutationResponse[AiConsentResponse])
def teacher_ai_consent_set_v2(
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """AI yakalama açık rızası ver (AI işleme + yurt dışı alt-işleyen onayı)."""
    from app.services.plans import ai_premium_allowed, effective_plan_for_user
    if user.ai_capture_consent_at is None:
        user.ai_capture_consent_at = datetime.now(timezone.utc)
        db.add(user)
        db.commit()
        db.refresh(user)
    at = user.ai_capture_consent_at
    return MutationResponse[AiConsentResponse](
        data=AiConsentResponse(
            consented=True, consent_at=at.isoformat() if at else None,
            ai_premium=ai_premium_allowed(db, user),
            plan_code=effective_plan_for_user(db, user),
        ),
        invalidate=["teacher:me:ai-consent"],
    )


@router.post("/students/{student_id}/sessions/parse-photo", response_model=SessionDraftResponse)
def teacher_parse_session_photo_v2(
    student_id: int,
    body: ParsePhotoBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Kâğıt görüşme formu fotoğrafı → seans form taslağı (Claude vision).

    GİZLİLİK: Görsel SAKLANMAZ — yalnız bu çağrıda işlenir. Sonuç taslaktır;
    koç düzenleyip /sessions ile kaydeder. Rıza zorunlu + kredi tüketir.
    """
    from app.services.ai_session_capture import parse_session_photo
    from app.services.ai_book_template import AIInvalidResponse, AIServiceUnavailable
    from app.models import UsageKind
    from app.services.credits import CreditBlocked, CreditOwner, consume_credits

    _get_owned_student(db, student_id, user.id)  # sahiplik 404
    _require_ai_premium(db, user)  # ücretli paket kapısı

    if user.ai_capture_consent_at is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error": "forbidden", "code": "consent_required",
                    "message": "AI yakalama için önce açık rıza vermelisiniz."},
        )

    img = (body.image_base64 or "").strip()
    if not img:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "image_required", "message": "Görsel boş."},
        )
    # ~7MB base64 üst sınırı (kabaca)
    if len(img) > 9_500_000:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "image_too_large", "message": "Görsel çok büyük (max ~7MB)."},
        )
    if body.media_type not in ("image/jpeg", "image/png", "image/webp"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "invalid_media_type",
                    "message": "Desteklenmeyen görsel türü (jpeg/png/webp)."},
        )

    owner = CreditOwner.for_user(user)
    draft: dict | None = None
    try:
        with consume_credits(
            db, owner=owner, kind=UsageKind.AI_SESSION_CAPTURE,
            actor_user_id=user.id, autocommit=False,
        ) as ctx:
            draft = parse_session_photo(img, body.media_type)
            ctx.set_metadata({"student_id": student_id, "source": "photo"})
    except CreditBlocked as e:
        db.rollback()
        raise _ai_credit_exhausted_error(user, e.message)
    except AIInvalidResponse as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "photo_unreadable",
                    "message": f"Fotoğraf okunamadı: {e}"},
        )
    except AIServiceUnavailable as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"error": "upstream_unavailable", "code": "ai_unavailable",
                    "message": f"AI servisi şu an kullanılamıyor: {e}"},
        )
    db.commit()  # kredi kaydını sabitle
    return SessionDraftResponse(**draft)


@router.post("/students/{student_id}/sessions/transcribe", response_model=TranscribeResponse)
def teacher_transcribe_v2(
    student_id: int,
    body: ParseVoiceBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Sesli dikte → DÜZ METİN (alan doldurma için). Gemini saf transkripsiyon.

    GİZLİLİK: Ses SAKLANMAZ — yalnız bu çağrıda işlenir. Sonuç düz metindir; koç
    ilgili form alanına ekler. Rıza zorunlu + kredi tüketir (ücretli paket).
    """
    from app.services.ai_session_capture import ALLOWED_AUDIO, transcribe_audio
    from app.services.ai_book_template import AIInvalidResponse, AIServiceUnavailable
    from app.models import UsageKind
    from app.services.credits import CreditBlocked, CreditOwner, consume_credits

    _get_owned_student(db, student_id, user.id)  # sahiplik 404
    _require_ai_premium(db, user)  # ücretli paket kapısı

    if user.ai_capture_consent_at is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error": "forbidden", "code": "consent_required",
                    "message": "AI yakalama için önce açık rıza vermelisiniz."},
        )

    audio = (body.audio_base64 or "").strip()
    if not audio:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "audio_required", "message": "Ses kaydı boş."},
        )
    if len(audio) > 18_000_000:  # ~13MB ham ses
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "audio_too_large", "message": "Ses kaydı çok uzun/büyük (max ~13MB)."},
        )
    if body.media_type not in ALLOWED_AUDIO:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "invalid_media_type",
                    "message": "Desteklenmeyen ses türü (webm/mp4/ogg/mp3/wav)."},
        )

    owner = CreditOwner.for_user(user)
    text: str = ""
    try:
        with consume_credits(
            db, owner=owner, kind=UsageKind.AI_TRANSCRIBE,
            actor_user_id=user.id, autocommit=False,
        ) as ctx:
            text = transcribe_audio(audio, body.media_type)
            ctx.set_metadata({"student_id": student_id, "source": "dictation"})
    except CreditBlocked as e:
        db.rollback()
        raise _ai_credit_exhausted_error(user, e.message)
    except AIInvalidResponse as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "voice_unreadable",
                    "message": f"Ses anlaşılamadı: {e}"},
        )
    except AIServiceUnavailable as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"error": "upstream_unavailable", "code": "ai_unavailable",
                    "message": f"AI servisi şu an kullanılamıyor: {e}"},
        )
    db.commit()  # kredi kaydını sabitle
    return TranscribeResponse(text=text)


def _insight_to_response(ci: CoachingInsight) -> CoachingInsightResponse:
    def _load(v: str | None) -> list[str]:
        if not v:
            return []
        try:
            return [str(x) for x in json.loads(v)]
        except (ValueError, TypeError):
            return []
    return CoachingInsightResponse(
        summary=ci.summary,
        agenda_suggestions=_load(ci.agenda_suggestions),
        psychological_tips=_load(ci.psychological_tips),
        watch_outs=_load(ci.watch_outs),
        based_on_sessions=ci.based_on_sessions,
        generated_at=ci.generated_at.isoformat() if ci.generated_at else None,
    )


def _mark_insight_stale(db: Session, student_id: int) -> None:
    """Seans değişince cache'lenmiş içgörüyü bayatla (AI çağrısı YOK — sadece bayrak)."""
    ci = db.query(CoachingInsight).filter(CoachingInsight.student_id == student_id).first()
    if ci is not None and not ci.is_stale:
        ci.is_stale = True


@router.get("/students/{student_id}/coaching-insight", response_model=CoachingInsightCacheResponse)
def teacher_coaching_insight_get_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Cache'lenmiş AI koçluk içgörüsünü oku — KREDİ DÜŞMEZ. None = henüz üretilmemiş.

    Kredi yalnız POST (üret/yenile) ile düşer. Bu salt-okuma.
    """
    _get_owned_student(db, student_id, user.id)  # sahiplik 404
    ci = db.query(CoachingInsight).filter(CoachingInsight.student_id == student_id).first()
    if ci is None:
        return CoachingInsightCacheResponse(insight=None, is_stale=False)
    return CoachingInsightCacheResponse(insight=_insight_to_response(ci), is_stale=ci.is_stale)


@router.post("/students/{student_id}/coaching-insight", response_model=CoachingInsightCacheResponse)
def teacher_coaching_insight_generate_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Seans geçmişi + akademik durum → AI koçluk içgörüsü ÜRET/YENİLE (KS4).

    KREDİ DÜŞER (her çağrıda yeni Claude isteği). Sonuç DB'ye cache'lenir; sonraki
    görüntülemeler GET ile ücretsiz okunur. Rıza zorunlu + en az 1 seans gerekir.
    """
    from app.services.ai_coaching_insight import generate_coaching_insight
    from app.services.ai_book_template import AIInvalidResponse, AIServiceUnavailable
    from app.models import UsageKind
    from app.services.credits import CreditBlocked, CreditOwner, consume_credits

    student = _get_owned_student(db, student_id, user.id)  # sahiplik 404
    _require_ai_premium(db, user)  # ücretli paket kapısı

    if user.ai_capture_consent_at is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error": "forbidden", "code": "consent_required",
                    "message": "AI özellikleri için önce açık rıza vermelisiniz."},
        )

    rows = (
        db.query(CoachingSession)
        .filter(CoachingSession.student_id == student.id)
        .order_by(CoachingSession.session_date.desc(), CoachingSession.id.desc())
        .limit(8)
        .all()
    )
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "not_enough_data",
                    "message": "İçgörü için en az bir seans kaydı gerekir."},
        )

    sessions_data: list[dict] = []
    for r in rows:
        tags: list[str] = []
        if r.tags:
            try:
                tags = [str(t) for t in json.loads(r.tags)]
            except (ValueError, TypeError):
                tags = []
        sessions_data.append({
            "session_date": r.session_date.isoformat(),
            "status_label": COACHING_STATUS_LABELS[r.status],
            "agenda": r.agenda,
            "coach_note": r.coach_note,
            "next_change": r.next_change,
            "mood": r.mood,
            "tags": tags,
        })
    academic = _compute_session_prefill(db, student)
    # YSA Faz 3: arşivde açık yanlışı biriken konular + hata türü dağılımı →
    # seans gündeminin en somut girdisi ("neden yanlış yapıyor" sorusunun cevabı)
    try:
        from app.services import wrong_question_service as _wqs
        wq_sum = _wqs.coach_summary(db, student.id)
        academic["wrong_archive"] = {
            "open": wq_sum.counts.open,
            "closed_last_30d": wq_sum.closed_last_30d,
            "top_topics": [
                {"topic": t.topic_name, "subject": t.subject_name, "open": t.open_count}
                for t in wq_sum.by_topic[:5] if t.open_count > 0
            ],
            "error_types": wq_sum.by_error_type,
        }
    except Exception:  # noqa: BLE001 — içgörü yanlış arşivi olmadan da üretilir
        pass
    # Deneme köprüsü (Faz 3): konu × deneme analizinden net fırsatları +
    # unutulan konular → seans gündeminin akademik kanıtı
    try:
        from app.services.exam_topic_analysis import exam_insight_summary
        es = exam_insight_summary(db, student)
        if es:
            academic["exam_topics"] = es
    except Exception:  # noqa: BLE001 — içgörü denemesiz de üretilir
        pass
    # Haftalık rapor köprüsü (2026-08-19): en güncel rapor varsa ölçülmüş hafta
    # verisi (gün gün seyir + ders/konu D/Y + branş denemeleri + mesajlar) —
    # içgörü yalnız seans notlarına değil rakamlara da dayanır.
    try:
        from app.models import CoachingReport as _CR
        from app.services import weekly_coach_report as _wcr
        _r = (db.query(_CR).filter(_CR.student_id == student.id)
              .order_by(_CR.week_end.desc(), _CR.version.desc()).first())
        if _r is not None:
            academic["weekly_report"] = _wcr.insight_bundle(_wcr.load_data(_r), _wcr.load_agenda(_r))
    except Exception:  # noqa: BLE001 — içgörü raporsuz da üretilir
        pass

    owner = CreditOwner.for_user(user)
    insight: dict | None = None
    try:
        with consume_credits(
            db, owner=owner, kind=UsageKind.AI_COACHING_INSIGHT,
            actor_user_id=user.id, autocommit=False,
        ) as ctx:
            insight = generate_coaching_insight(student.full_name, sessions_data, academic)
            ctx.set_metadata({"student_id": student_id, "sessions": len(rows)})
    except CreditBlocked as e:
        db.rollback()
        raise _ai_credit_exhausted_error(user, e.message)
    except AIInvalidResponse as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "insight_unreadable",
                    "message": f"İçgörü üretilemedi: {e}"},
        )
    except AIServiceUnavailable as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"error": "upstream_unavailable", "code": "ai_unavailable",
                    "message": f"AI servisi şu an kullanılamıyor: {e}"},
        )

    # Cache'e yaz (öğrenci başına tek kayıt — upsert)
    ci = db.query(CoachingInsight).filter(CoachingInsight.student_id == student.id).first()
    if ci is None:
        ci = CoachingInsight(student_id=student.id)
        db.add(ci)
    ci.generated_by_id = user.id
    ci.summary = insight["summary"]
    ci.agenda_suggestions = json.dumps(insight["agenda_suggestions"], ensure_ascii=False)
    ci.psychological_tips = json.dumps(insight["psychological_tips"], ensure_ascii=False)
    ci.watch_outs = json.dumps(insight["watch_outs"], ensure_ascii=False)
    ci.based_on_sessions = len(rows)
    ci.is_stale = False
    ci.generated_at = datetime.now(timezone.utc)
    db.commit()  # kredi kaydı + cache birlikte sabitlenir
    db.refresh(ci)
    return CoachingInsightCacheResponse(insight=_insight_to_response(ci), is_stale=False)


# =============================================================================
# Bağımsız koç — Paket (plan) görüntüleme + yükseltme
# =============================================================================

# Satın alınabilir solo planlar (ücretli). Plan değişimi YALNIZ ödemeyle olur
# (iyzico / App Store IAP / admin manuel aktivasyon) — ödemesiz doğrudan
# yükseltme ucu 2026-07-24'te kaldırıldı.
_SOLO_UPGRADE_TARGETS = ("solo_pro", "solo_elite", "solo_unlimited")


def _build_plan_response(db: Session, user: User):
    from app.services.plans import (
        SOLO_ELITE, SOLO_FREE, SOLO_PRO, SOLO_STUDENT_LIMITS, SOLO_UNLIMITED,
        ai_premium_allowed, count_solo_students, effective_plan_for_user,
        get_plan_info, is_paid_plan, is_trial_active, trial_days_left,
    )
    from app.services import pricing

    effective = effective_plan_for_user(db, user)
    info = get_plan_info(effective)
    is_solo = user.institution_id is None
    options: list[TeacherPlanOption] = []
    note: str | None = None

    # Abonelik durumu + öğrenci-sayısına uygun tier fiyatı (uygulama-içi ekran — tek kaynak)
    catalog = pricing.get_pricing_catalog()
    student_count = count_solo_students(db, teacher_id=user.id) if is_solo else 0
    solo_monthly_price = pricing.compute_solo_monthly(student_count) if is_solo else 0
    recommended_plan = pricing.solo_tier_for_students(student_count)["code"] if is_solo else ""
    if not is_solo:
        status = "managed"
    elif is_trial_active(user):
        status = "trialing"
    elif getattr(user, "subscription_status", None) == "past_due":
        status = "past_due"
    elif is_paid_plan(effective):
        # "Aktif" yalnız GERÇEK abonelik kaydı varsa (iyzico/IAP/admin manuel
        # aktivasyon hepsi subscription_status doldurur). Ücretli plan +
        # abonelik kaydı YOK = anormal durum → "payment_required" (ödeme
        # bekleniyor); UI ödeme çağrısı gösterir, veri bütünlüğü taraması
        # ayrıca işaretler. (2026-07-24 — ödemesiz solo_pro bug'ı dersinden.)
        if getattr(user, "subscription_status", None) in ("active", "canceled"):
            status = "active"
        else:
            status = "payment_required"
    else:
        status = "free"

    if is_solo:
        cur_info = get_plan_info(effective)
        cur_rank = cur_info.tier_rank if cur_info else 0
        for code in (SOLO_FREE, SOLO_PRO, SOLO_ELITE, SOLO_UNLIMITED):
            pi = get_plan_info(code)
            if pi is None:
                continue
            limit = SOLO_STUDENT_LIMITS.get(code, 0)
            options.append(TeacherPlanOption(
                code=code,
                label=pi.label,
                short_description=pi.short_description,
                price_monthly_try=pi.price_monthly_try,
                max_students=(None if limit < 0 else limit),
                tier_rank=pi.tier_rank,
                ai_included=is_paid_plan(code),
                is_current=(code == effective),
                is_upgrade=(code in _SOLO_UPGRADE_TARGETS and pi.tier_rank > cur_rank),
                is_recommended=(code == recommended_plan),
            ))
    else:
        note = "Paketiniz kurumunuz tarafından yönetilir. Yapay zekâ özellikleri " \
               "kurumunuzun planına bağlıdır."

    # Trial bitince geçecek plan — signup'ta seçilen tier veya solo_free
    from app.services.plans import PLAN_CATALOG
    from app.services.credits import PLAN_ALLOCATIONS
    post_trial = user.post_trial_plan if is_solo else None
    post_trial_label = None
    post_trial_credits = None
    if post_trial:
        pti = PLAN_CATALOG.get(post_trial)
        post_trial_label = pti.label if pti else post_trial
        post_trial_credits = PLAN_ALLOCATIONS.get(post_trial)

    # AI kredi durumu — /teacher/plan ilerleme çubuğu için
    ai_used = 0
    ai_alloc = 0
    if is_solo:
        try:
            from app.services.credits import CreditOwner, get_or_create_account
            acc = get_or_create_account(db, owner=CreditOwner.for_user(user))
            ai_used = int(acc.used_credits or 0)
            ai_alloc = int(acc.total_allocated or 0)
        except Exception:
            pass

    # Faz C — moment gösterim izi: bu yanıt CreditPackCard sinyalini taşıyor
    # (frontend render koşuluyla BİREBİR aynı: aktif abone + iyzico/manuel +
    # kullanım >= %80). record_moment best-effort — yanıtı asla kırmaz.
    if (
        is_solo and status == "active"
        and getattr(user, "subscription_platform", None) != "app_store"
        and ai_alloc > 0 and ai_used / ai_alloc >= 0.8
    ):
        from app.services.moments import record_moment
        record_moment(db, user_id=user.id, moment_key="credit_low")
        db.commit()

    # Bekleyen abonelik/ödeme talebi (subscription-request idempotency'siyle aynı sorgu)
    has_pending_sub = False
    if is_solo:
        from app.models.contact_request import ContactRequest
        has_pending_sub = (
            db.query(ContactRequest.id)
            .filter(
                ContactRequest.email == user.email,
                ContactRequest.source == "subscription_request",
                ContactRequest.status == "new",
            )
            .first()
            is not None
        )

    # Ödeme sorunu + yenileme günü (kullanıcı dili; plan sayfası + asistan)
    last_issue = None
    renewal_left = None
    if is_solo:
        from app.services.plan_assistant import payment_issue_for, renewal_days_left
        last_issue = payment_issue_for(db, user)
        renewal_left = renewal_days_left(user)

    return TeacherPlanResponse(
        last_payment_issue=last_issue,
        renewal_days_left=renewal_left,
        plan_code=effective,
        plan_label=info.label if info else effective,
        is_solo=is_solo,
        ai_premium=ai_premium_allowed(db, user),
        trial_active=is_trial_active(user) if is_solo else False,
        trial_days_left=trial_days_left(owner=user) if is_solo else None,
        options=options,
        note=note,
        status=status,
        student_count=student_count,
        solo_monthly_price=solo_monthly_price,
        recommended_plan=recommended_plan,
        annual_paid_months=int(catalog["annual_paid_months"]),
        sales_email=str(catalog.get("contact", {}).get("sales_email", "")),
        subscription_status=user.subscription_status if is_solo else None,
        subscription_period_end=(
            user.subscription_period_end.isoformat()
            if is_solo and user.subscription_period_end else None
        ),
        subscription_cycle=user.subscription_cycle if is_solo else None,
        subscription_platform=(
            getattr(user, "subscription_platform", None) if is_solo else None
        ),
        post_trial_plan=post_trial,
        post_trial_plan_label=post_trial_label,
        post_trial_plan_credits=post_trial_credits,
        ai_credits_used=ai_used,
        ai_credits_allocated=ai_alloc,
        has_pending_subscription_request=has_pending_sub,
    )


@router.get("/plan", response_model=TeacherPlanResponse)
def teacher_plan_get_v2(
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Koçun mevcut paketi + yükseltilebilir solo planlar + AI premium durumu."""
    return _build_plan_response(db, user)


@router.get("/trial-status", response_model=TrialStatusResponse)
def teacher_trial_status_v2(
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Bağımsız koç trial geri-sayım + ödeme-duvarı durumu (teacher-shell banner)."""
    from app.services.plans import solo_trial_status
    payload = solo_trial_status(db, user=user)

    # Faz 2D — deneme değer sayacı: denemede üretilen somut değer ("3 karne
    # okundu, 5 veli yorumu…"). Best-effort — hata banner'ı bloklamaz.
    if payload.get("trial_active"):
        try:
            from app.models.usage import UsageEvent, UsageKind, UsageOwnerType
            rows = (
                db.query(UsageEvent.kind, func.count(UsageEvent.id),
                         func.coalesce(func.sum(UsageEvent.credits), 0))
                .filter(
                    UsageEvent.owner_type == UsageOwnerType.USER,
                    UsageEvent.owner_id == user.id,
                )
                .group_by(UsageEvent.kind)
                .all()
            )
            karne = veli = etiket = icgoru = toplam = 0
            veli_kinds = {UsageKind.AI_PARENT_COMMENTARY, UsageKind.AI_PARENT_CHAT,
                          UsageKind.AI_PARENT_COMMENTARY_VOICE,
                          UsageKind.AI_PARENT_CHAT_STT, UsageKind.AI_PARENT_CHAT_TTS,
                          UsageKind.AI_PARENT_INSIGHT}
            for kind, cnt, credits in rows:
                toplam += int(credits)
                if kind == UsageKind.AI_EXAM_IMPORT:
                    karne += int(cnt)
                elif kind in veli_kinds:
                    veli += int(cnt)
                elif kind == UsageKind.AI_WRONG_TAG:
                    etiket += int(cnt)
                elif kind == UsageKind.AI_COACHING_INSIGHT:
                    icgoru += int(cnt)
            if toplam > 0:
                payload["trial_value"] = {
                    "karne": karne, "veli": veli, "etiket": etiket,
                    "icgoru": icgoru, "toplam_kredi": toplam,
                }
        except Exception:  # noqa: BLE001 — sayaç süs, banner asıl iş
            pass

    # Faz C — moment gösterim izi: bu yanıt banner sinyalini taşıyor.
    # (record_moment kendi içinde best-effort; endpoint'i asla kırmaz.)
    from app.services.moments import record_moment
    if payload.get("trial_critical"):
        record_moment(db, user_id=user.id, moment_key="trial_critical")
    if payload.get("paywall"):
        record_moment(db, user_id=user.id, moment_key="paywall")
    elif payload.get("payment_pending"):
        record_moment(db, user_id=user.id, moment_key="payment_pending")
    db.commit()

    return TrialStatusResponse(**payload)


@router.post("/subscription-request", response_model=MutationResponse[SubscriptionRequestResult])
def teacher_subscription_request_v2(
    body: SubscriptionRequestBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Uygulama-içi 'öde ve devam et' — abonelik aktivasyon talebi.

    Manuel aktivasyon: talep `contact_requests`'e (source=subscription_request)
    düşer → süper admin İletişim Talepleri'nde görür → ödeme alınınca
    /admin/users/{id}/activate-plan ile aktive eder. Migration YOK.
    """
    from app.models.contact_request import ContactRequest
    from app.services import pricing
    from app.services.plans import count_solo_students

    if user.institution_id is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error": "forbidden", "code": "managed_by_institution",
                    "message": "Paketin kurumun tarafından yönetilir."},
        )
    plan = (body.plan or "solo_pro").strip()
    if plan not in _SOLO_UPGRADE_TARGETS:
        plan = "solo_pro"
    cycle = (body.cycle or "monthly").strip()
    if cycle not in ("monthly", "academic_year"):
        cycle = "monthly"

    # Aynı koç için bekleyen talep varsa tekrar oluşturma (idempotent).
    existing = (
        db.query(ContactRequest)
        .filter(
            ContactRequest.email == user.email,
            ContactRequest.source == "subscription_request",
            ContactRequest.status == "new",
        )
        .first()
    )
    if existing is not None:
        return MutationResponse[SubscriptionRequestResult](
            data=SubscriptionRequestResult(
                ok=True, already_pending=True,
                message="Zaten bekleyen bir abonelik talebin var. En kısa sürede aktive edilecek.",
            ),
            invalidate=["teacher:me:plan"],
        )

    count = count_solo_students(db, teacher_id=user.id)
    monthly = pricing.compute_solo_monthly(count)
    catalog = pricing.get_pricing_catalog()
    months = int(catalog["annual_paid_months"])
    cycle_label = "Akademik yıl (peşin)" if cycle == "academic_year" else "Aylık"
    price_note = (
        f"~{pricing.annual_total(monthly):,} ₺ ({months} ay)".replace(",", ".")
        if cycle == "academic_year"
        else f"~{monthly:,} ₺/ay".replace(",", ".")
    )
    cr = ContactRequest(
        name=user.full_name or user.email,
        email=user.email,
        coach_count=count,
        source="subscription_request",
        message=(
            f"Bireysel koç abonelik talebi · {cycle_label} · {count} öğrenci · "
            f"{price_note} · koç_id={user.id}"
        ),
    )
    db.add(cr)
    db.commit()

    # Süper admin/satış inbox'una bildir — talep iletişim talepleri sayfasında
    # zaten görünür, ama mail proaktif uyarı olur (ödeme aktivasyonu manuel).
    try:
        from app.services.email_service import send_email
        catalog = pricing.get_pricing_catalog()
        to = (catalog.get("contact") or {}).get("sales_email") or ""
        if "<" in to and ">" in to:
            to = to.split("<", 1)[1].rstrip(">").strip()
        if to:
            send_email(to=to, template="contact_request_admin", ctx={
                "name": cr.name, "email": cr.email, "phone": "",
                "institution_name": cr.institution_name or "",
                "coach_count": str(cr.coach_count or ""),
                "source_label": "Abonelik talebi (koç)",
                "message": cr.message or "",
            })
    except Exception:
        logger.exception("Koç abonelik talebi admin maili gönderim hatası")

    return MutationResponse[SubscriptionRequestResult](
        data=SubscriptionRequestResult(
            ok=True,
            message="Talebin alındı. Ödeme/aktivasyon için en kısa sürede iletişime geçeceğiz.",
        ),
        invalidate=["teacher:me:plan", "admin:contact-requests"],
    )


# İptal-anı neden anketi (Faz 3B) — reason_code → okunur etiket.
_CANCEL_REASON_LABELS = {
    "price": "Fiyat yüksek geldi",
    "usage": "Yeterince kullanmadım",
    "missing_feature": "İhtiyacım olan bir özellik yok",
    "season_break": "Dönem/sezon bitti (ara veriyorum)",
    "student_drop": "Öğrenci sayım azaldı",
    "other": "Başka bir neden",
}


@router.post("/subscription/cancel", response_model=MutationResponse[SubscriptionRequestResult])
def teacher_subscription_cancel_v2(
    body: SubscriptionCancelBody | None = None,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Aktif aboneliği iptal et (yenilenmez). Dönem sonuna kadar erişim sürer,
    sonra ücretsize düşer. Ödeme gerektirmez → self-serve.

    Faz 3B: gövde opsiyonel neden anketi taşır → İletişim Talepleri'ne
    "İptal bildirimi (koç)" olarak düşer + satışa e-posta (kurtarma fırsatı).
    Anket best-effort — kaydı BLOKLAMAZ (iptal her koşulda işlenir)."""
    if user.institution_id is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error": "forbidden", "code": "managed_by_institution",
                    "message": "Paketin kurumun tarafından yönetilir."},
        )
    if getattr(user, "subscription_platform", None) == "app_store":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "validation", "code": "app_store_managed",
                    "message": "Aboneliğin App Store üzerinden yönetiliyor. "
                               "İptal için iPhone/iPad'de Ayarlar → Apple Kimliği → "
                               "Abonelikler'i kullan."},
        )
    if user.subscription_status != "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "validation", "code": "no_active_subscription",
                    "message": "İptal edilecek aktif abonelik yok."},
        )
    user.subscription_status = "canceled"

    # Faz 3B — neden anketi (best-effort; iptalin kendisini asla bloklamaz)
    try:
        reason_code = (body.reason_code if body else None) or None
        note = ((body.note if body else None) or "").strip()
        if reason_code or note:
            from app.models.contact_request import ContactRequest
            from app.services import pricing
            from app.services.plans import PLAN_CATALOG

            reason_label = _CANCEL_REASON_LABELS.get(
                reason_code or "", reason_code or "—",
            )
            pti = PLAN_CATALOG.get(user.plan or "")
            plan_label = pti.label if pti else (user.plan or "—")
            msg = (
                f"Abonelik iptali · paket={plan_label} · neden={reason_label}"
                + (f" · not={note}" if note else "")
                + f" · koç_id={user.id}"
            )
            db.add(ContactRequest(
                name=user.full_name or user.email,
                email=user.email,
                source="cancel_feedback",
                message=msg[:2000],
            ))
            try:
                from app.services.email_service import send_email
                catalog = pricing.get_pricing_catalog()
                to = (catalog.get("contact") or {}).get("sales_email") or ""
                if "<" in to and ">" in to:
                    to = to.split("<", 1)[1].rstrip(">").strip()
                if to:
                    send_email(to=to, template="contact_request_admin", ctx={
                        "name": user.full_name or user.email,
                        "email": user.email, "phone": "",
                        "institution_name": "", "coach_count": "",
                        "source_label": "İptal bildirimi (koç)",
                        "message": msg,
                    })
            except Exception:
                logger.exception("İptal bildirimi satış maili gönderilemedi")
    except Exception:
        logger.exception("İptal anketi kaydedilemedi (iptal yine işlendi)")

    db.commit()
    return MutationResponse[SubscriptionRequestResult](
        data=SubscriptionRequestResult(
            ok=True,
            message="Aboneliğin iptal edildi. Dönem sonuna kadar erişimin sürer; sonra ücretsize döner.",
        ),
        invalidate=["teacher:me:plan", "teacher:me:trial-status"],
    )


@router.post("/subscription/resume", response_model=MutationResponse[SubscriptionRequestResult])
def teacher_subscription_resume_v2(
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """İptal edilmiş aboneliği geri al (dönem sonunda yenilenmeye devam eder)."""
    if user.institution_id is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error": "forbidden", "code": "managed_by_institution",
                    "message": "Paketin kurumun tarafından yönetilir."},
        )
    if getattr(user, "subscription_platform", None) == "app_store":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "validation", "code": "app_store_managed",
                    "message": "Aboneliğin App Store üzerinden yönetiliyor. "
                               "Yeniden başlatmak için iPhone/iPad'de Abonelikler'i kullan."},
        )
    if user.subscription_status != "canceled":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "validation", "code": "not_canceled",
                    "message": "Geri alınacak iptal edilmiş abonelik yok."},
        )
    user.subscription_status = "active"
    db.commit()
    return MutationResponse[SubscriptionRequestResult](
        data=SubscriptionRequestResult(ok=True, message="İptal geri alındı. Aboneliğin aktif."),
        invalidate=["teacher:me:plan", "teacher:me:trial-status"],
    )


# NOT (2026-07-24): Eski POST /plan/upgrade ucu KALDIRILDI. iyzico öncesi
# dönemden kalma "ödemesiz doğrudan plan değişimi" arka kapısıydı — API'yi
# bilen herkes ücretli pakete bedava geçebiliyordu. Ücretli plana giden
# meşru yollar: iyzico ödemesi (payment/init → callback), iOS App Store
# aboneliği (webhooks/revenuecat + payment/iap/sync) ve süper admin manuel
# aktivasyonu (/admin/users/{id}/activate-plan).


# =============================================================================
# KS2 — Tahsilat (koç ↔ öğrenci)
# =============================================================================


def _month_bounds(month: str | None) -> tuple[date, date, str]:
    today = date.today()
    y, m = today.year, today.month
    if month:
        try:
            parts = month.split("-")
            y, m = int(parts[0]), int(parts[1])
            if not (1 <= m <= 12):
                raise ValueError
        except (ValueError, IndexError):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"error": "validation", "code": "invalid_month",
                        "message": "Geçersiz ay. YYYY-MM bekleniyor."},
            )
    first = date(y, m, 1)
    last = date(y, m, calendar.monthrange(y, m)[1])
    return first, last, f"{y:04d}-{m:02d}"


def _payment_row(p: CoachPayment) -> PaymentRow:
    return PaymentRow(
        id=p.id,
        amount=p.amount,
        paid_at=p.paid_at.isoformat(),
        method=p.method.value,
        method_label=COACH_PAYMENT_METHOD_LABELS[p.method],
        period_month=p.period_month,
        note=p.note,
        created_at=p.created_at,
    )


def _get_owned_payment(db: Session, payment_id: int, teacher_id: int) -> CoachPayment:
    p = (
        db.query(CoachPayment)
        .join(User, User.id == CoachPayment.student_id)
        .filter(CoachPayment.id == payment_id, User.teacher_id == teacher_id)
        .first()
    )
    if not p:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "not_found", "code": "payment_not_found",
                    "message": "Ödeme kaydı bulunamadı."},
        )
    return p


@router.get("/billing", response_model=BillingMonthResponse)
def teacher_billing_v2(
    month: str | None = Query(None),
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Aylık tahsilat panosu — öğrenci başına yapılan seans × ücret − ödenen."""
    first, last, month_str = _month_bounds(month)

    # Aktif + pasif TÜM öğrenciler alınır; pasif olanlar yalnız bu ay tahsilat
    # ayak izi (yapılmış seans VEYA ödeme) varsa listede gösterilir — koç pasife
    # alınan öğrencinin kalan bakiyesini görüp tahsil edebilsin.
    students = (
        db.query(User.id, User.full_name, User.email, User.is_active)
        .filter(User.role == UserRole.STUDENT, User.teacher_id == user.id)
        .all()
    )
    ids = [int(s.id) for s in students]
    name = {int(s.id): (s.full_name or s.email) for s in students}
    active_flag = {int(s.id): bool(s.is_active) for s in students}
    if not ids:
        return BillingMonthResponse(month=month_str, rows=[], totals=BillingTotals(accrued=0, paid=0, balance=0))

    done_rows = (
        db.query(CoachingSession.student_id, func.count(CoachingSession.id))
        .filter(
            CoachingSession.student_id.in_(ids),
            CoachingSession.status == CoachingSessionStatus.DONE,
            CoachingSession.session_date >= first,
            CoachingSession.session_date <= last,
        )
        .group_by(CoachingSession.student_id)
        .all()
    )
    done_map = {int(r[0]): int(r[1]) for r in done_rows}

    rate_map = {
        int(r[0]): int(r[1])
        for r in db.query(CoachStudentRate.student_id, CoachStudentRate.session_fee)
        .filter(CoachStudentRate.student_id.in_(ids)).all()
    }
    pay_map = {
        int(r[0]): int(r[1])
        for r in db.query(CoachPayment.student_id, func.coalesce(func.sum(CoachPayment.amount), 0))
        .filter(CoachPayment.student_id.in_(ids), CoachPayment.period_month == month_str)
        .group_by(CoachPayment.student_id).all()
    }

    rows: list[BillingStudentRow] = []
    t_accrued = t_paid = t_balance = 0
    for sid in ids:
        fee = rate_map.get(sid)
        done = done_map.get(sid, 0)
        paid = pay_map.get(sid, 0)
        is_act = active_flag.get(sid, True)
        # Pasif öğrenci + bu ay hiç aktivite yok → listeyi şişirme, gizle.
        if not is_act and done == 0 and paid == 0:
            continue
        if fee is None:
            rows.append(BillingStudentRow(
                student_id=sid, student_name=name[sid], session_fee=None,
                done_sessions=done, accrued=None, paid=paid, balance=None,
                status="no_rate", is_active=is_act))
            continue
        accrued = done * fee
        balance = accrued - paid
        t_accrued += accrued
        t_paid += paid
        t_balance += balance
        if accrued > 0 and balance <= 0:
            st = "paid"
        elif paid > 0:
            st = "partial"
        else:
            st = "pending"
        rows.append(BillingStudentRow(
            student_id=sid, student_name=name[sid], session_fee=fee,
            done_sessions=done, accrued=accrued, paid=paid, balance=balance,
            status=st, is_active=is_act))

    # Sıralama: önce ücretsizler, sonra bakiye; pasifler en sona.
    rows.sort(key=lambda r: (not r.is_active, r.status == "no_rate", -(r.balance or 0)))
    return BillingMonthResponse(
        month=month_str, rows=rows,
        totals=BillingTotals(accrued=t_accrued, paid=t_paid, balance=t_balance),
    )


@router.post("/students/{student_id}/rate", response_model=MutationResponse[dict])
def teacher_set_rate_v2(
    student_id: int,
    body: RateUpdateBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrenci başına seans ücretini belirle/güncelle (upsert)."""
    student = _get_owned_student(db, student_id, user.id)
    if body.session_fee < 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "invalid_fee", "message": "Ücret negatif olamaz."},
        )
    rate = db.query(CoachStudentRate).filter(CoachStudentRate.student_id == student.id).first()
    if rate is None:
        rate = CoachStudentRate(coach_id=user.id, student_id=student.id, session_fee=body.session_fee)
        db.add(rate)
    else:
        rate.session_fee = body.session_fee
    db.commit()
    return MutationResponse[dict](
        data={"student_id": student.id, "session_fee": body.session_fee},
        invalidate=[f"teacher:{user.id}:billing", f"teacher:{user.id}:students:{student.id}"],
    )


@router.get("/students/{student_id}/payments", response_model=StudentPaymentsResponse)
def teacher_student_payments_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    student = _get_owned_student(db, student_id, user.id)
    rows = (
        db.query(CoachPayment)
        .filter(CoachPayment.student_id == student.id)
        .order_by(CoachPayment.paid_at.desc(), CoachPayment.id.desc())
        .all()
    )
    return StudentPaymentsResponse(
        rows=[_payment_row(p) for p in rows],
        total_paid=sum(p.amount for p in rows),
    )


@router.post("/students/{student_id}/payments", response_model=MutationResponse[PaymentRow])
def teacher_create_payment_v2(
    student_id: int,
    body: PaymentCreateBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Ödeme kaydı ekle (elden/nakit). period_month set'lenirse o ayı kapatır."""
    student = _get_owned_student(db, student_id, user.id)
    if body.amount <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "invalid_amount", "message": "Tutar 0'dan büyük olmalı."},
        )
    try:
        paid_at = date.fromisoformat((body.paid_at or "").strip())
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "invalid_date", "message": "Geçersiz tarih."},
        )
    pm = (body.period_month or "").strip() or None
    if pm:
        _, _, pm = _month_bounds(pm)  # normalize + validate
    p = CoachPayment(
        coach_id=user.id, student_id=student.id, amount=body.amount, paid_at=paid_at,
        method=CoachPaymentMethod(body.method), period_month=pm,
        note=(body.note or "").strip()[:500] or None,
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    return MutationResponse[PaymentRow](
        data=_payment_row(p),
        invalidate=[f"teacher:{user.id}:billing", f"teacher:{user.id}:students:{student.id}:payments"],
    )


@router.delete("/payments/{payment_id}", response_model=MutationResponse[dict])
def teacher_delete_payment_v2(
    payment_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    p = _get_owned_payment(db, payment_id, user.id)
    student_id = p.student_id
    db.delete(p)
    db.commit()
    return MutationResponse[dict](
        data={"deleted": True, "id": payment_id},
        invalidate=[f"teacher:{user.id}:billing", f"teacher:{user.id}:students:{student_id}:payments"],
    )


# =============================================================================
# GET /teacher/books — öğretmenin sahip olduğu kitaplar (atama UI için)
# =============================================================================


@router.get("/books", response_model=TeacherBookListResponse)
def teacher_books_v2(
    student_id: int | None = None,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğretmenin sahip olduğu tüm kitaplar — kitap atama penceresi.

    `student_id` verilirse her kitap için `fits_student` (öğrencinin sınıfına
    uygun mu) doldurulur. Kaynak (katalog/şablon/elle), yayınevi, toplam test,
    kaç öğrencide kullanıldığı ve aynı adlı kitap sayısı koçun benzer
    kitapları ayırt edebilmesi için döner.
    """
    from app.models.book import BOOK_SOURCE_LABELS, BOOK_TYPE_LABELS
    from app.services.book_catalog import normalized_key

    books = (
        db.query(Book)
        .options(joinedload(Book.subject), joinedload(Book.sections))
        .filter(Book.teacher_id == user.id)
        .order_by(Book.name)
        .all()
    )
    student = None
    if student_id is not None:
        student = db.get(User, student_id)
        if student is None or student.teacher_id != user.id:
            student = None
    usage = dict(
        db.query(StudentBook.book_id, func.count(StudentBook.id))
        .join(User, User.id == StudentBook.student_id)
        .filter(
            StudentBook.book_id.in_([b.id for b in books] or [0]),
            StudentBook.archived_at.is_(None),
            User.is_active.is_(True),
        )
        .group_by(StudentBook.book_id)
        .all()
    )
    name_counts: dict[str, int] = {}
    for b in books:
        k = normalized_key(b.name)
        name_counts[k] = name_counts.get(k, 0) + 1

    def grade_label(b: Book) -> str | None:
        parts = []
        lo, hi = b.target_grade_min, b.target_grade_max
        if lo is not None or hi is not None:
            lo = lo if lo is not None else hi
            hi = hi if hi is not None else lo
            parts.append(f"{lo}. sınıf" if lo == hi else f"{lo}-{hi}. sınıf")
        if b.target_graduate:
            parts.append("mezun")
        return " · ".join(parts) or None

    items = [
        TeacherBookListItem(
            id=b.id,
            name=b.name,
            type=b.type.value if b.type else "soru_bankasi",
            subject_id=b.subject_id,
            subject_name=b.subject.name if b.subject else None,
            section_count=len(b.sections),
            type_label=BOOK_TYPE_LABELS.get(b.type) if b.type else None,
            publisher=b.publisher,
            total_tests=sum(s.test_count or 0 for s in b.sections),
            source_kind=b.source_kind,
            source_label=BOOK_SOURCE_LABELS.get(b.source_kind) if b.source_kind else None,
            assigned_student_count=int(usage.get(b.id, 0)),
            grade_label=grade_label(b),
            fits_student=(
                b.targets_grade(student.grade_level, is_graduate=bool(student.is_graduate))
                if student is not None else None
            ),
            created_at=b.created_at.date().isoformat() if b.created_at else None,
            same_name_count=name_counts.get(normalized_key(b.name), 1),
        )
        for b in books
    ]
    return TeacherBookListResponse(items=items, total=len(items))


# =============================================================================
# 4) GET /teacher/badges — 60s polling
# =============================================================================


@router.get("/badges", response_model=TeacherBadgesResponse)
def teacher_badges_v2(
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Polling — bekleyen talep + (ertelenmemiş) uyarısı olan öğrenci + cevaplanmış
    destek talebi. Rozetler 'işleyince azalır' (Gördüm/Ertele · cevapla · çöz)."""
    from app.models import SUPPORT_STATUS_ANSWERED, SupportRequest, WarningState

    now = datetime.now(timezone.utc)
    today = date.today()
    students = (
        db.query(User)
        .filter(
            User.teacher_id == user.id,
            User.role == UserRole.STUDENT,
            User.is_active.is_(True),
        )
        .all()
    )
    muted_ids = get_active_mutes(db, user.id)

    # Ertelenmiş (aktif snooze) uyarı anahtarları → bu uyarılar rozeti tetiklemez
    snoozed_keys = {
        (w.student_id, w.code)
        for w in db.query(WarningState).filter(
            WarningState.actor_id == user.id,
            WarningState.snooze_until.isnot(None),
            WarningState.snooze_until > now,
        ).all()
    }
    # 'Öğrenciler' rozeti = en az bir AKTİF (ertelenmemiş) uyarısı olan öğrenci
    at_risk = 0
    for s in students:
        if s.id in muted_ids:
            continue
        sn = student_snapshot(db, s, today=today)
        if any((s.id, w.code) not in snoozed_keys for w in sn.warnings):
            at_risk += 1

    support_answered = (
        db.query(SupportRequest)
        .filter(
            SupportRequest.requester_id == user.id,
            SupportRequest.status == SUPPORT_STATUS_ANSWERED,
        )
        .count()
    )
    from app.services.support_request_service import pending_count_teacher
    from app.services.task_topic_link import count_unlinked
    return TeacherBadgesResponse(
        # Rozet = ilgilenilmesi gereken her şey: onay bekleyen + görülmemiş
        # soru/not ("Gördüm" / cevap ile düşer).
        pending_request_count=pending_count_for_teacher(
            db, user.id, include_questions=True),
        at_risk_count=at_risk,
        support_answered_count=support_answered,
        support_inbox_pending=pending_count_teacher(db, user),
        unlinked_test_tasks=sum(count_unlinked(db, [s.id for s in students]).values()),
        checked_at=now,
    )


# =============================================================================
# 5) GET /teacher/me — hızlı kimlik + öğrenci sayım
# =============================================================================


@router.get("/me", response_model=TeacherMeResponse)
def teacher_me_v2(
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    total = (
        db.query(func.count(User.id))
        .filter(User.teacher_id == user.id, User.role == UserRole.STUDENT)
        .scalar()
        or 0
    )
    active = (
        db.query(func.count(User.id))
        .filter(
            User.teacher_id == user.id,
            User.role == UserRole.STUDENT,
            User.is_active.is_(True),
        )
        .scalar()
        or 0
    )
    return TeacherMeResponse(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        institution_id=user.institution_id,
        plan=getattr(user, "plan", None),
        student_count=int(total),
        active_student_count=int(active),
    )


# =============================================================================
# Paket 2 — Program CRUD (öğretmen perspektifi)
# =============================================================================


_TR_WEEK_LABELS_LONG = (
    "Pazartesi", "Salı", "Çarşamba", "Perşembe",
    "Cuma", "Cumartesi", "Pazar",
)


def _get_owned_task(db: Session, task_id: int, teacher_id: int) -> Task:
    """Görevin sahibi olan öğrenci öğretmene aitse görevi döndür, değilse 404.

    JOIN ile tek sorgu: Task → User(student) → teacher_id == teacher_id
    Cross-tenant ve "başkasının görevi" senaryolarında 404.
    """
    task = (
        db.query(Task)
        .options(
            joinedload(Task.book_items)
            .joinedload(TaskBookItem.book)
            .joinedload(Book.subject),
            joinedload(Task.book_items)
            .joinedload(TaskBookItem.section)
            .joinedload(BookSection.topic),
        )
        .join(User, User.id == Task.student_id)
        .filter(
            Task.id == task_id,
            User.teacher_id == teacher_id,
            User.role == UserRole.STUDENT,
        )
        .first()
    )
    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "not_found",
                "code": "task_not_found",
                "message": "Görev bulunamadı.",
            },
        )
    return task


def _parse_iso_date(s: str | None, *, fallback: date | None = None) -> date:
    if s is None:
        return fallback if fallback is not None else date.today()
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "invalid_date",
                "message": "Tarih formatı geçersiz. YYYY-MM-DD bekleniyor.",
            },
        )


def _section_progress_map(
    db: Session, student_id: int, section_ids: list[int],
) -> dict[int, SectionProgress]:
    """SectionProgress satırlarını {section_id → row} olarak yükle.

    Bilgi öğretmenin gördüğü kalem detaylarında rezerv/tamam/kalan exposure'ı için.
    """
    if not section_ids:
        return {}
    rows = (
        db.query(SectionProgress)
        .join(StudentBook, StudentBook.id == SectionProgress.student_book_id)
        .filter(
            StudentBook.student_id == student_id,
            SectionProgress.book_section_id.in_(section_ids),
        )
        .all()
    )
    return {r.book_section_id: r for r in rows}


def _build_teacher_task_item(
    item: TaskBookItem, sp_map: dict[int, SectionProgress],
) -> TeacherTaskItem:
    sec = item.section
    sp = sp_map.get(item.book_section_id)
    section_total = sec.test_count if sec else 0
    reserved = sp.reserved_count if sp else 0
    completed = sp.completed_count if sp else 0
    remaining = max(0, section_total - reserved - completed)
    subj = item.book.subject if (item.book and item.book.subject) else None
    # Kaynaksız konu kalemi (kitap yok, topic var): ders ve konu müfredat
    # konusundan gelir — yoksa gün kartı/ızgara görevi "Diğer" sanıyordu (2026-10-16).
    topic = item.topic if (item.book is None and item.topic_id) else None
    if subj is None and topic is not None:
        subj = topic.subject
    if subj is None and item.book is None and getattr(item, "exam_subject", None) is not None:
        subj = item.exam_subject  # kitapsız branş denemesi (D1)
    return TeacherTaskItem(
        id=item.id,
        book_id=item.book_id,
        book_name=item.book.name if item.book else (item.label or "Deneme"),
        book_type=(item.book.type.value if (item.book and item.book.type) else None),
        subject_id=subj.id if subj else None,
        subject_name=subj.name if subj else None,
        section_id=item.book_section_id,
        section_label=sec.label if sec else None,
        topic_name=(sec.topic.name if (sec and sec.topic) else (topic.name if topic else None)),
        topic_id=item.topic_id if item.book_id is None else None,
        # Müfredat konusu her iki türde: kitaplı → bölümün konusu, kaynaksız → kalem konusu
        # (hafta ızgarası konu özeti — 2026-10-18)
        curriculum_topic_id=(sec.topic_id if sec else item.topic_id),
        planned_count=item.planned_count,
        completed_count=item.completed_count,
        section_total_tests=section_total,
        section_reserved_count=reserved,
        section_completed_count=completed,
        section_remaining=remaining,
        correct_count=item.correct_count,
        wrong_count=item.wrong_count,
        blank_count=item.blank_count,
        exam_kind=item.exam_kind,
        exam_section=item.exam_section,
        question_count=item.question_count,
        unit=(item.unit if item.unit in ("soru", "sayfa") else "test"),
        page_from=item.page_from,
        page_to=item.page_to,
        duration_minutes=item.duration_minutes,
        net=(_ds_net(item) if item.exam_kind else None),
        result_pending=_ds_pending(item),
        combined_into_id=item.combined_into_id,
        combined_count=item.combined_count,
        exam_group=_ds_group(item),
    )


def _ds_group(item: TaskBookItem) -> str | None:
    from app.services.deneme_service import exam_group_label

    return exam_group_label(item)


def _ds_net(item: TaskBookItem) -> float | None:
    from app.services.deneme_service import item_net

    return item_net(item)


def _ds_pending(item: TaskBookItem) -> bool:
    from app.services.deneme_service import result_pending

    return result_pending(item)


def _build_teacher_task(db: Session, task: Task) -> TeacherTask:
    section_ids = [it.book_section_id for it in task.book_items]
    sp_map = _section_progress_map(db, task.student_id, section_ids)
    items_out = [_build_teacher_task_item(it, sp_map) for it in task.book_items]
    planned = sum(it.planned_count for it in items_out)
    completed = sum(it.completed_count for it in items_out)
    pct = (completed / planned) if planned > 0 else 0.0
    has_pending = (
        db.query(TaskRequest.id)
        .filter(
            TaskRequest.task_id == task.id,
            TaskRequest.status == RequestStatus.PENDING,
        )
        .first()
        is not None
    )
    return TeacherTask(
        id=task.id,
        student_id=task.student_id,
        date=task.date.isoformat(),
        type=task.type.value if task.type else "test",
        status=task.status.value if task.status else "pending",
        title=task.title or "",
        scheduled_hour=(
            f"{task.scheduled_hour:02d}:00" if task.scheduled_hour is not None else None
        ),
        period=task.period,
        order=task.order,
        is_draft=bool(task.is_draft),
        notes=task.notes,
        link_url=effective_link_url(task),
        videos=task_video_refs(task),
        items=items_out,
        planned_count=planned,
        completed_count=completed,
        pct=pct,
        solved_count=task.solved_count,
        has_pending_request=has_pending,
        work_block_id=task.work_block_id,
        work_block_title=(task.work_block.title if task.work_block else None),
        work_block_unit=(task.work_block.unit if task.work_block else None),
        activity_topic_id=task.topic_id,
        activity_topic_name=(task.topic.name if task.topic_id and task.topic else None),
        block_detached=bool(getattr(task, "block_detached", False)),
    )


def _load_day_tasks_for_student(
    db: Session, student_id: int, d: date, *, include_draft: bool = True,
) -> list[Task]:
    """Öğretmen perspektifi: taslakları da gör (öğrencinin /day'i taslakları hariç).

    Sıralama (Jinja `teacher_program.py:142-153` parite):
      1. Saat atanmış görevler önce (NULL last)
      2. Saatli görevler kronolojik
      3. Saatsiz görevler **ders bazında** (subject.order, subject.id) gruplanır
      4. Aynı ders içinde manuel `Task.order`
      5. Son olarak `Task.id` ile stabilize
    """
    q = (
        db.query(Task)
        .options(
            joinedload(Task.book_items).joinedload(TaskBookItem.book).joinedload(Book.subject),
            joinedload(Task.book_items).joinedload(TaskBookItem.section).joinedload(BookSection.topic),
        )
        .filter(Task.student_id == student_id, Task.date == d)
    )
    if not include_draft:
        q = q.filter(Task.is_draft.is_(False))
    tasks = q.all()
    # SQL-side ORDER BY subject join karmaşası yerine Python-side sort —
    # Jinja teacher_program.py:142-153 ile bire bir aynı davranış.
    tasks.sort(
        key=lambda t: (
            0 if t.scheduled_hour is not None else 1,
            t.scheduled_hour if t.scheduled_hour is not None else 0,
            (
                (_ps := primary_subject(t)).order or 0,
                _ps.id,
            )
            if primary_subject(t) is not None
            else (10**9, 10**9),
            t.order,
            t.id,
        )
    )
    return tasks


def _capacity_invalidate(teacher_id: int, sid: int) -> list[str]:
    """KAPASİTE YÜZEYLERİ — rezervi/atamayı değiştiren HER mutation bunları
    bayatlatır (görev ekle/sil/düzenle/yay/devret + kitap ata/kaldır/arşivle).
    Bir yüzey listede yoksa koç yanlış "kalan" görür (2026-09-03) ya da panel
    sayfa yenilenene kadar eski sayıyı gösterir (2026-09-19: müfredat panosu
    "+3 test" sonrası, Kaynak Durumu devret sonrası güncellenmiyordu).
      section-stats · book-sections · book-grid · next-units · curriculum ·
      books · sidebar (Kaynak Durumu) · topic-board (Müfredat panosu)
    """
    base = f"teacher:{teacher_id}:students:{sid}"
    return [
        f"{base}:section-stats",
        f"{base}:book-sections",
        f"{base}:book-grid",
        f"{base}:next-units",
        f"{base}:curriculum",
        f"{base}:books",
        f"{base}:sidebar",
        f"{base}:topic-board",
        f"{base}:topic-insights",  # hafta ızgarası konu özeti
        f"{base}:deneme-options",  # Deneme formu: sıradaki denemeler + kalıplar (D1)
        f"{base}:page-suggestion",  # sayfa görevi devam önerisi (2026-10-22)
    ]


def _invalidate_for_task(task: Task, teacher_id: int) -> list[str]:
    """Mutation invalidate listesi — hem öğretmen hem öğrenci tarafını günceller."""
    date_iso = task.date.isoformat()
    sid = task.student_id
    return [
        # Öğretmen perspektifi
        f"teacher:{teacher_id}:students:{sid}:day:{date_iso}",
        f"teacher:{teacher_id}:students:{sid}:week",
        f"teacher:{teacher_id}:students:{sid}:summary",
        f"teacher:{teacher_id}:students:{sid}:sidebar",
        # Öğrenci detayı — haftalık ilerleme (yük, gün gün, uyum)
        f"teacher:{teacher_id}:students:{sid}:weekly-progress",
        # Serbest iş blokları: bağlı görev ekle/sil/düzenle → dağıtılan/kalan değişir
        f"teacher:{teacher_id}:students:{sid}:work-blocks",
        # Haftalık İskelet: görev eklenince/silinince hayalet hücreler ve CANLI
        # çipler (yarının ipliği) değişir.
        f"teacher:{teacher_id}:students:{sid}:skeleton",
        # Video Sepeti: video görevi silinince/taşınınca videolar sepete döner
        f"teacher:{teacher_id}:students:{sid}:video-basket",
        # KAPASİTE YÜZEYLERİ — görev ekle/sil/düzenle rezervi değiştirir; bu
        # sorgular bayatlarsa koç "kalan test"i YANLIŞ görür (saha bug'ı
        # 2026-09-03: Salı'ya 3 test atandı, Çarşamba formunda kalan hâlâ eski
        # değeri gösteriyordu — sayfa yenilenene kadar).
        #   section-stats  → form altındaki BÖLÜMDE/ÇÖZÜLMÜŞ/KALAN kutusu
        #   book-sections  → ünite açılır listesindeki "kalan N"
        #   book-grid      → kitap ızgara modalı (koltuk görünümü)
        #   next-units     → "Sıradaki üniteler" paneli (kalan kapasite)
        #   curriculum     → müfredat paneli (işlenen/rezerv)
        #   books          → öğrenci kitapları paneli (bölüm ilerlemesi)
        *_capacity_invalidate(teacher_id, sid),
        # Kaynak Durumu sidebar'ı: kitap/section rezerv sayıları değiştiyse
        # yenilensin (görev ekle/sil/düzenle hepsinde geçerli)
        f"teacher:{teacher_id}:dashboard",
        # Öğrenci tarafı (aynı kullanıcı her iki tab'i de açık olabilir)
        f"student:{sid}:day:{date_iso}",
        f"student:{sid}:sidebar",
        f"student:{sid}:summary:{date_iso}",
    ]


def _ensure_section_belongs_to_book(
    db: Session, book_id: int, section_id: int,
) -> tuple[Book, BookSection]:
    """Kitap + bölüm uyumlu mu? Değilse 422 invalid_section."""
    book = db.query(Book).filter(Book.id == book_id).first()
    section = db.query(BookSection).filter(BookSection.id == section_id).first()
    if not book or not section or section.book_id != book.id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "invalid_section",
                "message": "Kitap ve bölüm uyumsuz.",
            },
        )
    return book, section


def _ensure_student_book_assigned(
    db: Session, student_id: int, book_id: int,
) -> None:
    """Kitap öğrenciye atanmamışsa 422 (mevcut sözleşme: öğretmen önce atamalı).

    P4: ARŞİVLİ kitap da reddedilir — gizli kaynağa görev atamak tutarsızlık
    üretir. Arşivden önce oluşturulmuş görevler bozulmadan çalışmaya devam eder.
    """
    sb = (
        db.query(StudentBook.id, StudentBook.archived_at)
        .filter(
            StudentBook.student_id == student_id,
            StudentBook.book_id == book_id,
        )
        .first()
    )
    if not sb:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "book_not_assigned",
                "message": "Bu kitap öğrenciye atanmamış. Önce kitabı atayın.",
            },
        )
    if sb[1] is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "book_archived",
                "message": "Bu kitap arşivde. Kullanmak için önce arşivden çıkarın.",
            },
        )


def _ensure_count_positive(count: int) -> None:
    if count < 1:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "invalid_count",
                "message": "Test/deneme sayısı en az 1 olmalı.",
            },
        )


def sourceless_title(topic_name: str, it) -> str:
    """Kaynaksız konulu görev başlığı: "Basınç (Hız Fen): s. 45–50" · "Basınç — 3 test"."""
    from app.services.gorev_stats import item_quantity_text

    note = (getattr(it, "label", None) or "").strip()
    src = f" ({note})" if note and note != topic_name else ""
    unit = getattr(it, "unit", None)
    if unit in (None, "test") and not src:
        return f"{topic_name} — {it.planned_count} test"[:255]
    return f"{topic_name}{src}: {item_quantity_text(it)}"[:255]


def _normalize_item_unit(it) -> None:
    """Kaynaksız konulu kalemde birim + sayfa aralığı (2026-10-22) — yerinde normalize.

    Birim yalnız kitapsız + konulu kalemde anlamlı; başka kalemde yok sayılır (test).
    Sayfa biriminde aralık verilirse planned_count = to − from + 1; ters/eksik aralık 422.
    """
    unit = getattr(it, "unit", None)
    sourceless_topic = it.book_id is None and getattr(it, "topic_id", None) and not getattr(it, "exam_kind", None)
    if not sourceless_topic or unit in (None, "test"):
        if hasattr(it, "unit"):
            it.unit = None
            it.page_from = None
            it.page_to = None
        return
    pf, pt = getattr(it, "page_from", None), getattr(it, "page_to", None)
    if unit != "sayfa":
        it.page_from = it.page_to = None
        return
    if pf is None and pt is None:
        return
    if pf is None or pt is None or pf < 1 or pt < pf:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "invalid_page_range",
                    "message": "Sayfa aralığını başlangıç ≤ bitiş olacak şekilde gir (örn. 45–50)."},
        )
    it.planned_count = pt - pf + 1


def _unit_fields(it) -> dict:
    unit = getattr(it, "unit", None)
    if unit in (None, "test"):
        return {}
    return {"unit": unit, "page_from": getattr(it, "page_from", None),
            "page_to": getattr(it, "page_to", None)}


_VALID_PERIODS = {"morning", "noon", "evening"}


def _validate_period(p: str | None) -> str | None:
    """M6 — periyot string normalize. None/boş → None; geçersiz → 422."""
    if p is None:
        return None
    norm = p.strip().lower()
    if norm == "":
        return None
    if norm not in _VALID_PERIODS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "invalid_period",
                "message": "Periyot 'morning' | 'noon' | 'evening' olabilir.",
            },
        )
    return norm


def _validate_scheduled_hour(h: int | None) -> int | None:
    if h is None:
        return None
    if not (0 <= h <= 23):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "invalid_hour",
                "message": "Saat 0-23 aralığında olmalı.",
            },
        )
    return h


def _reservation_to_http(e: ReservationError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail={
            "error": "validation",
            "code": "RESERVE_OVER_CAPACITY",
            "message": str(e),
        },
    )


def _next_order_for_day(db: Session, student_id: int, d: date) -> int:
    row = (
        db.query(Task.order)
        .filter(Task.student_id == student_id, Task.date == d)
        .order_by(Task.order.desc())
        .first()
    )
    return (row[0] + 1) if row else 0


def _compose_single_item_title(book: Book, section: BookSection, planned_count: int) -> str:
    """Tek kitap-kalemli görev başlığı — 'Kitap — Bölüm: N test/deneme'.

    Hem oluşturma (_create_task_with_items) hem tek-kalem düzenleme paylaşır →
    yeni görev de düzenlenmiş görevle aynı okunur başlığı taşır (placeholder yok).
    Biçim TEK MERKEZDE: app.services.task_titles."""
    return task_titles.compose_single(book, section, planned_count)


def _compose_items_title(db: Session, items: list) -> str | None:
    """Kalem gövdelerinden (TaskItemBody) başlık üret — haftaya yay sıradaki
    bölüme geçince kaynak başlığı ("Vektörler: 4 test") kopyalanmasın diye.
    Kitaplı kalem yoksa None."""
    entries = []
    for it in items:
        if it.book_id is None or it.section_id is None:
            continue
        book = db.get(Book, it.book_id)
        section = db.get(BookSection, it.section_id)
        if book is None or section is None:
            continue
        entries.append((book, section, it.planned_count))
    return task_titles.compose_entries(entries)


def _invalid_link_http() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail={
            "error": "validation",
            "code": "invalid_link_url",
            "message": "Bağlantı http:// veya https:// ile başlamalı.",
        },
    )


def _ensure_topic_accessible(db: Session, topic_id: int | None, student: User) -> None:
    """Kaynaksız kalemin konusu bu öğrenci için geçerli mi?

    Resmi müfredat konusu (is_builtin) herkese açıktır; koçun kendi tanımladığı
    konu yalnız kendi öğrencilerine verilebilir. Geçersiz/yabancı konu → 422
    (sessizce yok saymak koçu yanıltır: görev oluşur ama müfredata bağlanmaz).
    """
    if topic_id is None:
        return
    from app.models import Topic

    topic = db.query(Topic).filter(Topic.id == topic_id).first()
    coach_id = student.teacher_id
    if topic is None or not (topic.is_builtin or topic.teacher_id == coach_id):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "topic_not_found",
                "message": "Seçilen müfredat konusu bulunamadı.",
            },
        )


def _normalize_deneme_items(db: Session, items: list) -> list:
    """Deneme kitabından gelen, deneme alanı taşımayan kalemleri 1 kalem = 1 deneme
    olarak açar (planned N → N kalem). Diğer kalemler aynen döner."""
    from app.services import deneme_service as _ds

    out: list = []
    book_cache: dict[int, Book | None] = {}
    for it in items:
        if it.book_id is None or getattr(it, "exam_kind", None):
            out.append(it)
            continue
        if it.book_id not in book_cache:
            book_cache[it.book_id] = db.get(Book, it.book_id)
        book = book_cache[it.book_id]
        if book is None or book.type not in _ds.DENEME_BOOK_TYPES:
            out.append(it)
            continue
        section = db.get(BookSection, it.section_id) if it.section_id else None
        qn, _src = _ds.resolve_question_count(book=book, section=section, subject=book.subject)
        kind = (_ds.EXAM_KIND_BRANS if book.type == _ds.DENEME_BOOK_TYPES[0]
                else _ds.EXAM_KIND_GENEL)
        n = max(1, int(it.planned_count or 1))
        for _ in range(n):
            out.append(TaskItemBody(
                book_id=it.book_id, section_id=it.section_id, planned_count=1,
                allow_over_capacity=bool(getattr(it, "allow_over_capacity", False)),
                exam_kind=kind,
                exam_section=_ds.exam_section_for_subject(book.subject),
                question_count=qn,
            ))
    return out


def _ensure_exam_subject_accessible(db: Session, subject_id: int | None, student: User) -> None:
    """Kitapsız branş denemesinin dersi: resmi ders ya da bu koçun dersi olmalı."""
    if subject_id is None:
        return
    from app.models import Subject

    subj = db.get(Subject, subject_id)
    if subj is None or not (subj.is_builtin or subj.teacher_id == student.teacher_id):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "subject_not_found",
                    "message": "Seçilen ders bulunamadı."},
        )


def item_exam_kw(it) -> dict:
    """Kayıtlı kalemin deneme alanları — kopyalama yolları (yay/devret) için.

    Kaynaksız konulu kalemde konu + birim de taşınır (2026-10-22; önceden konu bağı
    kopyada düşüyor, görev 'deneme' sanılıyordu). Sayfa aralığı kopyaya taşınmaz —
    aynı aralık başka güne verilmez; sayfa ADEDİ korunur."""
    if not getattr(it, "exam_kind", None):
        if getattr(it, "book_id", None) is None and getattr(it, "topic_id", None):
            kw = {"topic_id": it.topic_id}
            if getattr(it, "unit", None) in ("soru", "sayfa"):
                kw["unit"] = it.unit
            return kw
        return {}
    return {"exam_kind": it.exam_kind, "exam_section": it.exam_section,
            "subject_id": it.subject_id, "question_count": it.question_count}


def _exam_fields(it) -> dict:
    """Kalem gövdesindeki deneme alanları (D1). exam_kind yoksa hepsi boş — eski
    davranış birebir. Deneme kaleminde planned_count 1 olmalı (1 kalem = 1 deneme)."""
    kind = getattr(it, "exam_kind", None)
    if kind is None:
        return {}
    if it.planned_count != 1:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "deneme_item_count",
                    "message": "Deneme kaleminde planlanan sayı 1 olmalı (her kalem bir deneme)."},
        )
    qn = getattr(it, "question_count", None)
    if qn is not None and not (1 <= qn <= 200):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "invalid_question_count",
                    "message": "Soru sayısı 1 ile 200 arasında olmalı."},
        )
    return {
        "exam_kind": kind,
        "exam_section": getattr(it, "exam_section", None),
        "subject_id": getattr(it, "subject_id", None),
        "question_count": qn,
    }


def _create_task_with_items(
    db: Session,
    *,
    student: User,
    payload: TaskCreateBody | "BulkTasksBody.tasks",  # noqa: F821 (tip ipucu)
    overflow_out: list[str] | None = None,
) -> Task:
    """TaskCreateBody veya BulkTaskItem'dan tek bir Task üret.

    Rezervi her kalem için reserve_item ile açar; kapasite hatası ReservationError
    çağrıya ulaşır (çağıran wrap eder).

    overflow_out: verilirse, kayıtlı kapasitesi aşılarak atanan kalemler için
    koça gösterilecek uyarı cümleleri buraya yazılır (kalem yine oluşur —
    `allow_over_capacity` bayrağı bunu bilinçli seçtiği anlamına gelir).
    """
    d = _parse_iso_date(payload.date)
    sched = _validate_scheduled_hour(payload.scheduled_hour)
    period = _validate_period(getattr(payload, "period", None))
    try:
        ttype = TaskType(payload.type)
    except ValueError:
        ttype = TaskType.TEST

    # "test" görevi = soru ataması → en az bir kalem (kitap + bölüm + sayı) şart.
    # Etkinlik tipleri (video/özet/tekrar/diğer) KALEMSİZ olabilir: başlık/not ile
    # tanımlı "yap/yapma" görevi; öğrenci görev-bazında tamamlar, soru %'sine girmez.
    # (Kullanıcı 2026-05-24: etkinlik tiplerine kalemsiz görev izni.)
    if not payload.items and ttype == TaskType.TEST:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "no_items",
                "message": "Test görevinde en az bir kalem olmalı (kitap + bölüm + soru sayısı). "
                           "Soru atamasız bir görev için tipi Video/Özet/Tekrar/Diğer seç.",
            },
        )

    # DENEME TANIMA (D1): deneme kitabından gelen kalem hangi yoldan gelirse gelsin
    # (görev kutusu, test formu, şablon, yay, devret, iskelet) 1 kalem = 1 deneme
    # olarak açılır ve deneme alanlarını taşır.
    pre_exam = any(getattr(it, "exam_kind", None) for it in payload.items)
    single_book_origin = (
        len(payload.items) == 1 and payload.items[0].book_id is not None
    )
    items = _normalize_deneme_items(db, payload.items)

    # Kalemler geçerli mi (kitap-bölüm uyumu + atama + sayım)? Kitapsız "deneme"
    # kalemi (book_id None) kitap doğrulaması + rezerv ATLAR; yalnız sayı kontrolü.
    for it in items:
        _normalize_item_unit(it)
        _ensure_count_positive(it.planned_count)
        if it.book_id is None:
            # Kitapsız kalem — kapasite/atama yok. topic_id verilmişse
            # ENJEKSİYON KORUMASI: konu gerçekten var olmalı ve ya resmi
            # müfredattan (builtin) ya da bu koçun kendi konusu olmalı.
            # Aksi hâlde başka koçun/öğrencinin konusu göreve bağlanabilirdi.
            _ensure_topic_accessible(db, getattr(it, "topic_id", None), student)
            _ensure_exam_subject_accessible(db, getattr(it, "subject_id", None), student)
            continue
        _ensure_section_belongs_to_book(db, it.book_id, it.section_id)
        _ensure_student_book_assigned(db, student.id, it.book_id)

    # Opsiyonel serbest iş bloğu bağı (Katman 3) — blok bu öğrenciye ait olmalı.
    work_block_id = getattr(payload, "work_block_id", None)
    if work_block_id is not None:
        from app.models import CoachWorkBlock
        block = (
            db.query(CoachWorkBlock)
            .filter(
                CoachWorkBlock.id == work_block_id,
                CoachWorkBlock.student_id == student.id,
            )
            .first()
        )
        if block is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"error": "not_found", "code": "work_block_not_found",
                        "message": "İş bloğu bulunamadı."},
            )

    # Etkinlik görevinin müfredat konusu (2026-10-22) — enjeksiyon koruması kalemle aynı.
    activity_topic_id = getattr(payload, "topic_id", None)
    if activity_topic_id is not None:
        _ensure_topic_accessible(db, activity_topic_id, student)

    order = _next_order_for_day(db, student.id, d)
    # Smart draft default (Jinja parite): is_draft=None → gelecek tarihler taslak,
    # bugün/geçmiş canlı. Açık True/False değer override eder.
    raw_is_draft = getattr(payload, "is_draft", None)
    if raw_is_draft is None:
        is_draft_value = d > date.today()
    else:
        is_draft_value = bool(raw_is_draft)
    published_at = None if is_draft_value else datetime.now(timezone.utc)
    # Video/etkinlik bağlantısı: açık alan > notes içindeki URL (eski web
    # formu URL'i notes'a gömüyordu — o kayıtlar da link kazanır).
    try:
        link_url = normalize_link(getattr(payload, "link_url", None))
    except ValueError:
        raise _invalid_link_http()
    if link_url is None:
        link_url = extract_url(getattr(payload, "notes", None))
    task = Task(
        student_id=student.id,
        date=d,
        type=ttype,
        title=(payload.title or "").strip() or "—",
        status=TaskStatus.PENDING,
        order=order,
        scheduled_hour=sched,
        period=period,
        is_draft=is_draft_value,
        published_at=published_at,
        notes=(payload.notes or None),
        link_url=link_url,
        work_block_id=work_block_id,
        topic_id=activity_topic_id,
    )
    db.add(task)
    db.flush()
    if not is_draft_value:
        # Moladaki öğrenciye yayınlanmış görev verildi → mola kendiliğinden biter
        from app.services.pause import resume_on_program
        resume_on_program(db, student)

    for it in items:
        if it.book_id is None:
            # Kitapsız kalem: rezerv/kapasite YOK.
            #   · topic_id doluysa  → KAYNAKSIZ KONU görevi (2026-09-07):
            #     koç kitap seçmeden müfredattan konu verdi. Konu bağı sayesinde
            #     müfredat takibine ve konu performansına girer; label konu adını
            #     taşır ki koç/öğrenci ne çalışacağını görsün.
            #   · topic_id boşsa    → tam deneme kalemi (eski davranış).
            topic_id = getattr(it, "topic_id", None)
            fallback_label = (payload.title or "").strip() or (
                "Konu çalışması" if topic_id else "Deneme"
            )
            db.add(TaskBookItem(
                task_id=task.id,
                book_id=None,
                book_section_id=None,
                topic_id=topic_id,
                label=(getattr(it, "label", None) or fallback_label),
                planned_count=it.planned_count,
                completed_count=0,
                **_exam_fields(it),
                **_unit_fields(it),
            ))
            continue
        # reserve_item kapasite aşımında ReservationError fırlatır — koç
        # bilinçli "yine de ata" dediyse (allow_over_capacity) aşıma izin verilir.
        over = bool(getattr(it, "allow_over_capacity", False))
        if over and overflow_out is not None:
            kalan, toplam = remaining_for(
                db, student_id=student.id,
                book_id=it.book_id, section_id=it.section_id,
            )
            asim = it.planned_count - kalan
            if asim > 0:
                overflow_out.append(
                    f"Kayıtlı kapasite {asim} test aşıldı "
                    f"(bölümde {kalan}/{toplam} boştu) — görev yine de oluşturuldu."
                )
        reserve_item(
            db,
            student_id=student.id,
            book_id=it.book_id,
            section_id=it.section_id,
            count=it.planned_count,
            allow_over_capacity=over,
        )
        db.add(TaskBookItem(
            task_id=task.id,
            book_id=it.book_id,
            book_section_id=it.section_id,
            planned_count=it.planned_count,
            completed_count=0,
            **_exam_fields(it),
        ))
    db.flush()

    # Tek kitap-kalemli görevde başlığı otomatik üret — tek-kalem düzenleme ile
    # tutarlı. Frontend 'Görev' placeholder'ı yerine 'Kitap — Bölüm: N test'.
    # (Kitapsız deneme/etkinlik kalemleri kendi label/başlığını korur.)
    book_items = [it for it in items if it.book_id is not None]
    exam_items = [it for it in items if getattr(it, "exam_kind", None)]
    if exam_items and not pre_exam and single_book_origin:
        # Deneme kitabından tek kalem geldi ve N denemeye açıldı → deneme başlığı.
        from app.services import deneme_service as _ds

        b0 = db.get(Book, exam_items[0].book_id)
        labels = []
        for it in exam_items:
            sec = db.get(BookSection, it.section_id) if it.section_id else None
            labels.append(sec.label if sec else "")
        task.title = _ds.compose_title(
            kind=exam_items[0].exam_kind, count=len(exam_items),
            question_count=int(exam_items[0].question_count or 0) or 0,
            subject=(b0.subject if b0 else None), book=b0, section_labels=labels,
        ) if (exam_items[0].question_count or 0) else (task.title or "Deneme")
        db.flush()
    elif pre_exam:
        pass  # /deneme-tasks başlığı kendisi kurar
    elif len(items) == 1 and len(book_items) == 1:
        bi = book_items[0]
        book = db.query(Book).filter(Book.id == bi.book_id).first()
        section = db.query(BookSection).filter(BookSection.id == bi.section_id).first()
        if book and section:
            task.title = _compose_single_item_title(book, section, bi.planned_count)
            db.flush()
    elif (
        len(items) == 1
        and getattr(items[0], "topic_id", None)
        and (task.title or "").strip() in ("", "Görev", "—")
    ):
        # Kaynaksız (konuya bağlı) tek kalem: yer tutucu "Görev" yerine
        # "Konu — N test" (hızlı görev kutusunun başlığıyla aynı biçim).
        ti = items[0]
        from app.models import Topic as _Topic

        topic = db.get(_Topic, ti.topic_id)
        name = (topic.name if topic else None) or (getattr(ti, "label", None) or "").strip()
        if name:
            task.title = sourceless_title(name, ti)
            db.flush()
    return task


# ---------------------- /students/{id}/day ----------------------


@router.get(
    "/students/{student_id}/day",
    response_model=TeacherStudentDayResponse,
)
def teacher_student_day_v2(
    student_id: int,
    date_param: str | None = Query(None, alias="date"),
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğretmen perspektifinde öğrencinin günü — taslaklar dahil."""
    student = _get_owned_student(db, student_id, user.id)
    today = date.today()
    d = _parse_iso_date(date_param, fallback=today)

    tasks = _load_day_tasks_for_student(db, student.id, d, include_draft=True)
    tasks_out = [_build_teacher_task(db, t) for t in tasks]
    planned = sum(t.planned_count for t in tasks_out)
    completed = sum(t.completed_count for t in tasks_out)
    pct = (completed / planned) if planned > 0 else 0.0
    # Görev/test/deneme özeti — yayınlanmış (öğrencinin gördüğü) görevler üzerinden.
    from app.services import gorev_stats
    gorev = _build_gorev_breakdown(
        gorev_stats.summarize([t for t in tasks if not t.is_draft])
    )
    # Öğrencinin o güne dair serbest düşünce notu (salt-okuma)
    from app.models import StudentDayNote
    _note = (
        db.query(StudentDayNote)
        .filter(StudentDayNote.student_id == student.id, StudentDayNote.date == d)
        .first()
    )

    return TeacherStudentDayResponse(
        student_id=student.id,
        date=d.isoformat(),
        is_today=(d == today),
        is_future=(d > today),
        is_past=(d < today),
        prev_date=(d - timedelta(days=1)).isoformat(),
        next_date=(d + timedelta(days=1)).isoformat(),
        tasks=tasks_out,
        today_planned=planned,
        today_completed=completed,
        today_pct=pct,
        gorev=gorev,
        day_note=(_note.body if _note else ""),
    )


# ---------------------- /students/{id}/week ----------------------


def _rec_hit_for_coach(db: Session, coach_id: int | None) -> tuple[float, int] | None:
    """Koçun öneri isabeti (gece ölçümü): ayrılmış son günlerde koçun verdiği bölümün
    ekrandaki önerilerde bulunma oranı + ölçülen kalem sayısı. Veri yoksa None."""
    if not coach_id:
        return None
    from app.models.rec_weights import REC_STATUS_LEARNED, CoachRecWeights

    row = db.query(CoachRecWeights).filter(CoachRecWeights.coach_id == coach_id).one_or_none()
    if row is None or row.shown_default is None:
        return None
    rate = row.shown_learned if row.status == REC_STATUS_LEARNED else row.shown_default
    return (round(float(rate or 0.0), 3), int(row.n_items or 0))


def _program_ranges(db: Session, student_id: int) -> list[tuple]:
    """Öğrencinin programları (program, başlangıç, GEÇERLİ bitiş) — başlangıca göre sıralı.

    Geçerli bitiş: içine sonradan başlayan bir program düşüyorsa onun başlangıcından
    bir gün önce (`weekly_program_service.effective_end` ile aynı kural, tek sorguda).
    """
    from app.models import WeeklyProgram

    progs = (
        db.query(WeeklyProgram)
        .filter(WeeklyProgram.student_id == student_id)
        .order_by(WeeklyProgram.start_date.asc(), WeeklyProgram.id.asc())
        .all()
    )
    out: list[tuple] = []
    for p in progs:
        later = [q.start_date for q in progs
                 if q.id != p.id and p.start_date < q.start_date <= p.end_date]
        eff = (min(later) - timedelta(days=1)) if later else p.end_date
        out.append((p, p.start_date, eff))
    return out


def _prev_window_start(db: Session, student_id: int, start: date) -> date:
    """"Önceki" gezinmesinin başlangıcı: bir önceki gün bir programın içindeyse o
    programın başı; değilse 7 gün geri (o tarih bir programa düşerse görünüm zaten
    programa oturur)."""
    prev_day = start - timedelta(days=1)
    ranges = _program_ranges(db, student_id)
    for _p, s, e in ranges:
        if s <= prev_day <= e:
            return s
    # Önceki gün programsız: son 7 günde biten bir program varsa aradaki boşluk gösterilir
    # (bir sonraki "önceki" o programa gider); yoksa 7 gün geri.
    week_back = start - timedelta(days=7)
    ends = [e for _p, _s, e in ranges if week_back <= e < prev_day]
    return (max(ends) + timedelta(days=1)) if ends else week_back


@router.get(
    "/students/{student_id}/week",
    response_model=TeacherStudentWeekResponse,
)
def teacher_student_week_v2(
    student_id: int,
    start_param: str | None = Query(None, alias="start"),
    program_id: int | None = Query(None, alias="program_id"),
    end_param: str | None = Query(None, alias="end"),
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğretmen perspektifinde program-aware görünüm.

    WP2 (2026-05-31) — Program-aware mantık:
      - `program_id` verilirse o programa odaklanır (geçmiş programları görme)
      - `program_id` yoksa: bugünü içeren aktif program → onun tarih aralığı
      - Aktif program yoksa: fallback (mevcut anchor-blok mantığı, bugünü
        içeren bloğa snap) — eski öğrenciler bozulmadan çalışsın

    Pencere uzunluğu artık dinamik: program 1-14 gün arası ne olursa onu
    gösterir. Eski parite alanları (week_anchor, anchor_is_manual,
    week_draft_total) korunur — frontend hâlâ aynı response şemasını kullanır.
    """
    from app.models import StudentBook, WeeklyProgram
    from app.routes.teacher_program import (
        _resolve_week_anchor,
        _student_week_start,
        compute_day_subject_summary,
    )
    from app.services.suggestions import (
        build_student_model,
        confidence_label,
        maturity,
        maturity_label,
        suggest_for_date,
    )
    from app.services.weekly_program_service import get_active_program

    from app.services import gorev_stats

    _task_completion_fraction = gorev_stats.gorev_fraction

    student = _get_owned_student(db, student_id, user.id)
    today = date.today()

    # Pencere belirleme — öncelik sırası:
    # 1) program_id verildi → o program (sahip kontrolü)
    # 2) start_param verildi → eski mantık (kullanıcı manuel gezdi)
    # 3) Hiçbiri yok → aktif program ara → varsa onu kullan
    # 4) Aktif yoksa → fallback (bugünü içeren anchor-blok)
    active_program: WeeklyProgram | None = None
    if program_id is not None:
        active_program = db.get(WeeklyProgram, program_id)
        if active_program is None or active_program.student_id != student.id:
            raise HTTPException(
                status_code=404,
                detail={"error": "not_found", "code": "program_not_found",
                        "message": "Program bulunamadı."},
            )
        from app.services.weekly_program_service import effective_end

        start = active_program.start_date
        end = effective_end(db, active_program)
    elif start_param:
        # Açık gezinme — kullanıcı buton bastı; eski 7-günlük davranış
        start = _parse_iso_date(start_param, fallback=today)
        end = start + timedelta(days=6)
        if end_param:
            # Program geçmişi: kırpılmış/takvim haftasını tam aralığıyla göster (1-14 gün)
            e = _parse_iso_date(end_param, fallback=end)
            if start <= e <= start + timedelta(days=13):
                end = e
        else:
            # Tarihle gezinme (mobil önceki/sonraki, "o günün programı" bağlantısı):
            # tarih bir programın içindeyse O PROGRAMIN aralığı gösterilir; değilse
            # 7 günlük pencere sonraki programın başlangıcında kesilir. Sabit 7 gün,
            # kısa programda komşu programın günlerini sızdırıyor, 14 günlük programı
            # ikiye bölüyordu.
            _ranges = _program_ranges(db, student.id)
            _hit = next((r for r in _ranges if r[1] <= start <= r[2]), None)
            if _hit is not None:
                active_program, start, end = _hit
            else:
                _nxt = [r[1] for r in _ranges if start < r[1] <= end]
                if _nxt:
                    end = min(_nxt) - timedelta(days=1)
    else:
        # Default: bugünü içeren aktif program
        active_program = get_active_program(
            db, student_id=student.id, today=today,
        )
        if active_program is not None:
            from app.services.weekly_program_service import effective_end

            start = active_program.start_date
            end = effective_end(db, active_program)
        else:
            # Fallback: eski anchor-blok mantığı (bugünü içeren bloğa snap)
            start = _student_week_start(db, student, today)
            end = start + timedelta(days=6)
            # Bugün iki programın ARASINDA (ör. program Cumartesi bitti, yenisi Pazartesi
            # başlıyor): 7 günlük blok iki programın günlerini karıştırmasın. Pencere
            # programsız aralığa kırpılır; o aralıkta görev yoksa en yakın program
            # (önce 7 gün içinde başlayacak olan, yoksa son 7 günde biten) gösterilir.
            _ranges = _program_ranges(db, student.id)
            if _ranges:
                _before = [r[2] for r in _ranges if r[2] < today]
                _after = [r[1] for r in _ranges if r[1] > today]
                if _before:
                    start = max(start, max(_before) + timedelta(days=1))
                if _after:
                    end = min(end, min(_after) - timedelta(days=1))
                _gap_has_task = db.query(Task.id).filter(
                    Task.student_id == student.id, Task.date >= start, Task.date <= end,
                ).first() is not None
                if not _gap_has_task:
                    _soon = [r for r in _ranges if today < r[1] <= today + timedelta(days=7)]
                    _recent = [r for r in _ranges if today - timedelta(days=7) <= r[2] < today]
                    _pick = (min(_soon, key=lambda r: r[1]) if _soon
                             else max(_recent, key=lambda r: r[2]) if _recent else None)
                    if _pick is not None:
                        active_program, start, end = _pick

    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]

    # Tek query'de tüm hafta tasklarını çek (taslaklar dahil — öğretmen görür)
    tasks = (
        db.query(Task)
        .options(
            joinedload(Task.book_items).joinedload(TaskBookItem.book).joinedload(Book.subject),
            joinedload(Task.book_items).joinedload(TaskBookItem.section).joinedload(BookSection.topic),
        )
        .filter(Task.student_id == student.id, Task.date.in_(days))
        .order_by(Task.date, Task.scheduled_hour.is_(None), Task.scheduled_hour, Task.order, Task.id)
        .all()
    )
    tasks_by_day: dict[date, list[Task]] = {d: [] for d in days}
    for t in tasks:
        tasks_by_day[t.date].append(t)

    # Her gün için Python-side ders bazlı sort (Jinja teacher_program.py:142-153 parite)
    def _day_sort_key(t: Task):
        return (
            0 if t.scheduled_hour is not None else 1,
            t.scheduled_hour if t.scheduled_hour is not None else 0,
            (
                (_ps := primary_subject(t)).order or 0,
                _ps.id,
            )
            if primary_subject(t) is not None
            else (10**9, 10**9),
            t.order,
            t.id,
        )
    for d in days:
        tasks_by_day[d].sort(key=_day_sort_key)

    # WeekNote anchor — mevcut Jinja servisini reuse et
    week_start_anchor = _student_week_start(db, student, start)
    notes_q = (
        db.query(WeekNote)
        .filter(
            WeekNote.student_id == student.id,
            WeekNote.week_start == week_start_anchor,
        )
        .order_by(WeekNote.order.asc(), WeekNote.id.asc())
        .all()
    )
    notes_out = [
        TeacherWeekNote(id=n.id, body=n.body, order=n.order, is_done=bool(n.is_done))
        for n in notes_q
    ]

    # Öğrenciye atanmış kitaplar (ders bazlı özet için) — arşivliler HARİÇ (P4)
    assignments = (
        db.query(StudentBook)
        .options(joinedload(StudentBook.book).joinedload(Book.subject))
        .filter(
            StudentBook.student_id == student.id,
            StudentBook.archived_at.is_(None),
        )
        .all()
    )
    subjects_map: dict[int, object] = {}
    for sb in assignments:
        subjects_map[sb.book.subject.id] = sb.book.subject
    # Kaynaksız konu kalemlerinin dersleri de özete girer (kitabı olmayan ders —
    # 2026-10-16: kaynaksız görev Ders Dağılımı'nda hiç görünmüyordu).
    for _d_tasks in tasks_by_day.values():
        for _t in _d_tasks:
            for _it in _t.book_items:
                if _it.book is None and _it.topic is not None and _it.topic.subject is not None:
                    subjects_map.setdefault(_it.topic.subject.id, _it.topic.subject)
                elif _it.book is None and getattr(_it, "exam_subject", None) is not None:
                    subjects_map.setdefault(_it.exam_subject.id, _it.exam_subject)  # kitapsız branş (D1)
    subjects = sorted(subjects_map.values(), key=lambda s: (s.order, s.name))

    # Öğrenme modeli — request başına 1 kez
    student_model = build_student_model(db, student.id, today=today)
    sug_cache: dict = {}  # 7 günün önerileri öğrenci verisini bir kez yükler
    rec_hit = _rec_hit_for_coach(db, student.teacher_id)
    mat = maturity(student_model)
    mat_label = maturity_label(mat)

    days_out: list[TeacherStudentWeekDay] = []
    total_planned = 0
    total_completed = 0
    week_draft_total = 0
    # Manşet % artık GÖREV-TAMAMLAMA bazlı (her görev = 1 birim; 'Diğer' etkinlik
    # görevleri de sayılır). planned/completed soru hacmi olarak KALIR ("8 test"
    # + analitik/veli soru tablosu bunları kullanmaya devam eder).
    from app.services import gorev_stats
    week_frac_sum = 0.0
    week_task_count = 0
    for d in days:
        day_tasks = tasks_by_day[d]
        tt = [_build_teacher_task(db, t) for t in day_tasks]
        planned = sum(t.planned_count for t in tt)
        completed = sum(t.completed_count for t in tt)
        # Görev/test/deneme ayrımı — "122 test" (deneme 120 sorusu test sayılıyordu)
        # yerine test (soru bankası) + deneme AYRI.
        _g = gorev_stats.summarize(day_tasks)
        frac_sum = sum(_task_completion_fraction(t) for t in day_tasks)
        pct = (frac_sum / len(day_tasks)) if day_tasks else 0.0
        week_frac_sum += frac_sum
        week_task_count += len(day_tasks)
        draft_count = sum(1 for t in day_tasks if t.is_draft)
        week_draft_total += draft_count

        # Ders bazlı özet (Jinja compute_day_subject_summary)
        raw_summary = compute_day_subject_summary(day_tasks, subjects, include_groups=True)
        day_subject_summary = [
            TeacherDaySubjectSummary(
                # Birleşik branş grubu gerçek ders değil → negatif sabit kimlik (−1 TYT Fen…)
                subject_id=(ent["subject"].id if ent.get("subject") is not None
                            else -(ent.get("group_order", 0) + 1)),
                subject_name=(ent["subject"].name if ent.get("subject") is not None else ent["group"]),
                is_group=ent.get("subject") is None,
                task_count=ent.get("task_count", 0),
                tests=ent.get("tests", 0),
                denemeler=ent.get("denemeler", 0),
            )
            for ent in raw_summary
        ]

        # Inline öneriler (exclude: günde zaten ekli olan kitap-bölüm çiftleri)
        exclude = {(it.book_id, it.book_section_id) for t in day_tasks for it in t.book_items}
        sugs = suggest_for_date(
            db, student.id, d, model=student_model, exclude_keys=exclude, today=today,
            cache=sug_cache,
        )
        day_sugs = [
            TeacherSuggestionInline(
                book_id=s.book_id,
                book_name=s.book_name,
                book_type=s.book_type,
                section_id=s.section_id,
                section_label=s.section_label,
                subject_id=s.subject_id,
                subject_name=s.subject_name,
                topic_name=s.topic_name,
                planned_count=s.planned_count,
                remaining=s.remaining,
                confidence=round(float(s.confidence), 3),
                confidence_label=confidence_label(s.confidence),
                score=round(float(s.score), 3),
                reasons=list(s.reasons or []),
            )
            for s in sugs
        ]

        days_out.append(TeacherStudentWeekDay(
            date=d.isoformat(),
            dow_label=_TR_WEEK_LABELS_LONG[d.weekday()],
            is_today=(d == today),
            is_future=(d > today),
            is_past=(d < today),
            tasks_count=len(day_tasks),
            planned=planned,
            completed=completed,
            pct=pct,
            test_planned=_g.test_planned,
            test_completed=_g.test_completed,
            question_completed=_g.question_completed,
            deneme_planned=_g.deneme_planned,
            deneme_completed=_g.deneme_completed,
            deneme_count=_g.deneme_units,
            etkinlik_count=_g.cat_total["etkinlik"],
            tasks=tt,
            draft_count=draft_count,
            subject_summary=day_subject_summary,
            suggestions=day_sugs,
        ))
        total_planned += planned
        total_completed += completed

    total_pct = (week_frac_sum / week_task_count) if week_task_count > 0 else 0.0

    # Hafta anchor (read-only)
    week_anchor = _resolve_week_anchor(db, student)
    anchor_is_manual = student.program_anchor_date is not None

    # Aktif phase (Jinja partial'da rozet için)
    active_phase: TeacherActivePhase | None = None
    if student.academic_year is not None:
        ph = student.academic_year.active_phase_on(today)
        if ph is not None:
            active_phase = TeacherActivePhase(
                kind=ph.kind.value if ph.kind else "regular",
                kind_label=ph.kind_label,
                kind_badge=ph.kind_badge,
                capacity_multiplier=float(ph.capacity_multiplier),
                is_no_school=bool(ph.is_no_school),
            )

    # Track durumu
    from app.models.user import TRACK_LABELS
    track_required = bool(student.requires_track)
    track_missing = track_required and student.track is None
    track_label = TRACK_LABELS.get(student.track) if student.track else None

    # WP2 — Program-aware ek alanlar (program seçici dropdown + banner)
    from app.services.weekly_program_service import (
        get_unlinked_task_summary,
        list_programs,
    )
    all_progs = list_programs(db, student_id=student.id)
    bugune_aktif = get_active_program(db, student_id=student.id, today=today)
    unlinked = get_unlinked_task_summary(db, student_id=student.id)

    # current_program = gösterilen pencereyi temsil eden program (eğer böyle bir
    # program varsa). Pencere tam olarak bir programın aralığıyla eşleşiyorsa
    # o program "current" sayılır.
    current_prog = active_program  # üstte set edildi (program_id veya default)
    if current_prog is None:
        # Pencere bir programın tarih aralığına denk geliyor mu (eski mantık fallback'inde)
        for p in all_progs:
            if p.start_date == start and p.end_date == end:
                current_prog = p
                break

    _wp_counts = _wp_task_counts(db, student.id, all_progs)

    def _wp_to_brief(p):
        return WeeklyProgramItem(
            id=p.id,
            student_id=p.student_id,
            start_date=p.start_date.isoformat(),
            end_date=p.end_date.isoformat(),
            day_count=p.day_count,
            name=p.name,
            notes=p.notes,
            is_active=(bugune_aktif is not None and p.id == bugune_aktif.id),
            created_at=p.created_at,
            label=p.label,
            task_count=_wp_counts.get(p.id, 0),
        )

    return TeacherStudentWeekResponse(
        student_id=student.id,
        start_date=start.isoformat(),
        end_date=end.isoformat(),
        prev_start=_prev_window_start(db, student.id, start).isoformat(),
        next_start=(end + timedelta(days=1)).isoformat(),
        week_start_anchor=week_start_anchor.isoformat(),
        days=days_out,
        total_planned=total_planned,
        total_completed=total_completed,
        total_pct=total_pct,
        notes=notes_out,
        # Paket 3.5a parity
        week_anchor=week_anchor.isoformat() if week_anchor else None,
        anchor_is_manual=anchor_is_manual,
        week_draft_total=week_draft_total,
        maturity_value=round(mat, 3),
        maturity_label=mat_label,
        rec_hit_rate=rec_hit[0] if rec_hit else None,
        rec_hit_items=rec_hit[1] if rec_hit else None,
        weeks_observed=student_model.weeks_observed,
        days_observed=student_model.days_observed,
        active_phase=active_phase,
        track_required=track_required,
        track_missing=track_missing,
        track_label=track_label,
        # WP2 — Program-aware
        active_program_id=bugune_aktif.id if bugune_aktif else None,
        current_program_id=current_prog.id if current_prog else None,
        current_program_label=current_prog.label if current_prog else None,
        current_program_name=current_prog.name if current_prog else None,
        current_program_day_count=current_prog.day_count if current_prog else None,
        programs=[_wp_to_brief(p) for p in all_progs],
        unlinked_task_count=int(unlinked["count"]) if unlinked else 0,
        unlinked_earliest=(
            unlinked["earliest"].isoformat() if unlinked else None
        ),
        unlinked_latest=(
            unlinked["latest"].isoformat() if unlinked else None
        ),
    )


# ---------------------- POST /students/{id}/tasks ----------------------


@router.post(
    "/students/{student_id}/tasks",
    response_model=MutationResponse[TeacherTask],
)
def teacher_create_task_v2(
    student_id: int,
    body: TaskCreateBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Yeni görev + kalem(ler) oluştur. Rezervleri açar, kapasite aşımında 422."""
    student = _get_owned_student(db, student_id, user.id)
    assert_active_coaching(db, user)
    overflow: list[str] = []
    try:
        task = _create_task_with_items(
            db, student=student, payload=body, overflow_out=overflow,
        )
    except ReservationError as e:
        db.rollback()
        raise _reservation_to_http(e)
    except HTTPException:
        db.rollback()
        raise
    db.commit()
    db.refresh(task)
    return MutationResponse[TeacherTask](
        data=_build_teacher_task(db, task),
        invalidate=_invalidate_for_task(task, user.id),
        warnings=overflow,
    )


# ---------------------- Görev ekleme kutusu (3 tık) ----------------------


@router.get(
    "/students/{student_id}/task-picker",
    response_model=TaskPickerResponse,
)
def teacher_task_picker_v2(
    student_id: int,
    q: str | None = Query(None, max_length=80),
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Görev kutusu: konu ekseninde aday listesi, kaynaklar konunun altında.

    Koç "türev çalışsın" diye düşünür, "345'in 12. ünitesi" diye değil. Bu
    bilgi bugüne kadar üç ayrı uçta dağınıktı (müfredat · öneri motoru ·
    kitap ağacı); kutu hepsini tek yerde toplar. Kapasitesi dolu bölüm
    GİZLENMEZ, `full` ile işaretlenir (P1: envanter engel değil).
    """
    student = _get_owned_student(db, student_id, user.id)
    groups = task_picker.build_task_picker(
        db, student=student, coach_id=user.id, q=q,
    )
    return TaskPickerResponse(
        groups=[
            PickerGroupItem(
                key=g.key, label=g.label,
                items=[
                    PickerTopicItem(
                        topic_id=i.topic_id, topic_name=i.topic_name,
                        subject_id=i.subject_id, subject_name=i.subject_name,
                        status=i.status, badge=i.badge,
                        quantity=i.quantity, quantity_reason=i.quantity_reason,
                        theme_name=i.theme_name, grade_level=i.grade_level, match=i.match,
                        kind=i.kind,
                        sources=[
                            PickerSourceItem(
                                book_id=s.book_id, book_name=s.book_name,
                                section_id=s.section_id,
                                section_label=s.section_label,
                                total=s.total, remaining=s.remaining, full=s.full,
                            )
                            for s in i.sources
                        ],
                    )
                    for i in g.items
                ],
            )
            for g in groups
        ]
    )


# ---------------------- Görev miktarı önerisi (koçun alışkanlığı) ----------------------


@router.get(
    "/students/{student_id}/task-quantity",
    response_model=TaskQuantityResponse,
)
def teacher_task_quantity_v2(
    student_id: int,
    subject_id: int | None = Query(None),
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Bu derste koçun tipik verdiği test sayısı — form öntanımlısı.

    Koç her görevde sayıyı elle yazmak zorunda kalmasın: canlı veride ders
    bazında görevlerin %58-72'si aynı sayıda. Gerekçesi de döner ("bu derste
    genelde 3") — kara kutu tahmin değil, koç neye baktığımızı görür.
    """
    student = _get_owned_student(db, student_id, user.id)
    sug = task_quantity.learned_quantity(
        db, coach_id=user.id, subject_id=subject_id, student_id=student.id,
    )
    return TaskQuantityResponse(
        quantity=sug.quantity, source=sug.source,
        sample_size=sug.sample_size, reason=sug.reason,
    )


@router.get(
    "/students/{student_id}/page-suggestion",
    response_model=PageSuggestionResponse,
)
def teacher_page_suggestion_v2(
    student_id: int,
    topic_id: int | None = Query(None),
    note: str | None = Query(None, max_length=255),
    exclude_task_id: int | None = Query(None),
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Sayfa birimli kaynaksız görev: son verilen aralık + devam sayfası + not önerileri.

    Süreklilik kitap notuna göre (aynı kitap konular arasında akar); not yoksa konuya göre.
    """
    from app.services import page_progress

    student = _get_owned_student(db, student_id, user.id)
    sug = page_progress.suggest(db, student.id, topic_id=topic_id, note=note,
                                 exclude_task_id=exclude_task_id)
    last = None
    if sug.last is not None:
        last = PageLastRange(
            page_from=sug.last.page_from, page_to=sug.last.page_to,
            date=sug.last.on.isoformat() if sug.last.on else None,
            note=sug.last.note, source=sug.last.source,
        )
    return PageSuggestionResponse(last=last, next_from=sug.next_from, notes=sug.notes)


# ---------------------- Müfredat paneli (konu kartları + kapatma kararı) ----------------------


@router.get(
    "/students/{student_id}/topic-board",
    response_model=TopicBoardResponse,
)
def teacher_topic_board_v2(
    student_id: int,
    subject_id: int | None = Query(None),
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Müfredat paneli: konu sırası + performans + kalan + kapatma ipucu.

    Koçun dört sorusu tek yerde: hangi konuları gördük · ne kadar çözüldü ·
    testi kaldı mı · ek görev mi vereyim kapatayım mı. Sistem ipucu üretir,
    KARAR koçundur.
    """
    student = _get_owned_student(db, student_id, user.id)
    page = topic_board.build_topic_board(
        db, student=student, coach_id=user.id, subject_id=subject_id,
    )
    return TopicBoardResponse(
        subject_options=[
            BoardSubjectOptionItem(
                subject_id=o.subject_id, name=o.name, has_source=o.has_source,
            )
            for o in page.options
        ],
        subjects=[
            BoardSubjectItem(
                subject_id=s.subject_id, name=s.name,
                total_topics=s.total_topics, closed_topics=s.closed_topics,
                coverage_pct=s.coverage_pct,
                topics=[
                    BoardTopicItem(
                        topic_id=t.topic_id, name=t.name, order=t.order,
                        unit_name=t.unit_name, status=t.status,
                        closed=t.closed, closed_at=t.closed_at,
                        tests_solved=t.tests_solved, correct=t.correct,
                        wrong=t.wrong, accuracy_pct=t.accuracy_pct,
                        last_solved_at=t.last_solved_at,
                        sourceless_completed=t.sourceless_completed,
                        remaining=t.remaining, exam_wrong=t.exam_wrong,
                        open_wrongs=t.open_wrongs,
                        readiness=t.readiness, readiness_note=t.readiness_note,
                        sources=[
                            BoardSourceItem(
                                book_id=x.book_id, book_name=x.book_name,
                                section_id=x.section_id,
                                section_label=x.section_label,
                                total=x.total, remaining=x.remaining, full=x.full,
                                completed=x.completed, recommended=x.recommended,
                            )
                            for x in t.sources
                        ],
                    )
                    for t in s.topics
                ],
                unmapped_sections=[
                    BoardUnmappedSectionItem(
                        section_id=u.section_id, label=u.label,
                        test_count=u.test_count, book_id=u.book_id,
                        book_name=u.book_name,
                    )
                    for u in s.unmapped
                ],
            )
            for s in page.subjects
        ]
    )


# ---------------------- Konu kapatma (müfredat tamamlanması) ----------------------
#
# KULLANICI KARARI (2026-09-07): "koç öğrenciyle görüşmesinde konu bitti mi
# sorsun; bittiğinde müfredat panelinden işaretlensin. Müfredatın tamamlanması
# böylece doğru izlenir." Kitabın test sayacı otorite DEĞİL — koçun kararı.


@router.post(
    "/students/{student_id}/topics/{topic_id}/close",
    response_model=MutationResponse[dict],
)
def teacher_close_topic_v2(
    student_id: int,
    topic_id: int,
    body: TopicCloseBody | None = None,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Konuyu 'bitti' işaretle. İdempotent — iki kez basmak güvenli."""
    student = _get_owned_student(db, student_id, user.id)
    _ensure_topic_accessible(db, topic_id, student)
    row = topic_closure.close_topic(
        db, student_id=student.id, topic_id=topic_id, actor=user,
        note=(body.note if body else None),
    )
    db.commit()
    return MutationResponse[dict](
        data={
            "topic_id": topic_id,
            "closed": True,
            "closed_at": row.closed_at.isoformat() if row.closed_at else None,
        },
        invalidate=[
            f"teacher:{user.id}:students:{student.id}:curriculum",
            f"teacher:{user.id}:students:{student.id}:next-units",
            f"teacher:{user.id}:students:{student.id}:pool",
        ],
    )


@router.post(
    "/students/{student_id}/topics/{topic_id}/reopen",
    response_model=MutationResponse[dict],
)
def teacher_reopen_topic_v2(
    student_id: int,
    topic_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Konuyu yeniden aç (yanlış kapatıldıysa). İdempotent."""
    student = _get_owned_student(db, student_id, user.id)
    _ensure_topic_accessible(db, topic_id, student)
    topic_closure.reopen_topic(db, student_id=student.id, topic_id=topic_id)
    db.commit()
    return MutationResponse[dict](
        data={"topic_id": topic_id, "closed": False},
        invalidate=[
            f"teacher:{user.id}:students:{student.id}:curriculum",
            f"teacher:{user.id}:students:{student.id}:next-units",
            f"teacher:{user.id}:students:{student.id}:pool",
        ],
    )


# ---------------------- Devret (carryover) — geçen haftadan eksikler ----------------------


def _carryover_context(db: Session, student_id: int, program_id: int | None):
    """Devret bağlamı → (mode, window_start, window_end, reconcile_cutoff).

    - Geçmiş bir program GÖRÜNTÜLENİYORSA (program_id verilmiş + end_date < bugün):
      mode='browse' (bilgi amaçlı) → pencere = O HAFTANIN aralığı [start, end+1).
      Reconcile yapılmaz (yalnız geçmişe bakılıyor).
    - Aksi halde (aktif/gelecek/program yok): mode='plan' (eylemli) → pencere =
      bir ÖNCEKİ hafta [prev.start, active.start); reconcile_cutoff = active.start.
    """
    from datetime import timedelta as _td

    from app.models import WeeklyProgram
    from app.services import weekly_program_service as wps

    today = date.today()
    if program_id:
        viewed = (
            db.query(WeeklyProgram)
            .filter(WeeklyProgram.id == program_id, WeeklyProgram.student_id == student_id)
            .first()
        )
        if viewed is not None and viewed.end_date < today:
            return ("browse", viewed.start_date, viewed.end_date + _td(days=1), None)

    active = wps.get_active_program(db, student_id=student_id, today=today)
    cutoff = active.start_date if active is not None else today
    prev = wps.get_previous_program(db, student_id=student_id, before_date=cutoff)
    since = prev.start_date if prev is not None else (cutoff - _td(days=7))
    return ("plan", since, cutoff, cutoff)


@router.get(
    "/students/{student_id}/carryover-candidates",
    response_model=CarryoverCandidatesResponse,
)
def teacher_carryover_candidates_v2(
    student_id: int,
    program_id: int | None = Query(None),
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Devret adayları — yapılmadan kalan GÖREVLER (tüm tipler, görev düzeyi).

    mode='plan' (aktif/yeni hafta): bir önceki haftanın taşınmamış eksikleri +
    önce ölü rezerv serbest bırakılır (TÜM geçmiş, kapasite hazır).
    mode='browse' (geçmiş program görüntüleniyor): O HAFTANIN taşınmamış eksikleri,
    BİLGİ AMAÇLI (eylemsiz). Taşınmış (carried) görevler her iki modda da düşer.
    """
    from app.services import task_service as tsvc

    student = _get_owned_student(db, student_id, user.id)
    mode, win_start, win_end, recon_cutoff = _carryover_context(db, student.id, program_id)
    if mode == "plan" and recon_cutoff is not None:
        # Ölü rezervi serbest bırak (idempotent, TÜM geçmiş) — kapasite hazır olsun.
        res = tsvc.reconcile_past_reservations(
            db, student_id=student.id, cutoff_date=recon_cutoff,
        )
        if res.get("released_tests"):
            db.commit()
    # browse (geçmiş program, bilgi amaçlı) → test dahil TÜM görevler; plan →
    # düz test görevleri hariç (rezerv iade edildi, kitapta görünür).
    rows = tsvc.list_carryover_candidates(
        db, student_id=student.id, cutoff_date=win_end, since_date=win_start,
        include_plain_tests=(mode == "browse"),
    )
    return CarryoverCandidatesResponse(
        candidates=[
            CarryoverCandidate(
                task_id=r["task_id"],
                task_date=r["task_date"].isoformat(),
                title=r["title"],
                type=r["type"],
                is_activity=r["is_activity"],
                is_block=r["is_block"],
                period=r["period"],
                section_items=[CarryoverSectionItem(**si) for si in r["section_items"]],
                itemless_items=[CarryoverItemlessItem(**il) for il in r["itemless_items"]],
                total_remaining=r["total_remaining"],
                notes=r.get("notes"),
                link_url=r.get("link_url"),
            )
            for r in rows
        ],
        mode=mode,
        window_start=win_start.isoformat(),
        window_end=win_end.isoformat(),
    )


@router.post(
    "/students/{student_id}/carryover",
    response_model=MutationResponse[CarryoverResult],
)
def teacher_carryover_v2(
    student_id: int,
    body: CarryoverBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Seçili görevleri yeni güne taşı (her görev → yeni görev, yapılmamış işiyle).

    Önce ölü rezerv serbest bırakılır (kapasite hazır). Her kaynak görev için
    YALNIZ yapılmamış kısmı (section: planned-completed; kitapsız: kalem; etkinlik:
    kalemsiz) hedef güne yeni görev olarak oluşturulur — blok dahil BAĞIMSIZ görev
    (eski blok muhasebesi geçmişte kalır). Kaynak görev `carried_at` ile işaretlenir
    (listeden düşer) ama kaydı DURUR.
    """
    from app.services import task_service as tsvc

    student = _get_owned_student(db, student_id, user.id)
    assert_active_coaching(db, user)
    target = _parse_iso_date(body.target_date)
    if not body.task_ids:
        raise HTTPException(
            status_code=422,
            detail={"error": "invalid", "code": "no_items", "message": "Taşınacak görev seçilmedi."},
        )
    # Hata 1: geçmiş güne tamamlanamayan görev eklenemez (aynı hafta bile olsa).
    if target < date.today():
        raise HTTPException(
            status_code=422,
            detail={
                "error": "invalid", "code": "past_target_date",
                "message": "Geçmiş bir güne görev taşınamaz; bugün veya ileri bir gün seçin.",
            },
        )
    # Ölü rezervi serbest bırak → taşınan görevler için kapasite açılsın.
    _mode, _ws, _we, recon_cutoff = _carryover_context(db, student.id, None)
    if recon_cutoff is not None:
        tsvc.reconcile_past_reservations(db, student_id=student.id, cutoff_date=recon_cutoff)

    created = 0
    carried_ids: list[int] = []
    try:
        for tid in body.task_ids:
            src = (
                db.query(Task)
                .filter(Task.id == tid, Task.student_id == student.id)
                .first()
            )
            if src is None or src.carried_at is not None or src.status == TaskStatus.COMPLETED:
                continue
            # Yapılmamış işi topla
            items: list[TaskItemBody] = []
            for it in src.book_items:
                if it.book_section_id is not None:
                    rem = max(0, it.planned_count - it.completed_count)
                    if rem > 0:
                        items.append(TaskItemBody(
                            book_id=it.book_id, section_id=it.book_section_id, planned_count=rem,
                        ))
                elif it.book_id is None:
                    # kitapsız (deneme/blok-counter) kalem
                    rem = max(0, it.planned_count - it.completed_count)
                    if it.exam_kind and rem <= 0:
                        continue  # çözülmüş deneme devredilmez (1 kalem = 1 deneme)
                    items.append(TaskItemBody(
                        book_id=None, section_id=None,
                        label=it.label or src.title, planned_count=(rem or it.planned_count),
                        **item_exam_kw(it),
                    ))
            src_type = src.type.value if hasattr(src.type, "value") else str(src.type)
            # Section'lı kalem varsa "test"; yoksa kaynak tipini koru (etkinlik).
            has_section = any(i.section_id is not None for i in items)
            new_type = "test" if has_section else (src_type if src_type in {
                "video", "ozet", "tekrar", "other",
            } else "other")
            payload = TaskCreateBody(
                date=target.isoformat(),
                type=new_type,
                title=src.title or "—",
                period=body.period,
                notes=src.notes,
                items=items,
                topic_id=src.topic_id,  # etkinliğin müfredat konusu taşınır (2026-10-22)
            )
            new_task = _create_task_with_items(db, student=student, payload=payload)
            # Hata 2 için: yeni görev kaynağa bağlanır → silinirse kaynak listeye döner.
            new_task.carried_from_task_id = src.id
            # Blok kökenli görev taşınırsa yeni görev de 'Diğer' (DENEME değil).
            if src.work_block_id is not None or getattr(src, "block_detached", False):
                new_task.block_detached = True
            tsvc.mark_task_carried(db, src)
            carried_ids.append(src.id)
            created += 1
    except ReservationError as e:
        db.rollback()
        raise _reservation_to_http(e)
    except HTTPException:
        db.rollback()
        raise
    db.commit()
    return MutationResponse[CarryoverResult](
        data=CarryoverResult(
            created_tasks=created, carried_task_ids=carried_ids,
            target_date=target.isoformat(),
        ),
        invalidate=[
            f"teacher:{user.id}:students:{student.id}:week",
            f"teacher:{user.id}:students:{student.id}:day",
            f"teacher:{user.id}:students:{student.id}:summary",
            f"teacher:{user.id}:students:{student.id}:work-blocks",
            # Devret rezerv YENİDEN kurar → Kaynak Durumu / Müfredat / kalan
            # sayaçları yenilenmeli (saha 2026-09-19: Sıvılar/Gazlar eski kaldı)
            *_capacity_invalidate(user.id, student.id),
        ],
    )


# ---------------------- Görev şablonları (TaskTemplate) ----------------------


def _task_template_invalidate(teacher_id: int) -> list[str]:
    return [f"teacher:{teacher_id}:task-templates"]


def _build_task_template_model(tpl) -> TaskTemplateModel:
    items: list[TaskTemplateItemModel] = []
    total = 0
    for it in tpl.items:
        total += it.planned_count
        items.append(TaskTemplateItemModel(
            book_id=it.book_id,
            section_id=it.book_section_id,
            book_name=(it.book.name if it.book else "—"),
            section_label=(it.section.label if it.section else "—"),
            planned_count=it.planned_count,
        ))
    return TaskTemplateModel(
        id=tpl.id, name=tpl.name, type=tpl.type.value, items=items,
        item_count=len(items), total_planned=total, created_at=tpl.created_at,
    )


def _get_owned_template(db: Session, template_id: int, teacher_id: int):
    from app.models import TaskTemplate, TaskTemplateItem
    tpl = (
        db.query(TaskTemplate)
        .options(
            joinedload(TaskTemplate.items).joinedload(TaskTemplateItem.book),
            joinedload(TaskTemplate.items).joinedload(TaskTemplateItem.section),
        )
        .filter(TaskTemplate.id == template_id, TaskTemplate.teacher_id == teacher_id)
        .first()
    )
    if not tpl:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "not_found", "code": "template_not_found",
                    "message": "Görev şablonu bulunamadı."},
        )
    return tpl


def _validate_template_item(db: Session, teacher_id: int, book_id: int, section_id: int, count: int):
    if count < 1:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "invalid_count",
                    "message": "Test sayısı en az 1 olmalı."},
        )
    book = db.query(Book).filter(Book.id == book_id, Book.teacher_id == teacher_id).first()
    if not book:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "not_found", "code": "book_not_found",
                    "message": "Kitap bulunamadı."},
        )
    _ensure_section_belongs_to_book(db, book_id, section_id)


@router.get("/task-templates", response_model=TaskTemplateListResponse)
def teacher_task_templates_list_v2(
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğretmenin görev şablonları (sık kullanılan görev kalıpları)."""
    from app.models import TaskTemplate, TaskTemplateItem
    tpls = (
        db.query(TaskTemplate)
        .options(
            joinedload(TaskTemplate.items).joinedload(TaskTemplateItem.book),
            joinedload(TaskTemplate.items).joinedload(TaskTemplateItem.section),
        )
        .filter(TaskTemplate.teacher_id == user.id)
        .order_by(TaskTemplate.created_at.desc())
        .all()
    )
    return TaskTemplateListResponse(items=[_build_task_template_model(t) for t in tpls])


@router.post("/task-templates", response_model=MutationResponse[TaskTemplateModel])
def teacher_task_template_create_v2(
    body: TaskTemplateCreateBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Yeni görev şablonu oluştur (formdan: kitap+bölüm+sayı kalemleri)."""
    from app.models import TaskTemplate, TaskTemplateItem
    name = (body.name or "").strip()
    if not name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "name_required", "message": "Ad boş olamaz."},
        )
    if not body.items:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "no_items", "message": "En az bir kalem ekleyin."},
        )
    try:
        ttype = TaskType(body.type)
    except ValueError:
        ttype = TaskType.TEST
    for it in body.items:
        _validate_template_item(db, user.id, it.book_id, it.section_id, it.planned_count)
    tpl = TaskTemplate(teacher_id=user.id, name=name[:160], type=ttype)
    db.add(tpl)
    db.flush()
    for it in body.items:
        db.add(TaskTemplateItem(
            template_id=tpl.id, book_id=it.book_id,
            book_section_id=it.section_id, planned_count=it.planned_count,
        ))
    db.commit()
    tpl = _get_owned_template(db, tpl.id, user.id)
    return MutationResponse[TaskTemplateModel](
        data=_build_task_template_model(tpl), invalidate=_task_template_invalidate(user.id),
    )


@router.post("/task-templates/from-task/{task_id}", response_model=MutationResponse[TaskTemplateModel])
def teacher_task_template_from_task_v2(
    task_id: int,
    body: TaskTemplateFromTaskBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Mevcut bir görevi şablon olarak kaydet (kalemleri kopyalanır)."""
    from app.models import TaskTemplate, TaskTemplateItem
    task = _get_owned_task(db, task_id, user.id)
    if not task.book_items:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "no_items", "message": "Görevde kalem yok."},
        )
    name = (body.name or "").strip() or task.title
    tpl = TaskTemplate(teacher_id=user.id, name=name[:160], type=task.type)
    db.add(tpl)
    db.flush()
    for it in task.book_items:
        db.add(TaskTemplateItem(
            template_id=tpl.id, book_id=it.book_id,
            book_section_id=it.book_section_id, planned_count=it.planned_count,
        ))
    db.commit()
    tpl = _get_owned_template(db, tpl.id, user.id)
    return MutationResponse[TaskTemplateModel](
        data=_build_task_template_model(tpl), invalidate=_task_template_invalidate(user.id),
    )


@router.delete("/task-templates/{template_id}", response_model=MutationResponse[dict])
def teacher_task_template_delete_v2(
    template_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    tpl = _get_owned_template(db, template_id, user.id)
    db.delete(tpl)
    db.commit()
    return MutationResponse[dict](
        data={"deleted": template_id}, invalidate=_task_template_invalidate(user.id),
    )


@router.post(
    "/students/{student_id}/tasks/from-template",
    response_model=MutationResponse[TeacherTask],
)
def teacher_apply_task_template_v2(
    student_id: int,
    body: ApplyTaskTemplateBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Görev şablonunu öğrenciye belirtilen tarihte tek tıkla uygula → görev oluşturur."""
    student = _get_owned_student(db, student_id, user.id)
    assert_active_coaching(db, user)
    tpl = _get_owned_template(db, body.template_id, user.id)
    if not tpl.items:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "no_items",
                    "message": "Şablonda kalem yok (kitap silinmiş olabilir)."},
        )
    # Başlık türet: tek kalem → 'kitap — bölüm: N test', çok kalem → şablon adı
    if len(tpl.items) == 1:
        it0 = tpl.items[0]
        bk = it0.book.name if it0.book else "—"
        sc = it0.section.label if it0.section else "—"
        unit = "deneme" if (it0.book and it0.book.type.value in ("brans_denemesi", "genel_deneme")) else "test"
        title = f"{bk} — {sc}: {it0.planned_count} {unit}"
    else:
        title = tpl.name
    payload = TaskCreateBody(
        date=body.date,
        type=tpl.type.value,
        title=title,
        scheduled_hour=body.scheduled_hour,
        is_draft=body.is_draft,
        notes=None,
        items=[
            TaskItemBody(book_id=it.book_id, section_id=it.book_section_id, planned_count=it.planned_count)
            for it in tpl.items
        ],
    )
    try:
        task = _create_task_with_items(db, student=student, payload=payload)
    except ReservationError as e:
        db.rollback()
        raise _reservation_to_http(e)
    except HTTPException:
        db.rollback()
        raise
    db.commit()
    db.refresh(task)
    return MutationResponse[TeacherTask](
        data=_build_teacher_task(db, task),
        invalidate=_invalidate_for_task(task, user.id),
    )


# ---------------------- PATCH /tasks/{task_id} ----------------------


@router.patch(
    "/tasks/{task_id}",
    response_model=MutationResponse[TeacherTask],
)
def teacher_patch_task_v2(
    task_id: int,
    body: TaskPatchBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Görev meta alanlarını güncelle (title/type/scheduled_hour/order/is_draft/notes).

    Kalem değişiklikleri burada YOK — dedicated endpoint'ler rezerv invariant'ını
    güvence altına alır.
    """
    task = _get_owned_task(db, task_id, user.id)

    if body.title is not None:
        title = body.title.strip()
        if not title:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error": "validation",
                    "code": "invalid_title",
                    "message": "Başlık boş olamaz.",
                },
            )
        task.title = title
    if body.type is not None:
        try:
            task.type = TaskType(body.type)
        except ValueError:
            pass
    if body.scheduled_hour is not None:
        task.scheduled_hour = _validate_scheduled_hour(body.scheduled_hour)
    if body.period is not None:
        # Boş string ("") → period temizle (NULL).
        task.period = _validate_period(body.period if body.period else None)
    if body.date is not None and body.date.strip():
        task.date = _parse_iso_date(body.date)
    if body.order is not None:
        task.order = int(body.order)
    if body.is_draft is not None:
        task.is_draft = bool(body.is_draft)
    if body.notes is not None:
        # Eski kayıt: URL yalnız notes'taysa koç notu düzenlerken link
        # kaybolmasın — önce kolona taşı.
        if not task.link_url:
            task.link_url = extract_url(task.notes)
        task.notes = body.notes.strip() or None
    if body.link_url is not None:
        try:
            task.link_url = normalize_link(body.link_url)
        except ValueError:
            raise _invalid_link_http()

    db.flush()
    db.commit()
    db.refresh(task)
    return MutationResponse[TeacherTask](
        data=_build_teacher_task(db, task),
        invalidate=_invalidate_for_task(task, user.id),
    )


# ---------------------- POST /tasks/{task_id}/spread ----------------------


def _section_kalan(db: Session, student_id: int, section: BookSection) -> int:
    """Bölümde rezerv edilebilir kalan test (test_count − completed − reserved).

    SectionProgress student_book anahtarlıdır — kitap öğrenciye atanmamışsa 0.
    """
    sb = (
        db.query(StudentBook)
        .filter(
            StudentBook.student_id == student_id,
            StudentBook.book_id == section.book_id,
        )
        .first()
    )
    if sb is None:
        return 0
    prog = (
        db.query(SectionProgress)
        .filter(
            SectionProgress.student_book_id == sb.id,
            SectionProgress.book_section_id == section.id,
        )
        .first()
    )
    used = (prog.completed_count + prog.reserved_count) if prog else 0
    return max(0, (section.test_count or 0) - used)


def _spread_alloc_for_day(
    db: Session,
    *,
    student_id: int,
    src_items: list[TaskBookItem],
    continue_sections: bool,
) -> tuple[list[TaskItemBody], int, int]:
    """Bir hedef gün için kalem tahsisi.

    Kaynak görevin kitaplı kalemleri birebir denenır; kapasite yetmezse ve
    continue_sections açıksa AYNI kitabın sıradaki bölümlerinden (order sırası)
    tamamlanır. Döner: (kalemler, istenen_toplam, tahsis_edilen_toplam).
    Kitapsız kalemler (deneme/blok satırı) kapasitesiz — aynen kopyalanır.
    """
    out: list[TaskItemBody] = []
    want_total = 0
    got_total = 0
    for it in src_items:
        want = it.planned_count or 0
        want_total += want
        if it.book_id is None:
            # Kitapsız kalem — rezerv yok, aynen kopyala.
            out.append(TaskItemBody(book_id=None, section_id=None,
                                    label=it.label, planned_count=want,
                                    **item_exam_kw(it)))
            got_total += want
            continue
        section = db.get(BookSection, it.book_section_id)
        if section is None:
            continue
        remaining = want
        take = min(remaining, _section_kalan(db, student_id, section))
        if take > 0:
            out.append(TaskItemBody(book_id=it.book_id, section_id=section.id,
                                    planned_count=take))
            got_total += take
            remaining -= take
        if remaining > 0 and continue_sections:
            nxt_sections = (
                db.query(BookSection)
                .filter(
                    BookSection.book_id == it.book_id,
                    BookSection.order > section.order,
                )
                .order_by(BookSection.order)
                .all()
            )
            for ns in nxt_sections:
                if remaining <= 0:
                    break
                take = min(remaining, _section_kalan(db, student_id, ns))
                if take <= 0:
                    continue
                out.append(TaskItemBody(book_id=it.book_id, section_id=ns.id,
                                        planned_count=take))
                got_total += take
                remaining -= take
    return out, want_total, got_total


@router.post(
    "/tasks/{task_id}/spread",
    response_model=MutationResponse[TaskSpreadResult],
)
def teacher_spread_task_v2(
    task_id: int,
    body: TaskSpreadBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Görevi seçilen günlere çoğalt (rutin görev — 2026-08-12 Hatice önerisi).

    Kopyalar TASLAK iner (yayınlamadan öğrenci görmez). Test görevlerinde
    rezerv gün gün düşer; kaynak biterse kalan günler atlanır + uyarı. Aynı
    günde aynı görev varsa atlanır (mükerrer koruması — tekrar basmak güvenli).
    """
    task = _get_owned_task(db, task_id, user.id)
    student = db.get(User, task.student_id)
    assert_active_coaching(db, user)
    if body.period is not None:
        _validate_period(body.period or None)

    src_items = list(task.book_items or [])
    has_book_items = any(it.book_id is not None for it in src_items)
    today = date.today()

    created: list[str] = []
    partial: list[str] = []
    skipped: list[dict] = []
    exhausted_from: str | None = None

    # Tarihler: sırala + tekilleştir; kaynak günü ve geçmişi atla.
    seen: set[str] = set()
    for ds in sorted(set(body.dates)):
        if ds in seen:
            continue
        seen.add(ds)
        try:
            d = _parse_iso_date(ds)
        except HTTPException:
            skipped.append({"date": ds, "reason": "invalid_date"})
            continue
        if d == task.date:
            continue  # kaynak gün — sessizce atla
        if d < today:
            skipped.append({"date": ds, "reason": "past_date"})
            continue

        # Mükerrer koruması: aynı günde aynı imzalı görev varsa atla.
        day_tasks = (
            db.query(Task)
            .options(joinedload(Task.book_items))
            .filter(Task.student_id == student.id, Task.date == d)
            .all()
        )
        dup = False
        src_primary_section = next(
            (it.book_section_id for it in src_items if it.book_id is not None), None,
        )
        for t2 in day_tasks:
            if has_book_items and src_primary_section is not None:
                if any(bi.book_section_id == src_primary_section for bi in (t2.book_items or [])):
                    dup = True
                    break
            elif t2.title == task.title and t2.type == task.type:
                dup = True
                break
        if dup:
            skipped.append({"date": ds, "reason": "duplicate"})
            continue

        # Kalem tahsisi (rezerv farkındalıklı)
        items, want, got = _spread_alloc_for_day(
            db, student_id=student.id, src_items=src_items,
            continue_sections=body.continue_sections,
        )
        if has_book_items and got <= 0:
            skipped.append({"date": ds, "reason": "source_exhausted"})
            if exhausted_from is None:
                exhausted_from = ds
            continue

        # Başlık: kalemler kaynaktan SAPTIYSA (bölüm bitti → sıradaki bölüm,
        # ya da kısmi tahsis) kaynak başlığını kopyalama — kalemlerden üret.
        # Aksi hâlde "Vektörler: 4 test" yazan görevin içinde Tork ve Denge
        # testleri durur (Taha #84, 2026-09). Birebir aynıysa koçun başlığı
        # (elle yazılmış olabilir) korunur.
        src_sig = [
            (it.book_id, it.book_section_id, it.planned_count or 0)
            for it in src_items if it.book_id is not None
        ]
        new_sig = [
            (it.book_id, it.section_id, it.planned_count)
            for it in items if it.book_id is not None
        ]
        copy_title = task.title
        if has_book_items and new_sig != src_sig:
            copy_title = _compose_items_title(db, items) or task.title

        payload = TaskCreateBody(
            date=ds,
            type=task.type.value,
            title=copy_title,
            period=(body.period or None) if body.period is not None else task.period,
            is_draft=True,
            notes=task.notes,
            link_url=task.link_url,
            items=items,
            work_block_id=task.work_block_id,
            topic_id=task.topic_id,  # etkinliğin müfredat konusu taşınır (2026-10-22)
        )
        try:
            _create_task_with_items(db, student=student, payload=payload)
        except ReservationError as e:
            db.rollback()
            skipped.append({"date": ds, "reason": "reserve_failed"})
            logger.warning("spread rezerv hatası %s: %s", ds, e)
            continue
        db.commit()
        if has_book_items and got < want:
            partial.append(ds)
            if exhausted_from is None:
                exhausted_from = ds
        created.append(ds)

    warning = None
    if exhausted_from is not None:
        warning = (
            f"Kaynak {exhausted_from} tarihinden itibaren yetmedi — "
            "kitapta rezerv edilebilir test kalmadı"
            + ("" if body.continue_sections else " (yalnız seçili bölüm sayıldı)")
            + ". Kaynak Durumu panelinden kalanları görebilirsin."
        )

    return MutationResponse[TaskSpreadResult](
        data=TaskSpreadResult(
            created=created, partial=partial,
            skipped=[TaskSpreadSkip(**s) for s in skipped],
            warning=warning,
        ),
        invalidate=_invalidate_for_task(task, user.id),
    )


# ---------------------- DELETE /tasks/{task_id} ----------------------


@router.delete(
    "/tasks/{task_id}",
    response_model=MutationResponse[dict],
)
def teacher_delete_task_v2(
    task_id: int,
    revert_completed: bool = Query(False),
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Görevi sil — `planned - completed` kadar rezervi iade et.

    `revert_completed=true`: görevde çözüldü işaretli testler de kitap
    sayacından GERİ ALINIR (yanlış konuya/bölüme girilen görev). Varsayılan
    False — silme, öğrencinin çözdüğü testi "çözülmedi" yapmaz.

    Hata 2: bu görev devret listesinden taşınmışsa (carried_from_task_id),
    silinince kaynak görevin carried_at'i temizlenir → kaynak tekrar
    'tamamlanmayanlar' listesine döner (geri-al)."""
    task = _get_owned_task(db, task_id, user.id)
    invalidate = _invalidate_for_task(task, user.id)
    src_id = task.carried_from_task_id
    try:
        if revert_completed:
            # completed → reserved'e döner; ardından release tamamını iade eder.
            svc_uncomplete_task(db, task)
        release_task_items(db, task.student_id, list(task.book_items))
    except ReservationError as e:
        db.rollback()
        raise _reservation_to_http(e)
    if src_id is not None:
        src = db.query(Task).filter(
            Task.id == src_id, Task.student_id == task.student_id,
        ).first()
        if src is not None and src.carried_at is not None:
            src.carried_at = None  # geri-al → listeye döner
    db.delete(task)
    db.commit()
    return MutationResponse[dict](
        data={"deleted": True, "task_id": task_id},
        invalidate=invalidate,
    )


# ---------------------- POST /tasks/{task_id}/items ----------------------


@router.post(
    "/tasks/{task_id}/items",
    response_model=MutationResponse[TeacherTask],
)
def teacher_add_task_item_v2(
    task_id: int,
    body: TaskItemBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Mevcut göreve yeni kalem ekle (rezerv açar)."""
    task = _get_owned_task(db, task_id, user.id)
    _ensure_count_positive(body.planned_count)
    _ensure_section_belongs_to_book(db, body.book_id, body.section_id)
    _ensure_student_book_assigned(db, task.student_id, body.book_id)

    warnings: list[str] = []
    if body.allow_over_capacity:
        kalan, toplam = remaining_for(
            db, student_id=task.student_id,
            book_id=body.book_id, section_id=body.section_id,
        )
        if body.planned_count > kalan:
            warnings.append(
                f"Kayıtlı kapasite {body.planned_count - kalan} test aşıldı "
                f"(bölümde {kalan}/{toplam} boştu) — kalem yine de eklendi."
            )
    try:
        reserve_item(
            db,
            student_id=task.student_id,
            book_id=body.book_id,
            section_id=body.section_id,
            count=body.planned_count,
            allow_over_capacity=body.allow_over_capacity,
        )
    except ReservationError as e:
        db.rollback()
        raise _reservation_to_http(e)

    db.add(TaskBookItem(
        task_id=task.id,
        book_id=body.book_id,
        book_section_id=body.section_id,
        planned_count=body.planned_count,
        completed_count=0,
    ))
    db.flush()
    db.refresh(task)
    # Görev çok kalemli oldu → otomatik başlık artık tüm bölümleri saysın.
    task_titles.refresh_auto_title(task)
    db.commit()
    db.refresh(task)
    return MutationResponse[TeacherTask](
        data=_build_teacher_task(db, task),
        invalidate=_invalidate_for_task(task, user.id),
        warnings=warnings,
    )


# ---------------------- POST /tasks/{task_id}/items/{item_id}/result ----------------------


def _teacher_validate_result_distribution(
    *,
    completed: int,
    correct: int | None,
    wrong: int | None,
    blank: int | None = None,
    is_book_item: bool,
) -> None:
    """D/Y validation — birim duyarlı (öğrenci simetrisi).

    Kitaplı görev: completed = test sayısı; D/Y = soru sayısı (bağımsız) →
    sadece c ≥ 0, w ≥ 0.
    Kitapsız deneme: completed = soru; c + w ≤ completed.
    """
    c = correct if correct is not None else 0
    w = wrong if wrong is not None else 0
    b = blank if blank is not None else 0
    if c < 0 or w < 0 or b < 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation_error",
                "code": "invalid_result_distribution",
                "message": "Doğru, yanlış ve boş sayıları negatif olamaz.",
            },
        )
    if not is_book_item and c + w + b > completed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation_error",
                "code": "invalid_result_distribution",
                "message": (
                    f"Doğru ({c}) + Yanlış ({w}) + Boş ({b}) = {c + w + b}, "
                    f"çözülen ({completed}) sorudan fazla olamaz."
                ),
            },
        )


@router.post(
    "/tasks/{task_id}/items/{item_id}/result",
    response_model=MutationResponse[TeacherTask],
)
def teacher_set_task_item_result_v2(
    task_id: int,
    item_id: int,
    body: TaskItemResultBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Koç bir görev kaleminin çözüldü + D/Y sonucunu düzenler.

    Öğrenci girmediyse veya yanlış girdiyse koç düzeltir. completed > planned →
    klamp (svc tarafında). correct + wrong ≤ completed (validation).

    Tutarlılık: svc_set_item_completion mevcut rezerv/section progress
    mantığını AYNEN uygular; D/Y opsiyonel parametre olarak iletilir.
    """
    task = _get_owned_task(db, task_id, user.id)
    item = next((i for i in task.book_items if i.id == item_id), None)
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "not_found",
                "code": "item_not_found",
                "message": "Görev kalemi bulunamadı.",
            },
        )

    effective_completed = max(0, min(body.completed, item.planned_count))
    _teacher_validate_result_distribution(
        completed=effective_completed,
        correct=body.correct,
        wrong=body.wrong,
        blank=body.blank,
        is_book_item=(item.book_id is not None or item.topic_id is not None
                      or item.exam_kind is not None),
    )

    try:
        svc_set_item_completion(
            db, item, body.completed,
            correct=body.correct, wrong=body.wrong, blank=body.blank,
        )
    except ReservationError as e:
        db.rollback()
        raise _reservation_to_http(e)

    # Görev status'ünü kalem toplamlarına göre yeniden değerlendir
    total_planned = sum(i.planned_count for i in task.book_items)
    total_done = sum(i.completed_count for i in task.book_items)
    if total_done == 0:
        task.status = TaskStatus.PENDING
        task.completed_at = None
    elif total_done >= total_planned:
        task.status = TaskStatus.COMPLETED
        task.completed_at = datetime.now(timezone.utc)
    else:
        task.status = TaskStatus.PARTIAL
        task.completed_at = None

    if task.pool_item_id is not None:  # havuz kap görevi: kalem sayacı hemen (2026-10-14)
        from app.models.pool import PoolItem
        from app.services.pool_mode import sync_item_progress

        item = db.get(PoolItem, task.pool_item_id)
        if item is not None:
            sync_item_progress(db, item)
    db.commit()
    db.refresh(task)
    return MutationResponse[TeacherTask](
        data=_build_teacher_task(db, task),
        invalidate=_invalidate_for_task(task, user.id),
    )


@router.post(
    "/tasks/{task_id}/deneme-results",
    response_model=MutationResponse[TeacherTask],
)
def teacher_set_deneme_results_v2(
    task_id: int,
    body: DenemeResultsBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Koç deneme sonuçlarını girer/düzeltir (seansta öğrenci adına) — öğrenciyle aynı servis (D2)."""
    from app.services.deneme_service import DenemeResultError, DenemeRow, apply_results

    task = _get_owned_task(db, task_id, user.id)
    try:
        apply_results(db, task, [DenemeRow(**r.model_dump()) for r in body.rows])
    except DenemeResultError as e:
        db.rollback()
        raise HTTPException(status_code=422, detail={"error": "validation", "code": e.code, "message": e.message})
    except ReservationError as e:
        db.rollback()
        raise _reservation_to_http(e)
    total_planned = sum(i.planned_count for i in task.book_items)
    total_done = sum(i.completed_count for i in task.book_items)
    if total_done == 0:
        task.status = TaskStatus.PENDING
        task.completed_at = None
    elif total_done >= total_planned:
        task.status = TaskStatus.COMPLETED
        task.completed_at = task.completed_at or datetime.now(timezone.utc)
    else:
        task.status = TaskStatus.PARTIAL
        task.completed_at = None
    if task.pool_item_id is not None:
        from app.models.pool import PoolItem
        from app.services.pool_mode import sync_item_progress

        pi = db.get(PoolItem, task.pool_item_id)
        if pi is not None:
            sync_item_progress(db, pi)
    db.commit()
    db.refresh(task)
    sid = task.student_id
    return MutationResponse[TeacherTask](
        data=_build_teacher_task(db, task),
        # D3: sonuçlu deneme Denemeler'e yazıldı (deneme_bridge)
        invalidate=_invalidate_for_task(task, user.id) + [
            f"teacher:{user.id}:students:{sid}:exams",
            f"teacher:{user.id}:students:{sid}:deneme-pending",
            f"teacher:{user.id}:students:{sid}:deneme-analysis",
            f"teacher:{user.id}:students:{sid}:weekly-progress",
        ],
    )


# ---------------------- PATCH /tasks/{task_id}/items/{item_id} ----------------------


@router.patch(
    "/tasks/{task_id}/items/{item_id}",
    response_model=MutationResponse[TeacherTask],
)
def teacher_patch_task_item_v2(
    task_id: int,
    item_id: int,
    body: TaskItemPatchBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Kalemin planned_count'unu değiştir (delta'ya göre rezerv ekle/iade).

    Tamamlanmış kısma asla dokunulmaz — yeni planned ≥ completed olmalı.
    """
    task = _get_owned_task(db, task_id, user.id)
    item = next((i for i in task.book_items if i.id == item_id), None)
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "not_found",
                "code": "item_not_found",
                "message": "Görev kalemi bulunamadı.",
            },
        )
    _ensure_count_positive(body.planned_count)
    if body.planned_count < item.completed_count:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "planned_below_completed",
                "message": (
                    f"Yeni sayı ({body.planned_count}) tamamlanan ({item.completed_count})'dan küçük olamaz."
                ),
            },
        )
    delta = body.planned_count - item.planned_count
    if delta == 0:
        return MutationResponse[TeacherTask](
            data=_build_teacher_task(db, task),
            invalidate=_invalidate_for_task(task, user.id),
        )

    warnings: list[str] = []
    try:
        if delta > 0:
            if body.allow_over_capacity:
                kalan, toplam = remaining_for(
                    db, student_id=task.student_id,
                    book_id=item.book_id, section_id=item.book_section_id,
                )
                if delta > kalan:
                    warnings.append(
                        f"Kayıtlı kapasite {delta - kalan} test aşıldı "
                        f"(bölümde {kalan}/{toplam} boştu) — sayı yine de artırıldı."
                    )
            reserve_item(
                db,
                student_id=task.student_id,
                book_id=item.book_id,
                section_id=item.book_section_id,
                count=delta,
                allow_over_capacity=body.allow_over_capacity,
            )
        else:
            release_item(
                db,
                student_id=task.student_id,
                book_id=item.book_id,
                section_id=item.book_section_id,
                count=abs(delta),
            )
    except ReservationError as e:
        db.rollback()
        raise _reservation_to_http(e)

    item.planned_count = body.planned_count
    # Otomatik başlık ("Bölüm: N test") sayıyı taşır → tazele; koçun elle
    # yazdığı başlığa dokunulmaz (task_titles.refresh_auto_title).
    db.flush()
    task_titles.refresh_auto_title(task)
    db.commit()
    db.refresh(task)
    return MutationResponse[TeacherTask](
        data=_build_teacher_task(db, task),
        invalidate=_invalidate_for_task(task, user.id),
        warnings=warnings,
    )


# ---------------------- PATCH /tasks/{task_id}/single-item ----------------------


@router.patch(
    "/tasks/{task_id}/single-item",
    response_model=MutationResponse[TeacherTask],
)
def teacher_patch_task_single_item_v2(
    task_id: int,
    body: TaskSingleItemEditBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Tek kalemli görev için atomik düzenleme (Jinja `task_edit.html` parite).

    - Kalem sayısı ≠ 1 ise 422 `multi_item_task` (kalem ekle/sil için ayrı endpoint).
    - Kaynak (book/section) değişti AMA `completed_count > 0` ise 422
      `source_change_with_completed` (öğretmen önce çözülenleri sıfırlamalı).
    - `planned_count < item.completed_count` ise 422 `planned_below_completed`.
    - Aksi halde: eski kaynaktan `planned - completed` rezervi iade et, yeni
      kaynaktan gereken miktarı reserve_item ile aç, başlığı yeniden üret.
    """
    task = _get_owned_task(db, task_id, user.id)
    if len(task.book_items) != 1:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "multi_item_task",
                "message": (
                    "Bu endpoint tek kalemli görevler içindir. "
                    "Çok kalemli görevlerde POST /items + DELETE /items kullanın."
                ),
            },
        )
    item = task.book_items[0]

    new_date = _parse_iso_date(body.date)
    new_sched = _validate_scheduled_hour(body.scheduled_hour)
    try:
        new_type = TaskType(body.type)
    except ValueError:
        new_type = task.type

    # KAYNAKSIZ hedef (2026-10-22): konu + birim + kitap notu + sayfa aralığı.
    if body.book_id is None:
        return _patch_single_item_sourceless(db, user, task, item, body, new_date, new_sched, new_type)

    if body.section_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "section_required", "message": "Ünite seçin."},
        )
    if item.book_id is None and item.completed_count > 0:
        # kaynaksız → kitaplı: çözülenler hangi bölüme yazılacağı belirsiz → güvenli ret
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "source_change_with_completed",
                    "message": f"Bu görevde {item.completed_count} çözüldü işaretlenmiş; kaynaksız görev "
                               "kitaba çevrilemez. Yeni görev oluşturup eskisini silebilirsin."},
        )

    _ensure_count_positive(body.planned_count)
    _ensure_section_belongs_to_book(db, body.book_id, body.section_id)
    _ensure_student_book_assigned(db, task.student_id, body.book_id)

    source_changed = (
        body.book_id != item.book_id or body.section_id != item.book_section_id
    )
    move_completed = bool(
        body.move_completed and source_changed and item.completed_count > 0
    )
    if source_changed and item.completed_count > 0 and not move_completed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "source_change_with_completed",
                "message": (
                    f"Bu görevde {item.completed_count} test tamamlanmış; "
                    "kaynak değiştirilemez. Yeni görev oluşturup eskisini silebilirsiniz."
                ),
            },
        )
    # Koç çözüleni AZALTIYORSA önce onu uygula (eski planlananla; kitap sayacı
    # çözülen→rezerv döner), sonra sayı/rezerv dengelemesi azalmış değerle yürür.
    if (body.completed_count is not None and not source_changed
            and body.completed_count < item.completed_count):
        try:
            svc_set_item_completion(db, item, int(body.completed_count))
        except ReservationError as e:
            db.rollback()
            raise _reservation_to_http(e)
    if body.planned_count < item.completed_count and not move_completed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "planned_below_completed",
                "message": (
                    f"Yeni sayı ({body.planned_count}) tamamlanmış miktardan "
                    f"({item.completed_count}) küçük olamaz."
                ),
            },
        )

    # Rezerv dengeleme (Jinja edit_task.py:560-586 parite)
    single_warnings: list[str] = []
    try:
        # Released (reconcile ile serbest bırakılmış) kalemin bekleyeni sayaçta
        # DEĞİL → tekrar iade etme (çift-iade başka görevlerin rezervini düşürür).
        was_released = item.reservation_released_at is not None
        old_pending = item.planned_count - item.completed_count
        if old_pending > 0 and not was_released and item.book_id is not None:
            release_item(
                db,
                student_id=task.student_id,
                book_id=item.book_id,
                section_id=item.book_section_id,
                count=old_pending,
            )
        moved_completed = 0
        if move_completed:
            # Çözülenleri eski bölümden yeni bölüme taşı. Eski bölümde yalnız
            # görev kaynaklı kısım düşer (elle girilen bağımsız çalışma korunur).
            old_done = int(item.completed_count)
            old_sp, _ = _get_progress(
                db, task.student_id, item.book_id, item.book_section_id
            )
            reducible = max(0, int(old_sp.completed_count) - int(old_sp.manual_count or 0))
            old_sp.completed_count = int(old_sp.completed_count) - min(old_done, reducible)
            moved_completed = min(old_done, body.planned_count)
            new_sp, new_sec = _get_progress(
                db, task.student_id, body.book_id, body.section_id
            )
            free = int(new_sec.test_count or 0) - int(new_sp.reserved_count) - int(new_sp.completed_count)
            if moved_completed > free:
                if not body.allow_over_capacity:
                    raise ReservationError(
                        f"Yeni bölümde yalnız {max(0, free)} test boş; "
                        f"{moved_completed} çözülmüş test taşınamaz."
                    )
                single_warnings.append(
                    f"Kayıtlı kapasite {moved_completed - max(0, free)} test aşıldı — "
                    "çözülenler yine de taşındı."
                )
            new_sp.completed_count = int(new_sp.completed_count) + moved_completed
        new_pending = body.planned_count - (
            item.completed_count if not source_changed
            else moved_completed
        )
        if new_pending > 0:
            if body.allow_over_capacity:
                kalan, toplam = remaining_for(
                    db, student_id=task.student_id,
                    book_id=body.book_id, section_id=body.section_id,
                )
                if new_pending > kalan:
                    single_warnings.append(
                        f"Kayıtlı kapasite {new_pending - kalan} test aşıldı "
                        f"(bölümde {kalan}/{toplam} boştu) — görev yine de kaydedildi."
                    )
            reserve_item(
                db,
                student_id=task.student_id,
                book_id=body.book_id,
                section_id=body.section_id,
                count=new_pending,
                allow_over_capacity=body.allow_over_capacity,
            )
            # Koç düzenledi → kalem yeniden canlı rezerv tutuyor; released
            # işaretini kaldır ki silme/reconcile yeniden doğru çalışsın.
            item.reservation_released_at = None
    except ReservationError as e:
        db.rollback()
        raise _reservation_to_http(e)

    # Item'ı güncelle
    item.book_id = body.book_id
    item.book_section_id = body.section_id
    item.planned_count = body.planned_count
    # kitaplı kalemde kaynaksız alanları temizle (kaynaksız → kitaplı geçiş)
    if item.topic_id is not None:
        item.label = None
    item.topic_id = None
    item.unit = None
    item.page_from = None
    item.page_to = None
    if source_changed:
        if move_completed:
            item.completed_count = moved_completed
        else:
            item.completed_count = 0  # kaynak değişti → eski tamamlama anlamsız

    # Task meta güncelle
    task.date = new_date
    task.type = new_type
    task.scheduled_hour = new_sched
    task.period = body.period if body.period in ("morning", "noon", "evening") else None
    task.notes = (body.notes or "").strip() or None
    # Bağlantı yalnız açıkça gönderildiyse değişir (None = koru; eski sürüm
    # her düzenlemede sessizce siliyordu).
    if body.link_url is not None:
        try:
            task.link_url = normalize_link(body.link_url)
        except ValueError:
            raise _invalid_link_http()

    # Başlığı otomatik üret (oluşturma ile paylaşılan helper — book.type'a göre
    # "test" / "deneme")
    new_book = db.query(Book).filter(Book.id == body.book_id).first()
    new_section = db.query(BookSection).filter(BookSection.id == body.section_id).first()
    if new_book and new_section:
        task.title = _compose_single_item_title(new_book, new_section, body.planned_count)

    _apply_coach_completed(db, task, item, body, source_changed=source_changed)

    db.commit()
    db.refresh(task)
    return MutationResponse[TeacherTask](
        data=_build_teacher_task(db, task),
        invalidate=_invalidate_for_task(task, user.id),
        warnings=single_warnings,
    )


def _apply_coach_completed(db, task, item, body, *, source_changed: bool = False) -> None:
    """Düzenleme penceresinden gelen 'çözülen' sayısını uygula + görev durumunu yenile.

    Kitaplı kalemde kitap sayacı `set_item_completion` ile dengelenir. Sayfa biriminde
    D/Y/B anlamsız; diğerlerinde mevcut D/Y/B korunur (çözülen 0'a inerse silinir).
    """
    if body.completed_count is not None and not source_changed:
        target = min(int(body.completed_count), int(item.planned_count))
        if target != int(item.completed_count or 0):
            try:
                svc_set_item_completion(db, item, target)
            except ReservationError as e:
                db.rollback()
                raise _reservation_to_http(e)
    done = int(item.completed_count or 0)
    if done >= item.planned_count and item.planned_count > 0:
        if task.status != TaskStatus.COMPLETED or task.completed_at is None:
            task.completed_at = task.completed_at or datetime.now(timezone.utc)
        task.status = TaskStatus.COMPLETED
    elif done > 0:
        task.status = TaskStatus.PARTIAL
    else:
        task.status = TaskStatus.PENDING
        task.completed_at = None


def _patch_single_item_sourceless(db, user, task, item, body, new_date, new_sched, new_type):
    """Tek kalemli görevi KAYNAKSIZ kaleme düzenle (2026-10-22).

    · kaynaksız → kaynaksız: konu / birim / kitap notu / sayfa aralığı / sayı serbest (rezerv yok).
    · kitaplı → kaynaksız: eski bölümün bekleyen rezervi iade edilir; çözülen varsa 422
      (kitap sayacındaki çözülenin nereye gideceği belirsiz).
    Sayı çözülenin altına inemez. Başlık yeniden üretilir.
    """
    if body.topic_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "topic_required",
                    "message": "Kaynaksız görevde müfredat konusu seçin."},
        )
    student = db.get(User, task.student_id)
    _ensure_topic_accessible(db, body.topic_id, student)
    if item.book_id is not None and item.completed_count > 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "source_change_with_completed",
                    "message": f"Bu görevde {item.completed_count} test kitaptan çözülmüş; kaynaksıza "
                               "çevrilemez. Yeni görev oluşturup eskisini silebilirsin."},
        )
    _normalize_item_unit(body)  # sayfada adet aralıktan; ters aralık 422
    _ensure_count_positive(body.planned_count)
    if (body.completed_count is not None and item.book_id is None
            and body.completed_count < item.completed_count):
        item.completed_count = int(body.completed_count)  # kaynaksız: sayaç yok
    if body.planned_count < item.completed_count:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "planned_below_completed",
                    "message": f"Yeni sayı ({body.planned_count}) çözülen miktardan "
                               f"({item.completed_count}) küçük olamaz."},
        )
    if item.book_id is not None:
        old_pending = item.planned_count - item.completed_count
        if old_pending > 0 and item.reservation_released_at is None:
            try:
                release_item(db, student_id=task.student_id, book_id=item.book_id,
                             section_id=item.book_section_id, count=old_pending)
            except ReservationError as e:
                db.rollback()
                raise _reservation_to_http(e)
    from app.models import Topic as _Topic

    topic = db.get(_Topic, body.topic_id)
    note = (body.label or "").strip()
    item.book_id = None
    item.book_section_id = None
    item.topic_id = body.topic_id
    item.label = note or (topic.name if topic else "Konu çalışması")
    item.planned_count = body.planned_count
    item.reservation_released_at = None
    uf = _unit_fields(body)
    item.unit = uf.get("unit")
    item.page_from = uf.get("page_from")
    item.page_to = uf.get("page_to")
    if item.unit == "sayfa":
        # sayfa biriminde soru sonucu anlamsız
        item.correct_count = item.wrong_count = item.blank_count = None

    task.date = new_date
    task.type = new_type
    task.scheduled_hour = new_sched
    task.period = body.period if body.period in ("morning", "noon", "evening") else None
    task.notes = (body.notes or "").strip() or None
    if body.link_url is not None:
        try:
            task.link_url = normalize_link(body.link_url)
        except ValueError:
            raise _invalid_link_http()
    task.title = sourceless_title(topic.name if topic else item.label, item)
    _apply_coach_completed(db, task, item, body)
    db.commit()
    db.refresh(task)
    return MutationResponse[TeacherTask](
        data=_build_teacher_task(db, task),
        invalidate=_invalidate_for_task(task, user.id),
    )


# ---------------------- POST /students/{id}/bulk-tasks ----------------------


MAX_BULK_TASKS = 20


@router.post(
    "/students/{student_id}/bulk-tasks",
    response_model=MutationResponse[BulkResult],
)
def teacher_bulk_tasks_v2(
    student_id: int,
    body: BulkTasksBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Atomik bulk task oluşturma — "Haftaya yay" akışı.

    Sözleşme:
      - Max MAX_BULK_TASKS görev (default 20)
      - Tek bir hata (kapasite, geçersiz section, vb.) tüm batch'i geri çevirir
      - SAVEPOINT (db.begin_nested) — outer transaction rollback ile sağlama
    """
    student = _get_owned_student(db, student_id, user.id)
    assert_active_coaching(db, user)
    if not body.tasks:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "no_tasks",
                "message": "En az bir görev gönderin.",
            },
        )
    if len(body.tasks) > MAX_BULK_TASKS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "too_many_tasks",
                "message": f"Tek seferde en fazla {MAX_BULK_TASKS} görev gönderebilirsiniz.",
            },
        )

    created_ids: list[int] = []
    # Atomik: tek bir savepoint, ilk hata → rollback, hiçbir görev kalmaz.
    sp = db.begin_nested()
    try:
        for payload in body.tasks:
            t = _create_task_with_items(db, student=student, payload=payload)
            created_ids.append(t.id)
        sp.commit()
    except ReservationError as e:
        sp.rollback()
        raise _reservation_to_http(e)
    except HTTPException:
        sp.rollback()
        raise
    except Exception:
        sp.rollback()
        raise

    db.commit()
    invalidate = [
        f"teacher:{user.id}:students:{student.id}:day",
        f"teacher:{user.id}:students:{student.id}:week",
        f"teacher:{user.id}:students:{student.id}:summary",
        f"teacher:{user.id}:dashboard",
        f"student:{student.id}:day",
        f"student:{student.id}:sidebar",
    ]
    return MutationResponse[BulkResult](
        data=BulkResult(created_count=len(created_ids), task_ids=created_ids),
        invalidate=invalidate,
    )


# =============================================================================
# Paket 3 — Talep Yanıtlama (öğretmen perspektifi)
# =============================================================================


_REQ_TYPE_VALUES = {"change", "replace", "remove", "question", "add"}
_REQ_STATUS_VALUES = {"pending", "approved", "rejected", "withdrawn", "resolved"}


def _get_owned_request(
    db: Session, request_id: int, teacher_id: int,
) -> TaskRequest:
    """Talep öğretmene aitse yükle, değilse 404 (varlık sızdırılmaz)."""
    req = (
        db.query(TaskRequest)
        .options(
            joinedload(TaskRequest.student),
            joinedload(TaskRequest.task).joinedload(Task.book_items)
                .joinedload(TaskBookItem.book),
            joinedload(TaskRequest.task).joinedload(Task.book_items)
                .joinedload(TaskBookItem.section).joinedload(BookSection.topic),
            joinedload(TaskRequest.proposed_book),
            joinedload(TaskRequest.proposed_section),
        )
        .filter(
            TaskRequest.id == request_id,
            TaskRequest.teacher_id == teacher_id,
        )
        .first()
    )
    if not req:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "not_found",
                "code": "request_not_found",
                "message": "Talep bulunamadı.",
            },
        )
    return req


def _request_no_effect(req: TaskRequest) -> bool:
    """Bekleyen CHANGE talebinde önerilen sayı mevcut sayıyla aynı mı?

    Öğrenci konu değişikliğini "sayı değiştir" mesajına yazınca koç onaylasa
    da program değişmiyordu (Zeynep #164, 2026-10-06/07). Koç onaylamadan önce
    uyarılsın.
    """
    if req.type != RequestType.CHANGE or req.status != RequestStatus.PENDING:
        return False
    task = req.task
    if task is None or req.proposed_count is None or len(task.book_items) != 1:
        return False
    return int(task.book_items[0].planned_count) == int(req.proposed_count)


def _build_request_list_item(req: TaskRequest) -> TeacherRequestListItem:
    return TeacherRequestListItem(
        no_effect=_request_no_effect(req),
        id=req.id,
        student_id=req.student_id,
        student_name=req.student.full_name if req.student else "—",
        type=req.type.value,
        status=req.status.value,
        task_id=req.task_id,
        # Task silindiyse (REMOVE onaylanmış) snapshot'tan göster — audit izi
        task_title=(req.task_title_snapshot
                    or (req.task.title if req.task else None)),
        task_date=(
            req.task_date_snapshot.isoformat() if req.task_date_snapshot
            else (req.task.date.isoformat() if req.task else None)
        ),
        message=req.message,
        proposed_count=req.proposed_count,
        proposed_date=req.proposed_date.isoformat() if req.proposed_date else None,
        teacher_response=req.teacher_response,
        created_at=req.created_at,
        responded_at=req.responded_at,
    )


def _build_request_detail(db: Session, req: TaskRequest) -> TeacherRequestDetail:
    """Diff için görevin TALEP ANINDAKİ hâlini döndür.

    2026-09-05 saha hatası: REPLACE/CHANGE onayı görevi yerinde değiştirdiği
    için canlı görevden okunan "Mevcut görev" bloğu önerilenle AYNI görünüyordu
    → koç neyi onayladığını göremiyordu. Yanıtlanmış talepte artık yanıt anında
    dondurulan snapshot gösterilir; snapshot yoksa (eski kayıtlar) canlı göreve
    düşülür — geriye uyum korunur.
    """
    import json as _json

    current_items: list[TeacherTaskItem] = []
    snapshot_used = False
    if req.task_items_snapshot:
        try:
            rows = _json.loads(req.task_items_snapshot) or []
        except (ValueError, TypeError):
            rows = []
        for r in rows:
            label = r.get("book_name") or "—"
            if r.get("section_label"):
                label = f"{label} · {r['section_label']}"
            # Dondurulmuş kalem: canlı kapasite alanları anlamsız (o an geçerliydi),
            # 0 bırakılır — UI "talep anındaki hâli" etiketiyle gösterir.
            current_items.append(TeacherTaskItem(
                id=0,
                book_id=None,
                book_name=label,
                book_type=("brans_denemesi" if r.get("unit") == "deneme" else None),
                subject_id=None,
                subject_name=None,
                section_id=None,
                section_label=r.get("section_label"),
                topic_name=None,
                planned_count=int(r.get("planned_count") or 0),
                completed_count=int(r.get("completed_count") or 0),
                section_total_tests=0,
                section_reserved_count=0,
                section_completed_count=0,
                section_remaining=0,
            ))
        snapshot_used = bool(current_items)
    if not snapshot_used and req.task and req.task.book_items:
        section_ids = [it.book_section_id for it in req.task.book_items]
        sp_map = _section_progress_map(db, req.task.student_id, section_ids)
        current_items = [
            _build_teacher_task_item(it, sp_map) for it in req.task.book_items
        ]
    return TeacherRequestDetail(
        no_effect=_request_no_effect(req),
        id=req.id,
        student_id=req.student_id,
        student_name=req.student.full_name if req.student else "—",
        student_email=req.student.email if req.student else "",
        type=req.type.value,
        status=req.status.value,
        task_id=req.task_id,
        # Task silindiyse (REMOVE onaylanmış) snapshot'tan göster — audit izi
        task_title=(req.task_title_snapshot
                    or (req.task.title if req.task else None)),
        task_date=(
            req.task_date_snapshot.isoformat() if req.task_date_snapshot
            else (req.task.date.isoformat() if req.task else None)
        ),
        message=req.message,
        teacher_response=req.teacher_response,
        proposed_book_id=req.proposed_book_id,
        proposed_book_name=req.proposed_book.name if req.proposed_book else None,
        proposed_section_id=req.proposed_section_id,
        proposed_section_label=req.proposed_section.label if req.proposed_section else None,
        proposed_count=req.proposed_count,
        proposed_date=req.proposed_date.isoformat() if req.proposed_date else None,
        current_items=current_items,
        current_is_snapshot=snapshot_used,
        created_at=req.created_at,
        updated_at=req.updated_at,
        responded_at=req.responded_at,
    )


def _invalidate_for_request(
    req: TaskRequest, teacher_id: int, *, affected_date: date | None = None,
) -> list[str]:
    """Talep mutasyonu invalidate listesi — öğretmen+öğrenci her iki perspektif.

    affected_date: approve sonrası etkilenen task'ın tarihi (eski/yeni). Verildiyse
    o günün view'ı da invalidate edilir.
    """
    sid = req.student_id
    keys = [
        # Öğretmen
        f"teacher:{teacher_id}:requests",
        f"teacher:{teacher_id}:requests:{req.id}",
        f"teacher:{teacher_id}:badges",
        f"teacher:{teacher_id}:dashboard",
        f"teacher:{teacher_id}:students:{sid}:summary",
        # Öğrenci tarafı (talep eden)
        f"student:{sid}:requests",
        f"badges:student:{sid}:pending",
    ]
    # Mevcut göreve referans varsa o günün viewları da bayatlar
    if req.task and req.task.date:
        d = req.task.date.isoformat()
        keys.append(f"teacher:{teacher_id}:students:{sid}:day:{d}")
        keys.append(f"teacher:{teacher_id}:students:{sid}:week")
        keys.append(f"student:{sid}:day:{d}")
        keys.append(f"student:{sid}:summary:{d}")
    # Talep önerilen yeni tarih veya approve sonrası başka bir tarih etkiliyorsa
    if req.proposed_date:
        d = req.proposed_date.isoformat()
        keys.append(f"teacher:{teacher_id}:students:{sid}:day:{d}")
        keys.append(f"student:{sid}:day:{d}")
    if affected_date is not None:
        d = affected_date.isoformat()
        if f"teacher:{teacher_id}:students:{sid}:day:{d}" not in keys:
            keys.append(f"teacher:{teacher_id}:students:{sid}:day:{d}")
            keys.append(f"student:{sid}:day:{d}")
    return keys


def _request_error_to_http(e: RequestError) -> HTTPException:
    """RequestError → 422 (öğretmen perspektifi). Mesaj kullanıcıya gösterilir."""
    msg = str(e)
    code = "request_invalid"
    upper = msg.upper()
    if "KAPASITE" in upper or "KAPASİTE" in upper or "REZERV" in upper:
        code = "RESERVE_OVER_CAPACITY"
    elif "BEKLEYEN TALEPLER" in upper or "ZATEN" in upper:
        code = "request_state_invalid"
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail={
            "error": "validation",
            "code": code,
            "message": msg,
        },
    )


# ---------------------- GET /requests (liste) ----------------------


@router.get("/requests", response_model=TeacherRequestListResponse)
def teacher_list_requests_v2(
    status_filter: str | None = Query(None, alias="status"),
    type_filter: str | None = Query(None, alias="type"),
    student_id: int | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğretmenin tüm öğrencilerinin talepleri.

    Filtreler:
      - status: pending (default) / approved / rejected / withdrawn / resolved / all
      - type:   change / replace / remove / question / add / all
      - student_id: belirli bir öğrencinin taleplerini izole et
    Sıralama: created_at desc.
    """
    q = (
        db.query(TaskRequest)
        .options(
            joinedload(TaskRequest.student),
            joinedload(TaskRequest.task),
        )
        .filter(TaskRequest.teacher_id == user.id)
    )

    # Status — default pending; "all" tümü
    if status_filter is None or status_filter == "":
        q = q.filter(TaskRequest.status == RequestStatus.PENDING)
    elif status_filter == "all":
        pass
    elif status_filter in _REQ_STATUS_VALUES:
        try:
            st = RequestStatus(status_filter)
            q = q.filter(TaskRequest.status == st)
        except ValueError:
            pass

    # Type
    if type_filter and type_filter != "all":
        if type_filter in _REQ_TYPE_VALUES:
            try:
                tp = RequestType(type_filter)
                q = q.filter(TaskRequest.type == tp)
            except ValueError:
                pass

    # Belirli öğrenci — sahiplik kontrolü: cross-tenant id verilirse boş döner
    if student_id is not None:
        q = q.filter(TaskRequest.student_id == student_id)

    total = q.count()
    rows = (
        q.order_by(TaskRequest.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    items = [_build_request_list_item(r) for r in rows]
    pending = pending_count_for_teacher(db, user.id)
    open_q = open_question_count_for_teacher(db, user.id)
    end = page * page_size
    return TeacherRequestListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        has_next=end < total,
        pending_count=pending,
        open_question_count=open_q,
    )


# ---------------------- GET /requests/{id} (detay) ----------------------


@router.get(
    "/requests/{request_id}",
    response_model=TeacherRequestDetail,
)
def teacher_request_detail_v2(
    request_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Talep tam detay — mevcut görev kalemleri ile birlikte diff için."""
    req = _get_owned_request(db, request_id, user.id)
    return _build_request_detail(db, req)


# ---------------------- POST /requests/{id}/approve ----------------------


@router.post(
    "/requests/{request_id}/approve",
    response_model=MutationResponse[TeacherRequestDetail],
)
def teacher_approve_request_v2(
    request_id: int,
    body: RequestApproveBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Talebi onayla — request_service.approve_request mevcut uygulamayı yürütür.

    Defansif kapsül: tüm uygulama bir SAVEPOINT içinde; kapasite ihlali (R-024)
    veya başka RequestError olursa rollback yapılır ve talep PENDING kalır.
    """
    req = _get_owned_request(db, request_id, user.id)
    if req.status != RequestStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "conflict",
                "code": "already_answered",
                "message": "Bu talep zaten yanıtlanmış.",
            },
        )

    affected_date: date | None = None
    sp = db.begin_nested()
    try:
        # notify=False: bildirim COMMIT SONRASI gönderilir — comm_log yazımı
        # açık transaction içinde kalırsa SQLite tek-yazar kilidine takılır ve
        # istek gereksiz uzar (2026-09-05).
        affected_task = svc_approve_request(
            db, teacher=user, req=req, response=body.response, notify=False,
        )
        if affected_task is not None:
            affected_date = affected_task.date
        sp.commit()
    except RequestError as e:
        sp.rollback()
        raise _request_error_to_http(e)
    except HTTPException:
        sp.rollback()
        raise
    except Exception:
        sp.rollback()
        raise
    db.commit()
    db.refresh(req)
    svc_notify_request_resolved(db, req, "approved")
    return MutationResponse[TeacherRequestDetail](
        data=_build_request_detail(db, req),
        invalidate=_invalidate_for_request(req, user.id, affected_date=affected_date),
    )


# ---------------------- POST /requests/{id}/reject ----------------------


@router.post(
    "/requests/{request_id}/reject",
    response_model=MutationResponse[TeacherRequestDetail],
)
def teacher_reject_request_v2(
    request_id: int,
    body: RequestRejectBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Talebi reddet — `reason` zorunlu (boş ≠ valid), veri değiştirmez."""
    reason = (body.reason or "").strip()
    if not reason:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "reason_required",
                "message": "Red gerekçesi boş olamaz.",
            },
        )
    req = _get_owned_request(db, request_id, user.id)
    if req.status != RequestStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "conflict",
                "code": "already_answered",
                "message": "Bu talep zaten yanıtlanmış.",
            },
        )
    try:
        svc_reject_request(
            db, teacher=user, req=req, response=reason, notify=False,
        )
        db.commit()
    except RequestError as e:
        db.rollback()
        raise _request_error_to_http(e)
    db.refresh(req)
    svc_notify_request_resolved(db, req, "rejected")
    return MutationResponse[TeacherRequestDetail](
        data=_build_request_detail(db, req),
        invalidate=_invalidate_for_request(req, user.id),
    )


# ---------------------- POST /requests/{id}/respond ----------------------


@router.post(
    "/requests/{request_id}/respond",
    response_model=MutationResponse[TeacherRequestDetail],
)
def teacher_respond_request_v2(
    request_id: int,
    body: RequestRespondBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """QUESTION tipindeki talebe cevap yaz — status RESOLVED'a geçer."""
    response_text = (body.response or "").strip()
    if not response_text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "response_required",
                "message": "Cevap boş olamaz.",
            },
        )
    req = _get_owned_request(db, request_id, user.id)
    if req.type != RequestType.QUESTION:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "respond_only_for_question",
                "message": "Sadece soru tipindeki talepler için cevap yazılır.",
            },
        )
    if req.status != RequestStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "conflict",
                "code": "already_answered",
                "message": "Bu talep zaten yanıtlanmış.",
            },
        )
    try:
        svc_respond_question(
            db, teacher=user, req=req, response=response_text, notify=False,
        )
        db.commit()
    except RequestError as e:
        db.rollback()
        raise _request_error_to_http(e)
    db.refresh(req)
    svc_notify_request_resolved(db, req, "answered")
    return MutationResponse[TeacherRequestDetail](
        data=_build_request_detail(db, req),
        invalidate=_invalidate_for_request(req, user.id),
    )


# ---------------------- POST /requests/{id}/acknowledge ----------------------


@router.post(
    "/requests/{request_id}/acknowledge",
    response_model=MutationResponse[TeacherRequestDetail],
)
def teacher_acknowledge_request_v2(
    request_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Soru/not mesajını cevap yazmadan "Gördüm" ile kapat (RESOLVED)."""
    req = _get_owned_request(db, request_id, user.id)
    if req.type != RequestType.QUESTION:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "acknowledge_only_for_question",
                    "message": "Yalnız soru/not mesajları 'Gördüm' ile kapatılır."},
        )
    if req.status != RequestStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error": "conflict", "code": "already_answered",
                    "message": "Bu mesaj zaten kapatılmış."},
        )
    try:
        svc_acknowledge_question(db, teacher=user, req=req)
        db.commit()
    except RequestError as e:
        db.rollback()
        raise _request_error_to_http(e)
    db.refresh(req)
    svc_notify_question_seen(db, req)
    return MutationResponse[TeacherRequestDetail](
        data=_build_request_detail(db, req),
        invalidate=_invalidate_for_request(req, user.id),
    )


# =============================================================================
# Paket 4 — Students CRUD (öğrenci yönetimi)
# =============================================================================


_PARENT_RELATION_VALUES = {"anne", "baba", "vasi", "diger"}


def _gen_temp_password(n: int = 10) -> str:
    alphabet = _string_mod.ascii_letters + _string_mod.digits
    return "".join(secrets.choice(alphabet) for _ in range(n))


def _parse_track(v: str | None) -> Track | None:
    if not v:
        return None
    try:
        return Track(v)
    except ValueError:
        return None


def _parse_graduate_mode(v: str | None) -> GraduateMode | None:
    if not v:
        return None
    try:
        return GraduateMode(v)
    except ValueError:
        return None


def _validation_error(code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail={"error": "validation", "code": code, "message": message},
    )


def _check_student_creation_quota(
    db: Session, teacher: User,
) -> None:
    """Plan kotası kontrolü — kurumlu öğretmen için institution quota, solo
    öğretmen için plan-bazlı solo quota. Aşımda HTTPException 422 fırlatılır.
    """
    # Ödeme duvarı: deneme bitip limit aşılmış / abonelik past_due ise yeni
    # öğrenci eklemek de aktif koçluk sayılır → 403 (program/görev ile tutarlı).
    assert_active_coaching(db, teacher)
    # Kurumsal
    if teacher.institution_id is not None and teacher.institution is not None:
        from app.services.quotas import (
            QuotaExceeded,
            check_quota_for_create,
        )
        try:
            check_quota_for_create(
                db, institution=teacher.institution, quota_key="students",
            )
        except QuotaExceeded as e:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error": "validation",
                    "code": "plan_quota_exceeded",
                    "message": e.message,
                    "details": {
                        "limit": e.limit,
                        "current": e.current,
                        "scope": "institution",
                    },
                },
            )
        return

    # Solo
    if teacher.institution_id is None and teacher.role == UserRole.TEACHER:
        # Ücretsiz paket kişi başına bir hesap (free_tier_guard): aynı kişinin
        # başka bir ücretsiz hesabında öğrenci varsa burada öğrenci eklenemez.
        from app.services.free_tier_guard import (
            FreeSeatTaken, check_free_seat, free_seat_error_detail,
        )
        try:
            check_free_seat(db, teacher)
        except FreeSeatTaken as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=free_seat_error_detail(exc),
            )
        from app.services.plans import check_solo_student_quota
        result = check_solo_student_quota(db, teacher=teacher, extra_count=1)
        if not result.ok:
            # BAĞLAMSAL YÜKSELTME ANI (Faz 2C): Reforge bulgusu — jenerik
            # "yükselt" yerine ÖZELLİK ADI + PLAN FİYATI + TEK TIK %28 fazla
            # çevirir. 422 detayı, sihirbaz-tarzı gerekçeli teklif diyaloğunu
            # besleyecek öneri yükünü taşır.
            from app.services.credits import PLAN_ALLOCATIONS
            from app.services.pricing import solo_tier_for_students
            rec = solo_tier_for_students((result.current or 0) + 1)
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error": "validation",
                    "code": "plan_quota_exceeded",
                    "message": (
                        f"{result.plan_label} planında en fazla {result.limit} aktif "
                        "öğrenci bulundurabilirsiniz."
                    ),
                    "details": {
                        "limit": result.limit,
                        "current": result.current,
                        "scope": "solo",
                        "upgrade_target": result.upgrade_target_code,
                        "current_plan_label": result.plan_label,
                        "recommended_plan": rec["code"],
                        "recommended_label": rec["label"],
                        "recommended_monthly": int(rec["monthly"]),
                        "recommended_students": rec["max_students"],  # None = sınırsız
                        "recommended_credits": int(
                            PLAN_ALLOCATIONS.get(rec["code"], 0)),
                    },
                },
            )


def _invalidate_for_students(teacher_id: int, student_id: int | None = None) -> list[str]:
    keys = [
        f"teacher:{teacher_id}:students",
        f"teacher:{teacher_id}:dashboard",
        f"teacher:{teacher_id}:badges",
        f"teacher:{teacher_id}:me",
    ]
    if student_id is not None:
        keys.append(f"teacher:{teacher_id}:students:{student_id}")
        keys.append(f"teacher:{teacher_id}:students:{student_id}:summary")
        keys.append(f"teacher:{teacher_id}:students:{student_id}:books")
        keys.append(f"teacher:{teacher_id}:students:{student_id}:parents")
    return keys


# ---------------------- POST /teacher/students ----------------------


@router.post("/students", response_model=MutationResponse[StudentCreateResult])
def teacher_create_student_v2(
    body: StudentCreateBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Yeni öğrenci oluştur — geçici şifre döner.

    İş kuralları:
      - Email unique (case-insensitive); çakışma 409 email_taken
      - Plan/kurum kotası kontrolü (kurumlu/solo)
      - 11+ veya is_graduate=True → track zorunlu
      - is_graduate=True → graduate_mode zorunlu
      - academic_year_id verilirse öğretmenin sahibi olmalı
    """
    full_name = (body.full_name or "").strip()
    email = (body.email or "").strip().lower()
    if not full_name:
        raise _validation_error("full_name_required", "Ad Soyad zorunlu.")
    from app.services.name_format import format_person_name

    full_name = format_person_name(full_name) or full_name
    if "@" not in email or len(email) < 5:
        raise _validation_error("invalid_email", "Geçerli bir e-posta girin.")
    if body.grade_level is not None and not (5 <= body.grade_level <= 12):
        raise _validation_error("invalid_grade", "Sınıf 5-12 aralığında olmalı.")

    # Track / graduate_mode iş kuralı
    grade = body.grade_level
    is_graduate = bool(body.is_graduate)
    if is_graduate:
        grade = None
    track_required = is_graduate or (grade is not None and grade >= 11)
    track_enum = _parse_track(body.track)
    if track_required and track_enum is None:
        raise _validation_error(
            "track_required",
            "11. sınıf, 12. sınıf ve mezunlar için alan zorunlu.",
        )
    grad_mode_enum: GraduateMode | None = None
    if is_graduate:
        grad_mode_enum = _parse_graduate_mode(body.graduate_mode)
        if grad_mode_enum is None:
            raise _validation_error(
                "graduate_mode_required",
                "Mezun öğrenciler için çalışma şekli zorunlu.",
            )

    # Email çakışma — case-insensitive. Çakışan hesap koçun KENDİ öğrencisiyse
    # çıkmaz mesaj yerine YOL GÖSTER (2026-08-11 saha vakası: koç sınıfı yanlış
    # girilen öğrenciyi "silip yeniden ekleme" yoluna gidip bu duvara çarptı).
    # Başkasının hesabıysa kimlik SIZDIRILMAZ — jenerik mesaj.
    existing = db.query(User).filter(User.email == email).first()
    if existing is not None:
        if existing.role == UserRole.STUDENT and existing.teacher_id == user.id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error": "conflict",
                    "code": "email_taken_own_student",
                    "message": (
                        f"Bu e-posta zaten öğrencin {existing.full_name} adına kayıtlı"
                        + ("" if existing.is_active else " (koçluk sonlandırılmış)")
                        + ". Yeniden eklemek yerine mevcut kaydı kullan: bilgilerini "
                        "(sınıf dahil) öğrenci sayfasındaki 'Profili Düzenle' ile "
                        "güncelleyebilirsin"
                        + (
                            "" if existing.is_active
                            else "; koçluğu listede ⋯ menüsünden yeniden başlatabilirsin"
                        )
                        + "."
                    ),
                    "details": {
                        "student_id": existing.id,
                        "full_name": existing.full_name,
                        "is_active": existing.is_active,
                    },
                },
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "conflict",
                "code": "email_taken",
                "message": "Bu e-posta zaten kayıtlı.",
            },
        )

    # Akademik yıl sahiplik
    parsed_year_id: int | None = None
    if body.academic_year_id is not None:
        owns = (
            db.query(AcademicYear.id)
            .filter(
                AcademicYear.id == body.academic_year_id,
                AcademicYear.teacher_id == user.id,
            )
            .first()
        )
        if not owns:
            raise _validation_error(
                "invalid_academic_year",
                "Akademik yıl bulunamadı veya size ait değil.",
            )
        parsed_year_id = body.academic_year_id

    # Kota kontrolü — exception fırlatır
    _check_student_creation_quota(db, user)

    # Yarat
    from app.services.security import hash_password
    temp_pw = _gen_temp_password()
    student = User(
        email=email,
        password_hash=hash_password(temp_pw),
        full_name=full_name,
        role=UserRole.STUDENT,
        teacher_id=user.id,
        institution_id=user.institution_id,
        academic_year_id=parsed_year_id,
        grade_level=grade,
        is_graduate=is_graduate,
        track=track_enum,
        graduate_mode=grad_mode_enum,
        class_group=normalize_class_group(body.class_group),
        must_change_password=True,  # ilk girişte geçici parolayı değiştirmek ZORUNLU
    )
    db.add(student)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(student)

    return MutationResponse[StudentCreateResult](
        data=StudentCreateResult(
            id=student.id,
            full_name=student.full_name,
            email=student.email,
            grade_level=student.grade_level,
            is_graduate=bool(student.is_graduate),
            is_active=bool(student.is_active),
            temp_password=temp_pw,
        ),
        invalidate=_invalidate_for_students(user.id),
    )


# ---------------------- PATCH /teacher/students/{id} ----------------------


@router.patch(
    "/students/{student_id}",
    response_model=MutationResponse[StudentBriefProfile],
)
def teacher_patch_student_v2(
    student_id: int,
    body: StudentPatchBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrenci profil alanları — None olanlar değişmez.

    Track/graduate_mode iş kuralı yine geçerli: yeni hedef sınıf 11+/mezun ise
    track zorunlu kalır.
    """
    student = _get_owned_student(db, student_id, user.id)

    new_full_name = student.full_name
    if body.full_name is not None:
        nn = body.full_name.strip()
        if not nn:
            raise _validation_error("full_name_required", "Ad Soyad boş olamaz.")
        new_full_name = nn

    new_is_graduate = bool(student.is_graduate) if body.is_graduate is None else bool(body.is_graduate)
    new_grade = student.grade_level if body.grade_level is None else body.grade_level
    if new_is_graduate:
        new_grade = None
    if new_grade is not None and not (5 <= new_grade <= 12):
        raise _validation_error("invalid_grade", "Sınıf 5-12 aralığında olmalı.")

    new_track = student.track
    if body.track is not None:
        new_track = _parse_track(body.track) or new_track
    elif body.is_graduate is not None or body.grade_level is not None:
        # field belirtilmedi ama mevcut değeri koru
        pass

    new_grad_mode = student.graduate_mode
    if body.graduate_mode is not None:
        new_grad_mode = _parse_graduate_mode(body.graduate_mode)

    track_required = new_is_graduate or (new_grade is not None and new_grade >= 11)
    if track_required and new_track is None:
        raise _validation_error(
            "track_required",
            "11. sınıf, 12. sınıf ve mezunlar için alan zorunlu.",
        )
    if new_is_graduate and new_grad_mode is None:
        raise _validation_error(
            "graduate_mode_required",
            "Mezun öğrenciler için çalışma şekli zorunlu.",
        )

    new_year_id = student.academic_year_id
    if body.academic_year_id is not None:
        owns = (
            db.query(AcademicYear.id)
            .filter(
                AcademicYear.id == body.academic_year_id,
                AcademicYear.teacher_id == user.id,
            )
            .first()
        )
        if not owns:
            raise _validation_error(
                "invalid_academic_year",
                "Akademik yıl bulunamadı veya size ait değil.",
            )
        new_year_id = body.academic_year_id

    # Email değişimi — opsiyonel. Boş string atılırsa "değişmedi" sayılır
    # (Pydantic str | None None ise zaten None). Format + uniqueness kontrolü.
    new_email = student.email
    if body.email is not None:
        candidate = body.email.strip().lower()
        if not candidate:
            # Boş string = "değişme" — sessizce yok say
            pass
        elif candidate != student.email.lower():
            # Basit format kontrolü (Pydantic EmailStr eklemiyoruz çünkü
            # diğer alanlarla simetri için str — burada elle doğrula).
            if "@" not in candidate or "." not in candidate.split("@")[-1]:
                raise _validation_error(
                    "invalid_email", "Geçersiz e-posta adresi."
                )
            # Çakışma: başka kullanıcı bu email'i kullanıyor mu?
            existing = (
                db.query(User.id)
                .filter(
                    User.email == candidate,
                    User.id != student.id,
                )
                .first()
            )
            if existing:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "error": "conflict",
                        "code": "email_taken",
                        "message": "Bu e-posta başka bir hesap tarafından kullanılıyor.",
                    },
                )
            new_email = candidate

    # Email değişimi etkisi: doğrulama sıfırla (koç değiştiriyor → öğrenci
    # yeni adresi doğrulasın). pwd_stamp'a dokunulmaz — oturum kesilmez.
    email_changed = new_email != student.email
    student.full_name = new_full_name
    student.email = new_email
    if email_changed:
        student.email_verified_at = None
    student.grade_level = new_grade
    student.is_graduate = new_is_graduate
    student.track = new_track
    student.graduate_mode = new_grad_mode if new_is_graduate else None
    student.academic_year_id = new_year_id
    if body.class_group is not None:
        student.class_group = normalize_class_group(body.class_group)

    # Dönem damgası (P2) — profil düzeltmesi YENİ DÖNEM AÇMAZ: burada sınıf
    # değişimi "yanlış girilmiş bilgiyi düzeltme" demektir. Yeni öğretim yılına
    # geçiş için Sınıf Yükseltme akışı kullanılır (o yeni dönem açar).
    db.flush()
    db.expire(student, ["academic_year"])
    grade_period_service.correct_current(db, student)

    db.commit()
    db.refresh(student)
    return MutationResponse[StudentBriefProfile](
        data=_build_brief_profile(student),
        invalidate=_invalidate_for_students(user.id, student.id),
    )


# ---------------------- POST /deactivate ve /reactivate ----------------------


@router.post(
    "/students/{student_id}/deactivate",
    response_model=MutationResponse[StudentBriefProfile],
)
def teacher_deactivate_student_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrenciyi pasif yap. is_active=False → kota sayımına dahil edilmez."""
    student = _get_owned_student(db, student_id, user.id)
    if not student.is_active:
        return MutationResponse[StudentBriefProfile](
            data=_build_brief_profile(student),
            invalidate=_invalidate_for_students(user.id, student.id),
        )
    student.is_active = False
    db.commit()
    db.refresh(student)
    return MutationResponse[StudentBriefProfile](
        data=_build_brief_profile(student),
        invalidate=_invalidate_for_students(user.id, student.id),
    )


@router.post(
    "/students/{student_id}/reactivate",
    response_model=MutationResponse[StudentBriefProfile],
)
def teacher_reactivate_student_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrenciyi aktif yap. Kota kontrolü uygulanır (pasiften aktife geçişi
    yeni kayıt gibi say)."""
    student = _get_owned_student(db, student_id, user.id)
    if student.is_active:
        return MutationResponse[StudentBriefProfile](
            data=_build_brief_profile(student),
            invalidate=_invalidate_for_students(user.id, student.id),
        )
    from app.services.kvkk import is_anonymized, pending_delete_request
    if is_anonymized(student):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error": "conflict", "code": "student_anonymized",
                    "message": "Bu öğrencinin verileri KVKK kapsamında silinmiş; hesap yeniden açılamaz."},
        )
    pend = pending_delete_request(db, target_id=student.id)
    if pend is not None and pend.requester_user_id not in (user.id, None):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error": "conflict", "code": "delete_requested_by_other",
                    "message": "Öğrenci ya da velisi verilerin silinmesini istemiş. "
                               "Talep iptal edilmeden koçluk yeniden başlatılamaz."},
        )
    _check_student_creation_quota(db, user)
    if pend is not None:
        from app.models import DataRequestStatus
        pend.status = DataRequestStatus.CANCELLED
        pend.processed_by_user_id = user.id
        pend.processed_at = datetime.now(timezone.utc)
        pend.admin_note = ((pend.admin_note or "") + "\nKoç koçluğu yeniden başlattı; talep iptal edildi.").strip()
    student.is_active = True
    db.commit()
    db.refresh(student)
    return MutationResponse[StudentBriefProfile](
        data=_build_brief_profile(student),
        invalidate=_invalidate_for_students(user.id, student.id),
    )


# ---------------------- KVKK: koç öğrenci adına silme talebi ----------------------


def _student_delete_status(db: Session, student: User, viewer: User) -> StudentDataDeleteStatus:
    from app.services.kvkk import can_manage_request, pending_delete_request, scheduled_deletion_at
    at, src = scheduled_deletion_at(db, user=student)
    req = pending_delete_request(db, target_id=student.id)
    return StudentDataDeleteStatus(
        student_id=student.id,
        request_id=req.id if req else None,
        scheduled_at=at,
        source=src,
        can_cancel=bool(req and can_manage_request(db, req=req, by_user=viewer)),
    )


@router.post(
    "/students/{student_id}/data-delete",
    response_model=MutationResponse[StudentDataDeleteStatus],
)
def teacher_student_data_delete_v2(
    student_id: int,
    body: StudentDataDeleteBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrencinin verileri için KVKK silme talebi aç (30 gün içinde iptal edilebilir).
    Yalnız koçluğu sonlandırılmış (pasif) öğrenci için."""
    from app.services.kvkk import is_anonymized, request_deletion

    student = _get_owned_student(db, student_id, user.id)
    if student.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error": "conflict", "code": "student_active",
                    "message": "Önce koçluğu sonlandırın; aktif öğrencinin verileri silinemez."},
        )
    if is_anonymized(student):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error": "conflict", "code": "student_anonymized",
                    "message": "Bu öğrencinin verileri zaten silinmiş."},
        )
    reason = (body.reason or "").strip()[:500] or "Koç talebi"
    request_deletion(db, target=student, requester=user, reason=reason)
    return MutationResponse[StudentDataDeleteStatus](
        data=_student_delete_status(db, student, user),
        invalidate=_invalidate_for_students(user.id, student.id),
    )


@router.post(
    "/students/{student_id}/data-delete/cancel",
    response_model=MutationResponse[StudentDataDeleteStatus],
)
def teacher_student_data_delete_cancel_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    from app.services.kvkk import cancel_request, pending_delete_request

    student = _get_owned_student(db, student_id, user.id)
    req = pending_delete_request(db, target_id=student.id)
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "not_found", "code": "no_pending_request",
                    "message": "Bekleyen silme talebi yok."},
        )
    try:
        cancel_request(db, request_id=req.id, by_user=user, note="Koç iptal etti")
    except PermissionError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error": "forbidden", "code": "cannot_cancel",
                    "message": "Bu talebi yalnız talebi açan kişi ya da süper admin iptal edebilir."},
        )
    return MutationResponse[StudentDataDeleteStatus](
        data=_student_delete_status(db, student, user),
        invalidate=_invalidate_for_students(user.id, student.id),
    )


# ---------------------- POST /pause ve /resume (mola modu — yaz molası) ----------------------


@router.post(
    "/students/{student_id}/pause",
    response_model=MutationResponse[StudentPauseResult],
)
def teacher_pause_student_v2(
    student_id: int,
    body: StudentPauseBody | None = None,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrenciyi 'mola' moduna al (yaz molası / takibe ara ver).

    is_active'ten FARKLI — öğrenci giriş yapar, planlarını görür; yalnız KOÇLUK
    TAKİBİ duraklar: durum özeti/öğrenci listesi rengi/uyarı akışı/rozet + veli
    bildirimleri susar (generate_warnings + _all_parent_student_pairs paused'ı
    atlar). Ek olarak bugüne kadarki yapılmamış görevlerin ölü rezervi HEMEN
    serbest bırakılır → koç kitabı 'Kaldır'abilir / üniteyi yeniden atayabilir.
    """
    from app.services.pause import REASON_SUMMER_BREAK, set_break
    from app.services.task_service import release_due_reservations_for_pause

    student = _get_owned_student(db, student_id, user.id)
    set_break(db, student, actor=user, reason=body.reason if body else REASON_SUMMER_BREAK)
    released = release_due_reservations_for_pause(db, student_id=student.id)
    db.commit()
    db.refresh(student)
    return MutationResponse[StudentPauseResult](
        data=StudentPauseResult(
            student=_build_brief_profile(student),
            released_tests=released["released_tests"],
            released_items=released["released_items"],
        ),
        invalidate=_invalidate_for_students(user.id, student.id),
    )


@router.post(
    "/students/{student_id}/resume",
    response_model=MutationResponse[StudentPauseResult],
)
def teacher_resume_student_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Mola modunu kapat (takibe devam et) — uyarılar tekrar üretilir.

    Serbest bırakılan rezervler geri YÜKLENMEZ (geçmiş görevler kapandı); koç
    yeni program yaparak devam eder. resume_user manuel resume → 7 gün sticky
    (otomatik inaktivite cron'u bu süre tekrar pause etmez)."""
    from app.services.pause import resume_user

    student = _get_owned_student(db, student_id, user.id)
    resume_user(db, student, actor=user, is_auto_resume=False)
    db.refresh(student)
    return MutationResponse[StudentPauseResult](
        data=StudentPauseResult(
            student=_build_brief_profile(student),
        ),
        invalidate=_invalidate_for_students(user.id, student.id),
    )


# ---------------------- DELETE /teacher/students/{id} ----------------------


@router.delete(
    "/students/{student_id}",
    response_model=MutationResponse[dict],
)
def teacher_delete_student_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrenciyi tamamen sil — sadece tarihçesi YOKSA.

    Bloklayan koşullar (409 has_history):
      - Task sayısı > 0
      - TaskRequest sayısı > 0
    """
    student = _get_owned_student(db, student_id, user.id)

    task_count = (
        db.query(func.count(Task.id))
        .filter(Task.student_id == student.id)
        .scalar() or 0
    )
    request_count = (
        db.query(func.count(TaskRequest.id))
        .filter(TaskRequest.student_id == student.id)
        .scalar() or 0
    )
    if task_count > 0 or request_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "conflict",
                "code": "has_history",
                "message": (
                    "Bu öğrencinin geçmiş kayıtları var (görev/talep). "
                    "Önce 'pasifleştir' kullanın."
                ),
                "details": {
                    "task_count": int(task_count),
                    "request_count": int(request_count),
                },
            },
        )

    db.delete(student)
    db.commit()
    return MutationResponse[dict](
        data={"deleted": True, "student_id": student_id},
        invalidate=_invalidate_for_students(user.id, student_id),
    )


# ---------------------- GET /teacher/students/{id}/books ----------------------


def _student_book_summary(
    db: Session, sb: StudentBook,
) -> StudentBookListItem:
    from app.models.book import BOOK_SOURCE_LABELS, BOOK_TYPE_LABELS

    book = sb.book
    sections = (
        db.query(BookSection)
        .options(joinedload(BookSection.topic))
        .filter(BookSection.book_id == sb.book_id)
        .order_by(BookSection.order, BookSection.id)
        .all()
    )
    section_ids = [s.id for s in sections]
    sp_rows = (
        db.query(SectionProgress)
        .filter(
            SectionProgress.student_book_id == sb.id,
            SectionProgress.book_section_id.in_(section_ids),
        )
        .all()
    ) if section_ids else []
    sp_by_section = {p.book_section_id: p for p in sp_rows}
    reserved_total = sum(p.reserved_count for p in sp_rows)
    completed_total = sum(p.completed_count for p in sp_rows)
    section_total_tests = sum(s.test_count for s in sections)

    section_rows: list[StudentBookSectionProgressRow] = []
    for s in sections:
        sp = sp_by_section.get(s.id)
        section_rows.append(StudentBookSectionProgressRow(
            section_id=s.id,
            label=s.label,
            order=s.order,
            topic_id=s.topic_id,
            topic_name=s.topic.name if s.topic else None,
            test_count=s.test_count,
            completed_count=sp.completed_count if sp else 0,
            reserved_count=sp.reserved_count if sp else 0,
            manual_count=(sp.manual_count or 0) if sp else 0,
        ))

    book_type = book.type if book and book.type else None
    subject = book.subject if book else None

    return StudentBookListItem(
        student_book_id=sb.id,
        book_id=sb.book_id,
        book_name=book.name if book else "—",
        book_type=(book_type.value if book_type else "soru_bankasi"),
        book_type_label_tr=(BOOK_TYPE_LABELS.get(book_type, "—") if book_type else "—"),
        publisher=(book.publisher if book else None),
        subject_id=(subject.id if subject else 0),
        subject_name=(subject.name if subject else "Diğer"),
        section_count=len(sections),
        section_total_tests=section_total_tests,
        section_reserved_total=reserved_total,
        section_completed_total=completed_total,
        has_reservations=(reserved_total > 0),
        is_archived=sb.archived_at is not None,
        archived_on=sb.archived_at.date().isoformat() if sb.archived_at else None,
        source_kind=(book.source_kind if book else None),
        source_label=(BOOK_SOURCE_LABELS.get(book.source_kind) if book and book.source_kind else None),
        sections=section_rows,
    )


@router.get(
    "/students/{student_id}/books",
    response_model=StudentBookListResponse,
)
def teacher_student_books_v2(
    student_id: int,
    include_archived: bool = False,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrenciye atanmış kitaplar.

    P4: varsayılan yalnız AKTİF kitaplar; arşivlenenler `?include_archived=true`
    ile gelir (kayıt silinmez, geçmiş görevler bozulmaz).
    """
    student = _get_owned_student(db, student_id, user.id)
    q = (
        db.query(StudentBook)
        .options(joinedload(StudentBook.book).joinedload(Book.subject))
        .filter(StudentBook.student_id == student.id)
    )
    if not include_archived:
        q = q.filter(StudentBook.archived_at.is_(None))
    sbs = q.all()
    items = [_student_book_summary(db, sb) for sb in sbs]
    # Ders adına, ardından kitap adına göre — frontend gruplama bunu varsayar
    items.sort(key=lambda x: (x.subject_name.lower(), x.book_name.lower()))
    return StudentBookListResponse(
        items=items,
        total=len(items),
        archived_count=book_archive.archived_count(db, student.id),
        showing_archived=bool(include_archived),
    )


@router.post(
    "/students/{student_id}/books/{student_book_id}/sections/{section_id}/completed",
    response_model=MutationResponse[StudentBookListItem],
)
def teacher_set_section_completed_v2(
    student_id: int,
    student_book_id: int,
    section_id: int,
    body: SectionCompletedBaselineBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
    request: Request = None,
):
    """Bir bölümü 'öğrenci zaten çözmüş' olarak işaretle (geçmiş yıl baseline).

    Artık İZLİ (self_study_service): artış → koç kaydı olarak saklanır; azalış
    önce elle/sahipsiz kısımdan, yetmezse en yeni görev kalemlerinden geri alınır
    (öğrenci çözmediği testi işaretlemişse koç gerçek sayıyı buraya yazar; yeniden
    açılan görevler `warnings` ile bildirilir + audit'e yazılır). Kalan (test − rezerv − tamam) düşer → programda bir
    daha atanmaz. Üst sınır = test_count − reserved_count (aktif rezerv korunur).
    """
    from app.services import self_study_service as ss_svc

    student = _get_owned_student(db, student_id, user.id)
    sb = (
        db.query(StudentBook)
        .filter(StudentBook.id == student_book_id, StudentBook.student_id == student.id)
        .first()
    )
    if not sb:
        raise HTTPException(
            status_code=404,
            detail={"error": "not_found", "code": "student_book_not_found",
                    "message": "Bu öğrenciye ait kitap bulunamadı."},
        )
    section = (
        db.query(BookSection)
        .filter(BookSection.id == section_id, BookSection.book_id == sb.book_id)
        .first()
    )
    if not section:
        raise HTTPException(
            status_code=404,
            detail={"error": "not_found", "code": "section_not_found",
                    "message": "Bölüm bu kitaba ait değil."},
        )
    prev_completed = None
    sp_row = (
        db.query(SectionProgress)
        .filter(SectionProgress.student_book_id == sb.id,
                SectionProgress.book_section_id == section_id)
        .first()
    )
    prev_completed = int(sp_row.completed_count) if sp_row else 0
    reopened: list[dict] = []
    try:
        ss_svc.set_absolute_completed(
            db, student=student, sb=sb, section=section,
            actor=user, target=body.completed_count, reopened=reopened,
        )
    except ss_svc.SelfStudyError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": e.code, "message": e.message},
        )
    if body.completed_count != prev_completed:
        from app.models import AuditAction
        from app.services.audit import log_action

        log_action(
            db,
            action=AuditAction.SELF_STUDY_UPDATE,
            actor_id=user.id,
            target_type="user",
            target_id=student.id,
            request=request,
            details={
                "op": "absolute_set",
                "section_id": section_id,
                "from": prev_completed,
                "to": body.completed_count,
                "reopened_tasks": reopened,
            },
            autocommit=False,
        )
    db.commit()
    db.refresh(sb)
    invalidate = _invalidate_for_students(user.id, student.id) + [
        f"teacher:{user.id}:students:{student.id}:books",
    ]
    warnings: list[str] = []
    if reopened:
        # Görevler yeniden açıldı → program/gün/kapasite yüzeylerinin tamamı
        # (öğrenci öneki prefix eşleşmesiyle hepsini kapsar).
        invalidate.append(f"teacher:{user.id}:students:{student.id}")
        for r in reopened:
            d = date.fromisoformat(r["date"]).strftime("%d.%m")
            warnings.append(
                f"{d} görevi {r['from']}→{r['to']} çözüldü olarak düzeltildi "
                f"(kalan testler öğrencinin programında yeniden bekliyor)"
            )
    return MutationResponse[StudentBookListItem](
        data=_student_book_summary(db, sb),
        invalidate=invalidate,
        warnings=warnings,
    )


# ---------------------- POST .../books/{book_id}/reconcile-counters ----------------------


@router.post(
    "/students/{student_id}/books/{book_id}/reconcile-counters",
    response_model=MutationResponse[dict],
)
def teacher_reconcile_book_counters_v2(
    student_id: int,
    book_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Kitap ızgarasındaki "sayaç uyumsuzluğu"nu koçun kendisi düzeltsin.

    SectionProgress sayaçları (rezerv/çözüldü) gerçek görev verisinden sapmış
    olabilir — ölü rezerv takılı kalınca koç o bölüme yeni test atayamaz
    ("rezerv kaldıramıyorum", saha 2026-09-03). Onarım bugüne kadar yalnız
    `scripts/reconcile_section_progress.py` ile (SSH) yapılabiliyordu.

    Hesap `section_counter_service` ile TEK MERKEZDE: release-aware, taslak
    dahil, baseline ("zaten çözmüştü") girişi KORUNUR. İdempotent — sapma
    yoksa hiçbir şey yazmaz.
    """
    from app.services.section_counter_service import reconcile_student_book

    student = _get_owned_student(db, student_id, user.id)
    sb = (
        db.query(StudentBook)
        .filter(StudentBook.student_id == student.id, StudentBook.book_id == book_id)
        .first()
    )
    if not sb:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "not_found",
                "code": "book_not_assigned",
                "message": "Bu kitap bu öğrenciye atanmamış.",
            },
        )
    result = reconcile_student_book(db, student_book_id=sb.id)
    if result["fixed"]:
        from app.services.audit import log_action

        log_action(
            db, action=AuditAction.USER_UPDATE, actor_id=user.id,
            target_type="user", target_id=student.id,
            details={
                "op": "reconcile_section_counters",
                "book_id": book_id,
                "fixed": result["fixed"],
                "changes": result["details"],
            },
            autocommit=False,
        )
    db.commit()
    return MutationResponse[dict](
        data=result,
        invalidate=[
            f"teacher:{user.id}:students:{student_id}:book-grid",
            f"teacher:{user.id}:students:{student_id}:books",
            f"teacher:{user.id}:students:{student_id}:sidebar",
            f"teacher:{user.id}:students:{student_id}:section-stats",
            f"teacher:{user.id}:students:{student_id}:book-sections",
            f"teacher:{user.id}:students:{student_id}:week",
        ],
    )


# ---------------------- POST .../sections/{section_id}/revert-completed ----------------------


class GridRevertBody(BaseModel):
    """Koltuk ızgarasından 'çözüldü'yü geri al.

    task_id: yeşil koltuğun bağlı olduğu görev (None = göreve bağlı olmayan
    'önceden çözülmüş' koltuk). count: geri alınacak test sayısı.
    """
    task_id: int | None = None
    count: int = Field(1, ge=1, le=500)


@router.post(
    "/students/{student_id}/books/{book_id}/sections/{section_id}/revert-completed",
    response_model=MutationResponse[dict],
)
def teacher_grid_revert_completed_v2(
    student_id: int,
    book_id: int,
    section_id: int,
    body: GridRevertBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
    request: Request = None,
):
    """Öğrenci çözmediği testi 'çözdüm' işaretlemiş (seansta kaynağa bakınca
    görülür) → koç koltuk ızgarasında yeşil koltuğa tıklayıp geri alır.

    Görev SİLİNMEZ: kalemin çözüleni düşer, görev kısmi/bekliyor olur (iz kalır).
    Sayaç muhasebesi `task_service.set_item_completion`'da (TEK MERKEZ). Görev
    geçmiş bir haftadaysa dönen rezerv 'ölü'dür → aynı istekte serbest bırakılır
    (`_reconcile_dead_reservations`) ki testler hemen yeniden atanabilsin.
    """
    from app.models import AuditAction
    from app.services import self_study_service as ss_svc
    from app.services.audit import log_action

    student = _get_owned_student(db, student_id, user.id)
    sb = (
        db.query(StudentBook)
        .filter(StudentBook.student_id == student.id, StudentBook.book_id == book_id)
        .first()
    )
    section = (
        db.query(BookSection)
        .filter(BookSection.id == section_id, BookSection.book_id == book_id)
        .first()
    )
    if not sb or not section:
        raise HTTPException(
            status_code=404,
            detail={"error": "not_found", "code": "section_not_found",
                    "message": "Kitap/bölüm bu öğrencide bulunamadı."},
        )

    reverted = 0
    task_status: str | None = None
    task_date: str | None = None
    if body.task_id is not None:
        task = _get_owned_task(db, body.task_id, user.id)
        item = next(
            (i for i in task.book_items
             if i.book_section_id == section_id and (i.completed_count or 0) > 0),
            None,
        )
        if task.student_id != student.id or item is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"error": "validation", "code": "nothing_to_revert",
                        "message": "Bu görevde bu bölüm için geri alınacak çözülmüş test yok."},
            )
        reverted = min(body.count, int(item.completed_count))
        try:
            svc_set_item_completion(db, item, int(item.completed_count) - reverted)
        except ReservationError as e:
            db.rollback()
            raise _reservation_to_http(e)
        total_planned = sum(i.planned_count for i in task.book_items)
        total_done = sum(i.completed_count for i in task.book_items)
        if total_done == 0:
            task.status = TaskStatus.PENDING
            task.completed_at = None
        elif total_done < total_planned:
            task.status = TaskStatus.PARTIAL
            task.completed_at = None
        task_status = task.status.value
        task_date = task.date.isoformat()
    else:
        sp = (
            db.query(SectionProgress)
            .filter(SectionProgress.student_book_id == sb.id,
                    SectionProgress.book_section_id == section_id)
            .first()
        )
        cur = int(sp.completed_count) if sp else 0
        reverted = min(body.count, cur)
        if reverted <= 0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"error": "validation", "code": "nothing_to_revert",
                        "message": "Bu bölümde geri alınacak çözülmüş test yok."},
            )
        ss_svc.set_absolute_completed(
            db, student=student, sb=sb, section=section, actor=user,
            target=cur - reverted,
        )

    log_action(
        db, action=AuditAction.SELF_STUDY_UPDATE, actor_id=user.id,
        target_type="user", target_id=student.id, request=request,
        details={"op": "grid_revert_completed", "book_id": book_id,
                 "section_id": section_id, "task_id": body.task_id,
                 "reverted": reverted},
        autocommit=False,
    )
    db.commit()

    # Geçmiş haftanın görevine dönen rezerv ölüdür → hemen serbest bırak.
    from app.routes.api_v2.weekly_plan import _reconcile_dead_reservations

    _reconcile_dead_reservations(db, student.id)
    sp = (
        db.query(SectionProgress)
        .filter(SectionProgress.student_book_id == sb.id,
                SectionProgress.book_section_id == section_id)
        .first()
    )
    remaining = max(
        0,
        int(section.test_count or 0)
        - (int(sp.reserved_count) if sp else 0)
        - (int(sp.completed_count) if sp else 0),
    )
    return MutationResponse[dict](
        data={"reverted": reverted, "task_status": task_status,
              "task_date": task_date, "section_remaining": remaining},
        invalidate=_capacity_invalidate(user.id, student.id) + [
            f"teacher:{user.id}:students:{student.id}",
        ],
    )


# ---------------------- POST .../sections/{section_id}/release-reserved ----------------------


class GridReleaseBody(BaseModel):
    """Koltuk ızgarasından rezervi kaldır (sarı koltuk)."""
    task_id: int
    count: int = Field(1, ge=1, le=500)


@router.post(
    "/students/{student_id}/books/{book_id}/sections/{section_id}/release-reserved",
    response_model=MutationResponse[dict],
)
def teacher_grid_release_reserved_v2(
    student_id: int,
    book_id: int,
    section_id: int,
    body: GridReleaseBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
    request: Request = None,
):
    """Sarı (rezerv) koltuktan görevin bekleyen testlerini kaldır.

    Kalemin `planned_count`'u düşer, rezerv iade edilir (mevcut kalem-düzenleme
    ucuyla aynı muhasebe: `release_item`). Kalemde hiç test kalmazsa kalem,
    görevde hiç kalem kalmazsa GÖREV silinir (devret kaynağı geri açılır —
    görev silme ucuyla aynı kural). Çözülmüş kısma dokunulmaz.
    """
    from app.models import AuditAction
    from app.services.audit import log_action

    student = _get_owned_student(db, student_id, user.id)
    task = _get_owned_task(db, body.task_id, user.id)
    item = next(
        (i for i in task.book_items
         if i.book_section_id == section_id and i.book_id == book_id
         and (i.planned_count - (i.completed_count or 0)) > 0),
        None,
    )
    if task.student_id != student.id or item is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "nothing_to_release",
                    "message": "Bu görevde bu bölüm için bekleyen (rezerv) test yok."},
        )
    pending = int(item.planned_count) - int(item.completed_count or 0)
    released = min(body.count, pending)
    invalidate = _invalidate_for_task(task, user.id)
    try:
        # Ölü rezerv zaten serbest bırakıldıysa sayaçta yok → tekrar iade ETME.
        if item.reservation_released_at is None:
            release_item(
                db, student_id=student.id, book_id=item.book_id,
                section_id=item.book_section_id, count=released,
            )
    except ReservationError as e:
        db.rollback()
        raise _reservation_to_http(e)

    item.planned_count = int(item.planned_count) - released
    task_deleted = False
    task_date = task.date.isoformat()
    if item.planned_count <= 0:
        task.book_items.remove(item)
        db.delete(item)
    db.flush()
    if not task.book_items:
        src_id = task.carried_from_task_id
        if src_id is not None:
            src = db.query(Task).filter(
                Task.id == src_id, Task.student_id == student.id).first()
            if src is not None and src.carried_at is not None:
                src.carried_at = None
        db.delete(task)
        task_deleted = True
    else:
        task_titles.refresh_auto_title(task)
        total_planned = sum(i.planned_count for i in task.book_items)
        total_done = sum(i.completed_count or 0 for i in task.book_items)
        if total_done > 0 and total_done >= total_planned:
            task.status = TaskStatus.COMPLETED
            task.completed_at = task.completed_at or datetime.now(timezone.utc)

    log_action(
        db, action=AuditAction.USER_UPDATE, actor_id=user.id,
        target_type="user", target_id=student.id, request=request,
        details={"op": "grid_release_reserved", "book_id": book_id,
                 "section_id": section_id, "task_id": body.task_id,
                 "released": released, "task_deleted": task_deleted},
        autocommit=False,
    )
    db.commit()
    return MutationResponse[dict](
        data={"released": released, "task_deleted": task_deleted,
              "task_date": task_date},
        invalidate=invalidate + [f"teacher:{user.id}:students:{student.id}"],
    )


# ---------------------- GET /students/{id}/books/{book_id}/grid (cinema-seat) ----------------------


@router.get(
    "/students/{student_id}/books/{book_id}/book-grid",
)
def teacher_student_book_grid_v2(
    student_id: int,
    book_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Sinema-koltuğu grid (öğretmen perspektifi).

    Eşdeğer Jinja: `app/routes/teacher_program.py` book-grid handler +
    `app/templates/teacher/partials/book_grid_content.html`. Her bölüm için
    test sayısı kadar hücre: DONE (çözüldü) / RESERVED (rezerv) / FREE (boş).
    """
    from app.routes.api_v2.schemas.student import (
        BookCell,
        BookGridResponse,
        BookSectionGrid,
    )
    from app.routes.teacher_program import build_book_grid_slots

    student = _get_owned_student(db, student_id, user.id)
    sb = (
        db.query(StudentBook)
        .options(
            joinedload(StudentBook.book).joinedload(Book.subject),
            joinedload(StudentBook.book).selectinload(Book.sections).joinedload(BookSection.topic),
            selectinload(StudentBook.section_progress),
        )
        .filter(StudentBook.student_id == student.id, StudentBook.book_id == book_id)
        .first()
    )
    if not sb:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "not_found",
                "code": "book_not_assigned",
                "message": "Bu kitap bu öğrenciye atanmamış.",
            },
        )

    pmap = {p.book_section_id: p for p in sb.section_progress}
    section_ids = [sec.id for sec in sb.book.sections]
    # Öğretmen görünümü: taslak görev rezervi de kapasite kilitler (kayıtlı
    # sayaçta var) → taslaklar dahil; release-aware slot üretimi (helper içinde).
    slots_map = build_book_grid_slots(
        db, student.id, section_ids, teacher_student_id=student.id,
        include_drafts=True,
    )

    sections_data: list[BookSectionGrid] = []
    total_done = 0
    total_res = 0
    for sec in sb.book.sections:
        sp = pmap.get(sec.id)
        completed = sp.completed_count if sp else 0
        reserved = sp.reserved_count if sp else 0
        slots = slots_map.get(sec.id, {"completed": [], "reserved": []})
        done_slots = slots.get("completed", [])
        res_slots = slots.get("reserved", [])

        cells: list[BookCell] = []
        idx = 0
        # Baseline dolgusu: koç "öğrenci bu bölümden zaten çözmüştü" girişi
        # yapmışsa kayıtlı çözüldü sayısı görev kalemlerinden büyüktür — fark,
        # görevsiz (tarihsiz) DONE kutusu olarak gösterilir.
        for _ in range(max(0, completed - len(done_slots))):
            idx += 1
            cells.append(BookCell(number=idx, state="DONE"))
        for s in done_slots:
            idx += 1
            cells.append(BookCell(
                number=idx,
                state="DONE",
                task_id=s.get("task_id"),
                task_date=s.get("date"),
            ))
        for s in res_slots:
            idx += 1
            cells.append(BookCell(
                number=idx,
                state="RESERVED",
                task_id=s.get("task_id"),
                task_date=s.get("date"),
            ))
        while idx < sec.test_count:
            idx += 1
            cells.append(BookCell(number=idx, state="FREE"))

        sections_data.append(BookSectionGrid(
            section_id=sec.id,
            label=sec.label,
            topic_name=sec.topic.name if sec.topic else None,
            test_count=sec.test_count,
            completed=completed,
            reserved=reserved,
            cells=cells,
        ))
        total_done += completed
        total_res += reserved

    return BookGridResponse(
        student_book_id=sb.id,
        book_id=sb.book.id,
        book_name=sb.book.name,
        subject_name=sb.book.subject.name if sb.book.subject else "—",
        book_type=sb.book.type.value,
        total_tests=sb.book.total_tests,
        total_completed=total_done,
        total_reserved=total_res,
        sections=sections_data,
    )


# ---------------------- POST /teacher/students/{id}/books ----------------------


@router.post(
    "/students/{student_id}/books",
    response_model=MutationResponse[StudentBookListItem],
)
def teacher_assign_book_v2(
    student_id: int,
    body: StudentBookAssignBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Kitabı öğrenciye ata. Kitap öğretmenin sahibi olmalı; duplicate 409."""
    student = _get_owned_student(db, student_id, user.id)
    book = (
        db.query(Book)
        .options(joinedload(Book.sections))
        .filter(Book.id == body.book_id, Book.teacher_id == user.id)
        .first()
    )
    if not book:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "not_found",
                "code": "book_not_found",
                "message": "Kitap bulunamadı veya size ait değil.",
            },
        )

    # Duplicate?
    existing_sb = (
        db.query(StudentBook)
        .filter(
            StudentBook.student_id == student.id,
            StudentBook.book_id == book.id,
        )
        .first()
    )
    # P4: arşivli kitap yeniden atanırsa çakışma DEĞİL — arşivden çıkar
    # (koç ayrıca "geri al" demek zorunda kalmasın).
    if existing_sb is not None and existing_sb.archived_at is not None:
        existing_sb.archived_at = None
        db.commit()
        return MutationResponse[StudentBookListItem](
            data=_student_book_summary(db, existing_sb),
            invalidate=_invalidate_for_students(user.id, student.id)
            + [f"teacher:{user.id}:students:{student.id}:books"],
        )
    existing = existing_sb.id if existing_sb else None
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "conflict",
                "code": "already_assigned",
                "message": "Bu kitap zaten öğrenciye atanmış.",
            },
        )

    sb = StudentBook(student_id=student.id, book_id=book.id)
    db.add(sb)
    db.flush()
    for section in book.sections:
        db.add(SectionProgress(
            student_book_id=sb.id,
            book_section_id=section.id,
            reserved_count=0,
            completed_count=0,
        ))
    db.commit()
    db.refresh(sb)

    return MutationResponse[StudentBookListItem](
        data=_student_book_summary(db, sb),
        invalidate=_invalidate_for_students(user.id, student.id) + [
            f"teacher:{user.id}:students:{student.id}:books",
            f"teacher:{user.id}:library:books",
            f"teacher:{user.id}:library:book-sets",
        ],
    )


# ---------------------- POST /teacher/students/{id}/books/bulk ----------------------


@router.post(
    "/students/{student_id}/books/bulk",
    response_model=MutationResponse[StudentBookBulkAssignResult],
)
def teacher_assign_books_bulk_v2(
    student_id: int,
    body: StudentBookBulkAssignBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Birden fazla kitabı tek seferde öğrenciye ata (Jinja `/books/assign` paritesi).

    Davranış:
      - Öğretmenin sahibi olmayan id'ler `skipped_invalid_ids` listesinde döner.
      - Zaten atanmış olanlar `skipped_already_ids` listesinde döner.
      - Kalanlar oluşturulur (her section için 0-baseline SectionProgress).
      - Boş `book_ids` → 200 / 0 atama.
    """
    student = _get_owned_student(db, student_id, user.id)
    requested = list(dict.fromkeys(body.book_ids or []))  # dedupe, preserve order
    if not requested:
        return MutationResponse[StudentBookBulkAssignResult](
            data=StudentBookBulkAssignResult(
                assigned=[],
                assigned_count=0,
                skipped_already_ids=[],
                skipped_invalid_ids=[],
            ),
            invalidate=_invalidate_for_students(user.id, student.id) + [
                f"teacher:{user.id}:students:{student.id}:books",
            ],
        )

    valid_books = (
        db.query(Book)
        .options(joinedload(Book.sections))
        .filter(
            Book.teacher_id == user.id,
            Book.id.in_(requested),
        )
        .all()
    )
    valid_by_id = {b.id: b for b in valid_books}
    invalid_ids = [bid for bid in requested if bid not in valid_by_id]

    # Tek merkez: app/services/book_assign (arşivli atama arşivden çıkar,
    # aktif atama "zaten var" sayılır, yeni atamada 0-baseline SectionProgress).
    from app.services.book_assign import assign_books_to_student
    ordered = [valid_by_id[bid] for bid in requested if bid in valid_by_id]
    outcome = assign_books_to_student(db, student.id, ordered)
    already_ids = [bid for bid in requested if bid in set(outcome.already_ids)]
    created: list[StudentBook] = outcome.created

    db.commit()
    for sb in created:
        db.refresh(sb)

    return MutationResponse[StudentBookBulkAssignResult](
        data=StudentBookBulkAssignResult(
            assigned=[_student_book_summary(db, sb) for sb in created],
            assigned_count=len(created),
            skipped_already_ids=already_ids,
            skipped_invalid_ids=invalid_ids,
        ),
        invalidate=_invalidate_for_students(user.id, student.id) + [
            f"teacher:{user.id}:students:{student.id}:books",
            f"teacher:{user.id}:library:books",
            f"teacher:{user.id}:library:book-sets",
        ],
    )


# ---------------------- DELETE /teacher/students/{id}/books/{book_id} ----------------------


@router.delete(
    "/students/{student_id}/books/{book_id}",
    response_model=MutationResponse[dict],
)
def teacher_unassign_book_v2(
    student_id: int,
    book_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Atamayı kaldır. Aktif rezerv (`reserved_count>0`) varsa 409 has_reservations."""
    student = _get_owned_student(db, student_id, user.id)
    sb = (
        db.query(StudentBook)
        .filter(
            StudentBook.student_id == student.id,
            StudentBook.book_id == book_id,
        )
        .first()
    )
    if not sb:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "not_found",
                "code": "assignment_not_found",
                "message": "Atama bulunamadı.",
            },
        )
    # Aktif rezerv varsa engelle
    has_reserved = (
        db.query(func.count(SectionProgress.id))
        .filter(
            SectionProgress.student_book_id == sb.id,
            SectionProgress.reserved_count > 0,
        )
        .scalar() or 0
    )
    if has_reserved > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "conflict",
                "code": "has_reservations",
                "message": (
                    "Bu kitapta açık görev rezervi var. Önce görevleri silin "
                    "veya tamamlayın."
                ),
            },
        )
    # Section progress kayıtlarını + sb'yi sil (cascade yoksa manuel)
    db.execute(
        SectionProgress.__table__.delete().where(
            SectionProgress.student_book_id == sb.id
        )
    )
    db.delete(sb)
    db.commit()
    return MutationResponse[dict](
        data={"unassigned": True, "book_id": book_id, "student_id": student_id},
        invalidate=_invalidate_for_students(user.id, student.id) + [
            f"teacher:{user.id}:students:{student.id}:books",
            f"teacher:{user.id}:library:books",
            f"teacher:{user.id}:library:book-sets",
        ],
    )


# ---------------------- GET /teacher/students/{id}/parents ----------------------


_PARENT_RELATION_LABEL_DEFAULT = "diger"


@router.get(
    "/students/{student_id}/parents",
    response_model=StudentParentsResponse,
)
def teacher_student_parents_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrenciye bağlı veliler + bekleyen davetler."""
    student = _get_owned_student(db, student_id, user.id)
    links = (
        db.query(ParentStudentLink)
        .options(joinedload(ParentStudentLink.parent))
        .filter(ParentStudentLink.student_id == student.id)
        .all()
    )
    now_utc = datetime.now(timezone.utc)
    pending = (
        db.query(ParentInvitation)
        .filter(
            ParentInvitation.student_id == student.id,
            ParentInvitation.consumed_at.is_(None),
            ParentInvitation.expires_at > now_utc,
        )
        .order_by(ParentInvitation.created_at.desc())
        .all()
    )
    link_items = [
        ParentLinkItem(
            link_id=l.id,
            parent_id=l.parent_id,
            parent_email=l.parent.email if l.parent else "—",
            parent_full_name=l.parent.full_name if l.parent else "—",
            relation=l.relation.value,
            is_primary=bool(l.is_primary),
            muted=bool(l.muted),
            created_at=l.created_at,
        )
        for l in links
    ]
    pending_items = [
        PendingParentInvitation(
            invitation_id=p.id,
            invited_email=p.invited_email,
            relation=p.relation.value,
            is_primary=bool(p.is_primary),
            expires_at=p.expires_at,
            created_at=p.created_at,
        )
        for p in pending
    ]
    return StudentParentsResponse(
        links=link_items,
        pending_invitations=pending_items,
    )


# ---------------------- POST /teacher/students/{id}/parents ----------------------


@router.post(
    "/students/{student_id}/parents",
    response_model=MutationResponse[ParentInviteResult],
)
def teacher_invite_parent_v2(
    student_id: int,
    body: ParentInviteBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Veli davet et — mevcut Jinja akışıyla aynı service'i kullanır.

    Hata kodları:
      - invalid_email (422)
      - email_in_use_other_role (409) — başka rolde kullanıcı
      - already_invited (409) — açık davet var
      - already_linked (409) — zaten bağlı
    """
    student = _get_owned_student(db, student_id, user.id)
    email = (body.parent_email or "").strip().lower()
    if "@" not in email or len(email) < 5:
        raise _validation_error("invalid_email", "Geçerli bir e-posta girin.")

    relation_value = (body.relation or _PARENT_RELATION_LABEL_DEFAULT).lower()
    if relation_value not in _PARENT_RELATION_VALUES:
        relation_value = _PARENT_RELATION_LABEL_DEFAULT
    relation_enum = ParentRelation(relation_value)

    from app.services.parent_invitation import (
        can_register_parent_email,
        create_invitation,
        has_pending_invitation,
    )
    can_register, conflict_role = can_register_parent_email(db, email)
    if not can_register:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "conflict",
                "code": "email_in_use_other_role",
                "message": (
                    "Bu e-posta başka bir rolde kullanılıyor — veli olarak eklenemez."
                ),
                "details": {"conflict_role": conflict_role.value if conflict_role else None},
            },
        )
    if has_pending_invitation(db, invited_email=email, student_id=student.id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "conflict",
                "code": "already_invited",
                "message": "Bu e-postaya açık bir davet zaten var.",
            },
        )
    # Mevcut bağ kontrolü
    parent_user = (
        db.query(User)
        .filter(User.email == email, User.role == UserRole.PARENT)
        .first()
    )
    if parent_user:
        existing_link = (
            db.query(ParentStudentLink.id)
            .filter(
                ParentStudentLink.parent_id == parent_user.id,
                ParentStudentLink.student_id == student.id,
            )
            .first()
        )
        if existing_link:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error": "conflict",
                    "code": "already_linked",
                    "message": "Bu veli öğrenciye zaten bağlı.",
                },
            )

    inv = create_invitation(
        db,
        invited_email=email,
        student_id=student.id,
        invited_by_id=user.id,
        relation=relation_enum,
        is_primary=bool(body.is_primary),
    )
    db.commit()
    db.refresh(inv)

    # Davet mailini gönder — Jinja akışıyla eşdeğer (teacher_parents.py:132-158).
    # Bu yoksa davet satırı DB'de durur ama veliye link asla ulaşmaz (gerçek bug).
    from app.services.email_service import notify_parent_invitation
    sent_ok = False
    try:
        sent_ok = notify_parent_invitation(
            inv,
            teacher=user,
            student=student,
            relation_label=PARENT_RELATION_LABELS[relation_enum],
        )
    except Exception:
        logger.exception("Veli davet maili gönderim hatası")
    db.add(NotificationLog(
        parent_id=user.id,  # henüz parent yok — KVKK izi için davet eden öğretmen
        student_id=student.id,
        kind=NotificationKind.INVITATION,
        channel=NotificationChannel.EMAIL,
        status=NotificationStatus.SENT if sent_ok else NotificationStatus.QUEUED,
        subject=f"Veli daveti: {student.full_name}",
        payload_json=None,
        external_id=None,
        sent_at=datetime.now(timezone.utc) if sent_ok else None,
    ))
    db.commit()

    return MutationResponse[ParentInviteResult](
        data=ParentInviteResult(
            invitation_id=inv.id,
            invited_email=inv.invited_email,
            expires_at=inv.expires_at,
        ),
        invalidate=_invalidate_for_students(user.id, student.id) + [
            f"teacher:{user.id}:students:{student.id}:parents",
        ],
    )


# ---------------------- DELETE /teacher/students/{id}/parents/{link_id} ----------------------


@router.delete(
    "/students/{student_id}/parents/{link_id}",
    response_model=MutationResponse[dict],
)
def teacher_unlink_parent_v2(
    student_id: int,
    link_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Veli bağlantısını kaldır (veli hesabı silinmez — başka çocuklarına bağ varsa korunur)."""
    student = _get_owned_student(db, student_id, user.id)
    link = (
        db.query(ParentStudentLink)
        .filter(
            ParentStudentLink.id == link_id,
            ParentStudentLink.student_id == student.id,
        )
        .first()
    )
    if not link:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "not_found",
                "code": "link_not_found",
                "message": "Veli bağlantısı bulunamadı.",
            },
        )
    db.delete(link)
    db.commit()
    return MutationResponse[dict](
        data={"unlinked": True, "link_id": link_id, "student_id": student.id},
        invalidate=_invalidate_for_students(user.id, student.id) + [
            f"teacher:{user.id}:students:{student.id}:parents",
        ],
    )


# ---------------------- DELETE /teacher/students/{id}/parent-invitations/{inv_id} ----------------------


@router.delete(
    "/students/{student_id}/parent-invitations/{invitation_id}",
    response_model=MutationResponse[dict],
)
def teacher_revoke_parent_invitation_v2(
    student_id: int,
    invitation_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Bekleyen veli davetini geri çek (henüz kullanılmamış davet → satır silinir).
    Tüketilmiş (consumed_at dolu) davet 404 ile reddedilir — bağ zaten kurulmuş,
    veli bağlantısını kaldırmak için DELETE /parents/{link_id} kullanılır.
    """
    student = _get_owned_student(db, student_id, user.id)
    inv = (
        db.query(ParentInvitation)
        .filter(
            ParentInvitation.id == invitation_id,
            ParentInvitation.student_id == student.id,
            ParentInvitation.consumed_at.is_(None),
        )
        .first()
    )
    if not inv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "not_found",
                "code": "invitation_not_found",
                "message": "Bekleyen davet bulunamadı (zaten kullanılmış veya silinmiş olabilir).",
            },
        )
    db.delete(inv)
    db.commit()
    return MutationResponse[dict](
        data={"revoked": True, "invitation_id": invitation_id, "student_id": student.id},
        invalidate=_invalidate_for_students(user.id, student.id) + [
            f"teacher:{user.id}:students:{student.id}:parents",
        ],
    )


# =============================================================================
# Paket 3.5c — Sınıf Yükselt (Promote)
# =============================================================================


_GRADE_CHOICES_5C: list[tuple[str, str]] = [
    ("5", "5. Sınıf"),
    ("6", "6. Sınıf"),
    ("7", "7. Sınıf"),
    ("8", "8. Sınıf (LGS)"),
    ("9", "9. Sınıf"),
    ("10", "10. Sınıf"),
    ("11", "11. Sınıf"),
    ("12", "12. Sınıf"),
    ("graduate", "Mezun (YKS hazırlık)"),
]
_TRACK_CHOICES_5C: list[tuple[str, str]] = [
    ("sayisal", "Sayısal"),
    ("ea", "Eşit Ağırlık"),
    ("sozel", "Sözel"),
    ("dil", "Dil"),
]
_GRADUATE_MODE_CHOICES_5C: list[tuple[str, str]] = [
    ("full_time", "Tam-zamanlı (okul yok)"),
    ("dershane", "Dershane / etüt merkezi"),
]


def _next_grade_5c(grade_level: int | None, is_graduate: bool) -> str:
    if is_graduate:
        return "graduate"
    if grade_level is None:
        return "8"
    if grade_level == 12:
        return "graduate"
    if 5 <= grade_level < 12:
        return str(grade_level + 1)
    return str(grade_level)


def _invalidate_for_student_detail(teacher_id: int, student_id: int) -> list[str]:
    return [
        f"teacher:{teacher_id}:students:{student_id}",
        f"teacher:{teacher_id}:students:{student_id}:promote-form",
        f"teacher:{teacher_id}:students:{student_id}:focus",
        f"teacher:{teacher_id}:students:{student_id}:dna",
        f"teacher:{teacher_id}:students:{student_id}:review",
        f"teacher:{teacher_id}:students:{student_id}:goals",
        f"teacher:{teacher_id}:students:{student_id}:week",
        f"teacher:{teacher_id}:students",
    ]


@router.get(
    "/students/{student_id}/promote-form",
    response_model=PromoteFormResponse,
)
def teacher_promote_form_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Sınıf Yükselt formu için seçenekler + mevcut profil.

    Eşdeğer Jinja: app/routes/teacher_students.py:273 (promote_student_form).
    """
    from app.models.user import GRADUATE_MODE_LABELS, TRACK_LABELS

    student = _get_owned_student(db, student_id, user.id)
    years = (
        db.query(AcademicYear)
        .filter(AcademicYear.teacher_id == user.id)
        .order_by(AcademicYear.name.desc())
        .all()
    )
    suggested_year_id: int | None = None
    if student.academic_year and student.academic_year.start_year is not None:
        cur_start = student.academic_year.start_year
        candidates = [y for y in years if y.start_year and y.start_year > cur_start]
        if candidates:
            suggested_year_id = min(candidates, key=lambda y: y.start_year).id

    curriculum_labels = {
        "lgs": "LGS Müfredatı",
        "klasik_lise": "Klasik Lise",
        "maarif_lise": "Maarif Modeli",
    }
    cm = student.effective_curriculum_model
    cm_value = cm.value if cm else None
    track_value = student.track.value if student.track else None
    track_label = TRACK_LABELS.get(student.track) if student.track else None
    grad_mode_value = (
        student.graduate_mode.value
        if (student.is_graduate and student.graduate_mode)
        else None
    )

    return PromoteFormResponse(
        student_id=student.id,
        student_name=student.full_name,
        current_grade_label=student.display_grade_label,
        current_track=track_value,
        current_track_label=track_label,
        current_curriculum_model=cm_value,
        current_curriculum_label=curriculum_labels.get(cm_value) if cm_value else None,
        current_exam_label=student.effective_exam_label,
        current_graduate_mode=grad_mode_value,
        current_academic_year_name=(
            student.academic_year.name if student.academic_year else None
        ),
        entry_year_grade9=student.entry_year_grade9,
        is_graduate=bool(student.is_graduate),
        years=[
            PromoteYearOption(id=y.id, name=y.name, start_year=y.start_year)
            for y in years
        ],
        suggested_year_id=suggested_year_id,
        suggested_grade=_next_grade_5c(student.grade_level, student.is_graduate),
        grade_choices=[PromoteChoice(value=v, label=l) for v, l in _GRADE_CHOICES_5C],
        track_choices=[PromoteChoice(value=v, label=l) for v, l in _TRACK_CHOICES_5C],
        graduate_mode_choices=[
            PromoteChoice(value=v, label=l) for v, l in _GRADUATE_MODE_CHOICES_5C
        ],
    )


@router.post(
    "/students/{student_id}/promote",
    response_model=MutationResponse[PromoteResult],
)
def teacher_promote_v2(
    student_id: int,
    body: PromoteBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrenciyi yeni sınıfa/akademik yıla taşı.

    Eşdeğer Jinja: app/routes/teacher_students.py:325 (promote_student).
    Kitap kütüphanesi ve görev tarihçesi korunur — sadece profil alanları
    güncellenir. 11-12 ve mezun için track zorunlu; mezun için graduate_mode
    zorunlu. Müfredat modeli akademik yıl + sınıf + (override) entry_year'dan
    türetilir.
    """
    from app.models.curriculum import derive_curriculum_model
    from app.models.user import GRADUATE_MODE_LABELS, TRACK_LABELS

    student = _get_owned_student(db, student_id, user.id)

    grade_raw = body.grade
    if grade_raw == "graduate":
        new_grade: int | None = None
        new_is_graduate = True
    else:
        try:
            new_grade = int(grade_raw)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error": "validation",
                    "code": "invalid_grade",
                    "message": "Sınıf değeri geçersiz.",
                },
            )
        new_is_graduate = False

    track_required = new_is_graduate or (new_grade is not None and new_grade >= 11)
    track_enum: Track | None = None
    if body.track:
        try:
            track_enum = Track(body.track)
        except ValueError:
            track_enum = None
    if track_required and track_enum is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "track_required",
                "message": "11. sınıf, 12. sınıf ve mezunlar için alan zorunlu.",
            },
        )

    graduate_mode_enum: GraduateMode | None = None
    if body.graduate_mode:
        try:
            graduate_mode_enum = GraduateMode(body.graduate_mode)
        except ValueError:
            graduate_mode_enum = None
    if new_is_graduate and graduate_mode_enum is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "graduate_mode_required",
                "message": "Mezun öğrenciler için çalışma şekli zorunlu.",
            },
        )

    parsed_year_id: int | None = body.academic_year_id
    if parsed_year_id is not None:
        owns = (
            db.query(AcademicYear)
            .filter(
                AcademicYear.id == parsed_year_id,
                AcademicYear.teacher_id == user.id,
            )
            .first()
        )
        if not owns:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error": "validation",
                    "code": "invalid_academic_year",
                    "message": "Akademik yıl bulunamadı veya sizin değil.",
                },
            )

    entry_year = body.entry_year_grade9
    if entry_year is not None and not (2000 <= entry_year <= 2100):
        entry_year = None

    prev_snapshot = grade_period_service.snapshot_of(student)
    grade_changed = (new_grade, new_is_graduate) != (
        student.grade_level, bool(student.is_graduate)
    )
    student.grade_level = new_grade
    student.is_graduate = new_is_graduate
    student.track = track_enum
    student.graduate_mode = graduate_mode_enum if new_is_graduate else None
    student.entry_year_grade9 = entry_year
    if parsed_year_id is not None:
        student.academic_year_id = parsed_year_id

    # Dönem damgası (P2) — sınıf yükseltme YENİ dönem açar; geçmiş yılın
    # görev/deneme/kitapları yerinde kalır, yalnız sınır kaydedilir.
    db.flush()
    db.expire(student, ["academic_year"])
    if grade_changed:
        grade_period_service.stamp_advance(
            db, student, previous_snapshot=prev_snapshot
        )
    else:
        grade_period_service.correct_current(db, student)

    db.commit()
    db.refresh(student)

    curriculum_labels = {
        "lgs": "LGS Müfredatı",
        "klasik_lise": "Klasik Lise",
        "maarif_lise": "Maarif Modeli",
    }
    new_cm = derive_curriculum_model(
        grade_level=new_grade,
        is_graduate=new_is_graduate,
        entry_year_grade9=entry_year,
        academic_year_start=(
            student.academic_year.start_year if student.academic_year else None
        ),
    )
    cm_label = curriculum_labels.get(new_cm.value) if new_cm else "—"

    msg = f"{student.full_name} → {student.display_grade_label}"
    if student.academic_year:
        msg += f" · {student.academic_year.name}"
    msg += f" · müfredat: {cm_label}"

    return MutationResponse[PromoteResult](
        data=PromoteResult(
            student_id=student.id,
            new_grade_label=student.display_grade_label,
            new_curriculum_label=cm_label or "—",
            new_track_label=TRACK_LABELS.get(student.track) if student.track else None,
            new_graduate_mode_label=(
                GRADUATE_MODE_LABELS.get(student.graduate_mode)
                if (student.is_graduate and student.graduate_mode)
                else None
            ),
            new_academic_year_name=(
                student.academic_year.name if student.academic_year else None
            ),
            message=msg,
        ),
        invalidate=_invalidate_for_student_detail(user.id, student.id),
    )


# =============================================================================
# Paket 3.5c — Odak (Focus) — read-only öğretmen görünümü
# =============================================================================


def _focus_session_to_row(s) -> FocusSessionRow:
    return FocusSessionRow(
        id=s.id,
        kind=s.kind.value if hasattr(s.kind, "value") else str(s.kind),
        started_at=s.started_at,
        ended_at=s.ended_at,
        planned_minutes=s.planned_minutes,
        actual_minutes=s.actual_minutes or 0,
        interrupted=bool(s.interrupted),
        label=s.label,
    )


@router.get(
    "/students/{student_id}/focus",
    response_model=TeacherFocusResponse,
)
def teacher_student_focus_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğretmen — öğrencinin pomodoro istatistikleri.

    Eşdeğer Jinja: app/routes/focus.py:291 (teacher_student_focus).
    Read-only: öğretmen seans başlatamaz/bitiremez.
    """
    from app.services.gamification import (
        compute_points,
        compute_streak,
        list_student_badges,
        longest_streak,
    )
    from app.services.pomodoro import (
        recent_sessions as svc_recent,
        today_summary as svc_today,
        total_work_minutes as svc_30d,
    )

    student = _get_owned_student(db, student_id, user.id)
    now = datetime.now(timezone.utc)
    summary = svc_today(db, student_id=student.id, now=now)
    recent = svc_recent(db, student_id=student.id, limit=20)
    streak = compute_streak(db, student_id=student.id, now=now)
    longest = longest_streak(db, student_id=student.id)
    points_bd = compute_points(db, student_id=student.id)
    points_total = points_bd.total if hasattr(points_bd, "total") else int(points_bd)
    badges_raw = list_student_badges(db, student_id=student.id)
    work_30 = svc_30d(db, student_id=student.id, since_days=30)

    badges: list[FocusBadge] = []
    for badge_def, rec in badges_raw:
        badges.append(FocusBadge(
            kind=str(badge_def.kind.value if hasattr(badge_def.kind, "value") else badge_def.kind),
            title=badge_def.title,
            emoji=badge_def.emoji,
            description=badge_def.description,
            earned_at=rec.earned_at,
        ))

    return TeacherFocusResponse(
        student_id=student.id,
        student_name=student.full_name,
        today_work_sessions=summary.work_sessions,
        today_work_minutes=summary.work_minutes,
        today_break_minutes=summary.break_minutes,
        today_interrupted_count=summary.interrupted_count,
        streak_days=streak,
        longest_streak=longest,
        points_total=points_total,
        work_minutes_30d=work_30,
        badges=badges,
        recent_sessions=[_focus_session_to_row(s) for s in recent],
    )


# =============================================================================
# Paket 3.5c — DNA (Çalışma profili + Tükenmişlik)
# =============================================================================


@router.get(
    "/students/{student_id}/dna",
    response_model=TeacherDnaResponse,
)
def teacher_student_dna_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğretmen — öğrencinin DNA profili + burnout sinyalleri + veliye mesaj
    önizleme.

    Eşdeğer Jinja: app/routes/dna.py:91 (teacher_student_dna).
    """
    from app.services.burnout import compute_burnout
    from app.services.dna_parent_message import build_dna_parent_message
    from app.services.event_triggers import _active_parents_for
    from app.services.study_dna import DAY_NAMES_TR, compute_profile

    student = _get_owned_student(db, student_id, user.id)
    now = datetime.now(timezone.utc)
    profile = compute_profile(db, student_id=student.id, now=now)
    burnout = compute_burnout(db, student_id=student.id, now=now)

    by_subject = [
        DnaSubjectRow(
            subject_id=sa.subject_id,
            subject_name=sa.subject_name,
            planned=sa.planned,
            completed=sa.completed,
            completion_rate=float(sa.completion_rate),
        )
        for sa in profile.by_subject
    ]
    trend = None
    if profile.trend is not None:
        trend = DnaTrendInfo(
            direction=profile.trend.direction,
            this_week_completed=profile.trend.this_week_completed,
            last_week_completed=profile.trend.last_week_completed,
            delta_pct=profile.trend.delta_pct,
        )
    signals = [
        BurnoutSignalRow(
            kind=s.kind,
            severity=s.severity,
            label=s.label,
            emoji=s.emoji,
            detail=s.detail,
            metric=s.metric,
        )
        for s in burnout.signals
    ]
    peak_day_name = None
    if profile.peak_day_idx is not None and 0 <= profile.peak_day_idx < 7:
        peak_day_name = DAY_NAMES_TR[profile.peak_day_idx]

    parents = _active_parents_for(db, student.id)
    parent_count = len(parents)
    parent_preview = build_dna_parent_message(
        student=student, teacher=user, burnout=burnout, profile=profile,
    )

    return TeacherDnaResponse(
        student_id=student.id,
        student_name=student.full_name,
        window_days=profile.window_days,
        has_enough_data=profile.has_enough_data,
        total_completed=profile.total_completed,
        total_planned=profile.total_planned,
        completion_rate=float(profile.completion_rate),
        chronotype=profile.chronotype,
        peak_hour=profile.peak_hour,
        peak_day_idx=profile.peak_day_idx,
        peak_day_name=peak_day_name,
        heatmap=profile.heatmap,
        morning_count=profile.morning_count,
        afternoon_count=profile.afternoon_count,
        evening_count=profile.evening_count,
        night_count=profile.night_count,
        weekend_count=profile.weekend_count,
        weekday_count=profile.weekday_count,
        by_subject=by_subject,
        trend=trend,
        hour_data_confidence=profile.hour_data_confidence,
        batch_completion_count=getattr(profile, "batch_completion_count", 0),
        fallback_scheduled_count=getattr(profile, "fallback_scheduled_count", 0),
        burnout_risk_score=burnout.risk_score,
        burnout_risk_level=burnout.risk_level,
        burnout_signals=signals,
        parent_count=parent_count,
        parent_message_preview=parent_preview,
    )


@router.post(
    "/students/{student_id}/dna/notify-parent",
    response_model=MutationResponse[DnaNotifyParentResult],
)
def teacher_student_dna_notify_v2(
    student_id: int,
    body: DnaNotifyParentBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """DNA panelinden veliye sayı destekli mesaj gönder.

    Eşdeğer Jinja: app/routes/dna.py:139 (teacher_student_dna_notify_parent).
    Mesaj boşsa 422; veli yoksa 422 no_active_parents; başarıda mevcut bildirim
    kuyruğuna düşer (email + WhatsApp).
    """
    from app.models import TeacherNoteToParent
    from app.services.event_triggers import _active_parents_for, on_teacher_note_created

    student = _get_owned_student(db, student_id, user.id)
    text = (body.body or "").strip()
    if not text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "empty_message",
                "message": "Mesaj boş olamaz.",
            },
        )
    if len(text) > 2000:
        text = text[:2000]

    parents = _active_parents_for(db, student.id)
    if not parents:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "no_active_parents",
                "message": "Bu öğrenciye bağlı aktif veli yok.",
            },
        )

    note = TeacherNoteToParent(
        student_id=student.id,
        teacher_id=user.id,
        body=text,
    )
    db.add(note)
    db.flush()
    on_teacher_note_created(db, note)
    db.commit()
    db.refresh(note)

    return MutationResponse[DnaNotifyParentResult](
        data=DnaNotifyParentResult(
            note_id=note.id,
            student_id=student.id,
            parent_count=len(parents),
        ),
        invalidate=[
            f"teacher:{user.id}:students:{student.id}:dna",
            f"teacher:{user.id}:students:{student.id}:parents",
        ],
    )


# =============================================================================
# Paket 3.5c — Tekrar (Review / FSRS)
# =============================================================================


@router.get(
    "/students/{student_id}/review",
    response_model=TeacherReviewResponse,
)
def teacher_student_review_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğretmen — öğrencinin tekrar kartları + müdahale önerileri.

    Eşdeğer Jinja: app/routes/review.py:117 (teacher_student_review).
    Subject listesi öğrencinin sınıf seviyesi + müfredat modeline göre
    filtrelenir. Struggle cards 0-100 skor + öğrenci envanterindeki uygun
    bölüm listesi ile döner.
    """
    from app.models import REVIEW_STATE_LABELS_TR, REVIEW_STATE_NEW, ReviewCard, Subject, Topic
    from app.services.review_scheduler import cards_breakdown, struggling_topics_for_student

    student = _get_owned_student(db, student_id, user.id)
    now = datetime.now(timezone.utc)
    breakdown = cards_breakdown(db, student_id=student.id, now=now)

    cards_q = (
        db.query(ReviewCard)
        .options(joinedload(ReviewCard.topic).joinedload(Topic.subject))
        .filter(ReviewCard.student_id == student.id)
        .order_by(
            (ReviewCard.state == REVIEW_STATE_NEW).desc(),
            ReviewCard.due_at.asc().nulls_first(),
        )
        .all()
    )
    cards = [
        ReviewCardRow(
            id=c.id,
            topic_id=c.topic_id,
            topic_name=c.topic.name if c.topic else "—",
            subject_id=c.topic.subject_id if (c.topic and c.topic.subject) else None,
            subject_name=c.topic.subject.name if (c.topic and c.topic.subject) else None,
            state=c.state,
            state_label=REVIEW_STATE_LABELS_TR.get(c.state, c.state),
            due_at=c.due_at,
            last_reviewed_at=c.last_reviewed_at,
            last_rating=c.last_rating,
            review_count=c.review_count,
            lapse_count=c.lapse_count,
            stability=float(c.stability),
            difficulty=float(c.difficulty),
        )
        for c in cards_q
    ]

    # Subject listesi — sınıf seviyesi + müfredat modeline göre filtreli
    from sqlalchemy import or_ as sa_or
    all_subjects = (
        db.query(Subject)
        .filter(
            sa_or(Subject.is_builtin.is_(True), Subject.teacher_id == user.id)
        )
        .order_by(Subject.order, Subject.name)
        .all()
    )
    student_cm = student.effective_curriculum_model
    seen: set[str] = set()
    subjects: list[ReviewSubjectOption] = []
    for s in all_subjects:
        if not s.covers_grade(student.grade_level, is_graduate=student.is_graduate):
            continue
        if student_cm and s.curriculum_model and s.curriculum_model != student_cm:
            continue
        if s.name in seen:
            continue
        seen.add(s.name)
        subjects.append(ReviewSubjectOption(id=s.id, name=s.name))

    # Struggle cards + uygun book sections
    struggling = struggling_topics_for_student(
        db, student_id=student.id, limit=8, min_score=10.0,
    )
    struggle_cards: list[StruggleCardRow] = []
    if struggling:
        topic_ids = [st.topic_id for st in struggling]
        rows = (
            db.query(BookSection)
            .options(joinedload(BookSection.book))
            .join(StudentBook, StudentBook.book_id == BookSection.book_id)
            .filter(
                StudentBook.student_id == student.id,
                StudentBook.archived_at.is_(None),   # P4: arşivliden öneri yok
                BookSection.topic_id.in_(topic_ids),
            )
            .all()
        )
        sections_by_topic: dict[int, list] = {}
        for sec in rows:
            sections_by_topic.setdefault(sec.topic_id, []).append(sec)

        for st in struggling:
            secs = sections_by_topic.get(st.topic_id, [])
            struggle_cards.append(StruggleCardRow(
                topic_id=st.topic_id,
                topic_name=st.topic_name,
                subject_id=st.subject_id,
                subject_name=st.subject_name,
                card_id=st.card_id,
                state=st.state,
                state_label=REVIEW_STATE_LABELS_TR.get(st.state, st.state),
                difficulty=float(st.difficulty),
                stability=float(st.stability),
                lapse_count=st.lapse_count,
                review_count=st.review_count,
                score=float(st.score),
                reasons=list(st.reasons),
                sections=[
                    StruggleSectionOption(
                        id=sec.id,
                        book_id=sec.book_id,
                        book_name=sec.book.name,
                        label=sec.label,
                        test_count=sec.test_count or 0,
                    )
                    for sec in secs
                ],
            ))

    return TeacherReviewResponse(
        student_id=student.id,
        student_name=student.full_name,
        grade_label=student.display_grade_label,
        exam_label=student.effective_exam_label,
        breakdown=ReviewBreakdownInfo(
            new=breakdown.new,
            learning=breakdown.learning,
            review=breakdown.review,
            relearning=breakdown.relearning,
            due_now=breakdown.due_now,
            total=breakdown.total,
            mastered=breakdown.mastered,
            new_waiting=breakdown.new_waiting,
            new_per_day=_review_new_per_day(),
        ),
        cards=cards,
        subjects=subjects,
        struggle_cards=struggle_cards,
    )


@router.post(
    "/students/{student_id}/review/seed",
    response_model=MutationResponse[ReviewSeedResult],
)
def teacher_student_review_seed_v2(
    student_id: int,
    body: ReviewSeedBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Seçilen konuları öğrenciye tekrar kartı olarak ekle (idempotent).

    2026-11-01: dersin TÜM konuları artık eklenmez (saha: 8. sınıfa tema
    başlıkları + 5-7. sınıf dahil 114 kart). `topic_ids` verilirse yalnız
    dersin aday listesindeki o konular; verilmezse yalnız ÖNERİLEN konular
    (çalışılmış / denemede yanlış / arşivde açık yanlış / koçun kapattığı).
    """
    from app.services.review_scheduler import seed_topics_for_student, topic_candidates

    student = _get_owned_student(db, student_id, user.id)
    subject = _review_subject_or_404(db, body.subject_id, user.id)
    now = datetime.now(timezone.utc)
    cands = topic_candidates(db, student=student, coach_id=user.id, subject_id=subject.id, now=now)
    allowed = {c.topic_id for c in cands}
    if body.topic_ids is None:
        wanted = [c.topic_id for c in cands if c.recommended]
        invalid = 0
        used_rec = True
    else:
        wanted = [t for t in body.topic_ids if t in allowed]
        invalid = len(set(body.topic_ids) - allowed)
        used_rec = False

    res = seed_topics_for_student(db, student=student, topic_ids=wanted, teacher=user)
    db.commit()

    return MutationResponse[ReviewSeedResult](
        data=ReviewSeedResult(
            subject_id=subject.id,
            subject_name=subject.name,
            added=res.added,
            skipped_existing=res.skipped_existing,
            skipped_invalid=invalid,
            used_recommended=used_rec,
        ),
        invalidate=[f"teacher:{user.id}:students:{student.id}:review"],
    )


def _review_new_per_day() -> int:
    from app.services.review_scheduler import NEW_CARDS_PER_DAY
    return NEW_CARDS_PER_DAY


def _review_subject_or_404(db: Session, subject_id: int, teacher_id: int):
    from sqlalchemy import or_ as sa_or
    from app.models import Subject

    subject = (
        db.query(Subject)
        .filter(
            Subject.id == subject_id,
            sa_or(Subject.is_builtin.is_(True), Subject.teacher_id == teacher_id),
        )
        .first()
    )
    if not subject:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "not_found", "code": "subject_not_found",
                    "message": "Ders bulunamadı."},
        )
    return subject


@router.get(
    "/students/{student_id}/review/candidates",
    response_model=ReviewCandidatesResponse,
)
def teacher_student_review_candidates_v2(
    student_id: int,
    subject_id: int = Query(...),
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Kart eklemeden önce: dersin konuları + hangisinin önerildiği ve neden."""
    from app.services.review_scheduler import topic_candidates

    student = _get_owned_student(db, student_id, user.id)
    subject = _review_subject_or_404(db, subject_id, user.id)
    cands = topic_candidates(
        db, student=student, coach_id=user.id, subject_id=subject.id,
        now=datetime.now(timezone.utc),
    )
    return ReviewCandidatesResponse(
        subject_id=subject.id,
        subject_name=subject.name,
        student_grade=student.grade_level,
        topics=[
            ReviewCandidateRow(
                topic_id=c.topic_id, name=c.name, grade_level=c.grade_level,
                unit_name=c.unit_name, tests_done=c.tests_done,
                exam_wrong=c.exam_wrong, open_wrong=c.open_wrong, closed=c.closed,
                recommended=c.recommended, reasons=list(c.reasons),
                card_id=c.card_id, card_state=c.card_state,
            )
            for c in cands
        ],
        recommended_count=sum(1 for c in cands if c.recommended and c.card_id is None),
        new_per_day=_review_new_per_day(),
    )


@router.post(
    "/students/{student_id}/review/cards/delete",
    response_model=MutationResponse[ReviewCardsActionResult],
)
def teacher_student_review_cards_delete_v2(
    student_id: int,
    body: ReviewCardIdsBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Seçili tekrar kartlarını (geçmişleriyle) sil."""
    from app.services.review_scheduler import delete_cards

    student = _get_owned_student(db, student_id, user.id)
    n = delete_cards(db, student_id=student.id, card_ids=body.card_ids)
    db.commit()
    return MutationResponse[ReviewCardsActionResult](
        data=ReviewCardsActionResult(count=n),
        invalidate=[f"teacher:{user.id}:students:{student.id}:review"],
    )


@router.post(
    "/students/{student_id}/review/cards/reopen",
    response_model=MutationResponse[ReviewCardsActionResult],
)
def teacher_student_review_cards_reopen_v2(
    student_id: int,
    body: ReviewCardIdsBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Kalıcı olmuş kartları yeniden tekrar kuyruğuna al."""
    from app.services.review_scheduler import reopen_cards

    student = _get_owned_student(db, student_id, user.id)
    n = reopen_cards(db, student_id=student.id, card_ids=body.card_ids,
                     now=datetime.now(timezone.utc))
    db.commit()
    return MutationResponse[ReviewCardsActionResult](
        data=ReviewCardsActionResult(count=n),
        invalidate=[f"teacher:{user.id}:students:{student.id}:review"],
    )


# =============================================================================
# Paket 3.5c — Hedefler (Goals)
# =============================================================================


def _goal_node_to_row(node, *, kind_labels, kind_emojis) -> GoalNodeRow:
    g = node.goal
    return GoalNodeRow(
        id=g.id,
        parent_id=g.parent_id,
        kind=g.kind.value,
        kind_label=kind_labels.get(g.kind, g.kind.value),
        kind_emoji=kind_emojis.get(g.kind, "⭐"),
        status=g.status.value,
        title=g.title,
        description=g.description,
        target_value=g.target_value,
        current_value=g.current_value,
        unit=g.unit,
        target_date=g.target_date.isoformat() if g.target_date else None,
        is_auto_generated=bool(g.is_auto_generated),
        progress_pct=g.progress_pct,
        aggregated_pct=node.aggregated_pct,
        achieved_count=node.achieved_count,
        total_count=node.total_count,
        achieved_at=g.achieved_at,
        created_at=g.created_at,
        children=[
            _goal_node_to_row(c, kind_labels=kind_labels, kind_emojis=kind_emojis)
            for c in node.children
        ],
    )


def _filter_personal_goal_roots(roots):
    """EXAM_TARGET + auto-generated SUBJECT'leri gizle (goals.py:149 paritesi)."""
    from app.models import GoalKind

    out = []
    for r in roots:
        g = r.goal
        if g.kind == GoalKind.EXAM_TARGET and g.is_auto_generated:
            continue
        if g.kind == GoalKind.SUBJECT and g.is_auto_generated:
            continue
        out.append(r)
    return out


@router.get(
    "/students/{student_id}/goals",
    response_model=TeacherGoalsResponse,
)
def teacher_student_goals_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğretmen — müfredat ilerleme + kişisel hedef ağacı.

    Eşdeğer Jinja: app/routes/goals.py:194 (teacher_student_goals).
    Otomatik üretilmiş EXAM_TARGET / SUBJECT'ler ağaçtan gizlenir.
    """
    from app.models import GOAL_KIND_EMOJIS, GOAL_KIND_LABELS_TR, GoalKind
    from app.services.goals import build_tree, student_goal_summary
    from app.services.goals_progress import (
        compute_overall_progress,
        compute_subject_progress,
        list_active_topic_progress,
    )

    student = _get_owned_student(db, student_id, user.id)

    topics = list_active_topic_progress(db, student_id=student.id)
    subjects_progress = compute_subject_progress(topics)
    overall = compute_overall_progress(subjects_progress)

    finished = 0
    for sp in subjects_progress:
        for t in sp.topics:
            if t.progress_pct >= 100:
                finished += 1

    roots = build_tree(db, student_id=student.id, include_abandoned=True)
    personal = _filter_personal_goal_roots(roots)

    summary_dict = student_goal_summary(db, student_id=student.id)
    raw_next = summary_dict.get("next_target_date")
    next_iso = (
        raw_next if isinstance(raw_next, str)
        else raw_next.isoformat() if raw_next is not None
        else None
    )

    return TeacherGoalsResponse(
        student_id=student.id,
        student_name=student.full_name,
        subjects=[
            GoalSubjectProgressRow(
                subject_id=sp.subject_id,
                subject_name=sp.subject_name,
                total_completed=sp.total_completed,
                total_target=sp.total_target,
                progress_pct=sp.progress_pct,
                topics=[
                    GoalTopicProgressRow(
                        section_id=t.section_id,
                        section_label=t.section_label,
                        book_id=t.book_id,
                        book_name=t.book_name,
                        completed_tests=t.completed_tests,
                        target_tests=t.target_tests,
                        progress_pct=t.progress_pct,
                    )
                    for t in sp.topics
                ],
            )
            for sp in subjects_progress
        ],
        topic_count=len(topics),
        overall_pct=overall,
        roots=[
            _goal_node_to_row(
                r,
                kind_labels=GOAL_KIND_LABELS_TR,
                kind_emojis=GOAL_KIND_EMOJIS,
            )
            for r in personal
        ],
        summary=GoalSummaryInfo(
            total=summary_dict.get("total", 0),
            active=summary_dict.get("active", 0),
            achieved=summary_dict.get("achieved", 0),
            abandoned=summary_dict.get("abandoned", 0),
            overall_pct=summary_dict.get("overall_pct"),
            next_target_date=next_iso,
        ),
        finished_topic_count=finished,
        kind_options=[
            PromoteChoice(value=k.value, label=GOAL_KIND_LABELS_TR.get(k, k.value))
            for k in GoalKind
        ],
    )


@router.post(
    "/students/{student_id}/goals",
    response_model=MutationResponse[GoalNodeRow],
)
def teacher_create_goal_v2(
    student_id: int,
    body: TeacherGoalCreateBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğretmen yeni hedef oluştur (her kind dahil EXAM_TARGET).

    Eşdeğer Jinja: app/routes/goals.py:268 (teacher_create_goal).
    title boş→422 invalid_title; target_date geçersiz→422 invalid_date.
    """
    from app.models import GOAL_KIND_EMOJIS, GOAL_KIND_LABELS_TR, GoalKind
    from app.services.goals import build_tree, create_goal

    student = _get_owned_student(db, student_id, user.id)

    title = (body.title or "").strip()
    if not title:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "invalid_title",
                "message": "Başlık boş olamaz.",
            },
        )
    target_date_parsed: date | None = None
    if body.target_date:
        try:
            target_date_parsed = date.fromisoformat(body.target_date)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error": "validation",
                    "code": "invalid_date",
                    "message": "Tarih formatı geçersiz. YYYY-MM-DD bekleniyor.",
                },
            )

    try:
        kind_enum = GoalKind(body.kind)
    except ValueError:
        kind_enum = GoalKind.CUSTOM

    try:
        g = create_goal(
            db, student=student, kind=kind_enum, title=title,
            parent_id=body.parent_id,
            description=body.description,
            target_value=body.target_value,
            current_value=body.current_value,
            unit=(body.unit or "").strip() or None,
            target_date=target_date_parsed,
            created_by_user_id=user.id,
        )
    except (ValueError, PermissionError) as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "goal_create_failed",
                "message": str(e),
            },
        )

    # Roots'tan kendi node'unu bul — children + aggregated_pct dolu olsun
    roots = build_tree(db, student_id=student.id, include_abandoned=True)
    found_node = None

    def _find(node):
        nonlocal found_node
        if node.goal.id == g.id:
            found_node = node
            return
        for c in node.children:
            _find(c)
            if found_node is not None:
                return

    for r in roots:
        _find(r)
        if found_node is not None:
            break

    if found_node is None:
        raise HTTPException(status_code=500, detail="goal node missing after create")

    return MutationResponse[GoalNodeRow](
        data=_goal_node_to_row(
            found_node,
            kind_labels=GOAL_KIND_LABELS_TR,
            kind_emojis=GOAL_KIND_EMOJIS,
        ),
        invalidate=[f"teacher:{user.id}:students:{student.id}:goals"],
    )


def _get_owned_goal_for_teacher(db: Session, goal_id: int, teacher_id: int):
    from app.models import StudentGoal, User as UserModel

    g = db.get(StudentGoal, goal_id)
    if g is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "not_found",
                "code": "goal_not_found",
                "message": "Hedef bulunamadı.",
            },
        )
    student = db.get(UserModel, g.student_id)
    if not student or student.teacher_id != teacher_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "not_found",
                "code": "goal_not_found",
                "message": "Hedef bulunamadı.",
            },
        )
    return g, student


@router.patch(
    "/goals/{goal_id}",
    response_model=MutationResponse[TeacherGoalActionResult],
)
def teacher_update_goal_v2(
    goal_id: int,
    body: TeacherGoalUpdateBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğretmen — hedefi güncelle (title/desc/target/current/unit/target_date)."""
    from app.services.goals import update_goal

    g, student = _get_owned_goal_for_teacher(db, goal_id, user.id)

    target_date_parsed: date | None = None
    if body.target_date:
        try:
            target_date_parsed = date.fromisoformat(body.target_date)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error": "validation",
                    "code": "invalid_date",
                    "message": "Tarih formatı geçersiz. YYYY-MM-DD bekleniyor.",
                },
            )

    update_goal(
        db, goal=g,
        title=(body.title.strip() if body.title is not None and body.title.strip() else None),
        description=(body.description if body.description is not None else None),
        target_value=body.target_value,
        current_value=body.current_value,
        unit=(body.unit.strip() if body.unit else None),
        target_date=target_date_parsed,
    )
    return MutationResponse[TeacherGoalActionResult](
        data=TeacherGoalActionResult(
            goal_id=g.id, student_id=student.id, status=g.status.value,
        ),
        invalidate=[f"teacher:{user.id}:students:{student.id}:goals"],
    )


@router.post(
    "/goals/{goal_id}/achieve",
    response_model=MutationResponse[TeacherGoalActionResult],
)
def teacher_achieve_goal_v2(
    goal_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    from app.services.goals import mark_achieved

    g, student = _get_owned_goal_for_teacher(db, goal_id, user.id)
    mark_achieved(db, goal=g)
    return MutationResponse[TeacherGoalActionResult](
        data=TeacherGoalActionResult(
            goal_id=g.id, student_id=student.id, status=g.status.value,
        ),
        invalidate=[f"teacher:{user.id}:students:{student.id}:goals"],
    )


@router.post(
    "/goals/{goal_id}/abandon",
    response_model=MutationResponse[TeacherGoalActionResult],
)
def teacher_abandon_goal_v2(
    goal_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    from app.services.goals import mark_abandoned

    g, student = _get_owned_goal_for_teacher(db, goal_id, user.id)
    mark_abandoned(db, goal=g)
    return MutationResponse[TeacherGoalActionResult](
        data=TeacherGoalActionResult(
            goal_id=g.id, student_id=student.id, status=g.status.value,
        ),
        invalidate=[f"teacher:{user.id}:students:{student.id}:goals"],
    )


@router.delete(
    "/goals/{goal_id}",
    response_model=MutationResponse[TeacherGoalActionResult],
)
def teacher_delete_goal_v2(
    goal_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    from app.services.goals import delete_goal

    g, student = _get_owned_goal_for_teacher(db, goal_id, user.id)
    sid = student.id
    delete_goal(db, goal=g)
    return MutationResponse[TeacherGoalActionResult](
        data=TeacherGoalActionResult(goal_id=goal_id, student_id=sid, deleted=True),
        invalidate=[f"teacher:{user.id}:students:{sid}:goals"],
    )


@router.post(
    "/students/{student_id}/goals/seed-exam",
    response_model=MutationResponse[TeacherGoalActionResult],
)
def teacher_seed_exam_goals_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrencinin sınav hedefinden otomatik subject ağacı türet (idempotent)."""
    from app.services.goals_auto import seed_for_exam_target

    student = _get_owned_student(db, student_id, user.id)
    result = seed_for_exam_target(
        db, student=student, created_by_user_id=user.id,
    )
    if result.get("exam_target") is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "no_exam_target",
                "message": "Önce öğrenciye sınav hedefi (exam_target) tanımla.",
            },
        )
    if result.get("skipped_existing"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "conflict",
                "code": "already_seeded",
                "message": "Bu öğrenciye zaten otomatik hedef ağacı kurulu.",
            },
        )
    return MutationResponse[TeacherGoalActionResult](
        data=TeacherGoalActionResult(goal_id=0, student_id=student.id, status="active"),
        invalidate=[f"teacher:{user.id}:students:{student.id}:goals"],
    )


# =============================================================================
# Paket 3.5d.1 — Analitik (30 gün trend + ders bazlı)
# =============================================================================


_TR_MONTHS_SHORT = [
    "Oca", "Şub", "Mar", "Nis", "May", "Haz",
    "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara",
]


def _format_trend_label(d: date) -> str:
    return f"{d.day:02d} {_TR_MONTHS_SHORT[d.month - 1]}"


class ExamReadinessBook(BaseModel):
    name: str
    remaining: int


class ExamReadinessSubject(BaseModel):
    subject_id: int
    subject_name: str
    status: str                      # ok | late | stalled | early | done
    goal: str = ""
    active_books: list[ExamReadinessBook]
    dropped_books: list[str]
    finished_books: list[str]
    remaining_tests: int
    remaining_topics: int
    pace: float
    pace_days: int
    solved_window: int
    finish_date: date | None
    target_date: date | None
    days_late: int | None
    required_pace: float | None


class ExamReadinessResponse(BaseModel):
    exam_date: date | None
    target_date: date | None
    days_to_exam: int | None
    subjects: list[ExamReadinessSubject]


@router.get("/students/{student_id}/exam-readiness", response_model=ExamReadinessResponse)
def teacher_student_exam_readiness_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Sınava hazırlık — ders bazlı, aktif kaynak modeli (exam_readiness)."""
    from app.services.exam_readiness import compute_readiness

    student = _get_owned_student(db, student_id, user.id)
    today = date.today()
    rd = compute_readiness(db, student, today)
    out = []
    for sr in rd.subjects:
        days_left_target = (sr.target_date - today).days if sr.target_date else None
        need = (sr.remaining_tests / days_left_target) if days_left_target and days_left_target > 0 else None
        out.append(ExamReadinessSubject(
            subject_id=sr.subject_id, subject_name=sr.subject_name, status=sr.status, goal=sr.goal,
            active_books=[ExamReadinessBook(**b) for b in sr.active_books],
            dropped_books=sr.dropped_books, finished_books=sr.finished_books,
            remaining_tests=sr.remaining_tests, remaining_topics=sr.remaining_topics,
            pace=round(sr.pace, 2), pace_days=sr.pace_days, solved_window=sr.solved_window,
            finish_date=sr.finish_date, target_date=sr.target_date, days_late=sr.days_late,
            required_pace=round(need, 2) if need is not None else None,
        ))
    return ExamReadinessResponse(
        exam_date=rd.exam_date, target_date=rd.target_date,
        days_to_exam=(rd.exam_date - today).days if rd.exam_date else None,
        subjects=out,
    )


@router.get(
    "/students/{student_id}/analytics",
    response_model=TeacherStudentAnalyticsResponse,
)
def teacher_student_analytics_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrenci analitik sekmesi (koç). Hesap `build_student_analytics`'te — öğrenci Gelişim
    sayfası da aynı fonksiyonu kullanır (sayılar iki yüzde birebir)."""
    student = _get_owned_student(db, student_id, user.id)
    return build_student_analytics(db, student, user.id)


def build_student_analytics(db: Session, student: User, coach_id: int | None):
    """Öğrenci analitik sekmesi — 30 gün trend + ders bazlı dağılım.

    Eşdeğer Jinja: app/routes/teacher_student_detail.py:65-72 (trend serileri) +
    app/services/analytics.py:489 (subject_breakdown).
    """
    from app.services.analytics import (
        consistency_score,
        daily_activity_flag_series,
        daily_completed_series,
        daily_planned_series,
        student_snapshot,
        subject_breakdown,
    )
    from app.models.curriculum import EXAM_SECTION_LABELS, ExamSection
    from app.models.exam_result import ExamResult

    today = date.today()

    # --- 30 gün TEST trendi (mevcut) — yalnız soru bankası ---
    completed = daily_completed_series(db, student.id, today, 30, tests_only=True)
    planned = daily_planned_series(db, student.id, today, 30, tests_only=True)
    days = sorted(completed.keys())
    trend = [
        AnalyticsTrendPoint(date=d.isoformat(), label=_format_trend_label(d),
                            completed=completed[d], planned=planned[d])
        for d in days
    ]

    # --- Ders bazlı ilerleme (mevcut) ---
    raw_subjects = subject_breakdown(db, student.id)
    subjects = [
        AnalyticsSubjectRow(
            subject_id=row["subject_id"], name=row["name"], total=row["total"],
            completed=row["completed"], reserved=row["reserved"], remaining=row["remaining"],
            percent_done=row["percent_done"], percent_reserved=row["percent_reserved"],
            last_completed_at=row["last_completed_at"],
        )
        for row in raw_subjects
    ]

    # --- Snapshot: tempo + projeksiyon + uyarılar ---
    snap = student_snapshot(db, student, today=today)
    proj = snap.projection

    # Aktif gün + en uzun seri (son 30 gün)
    flags30 = daily_activity_flag_series(db, student.id, today, 30)
    active_days_30 = sum(1 for v in flags30.values() if v)
    longest = cur = 0
    for d in sorted(flags30.keys()):
        if flags30[d]:
            cur += 1
            longest = max(longest, cur)
        else:
            cur = 0

    is_pool = getattr(student, "program_mode", None) == "havuz"
    if is_pool:
        # Havuz: her dönem günü programlıdır (yapılmayan kap silindiği için görev günü yanıltır)
        from app.services import pool_metrics
        _c30 = pool_metrics.consistency(db, student.id, today, 30)
        cons30 = _c30 if _c30 is not None else 0.0
    else:
        cons30 = consistency_score(db, student.id, today, 30)
    summary = AnalyticsSummary(
        rate_7d=round(snap.rate_7d, 2),
        rate_30d=round(snap.rate_30d, 2),
        consistency_7d_pct=round(snap.consistency_7d * 100),
        consistency_30d_pct=round(cons30 * 100),
        hit_rate_7d_pct=min(100, round(snap.hit_rate_7d * 100)),
        active_days_30=active_days_30,
        longest_streak_30=longest,
        worst_warning_level=snap.worst_warning_level,
    )

    # --- Haftalık tamamlama trendi (son ~10 hafta) ---
    wk_c = daily_completed_series(db, student.id, today, 70, tests_only=True)
    wk_p = daily_planned_series(db, student.id, today, 70, tests_only=True)
    wk_buckets: dict[date, dict[str, int]] = {}
    for d in wk_p:
        mon = d - timedelta(days=d.weekday())
        b = wk_buckets.setdefault(mon, {"planned": 0, "completed": 0})
        b["planned"] += wk_p[d]
        b["completed"] += wk_c.get(d, 0)
    weekly_trend = []
    pool_ranges = []
    if is_pool:
        from app.services import pool_metrics
        pool_ranges = [r for r in pool_metrics.period_ranges(db, student.id, today)
                       if r[2] >= today - timedelta(days=69)]
    first_pool = pool_ranges[0][1] if pool_ranges else None
    for mon in sorted(wk_buckets.keys()):
        if first_pool is not None and mon + timedelta(days=6) >= first_pool:
            continue  # havuz dönemine giren haftalar aşağıda dönem olarak eklenir
        b = wk_buckets[mon]
        pct = round(100 * b["completed"] / b["planned"]) if b["planned"] > 0 else 0
        weekly_trend.append(AnalyticsWeekPoint(
            week_start=mon.isoformat(), label=_format_trend_label(mon),
            planned=b["planned"], completed=b["completed"], pct=pct))
    for p_, a_, b_ in pool_ranges:
        # Havuz dönemi = bir nokta: planlanan = havuza yazılan birim, tamamlanan = yapılan birim
        from app.services import pool_mode as _pm
        sm_ = _pm.period_summary(db, p_, today)
        weekly_trend.append(AnalyticsWeekPoint(
            week_start=a_.isoformat(), label=f"{_format_trend_label(a_)} dönemi",
            planned=sm_.total_units, completed=sm_.done_units, pct=sm_.pct, kind="donem"))

    # --- Aktivite takvimi (son 35 gün) ---
    flags35 = daily_activity_flag_series(db, student.id, today, 35)
    plan35 = daily_planned_series(db, student.id, today, 35, tests_only=False)
    pool35: set = set()
    if is_pool:
        from app.services import pool_metrics
        pool35 = pool_metrics.pool_days(db, student.id, today - timedelta(days=34), today, today)
    activity_calendar = [
        AnalyticsDayFlag(date=d.isoformat(), weekday=d.weekday(),
                         active=flags35[d], has_plan=plan35.get(d, 0) > 0 or d in pool35)
        for d in sorted(flags35.keys())
    ]

    # --- Haftanın günleri performansı (DOW) ---
    _DOW = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]
    dow_performance = [
        AnalyticsDow(weekday=i, label=_DOW[i],
                     avg_completed=round(proj.dow_rates.get(i, 0.0), 1),
                     hit_pct=min(100, round(proj.dow_hit_rates.get(i, 0.0) * 100)),
                     measured=bool(proj.dow_hit_measured.get(i, False)))
        for i in range(7)
    ]

    # --- Sınava projeksiyon ---
    remaining_work = max(0, proj.total_tests - proj.completed)
    if remaining_work <= 0:
        pstatus = "green"
    elif proj.gap < 0:
        pstatus = "red" if abs(proj.gap) > remaining_work * 0.2 else "amber"
    elif proj.gap < remaining_work * 0.1:
        pstatus = "amber"
    else:
        pstatus = "green"
    projection = AnalyticsProjection(
        exam_label=student.effective_exam_label,
        exam_date=proj.exam_date.isoformat() if proj.exam_date else None,
        days_left=proj.days_left,
        total_tests=proj.total_tests,
        completed=proj.completed,
        remaining=remaining_work,
        projected_completable=proj.projected_completable,
        gap=proj.gap,
        rate_per_day=round(proj.rate_per_day, 2),
        required_rate=round(proj.required_rate, 2),
        confidence_level=proj.confidence_level,
        status=pstatus,
    )

    # --- Deneme net trendi (son 60 gün) ---
    def _sec_label(s):
        if s is None:
            return "Deneme"
        if isinstance(s, ExamSection):
            return EXAM_SECTION_LABELS.get(s, s.value.upper())
        return str(s).upper()

    def _sec_val(s):
        return s.value if hasattr(s, "value") else (str(s) if s else None)

    # P3 — analitik panosu bilinçli olarak ZAMAN PENCERELİ kalır (son 7/30/35
    # gün: tempo, haftalık trend, aktivite takvimi). "Son 30 gün" derken 30 günü
    # göstermeli. AMA deneme bloğu dönem-duyarlı deneme listesi/analiziyle
    # ÇELİŞMESİN diye güncel dönemin dışına taşmaz.
    _exam_win = grade_period_service.resolve_window(db, student.id, None)
    _exam_q = db.query(ExamResult).filter(
        ExamResult.student_id == student.id,
        ExamResult.exam_date >= today - timedelta(days=60),
    )
    if _exam_win.start is not None:
        _exam_q = _exam_q.filter(ExamResult.exam_date >= _exam_win.start)
    if _exam_win.end is not None:
        _exam_q = _exam_q.filter(ExamResult.exam_date <= _exam_win.end)
    exam_rows = (
        _exam_q.order_by(ExamResult.exam_date.desc(), ExamResult.created_at.desc())
        .limit(40).all()
    )
    from app.services import exam_scope as _es

    # Her denemenin KENDİ serisindeki bir öncekiyle farkı (seri = tür + genel/branş + ders).
    # Önceki deneme 60 günden eski olabilir → seri geçmişi dönem içinden okunur.
    _hist_q = db.query(ExamResult).filter(ExamResult.student_id == student.id)
    if _exam_win.start is not None:
        _hist_q = _hist_q.filter(ExamResult.exam_date >= _exam_win.start)
    if _exam_win.end is not None:
        _hist_q = _hist_q.filter(ExamResult.exam_date <= _exam_win.end)
    _by_series: dict[str, list] = {}
    for r in _hist_q.order_by(ExamResult.exam_date, ExamResult.id).all():
        _by_series.setdefault(_es.series_key(r), []).append(r)

    def _exam_point(r):
        sc = _es.exam_scope(r)
        key = _es.series_key(r)
        seq = _by_series.get(key, [])
        idx = next((i for i, x in enumerate(seq) if x.id == r.id), -1)
        prev = seq[idx - 1] if idx > 0 else None
        nets_ = [float(x.net) for x in seq if x.net is not None]
        qn = int((r.total_correct or 0) + (r.total_wrong or 0) + (r.total_blank or 0)) or None
        net = float(r.net) if r.net is not None else 0.0
        return AnalyticsExamPoint(
            title=r.title, exam_date=r.exam_date.isoformat() if r.exam_date else None,
            section_label=sc.series_label, net=net, series_key=key,
            is_general=(getattr(sc, "kind", None) == "genel"), questions=qn,
            delta=round(net - float(prev.net), 2) if (prev is not None and prev.net is not None) else None,
            prev_net=float(prev.net) if (prev is not None and prev.net is not None) else None,
            prev_date=prev.exam_date.isoformat() if (prev is not None and prev.exam_date) else None,
            series_count=len(seq),
            series_avg=round(sum(nets_) / len(nets_), 2) if nets_ else None,
        )

    exam_trend = [_exam_point(r) for r in exam_rows]
    exam_trend_delta = exam_trend[0].delta if exam_trend else None
    exam_trend_section = exam_trend[0].section_label if exam_trend and exam_trend[0].delta is not None else None

    warnings = [
        AnalyticsWarningItem(level=w.level, code=w.code, title=w.title, detail=w.detail)
        for w in snap.warnings
    ]

    # --- 2026-10-15: kaynak ayrımlı çalışma (kitaplı / kaynaksız / seansta) + müfredat ---
    from app.services.study_mix import compute_study_mix
    from app.services import curriculum_progress as _cp

    mx = compute_study_mix(db, student, today=today, days=30)
    mix_out = AnalyticsMix(
        window_days=mx.window_days, book_planned=mx.book.planned, book_completed=mx.book.completed,
        sourceless_planned=mx.sourceless.planned, sourceless_completed=mx.sourceless.completed,
        session_tests=mx.session_tests, total_tests=mx.total_tests, correct=mx.correct, wrong=mx.wrong,
        blank=mx.blank, tests_with_result=mx.tests_with_result,
        result_coverage_pct=mx.result_coverage_pct, accuracy_pct=mx.accuracy_pct,
    )
    subject_work = [
        AnalyticsSubjectWork(
            subject_id=w.subject_id, name=w.name, book_tests=w.book_tests,
            sourceless_tests=w.sourceless_tests, session_tests=w.session_tests, total=w.total,
            planned=w.planned, correct=w.correct, wrong=w.wrong, blank=w.blank,
            tests_with_result=w.tests_with_result, accuracy_pct=w.accuracy_pct,
            coverage_pct=w.coverage_pct, started_topics=w.started_topics, total_topics=w.total_topics,
            next_topic=w.next_topic, last_topic=w.last_topic,
        )
        for w in mx.subjects
    ]
    # --- 2026-12-07: tür tür çalışma (test · soru · sayfa · deneme · video · etkinlik) ---
    from app.services import work_summary as _ws

    def _work_out(bucket, days_, dominant=None):
        return AnalyticsWork(
            window_days=days_, gorev_total=bucket.gorev_total, gorev_done=bucket.gorev_done,
            gorev_pct=bucket.gorev_pct, extra_questions=bucket.extra_questions, dominant=dominant,
            kinds=[AnalyticsWorkKind(key=k.key, label=k.label, unit=k.unit, planned=k.planned,
                                     done=k.done, tasks=k.tasks, tasks_done=k.tasks_done)
                   for k in bucket.kind_list()],
        )

    work_out = work7_out = None
    try:
        w30 = _ws.compute_work(db, student, today=today, days=30)
        w7 = _ws.compute_work(db, student, today=today, days=7)
        work_out = _work_out(w30.total, 30, w30.dominant.key if w30.dominant else None)
        work7_out = _work_out(w7.total, 7, w7.dominant.key if w7.dominant else None)
        by_sid = {sw.subject_id: sw for sw in subject_work}
        for row in w30.subjects:
            sw = by_sid.get(row.subject_id)
            if sw is None:
                sw = AnalyticsSubjectWork(
                    subject_id=row.subject_id, name=row.name, book_tests=0, sourceless_tests=0,
                    session_tests=0, total=0, planned=0, correct=0, wrong=0, blank=0, tests_with_result=0)
                subject_work.append(sw)
            sw.work = _work_out(row.bucket, 30)
        subject_work.sort(key=lambda x: (x.subject_id == 0, -(x.work.gorev_total if x.work else 0), -x.total, x.name.lower()))
    except Exception:  # noqa: BLE001 — ek blok; analitiği düşürmez
        import logging
        logging.getLogger(__name__).exception("work_summary hesaplanamadı")

    dow_all = [
        AnalyticsDowAll(weekday=r.weekday, label=_DOW[r.weekday], avg_completed=r.avg_completed,
                        hit_pct=r.hit_pct, programmed_days=r.programmed_days)
        for r in mx.dow
    ]
    curriculum_out = None
    try:
        cpr = _cp.compute_curriculum_progress(db, student, coach_id)
        pj = cpr.projection
        curriculum_out = AnalyticsCurriculum(
            focus_grade=cpr.focus_grade, coverage_pct=cpr.overall_coverage_pct,
            started_topics=cpr.overall_started_topics, total_topics=cpr.overall_total_topics,
            cumulative_coverage_pct=cpr.cumulative_coverage_pct,
            cumulative_started_topics=cpr.cumulative_started_topics,
            cumulative_total_topics=cpr.cumulative_total_topics,
            verdict=pj.verdict if pj else None, days_to_exam=pj.days_to_exam if pj else None,
            remaining_topics=pj.remaining_topics if pj else None,
            pace_per_week=pj.pace_per_week if pj else None,
            projected_coverage_pct=pj.projected_coverage_pct if pj else None,
            target_kind=pj.target_kind if pj else None,
            target_date=pj.target_date if pj else None,
            target_label=pj.target_label if pj else None,
        )
    except Exception:  # noqa: BLE001 — müfredat bloğu best-effort
        curriculum_out = None

    return TeacherStudentAnalyticsResponse(
        work=work_out,
        work_7d=work7_out,
        mix=mix_out,
        subject_work=subject_work,
        dow_all=dow_all,
        curriculum=curriculum_out,
        program_mode=getattr(student, "program_mode", None) or "gun_gun",
        student_id=student.id,
        student_name=student.full_name,
        window_days=30,
        trend=trend,
        subjects=subjects,
        summary=summary,
        weekly_trend=weekly_trend,
        activity_calendar=activity_calendar,
        dow_performance=dow_performance,
        projection=projection,
        exam_trend=exam_trend,
        exam_trend_section=exam_trend_section,
        exam_trend_delta=exam_trend_delta,
        warnings=warnings,
    )


# =============================================================================
# Paket 3.5d.1 — Veliye Not Gönder (Veliler sekmesi)
# =============================================================================


@router.post(
    "/students/{student_id}/parent-note",
    response_model=MutationResponse[ParentNoteResult],
)
def teacher_send_parent_note_v2(
    student_id: int,
    body: ParentNoteBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrencinin tüm aktif velilerine özel not gönder.

    Eşdeğer Jinja: app/routes/teacher_student_detail.py:291 (send_parent_note).
    Validation: 10-2000 karakter. on_teacher_note_created tüm aktif veliler için
    bildirim üretir. ÖĞRENCİ bu notu görmez (gizlilik kuralı).
    """
    from app.models import TeacherNoteToParent
    from app.services.event_triggers import _active_parents_for, on_teacher_note_created

    student = _get_owned_student(db, student_id, user.id)
    text = (body.body or "").strip()
    if len(text) < 10:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "note_too_short",
                "message": "Not en az 10 karakter olmalıdır.",
            },
        )
    if len(text) > 2000:
        text = text[:2000]

    parents = _active_parents_for(db, student.id)
    parent_count = len(parents)
    if parent_count == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "validation",
                "code": "no_active_parents",
                "message": "Bu öğrenciye bağlı aktif veli yok.",
            },
        )

    note = TeacherNoteToParent(
        student_id=student.id,
        teacher_id=user.id,
        body=text,
    )
    db.add(note)
    db.flush()

    summary = on_teacher_note_created(db, note)
    db.commit()
    db.refresh(note)

    return MutationResponse[ParentNoteResult](
        data=ParentNoteResult(
            note_id=note.id,
            fired=int(summary.get("fired", 0)),
            parent_count=parent_count,
        ),
        invalidate=[
            f"teacher:{user.id}:students:{student.id}:parents",
        ],
    )


# =============================================================================
# Paket 3.5d.1 — Fleet panoları (Burnout + Review tüm-öğrenciler)
# =============================================================================


@router.get(
    "/burnout",
    response_model=TeacherBurnoutFleetResponse,
)
def teacher_burnout_fleet_v2(
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Tüm öğrenciler için tükenmişlik risk listesi.

    Eşdeğer Jinja: app/routes/dna.py:197 (teacher_burnout_dashboard).
    """
    from app.services.burnout import bulk_burnout_for_teacher

    now = datetime.now(timezone.utc)
    rows = bulk_burnout_for_teacher(db, teacher_id=user.id, now=now)

    healthy = sum(1 for r in rows if r["risk_level"] == "healthy")
    watch = sum(1 for r in rows if r["risk_level"] == "watch")
    warn = sum(1 for r in rows if r["risk_level"] == "warn")
    critical = sum(1 for r in rows if r["risk_level"] == "critical")

    return TeacherBurnoutFleetResponse(
        rows=[
            TeacherBurnoutFleetRow(
                student_id=r["student"].id,
                full_name=r["student"].full_name,
                risk_score=r["risk_score"],
                risk_level=r["risk_level"],
                signal_count=r["signal_count"],
                is_active=bool(r["student"].is_active),
            )
            for r in rows
        ],
        healthy_count=healthy,
        watch_count=watch,
        warn_count=warn,
        critical_count=critical,
    )


@router.get(
    "/review",
    response_model=TeacherReviewFleetResponse,
)
def teacher_review_fleet_v2(
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Tüm öğrenciler için tekrar (FSRS) yükü.

    Eşdeğer Jinja: app/routes/review.py:300 (teacher_review_dashboard).
    """
    from app.services.review_scheduler import teacher_review_load

    now = datetime.now(timezone.utc)
    rows = teacher_review_load(db, teacher_id=user.id, now=now)

    total_due = sum(int(r.get("due_now", 0)) for r in rows)
    total_cards = sum(int(r.get("total", 0)) for r in rows)

    return TeacherReviewFleetResponse(
        rows=[
            TeacherReviewFleetRow(
                student_id=r["student"].id,
                full_name=r["student"].full_name,
                due_now=int(r.get("due_now", 0)),
                total=int(r.get("total", 0)),
                is_active=bool(r["student"].is_active),
            )
            for r in rows
        ],
        total_due=total_due,
        total_cards=total_cards,
    )


# =============================================================================
# Paket 3.5d.2 — Dashboard warnings-feed
# =============================================================================


@router.get(
    "/dashboard/warnings-feed",
    response_model=DashboardWarningsFeedResponse,
)
def teacher_dashboard_warnings_feed_v2(
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Tüm öğrencilerin aktif uyarı listesi (öncelik sıralı, üst N).

    Eşdeğer Jinja: teacher_dashboard.py top_warnings — öğrenci için
    student_snapshot.warnings, sonra severity sıralı liste.
    """
    from app.services.warning_state_service import reconcile_states

    now = datetime.now(timezone.utc)

    def _aw(dt):
        return dt if (dt is None or dt.tzinfo) else dt.replace(tzinfo=timezone.utc)

    today = date.today()
    # YALNIZ AKTİF öğrenci — koçluğu sonlandırılan (pasif) öğrenci uyarı akışına
    # girmez (bayat "program yok / 3 gün boş" uyarıları koçun ekranında kalmaz;
    # velisine zaten bildirim gitmiyor).
    students = (
        db.query(User)
        .filter(User.teacher_id == user.id, User.role == UserRole.STUDENT,
                User.is_active.is_(True))
        .order_by(User.full_name)
        .all()
    )
    level_rank = {"red": 0, "amber": 1, "green": 2}
    raw: list[tuple[User, object]] = []
    present_keys: set[tuple[int, str]] = set()
    for s in students:
        sn = student_snapshot(db, s, today=today)
        for w in sn.warnings:
            raw.append((s, w))
            present_keys.add((s.id, w.code))

    # Tazelik + erteleme durumlarını canlı uyarılarla uzlaştır (first_seen yaz,
    # koşulu düzelenleri sil). GET ama durum izleme yan etkisi — commit edilir.
    states = reconcile_states(db, actor_id=user.id, present_keys=present_keys, now=now)
    db.commit()

    active: list[DashboardWarningRow] = []
    snoozed: list[DashboardWarningRow] = []
    for s, w in raw:
        st = states[(s.id, w.code)]
        age_days = max(0, (now - _aw(st.first_seen_at)).days)
        snz = _aw(st.snooze_until)
        is_snoozed = bool(snz and snz > now)
        link, label = warning_link(s.id, w.code)
        row = DashboardWarningRow(
            student_id=s.id, student_name=s.full_name, level=w.level, code=w.code,
            title=w.title, detail=w.detail, is_paused=_pause_silences(s),
            age_days=age_days, snoozed=is_snoozed, snooze_until=st.snooze_until,
            evidence=warning_evidence(w), link=link, link_label=label,
        )
        (snoozed if is_snoozed else active).append(row)

    active.sort(key=lambda r: (level_rank.get(r.level, 9), r.student_name.lower()))
    snoozed.sort(key=lambda r: (level_rank.get(r.level, 9), r.student_name.lower()))
    return DashboardWarningsFeedResponse(
        rows=active[:200], snoozed_rows=snoozed[:100],
        total=len(active), snoozed_count=len(snoozed),
    )


@router.post("/dashboard/warnings/ack", response_model=MutationResponse[dict])
def teacher_warning_ack_v2(
    body: WarningAckBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Uyarıyı 'gördüm/ertele' — N gün aktif akıştan gizler (koşul sürerse geri döner)."""
    from app.services.warning_state_service import set_snooze

    _get_owned_student(db, body.student_id, user.id)  # sahiplik 404
    set_snooze(db, actor_id=user.id, student_id=body.student_id,
               code=body.code, days=body.snooze_days)
    db.commit()
    return MutationResponse[dict](
        data={"ok": True},
        invalidate=[f"teacher:{user.id}:dashboard:warnings-feed"],
    )


@router.post("/dashboard/warnings/unack", response_model=MutationResponse[dict])
def teacher_warning_unack_v2(
    body: WarningUnackBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Erteleme/gördüm geri al → uyarı aktif akışa döner."""
    from app.services.warning_state_service import clear_snooze

    _get_owned_student(db, body.student_id, user.id)
    clear_snooze(db, actor_id=user.id, student_id=body.student_id, code=body.code)
    db.commit()
    return MutationResponse[dict](
        data={"ok": True},
        invalidate=[f"teacher:{user.id}:dashboard:warnings-feed"],
    )


# =============================================================================
# Paket 3.5d.2 — Öğrenci şifre sıfırla
# =============================================================================


def _gen_temp_password_5d(n: int = 10) -> str:
    alphabet = _string_mod.ascii_letters + _string_mod.digits
    return "".join(secrets.choice(alphabet) for _ in range(n))


@router.post(
    "/students/{student_id}/reset-password",
    response_model=MutationResponse[StudentResetPasswordResult],
)
def teacher_reset_student_password_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrencinin şifresini sıfırla — geçici parola üret, must_change_password=True.

    Eşdeğer Jinja: app/routes/teacher_students.py:443 (reset_password).
    Öğrenci ilk girişinde mecburen şifre değiştirme ekranına yönlendirilir.
    """
    from app.services.security import hash_password

    student = _get_owned_student(db, student_id, user.id)
    temp_pw = _gen_temp_password_5d()
    student.password_hash = hash_password(temp_pw)
    student.must_change_password = True
    student.failed_login_count = 0
    student.locked_until = None
    db.commit()
    db.refresh(student)
    return MutationResponse[StudentResetPasswordResult](
        data=StudentResetPasswordResult(
            student_id=student.id,
            email=student.email,
            temp_password=temp_pw,
            full_name=student.full_name,
        ),
        invalidate=[
            f"teacher:{user.id}:students:{student.id}",
            f"teacher:{user.id}:students",
        ],
    )


# =============================================================================
# WP1 — Weekly Programs CRUD endpoint'leri (2026-05-31)
# =============================================================================


def _wp_task_counts(db: Session, student_id: int, programs) -> dict[int, int]:
    """Program başına görev sayısı — TEK sorgu (N+1 yok).

    Program-görev bağı tarih aralığıyla kurulur (WeeklyProgram tasarımı: Task'ta
    program_id yok), o yüzden öğrencinin tüm görev TARİHLERİ bir kez çekilip
    aralıklara dağıtılır. Taslak görevler de sayılır — koç "bu program boş mu?"
    sorusunun yanıtını buradan alır.
    """
    if not programs:
        return {}
    from app.services.weekly_program_service import active_program_id

    rows = db.query(Task.date).filter(Task.student_id == student_id).all()
    out: dict[int, int] = {p.id: 0 for p in programs}
    # Çakışan günde görev yalnız o gün geçerli programa sayılır (iki kez sayılmaz).
    for (d,) in rows:
        if d is None:
            continue
        pid = active_program_id(programs, d)
        if pid in out:
            out[pid] += 1
    return out


def _wp_to_item(p, *, today: date, task_count: int = 0,
                active_id: int | None | bool = False) -> WeeklyProgramItem:
    """active_id: listede hesaplanan geçerli program id'si (False = yalnız tarih)."""
    return WeeklyProgramItem(
        id=p.id,
        student_id=p.student_id,
        start_date=p.start_date.isoformat(),
        end_date=p.end_date.isoformat(),
        day_count=p.day_count,
        name=p.name,
        notes=p.notes,
        is_active=p.contains(today) if active_id is False else (p.id == active_id),
        created_at=p.created_at,
        label=p.label,
        task_count=task_count,
    )


def _wp_overlap_to_item(o) -> WeeklyProgramOverlapItem:
    return WeeklyProgramOverlapItem(
        program_id=o.program_id,
        label=o.label,
        start_date=o.start_date.isoformat(),
        end_date=o.end_date.isoformat(),
        overlap_days=o.overlap_days,
        task_count_in_overlap=o.task_count_in_overlap,
        trimmable=bool(getattr(o, "trimmable", False)),
        trim_to=o.trim_to.isoformat() if getattr(o, "trim_to", None) else None,
        cut_days=getattr(o, "cut_days", 0), cut_untouched=getattr(o, "cut_untouched", 0),
        cut_partial=getattr(o, "cut_partial", 0), cut_completed=getattr(o, "cut_completed", 0),
        cut_release_tests=getattr(o, "cut_release_tests", 0),
    )


def _wp_program_error_to_http(e) -> HTTPException:
    """ProgramError → HTTPException dönüşümü."""
    code = getattr(e, "code", "validation")
    msg = str(e)
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    if code == "not_found":
        status_code = status.HTTP_404_NOT_FOUND
    elif code == "overlap":
        status_code = status.HTTP_409_CONFLICT
    return HTTPException(
        status_code=status_code,
        detail={"error": "validation", "code": code, "message": msg},
    )


@router.get(
    "/students/{student_id}/programs",
    response_model=WeeklyProgramListResponse,
)
def teacher_list_programs_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Bir öğrencinin tüm programları + aktif program + unlinked tasks özeti."""
    from app.services.weekly_program_service import (
        get_active_program,
        get_unlinked_task_summary,
        list_programs,
    )

    student = _get_owned_student(db, student_id, user.id)
    today = date.today()

    programs = list_programs(db, student_id=student.id)
    active = get_active_program(db, student_id=student.id, today=today)
    unlinked = get_unlinked_task_summary(db, student_id=student.id)
    _wp_counts = _wp_task_counts(db, student.id, programs)

    return WeeklyProgramListResponse(
        student_id=student.id,
        items=[
            _wp_to_item(p, today=today, task_count=_wp_counts.get(p.id, 0),
                        active_id=active.id if active else None)
            for p in programs
        ],
        active_program_id=active.id if active else None,
        unlinked_task_count=int(unlinked["count"]) if unlinked else 0,
        unlinked_earliest=(
            unlinked["earliest"].isoformat() if unlinked else None
        ),
        unlinked_latest=(
            unlinked["latest"].isoformat() if unlinked else None
        ),
    )


@router.post(
    "/students/{student_id}/programs",
    response_model=MutationResponse[WeeklyProgramItem],
)
def teacher_create_program_v2(
    student_id: int,
    body: WeeklyProgramCreateBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Yeni program yarat. Çakışma varsa 409 + detail.overlaps listesi.

    Kullanıcı uyarıyı görüp `allow_overlap=True` ile yeniden çağırırsa zorla yaratılır.
    """
    from app.services.weekly_program_service import (
        ProgramError,
        create_program,
        find_overlapping,
    )

    try:
        start = date.fromisoformat(body.start_date)
        end = date.fromisoformat(body.end_date)
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail={"error": "validation", "code": "invalid_date",
                    "message": "Tarih formatı YYYY-MM-DD olmalı."},
        )

    try:
        prog = create_program(
            db,
            coach=user,
            student_id=student_id,
            start=start,
            end=end,
            name=body.name,
            notes=body.notes,
            allow_overlap=body.allow_overlap,
            early_end_reason=body.early_end_reason,
            early_end_mode=body.early_end_mode,
        )
    except ProgramError as e:
        if e.code == "overlap":
            db.rollback()
            overlaps = find_overlapping(
                db, student_id=student_id, start=start, end=end,
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error": "conflict",
                    "code": "overlap",
                    "message": str(e),
                    "overlaps": [
                        _wp_overlap_to_item(o).model_dump() for o in overlaps
                    ],
                },
            )
        db.rollback()
        raise _wp_program_error_to_http(e)

    db.commit()
    db.refresh(prog)
    today = date.today()
    inv = [
        f"teacher:{user.id}:students:{student_id}:programs",
        f"teacher:{user.id}:students:{student_id}:week",
    ]
    if body.early_end_mode:
        # Erken bitirmede görev silinmiş / rezerv iade edilmiş olabilir → öğrencinin tüm yüzeyleri
        inv.append(f"teacher:{user.id}:students:{student_id}")
    return MutationResponse[WeeklyProgramItem](
        data=_wp_to_item(prog, today=today),
        invalidate=inv,
    )


@router.post(
    "/students/{student_id}/programs/wrap-legacy",
    response_model=MutationResponse[WeeklyProgramItem],
)
def teacher_wrap_legacy_v2(
    student_id: int,
    body: WeeklyProgramWrapLegacyBody | None = None,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Programa bağlı olmayan tüm görevleri tek "Eski Dönem" programına bağla.

    Bu route TANIM SIRASI ÖNEMLİDİR: `/programs/{program_id}` (UPDATE) ile aynı
    pattern'i paylaştığı için bu route DAHA ÖNCE tanımlı olmalı — FastAPI ilk
    eşleşeni alır. Aksi halde "wrap-legacy" path param olarak yorumlanır ve
    422 int_parsing hatası alınır.
    """
    from app.services.weekly_program_service import ProgramError, wrap_legacy_tasks

    name = (body.name if body else None) or "Eski Dönem"
    try:
        prog = wrap_legacy_tasks(
            db, coach=user, student_id=student_id, name=name,
        )
    except ProgramError as e:
        raise _wp_program_error_to_http(e)
    db.commit()
    db.refresh(prog)
    today = date.today()
    return MutationResponse[WeeklyProgramItem](
        data=_wp_to_item(prog, today=today),
        invalidate=[
            f"teacher:{user.id}:students:{student_id}:programs",
            f"teacher:{user.id}:students:{student_id}:week",
        ],
    )


@router.post(
    "/students/{student_id}/programs/{program_id}",
    response_model=MutationResponse[WeeklyProgramItem],
)
def teacher_update_program_v2(
    student_id: int,
    program_id: int,
    body: WeeklyProgramUpdateBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Program tarih/etiket güncelle."""
    from app.services.weekly_program_service import (
        ProgramError,
        find_overlapping,
        update_program,
    )

    _get_owned_student(db, student_id, user.id)

    start = None
    end = None
    if body.start_date:
        try:
            start = date.fromisoformat(body.start_date)
        except ValueError:
            raise HTTPException(
                status_code=422,
                detail={"error": "validation", "code": "invalid_date",
                        "message": "Başlangıç tarihi YYYY-MM-DD olmalı."},
            )
    if body.end_date:
        try:
            end = date.fromisoformat(body.end_date)
        except ValueError:
            raise HTTPException(
                status_code=422,
                detail={"error": "validation", "code": "invalid_date",
                        "message": "Bitiş tarihi YYYY-MM-DD olmalı."},
            )

    try:
        prog = update_program(
            db,
            coach=user,
            program_id=program_id,
            start=start,
            end=end,
            name=body.name,
            notes=body.notes,
            allow_overlap=body.allow_overlap,
            early_end_reason=body.early_end_reason,
            early_end_mode=body.early_end_mode,
        )
    except ProgramError as e:
        db.rollback()
        if e.code == "overlap":
            from app.models import WeeklyProgram
            current = db.get(WeeklyProgram, program_id)
            new_start = start or (current.start_date if current else date.today())
            new_end = end or (current.end_date if current else date.today())
            overlaps = find_overlapping(
                db, student_id=student_id, start=new_start, end=new_end,
                exclude_id=program_id,
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error": "conflict", "code": "overlap", "message": str(e),
                    "overlaps": [
                        _wp_overlap_to_item(o).model_dump() for o in overlaps
                    ],
                },
            )
        raise _wp_program_error_to_http(e)

    db.commit()
    db.refresh(prog)
    today = date.today()
    inv = [
        f"teacher:{user.id}:students:{student_id}:programs",
        f"teacher:{user.id}:students:{student_id}:week",
    ]
    if body.early_end_mode:
        inv.append(f"teacher:{user.id}:students:{student_id}")
    return MutationResponse[WeeklyProgramItem](
        data=_wp_to_item(prog, today=today),
        invalidate=inv,
    )


@router.post(
    "/students/{student_id}/programs/{program_id}/delete",
    response_model=MutationResponse[dict],
)
def teacher_delete_program_v2(
    student_id: int,
    program_id: int,
    body: WeeklyProgramDeleteBody | None = None,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Program'ı sil. body.delete_tasks=True ise içindeki görevleri de sil."""
    from app.services.weekly_program_service import ProgramError, delete_program

    _get_owned_student(db, student_id, user.id)
    delete_tasks = bool(body.delete_tasks) if body else False
    try:
        result = delete_program(
            db, coach=user, program_id=program_id,
            delete_tasks=delete_tasks,
        )
    except ProgramError as e:
        raise _wp_program_error_to_http(e)
    db.commit()
    return MutationResponse[dict](
        data=result,
        invalidate=[
            f"teacher:{user.id}:students:{student_id}:programs",
            f"teacher:{user.id}:students:{student_id}:week",
            f"teacher:{user.id}:students:{student_id}",
        ],
    )


# ============================================================================
# Serbest iş blokları (Katman 3) — CoachWorkBlock CRUD + dağıtılan/kalan
# ============================================================================

_WORK_BLOCK_UNITS = ("test", "soru", "deneme")


def _work_block_aggregates(
    db: Session, student_id: int, block_ids: list[int],
) -> dict[int, tuple[int, int, int]]:
    """block_id -> (dağıtılan, çözülen, görev_sayısı). İptal görevler hariç."""
    if not block_ids:
        return {}
    rows = (
        db.query(
            Task.work_block_id,
            func.coalesce(func.sum(TaskBookItem.planned_count), 0),
            func.coalesce(func.sum(TaskBookItem.completed_count), 0),
            func.count(func.distinct(Task.id)),
        )
        .join(TaskBookItem, TaskBookItem.task_id == Task.id)
        .filter(
            Task.student_id == student_id,
            Task.work_block_id.in_(block_ids),
            Task.status != TaskStatus.CANCELLED,
        )
        .group_by(Task.work_block_id)
        .all()
    )
    return {r[0]: (int(r[1]), int(r[2]), int(r[3])) for r in rows}


def _build_work_block_item(block, agg: tuple[int, int, int]) -> WorkBlockItem:
    distributed, completed, task_count = agg
    return WorkBlockItem(
        id=block.id,
        title=block.title,
        subject_id=block.subject_id,
        subject_name=(block.subject.name if block.subject else None),
        total_count=block.total_count,
        unit=block.unit,
        note=block.note,
        status=block.status,
        distributed=distributed,
        completed=completed,
        remaining=max(0, block.total_count - distributed),
        task_count=task_count,
        created_at=block.created_at,
        archived_at=block.archived_at,
    )


def _get_owned_work_block(db: Session, block_id: int, user: User):
    """Bloğu getir + bloğun öğrencisi bu koça ait olmalı (tenant izolasyonu)."""
    from app.models import CoachWorkBlock
    block = db.query(CoachWorkBlock).filter(CoachWorkBlock.id == block_id).first()
    if block is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "not_found", "code": "work_block_not_found",
                    "message": "İş bloğu bulunamadı."},
        )
    # _get_owned_student koça ait değilse 404 fırlatır → sızıntı önleme.
    _get_owned_student(db, block.student_id, user.id)
    return block


@router.get(
    "/students/{student_id}/work-blocks",
    response_model=WorkBlockListResponse,
)
def teacher_list_work_blocks_v2(
    student_id: int,
    include_archived: bool = Query(False),
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrencinin serbest iş blokları — dağıtılan/kalan hesaplı.

    Varsayılan yalnız aktif/biten bloklar; include_archived=True ise arşivliler de.
    """
    from app.models import CoachWorkBlock

    student = _get_owned_student(db, student_id, user.id)
    # Lazy auto-arşiv: tamamen tamamlanmış (çözülen >= toplam) aktif bloklar artık
    # işe yaramaz → Serbest Bloklar listesinden otomatik kalkar (status=archived).
    # Görevler programda BLOK olarak kalır (tamamlanmış); yalnız blok listeden düşer.
    active_blocks = (
        db.query(CoachWorkBlock)
        .filter(CoachWorkBlock.student_id == student.id, CoachWorkBlock.status == "active")
        .all()
    )
    if active_blocks:
        agg_all = _work_block_aggregates(db, student.id, [b.id for b in active_blocks])
        changed = False
        for b in active_blocks:
            _dist, completed, _cnt = agg_all.get(b.id, (0, 0, 0))
            if b.total_count > 0 and completed >= b.total_count:
                b.status = "archived"
                b.archived_at = datetime.now(timezone.utc)
                changed = True
        if changed:
            db.commit()

    q = db.query(CoachWorkBlock).filter(CoachWorkBlock.student_id == student.id)
    if not include_archived:
        q = q.filter(CoachWorkBlock.status != "archived")
    blocks = q.order_by(CoachWorkBlock.created_at.desc()).all()
    agg = _work_block_aggregates(db, student.id, [b.id for b in blocks])
    items = [_build_work_block_item(b, agg.get(b.id, (0, 0, 0))) for b in blocks]
    return WorkBlockListResponse(items=items)


@router.post(
    "/students/{student_id}/work-blocks",
    response_model=MutationResponse[WorkBlockItem],
)
def teacher_create_work_block_v2(
    student_id: int,
    body: WorkBlockCreateBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Yeni serbest iş bloğu oluştur (sistem-dışı kaynak için sayaç)."""
    from app.models import CoachWorkBlock

    student = _get_owned_student(db, student_id, user.id)
    title = (body.title or "").strip()
    if not title:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "title_required",
                    "message": "Blok adı zorunlu."},
        )
    if body.total_count < 1:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "validation", "code": "invalid_total",
                    "message": "Toplam en az 1 olmalı."},
        )
    unit = body.unit if body.unit in _WORK_BLOCK_UNITS else "test"
    block = CoachWorkBlock(
        coach_id=user.id,
        student_id=student.id,
        title=title[:255],
        subject_id=body.subject_id,
        total_count=body.total_count,
        unit=unit,
        note=(body.note or None),
        status="active",
    )
    db.add(block)
    db.commit()
    db.refresh(block)
    return MutationResponse[WorkBlockItem](
        data=_build_work_block_item(block, (0, 0, 0)),
        invalidate=[f"teacher:{user.id}:students:{student.id}:work-blocks"],
    )


@router.post(
    "/work-blocks/{block_id}",
    response_model=MutationResponse[WorkBlockItem],
)
def teacher_update_work_block_v2(
    block_id: int,
    body: WorkBlockUpdateBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Bloğu düzenle — None geçilen alan değişmez. status='archived' arşivler."""
    block = _get_owned_work_block(db, block_id, user)
    if body.title is not None:
        t = body.title.strip()
        if t:
            block.title = t[:255]
    if body.total_count is not None:
        if body.total_count < 1:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"error": "validation", "code": "invalid_total",
                        "message": "Toplam en az 1 olmalı."},
            )
        block.total_count = body.total_count
    if body.unit is not None and body.unit in _WORK_BLOCK_UNITS:
        block.unit = body.unit
    if body.subject_id is not None:
        block.subject_id = body.subject_id or None
    if body.note is not None:
        block.note = body.note.strip() or None
    if body.status is not None and body.status in ("active", "done", "archived"):
        block.status = body.status
        block.archived_at = (
            datetime.now(timezone.utc) if body.status == "archived" else None
        )
    db.commit()
    db.refresh(block)
    agg = _work_block_aggregates(db, block.student_id, [block.id]).get(
        block.id, (0, 0, 0)
    )
    return MutationResponse[WorkBlockItem](
        data=_build_work_block_item(block, agg),
        invalidate=[f"teacher:{user.id}:students:{block.student_id}:work-blocks"],
    )


@router.post(
    "/work-blocks/{block_id}/archive",
    response_model=MutationResponse[dict],
)
def teacher_archive_work_block_v2(
    block_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Bloğu arşivle (yumuşak) — görev bağları korunur, listeden gizlenir."""
    block = _get_owned_work_block(db, block_id, user)
    block.status = "archived"
    block.archived_at = datetime.now(timezone.utc)
    sid = block.student_id
    db.commit()
    return MutationResponse[dict](
        data={"ok": True},
        invalidate=[f"teacher:{user.id}:students:{sid}:work-blocks"],
    )


@router.delete(
    "/work-blocks/{block_id}",
    response_model=MutationResponse[dict],
)
def teacher_delete_work_block_v2(
    block_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Bloğu sil — bağlı görevler KALIR (work_block_id SET NULL), ama 'Diğer'
    olarak işaretlenir (block_detached=True) → DENEME yazmaz, program değişmez."""
    block = _get_owned_work_block(db, block_id, user)
    sid = block.student_id
    # Bağlı görevleri 'bloğu silinmiş' işaretle → DENEME değil, Diğer görünür.
    db.query(Task).filter(
        Task.work_block_id == block.id, Task.student_id == sid,
    ).update({Task.block_detached: True}, synchronize_session=False)
    db.delete(block)
    db.commit()
    return MutationResponse[dict](
        data={"ok": True},
        invalidate=[
            f"teacher:{user.id}:students:{sid}:work-blocks",
            f"teacher:{user.id}:students:{sid}:week",
        ],
    )




# =============================================================================
# Sınıf dönemleri (P2, 2026-09-04)
# =============================================================================
#
# Öğrenci sınıf atlayınca geçmiş yılın verisi yerinde kalır; hangi döneme ait
# olduğu tarihinden çözülür. Bu uçlar yalnız SINIRI okur/düzeltir — hiçbir
# görev/deneme/kitap satırına dokunmaz.

_CURRICULUM_PERIOD_LABELS = {
    "lgs": "LGS Müfredatı",
    "maarif_lise": "Maarif Modeli",
    "klasik_lise": "Klasik Lise",
}


def _grade_period_counts(db: Session, student_id: int, p) -> tuple[int, int]:
    """(görev, deneme) sayısı — sınırın doğru çizilip çizilmediğini gösterir."""
    tq = db.query(func.count(Task.id)).filter(
        Task.student_id == student_id, Task.date >= p.started_on
    )
    eq = db.query(func.count(ExamResult.id)).filter(
        ExamResult.student_id == student_id, ExamResult.exam_date >= p.started_on
    )
    if p.ended_on is not None:
        tq = tq.filter(Task.date <= p.ended_on)
        eq = eq.filter(ExamResult.exam_date <= p.ended_on)
    return (int(tq.scalar() or 0), int(eq.scalar() or 0))


def _grade_period_item(db: Session, p, year_names: dict) -> GradePeriodItem:
    tasks, exams = _grade_period_counts(db, p.student_id, p)
    return GradePeriodItem(
        id=p.id,
        grade_level=p.grade_level,
        is_graduate=bool(p.is_graduate),
        grade_label=p.grade_label,
        curriculum_model=p.curriculum_model,
        curriculum_label=_CURRICULUM_PERIOD_LABELS.get(p.curriculum_model or ""),
        track=p.track,
        academic_year_id=p.academic_year_id,
        academic_year_name=year_names.get(p.academic_year_id),
        started_on=p.started_on.isoformat(),
        ended_on=p.ended_on.isoformat() if p.ended_on else None,
        is_current=p.ended_on is None,
        task_count=tasks,
        exam_count=exams,
    )


def _grade_period_payload(db: Session, student) -> GradePeriodListResponse:
    periods = grade_period_service.list_periods(db, student.id)
    if not periods:
        # Lazy geriye dönük doldurma: dönemi olmayan öğrenciye ilk bakışta açılır
        # (toplu backfill script'i koşmamışsa da UI tutarlı kalsın). Best-effort.
        has_old = (
            db.query(Task.id).filter(Task.student_id == student.id).first() is not None
        )
        try:
            grade_period_service.backfill_student(
                db, student, has_old_data=has_old
            )
            db.commit()
        except Exception:
            db.rollback()
        periods = grade_period_service.list_periods(db, student.id)

    year_ids = {p.academic_year_id for p in periods if p.academic_year_id}
    year_names: dict = {}
    if year_ids:
        year_names = {
            y.id: y.name
            for y in db.query(AcademicYear).filter(AcademicYear.id.in_(year_ids)).all()
        }
    return GradePeriodListResponse(
        student_id=student.id,
        periods=[_grade_period_item(db, p, year_names) for p in periods],
    )


def _get_owned_period(db: Session, student_id: int, period_id: int):
    p = (
        db.query(StudentGradePeriod)
        .filter(
            StudentGradePeriod.id == period_id,
            StudentGradePeriod.student_id == student_id,
        )
        .first()
    )
    if not p:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "not_found",
                "code": "period_not_found",
                "message": "Dönem bulunamadı.",
            },
        )
    return p


@router.get(
    "/students/{student_id}/grade-periods",
    response_model=GradePeriodListResponse,
)
def teacher_grade_periods_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Öğrencinin sınıf dönemleri (en yeni önce) + dönem başına görev/deneme sayısı."""
    student = _get_owned_student(db, student_id, user.id)
    return _grade_period_payload(db, student)


@router.post(
    "/students/{student_id}/grade-periods/{period_id}",
    response_model=MutationResponse[GradePeriodListResponse],
)
def teacher_update_grade_period_v2(
    student_id: int,
    period_id: int,
    body: GradePeriodUpdateBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Dönem başlangıcını düzelt (otomatik sınır yanlış çıkarsa)."""
    student = _get_owned_student(db, student_id, user.id)
    period = _get_owned_period(db, student.id, period_id)
    try:
        new_start = date.fromisoformat(body.started_on)
    except ValueError:
        raise _validation_error("invalid_date", "Tarih GG.AA.YYYY biçiminde olmalı.")
    try:
        grade_period_service.update_period_start(db, period, new_start)
    except grade_period_service.GradePeriodError as e:
        raise _validation_error(e.code, e.message)
    db.commit()
    return MutationResponse[GradePeriodListResponse](
        data=_grade_period_payload(db, student),
        invalidate=_invalidate_for_students(user.id, student.id)
        + [f"teacher:{user.id}:students:{student.id}:grade-periods"],
    )


@router.post(
    "/students/{student_id}/grade-periods/{period_id}/delete",
    response_model=MutationResponse[GradePeriodListResponse],
)
def teacher_delete_grade_period_v2(
    student_id: int,
    period_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Gereksiz dönemi sil — aralığı komşu dönem devralır, VERİ SİLİNMEZ."""
    student = _get_owned_student(db, student_id, user.id)
    period = _get_owned_period(db, student.id, period_id)
    try:
        grade_period_service.delete_period(db, period)
    except grade_period_service.GradePeriodError as e:
        raise _validation_error(e.code, e.message)
    db.commit()
    return MutationResponse[GradePeriodListResponse](
        data=_grade_period_payload(db, student),
        invalidate=_invalidate_for_students(user.id, student.id)
        + [f"teacher:{user.id}:students:{student.id}:grade-periods"],
    )


# =============================================================================
# Kitap arşivi (P4, 2026-09-04)
# =============================================================================
#
# Sınıf atlayınca geçen yılın kitapları kütüphaneyi kalabalıklaştırıyordu.
# ARŞİV = SOFT + GERİ ALINABİLİR: kayıt silinmez, görev geçmişi ve sayaçlar
# korunur; kitap yalnız ileriye dönük yüzeylerde gizlenir. Silme (`DELETE`)
# ayrı akış olarak durur — rezerv varsa hâlâ 409 verir.


@router.get(
    "/students/{student_id}/books/archive-candidates",
    response_model=ArchiveCandidatesResponse,
)
def teacher_book_archive_candidates_v2(
    student_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Geçen döneme ait (güncel dönem başlamadan atanmış) aktif kitaplar.

    Sınır P2'den gelir — sınıf yükseltmede açılan dönemin başlangıcı. Dönem
    yoksa aday listesi boş döner (öneri yapılmaz, körü körüne arşiv yok).
    """
    student = _get_owned_student(db, student_id, user.id)
    period = grade_period_service.current_period(db, student.id)
    before = period.started_on if period else None
    cands = book_archive.archive_candidates(db, student.id, before=before)
    return ArchiveCandidatesResponse(
        student_id=student.id,
        period_started_on=before.isoformat() if before else None,
        period_label=(period.grade_label if period else None),
        candidates=[ArchiveCandidateItem(**c) for c in cands],
    )


@router.post(
    "/students/{student_id}/books/archive",
    response_model=MutationResponse[BookArchiveResult],
)
def teacher_archive_books_v2(
    student_id: int,
    body: BookArchiveBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Kitapları arşivle / arşivden çıkar (toplu, idempotent).

    Sayaçlara ve görevlere DOKUNULMAZ — yalnız görünürlük değişir.
    """
    student = _get_owned_student(db, student_id, user.id)
    ids = [int(b) for b in (body.book_ids or [])]
    if not ids:
        raise _validation_error("no_books", "En az bir kitap seçmelisiniz.")

    from app.services.audit import log_action

    changed = book_archive.set_archived(
        db, student.id, ids, archived=bool(body.archived)
    )
    log_action(
        db,
        action=AuditAction.USER_UPDATE,
        actor_id=user.id,
        target_type="user",
        target_id=student.id,
        details={
            "op": "archive_books" if body.archived else "unarchive_books",
            "book_ids": ids,
            "changed": changed,
        },
        autocommit=False,
    )
    db.commit()

    total_archived = book_archive.archived_count(db, student.id)
    if changed == 0:
        msg = "Değişiklik yok — kitaplar zaten istenen durumdaydı."
    elif body.archived:
        msg = f"{changed} kitap arşive alındı. Görev geçmişi korundu."
    else:
        msg = f"{changed} kitap arşivden çıkarıldı."
    return MutationResponse[BookArchiveResult](
        data=BookArchiveResult(
            student_id=student.id,
            changed=changed,
            archived_count=total_archived,
            message=msg,
        ),
        invalidate=_invalidate_for_students(user.id, student.id)
        + [
            f"teacher:{user.id}:students:{student.id}:books",
            f"teacher:{user.id}:students:{student.id}:book-grid",
            f"teacher:{user.id}:students:{student.id}:section-stats",
            f"teacher:{user.id}:students:{student.id}:book-sections",
            f"teacher:{user.id}:students:{student.id}:next-units",
            f"teacher:{user.id}:students:{student.id}:curriculum",
        ],
    )


# =============================================================================
# Sınıf geçişi önizlemesi (P5, 2026-09-05)
# =============================================================================
#
# 8→9 geçişi 9→10'dan FARKLIDIR: müfredat MODELİ değişir (LGS → Maarif).
# Bu uç YALNIZ ÖNİZLEME üretir — uygulama mevcut, test edilmiş uçlarla yapılır:
#   POST .../promote        → profil + dönem damgası (P2)
#   POST .../books/archive  → kitap arşivi (P4)


@router.get(
    "/students/{student_id}/transition-preview",
    response_model=TransitionPreviewResponse,
)
def teacher_transition_preview_v2(
    student_id: int,
    grade: str,
    academic_year_id: int | None = None,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Yükseltme uygulanırsa ne olacağını göster (yazma YOK).

    `grade`: "9" | "12" | "graduate" — promote formundaki seçimle aynı sözleşme.
    """
    student = _get_owned_student(db, student_id, user.id)

    raw = (grade or "").strip().lower()
    if raw == "graduate":
        new_grade: int | None = None
        new_is_graduate = True
    else:
        try:
            new_grade = int(raw)
        except ValueError:
            raise _validation_error("invalid_grade", "Sınıf değeri geçersiz.")
        new_is_graduate = False
        if not (5 <= new_grade <= 12):
            raise _validation_error("invalid_grade", "Sınıf 5-12 aralığında olmalı.")

    ay_start: int | None = None
    if academic_year_id is not None:
        year = (
            db.query(AcademicYear)
            .filter(
                AcademicYear.id == academic_year_id,
                AcademicYear.teacher_id == user.id,
            )
            .first()
        )
        if not year:
            raise _validation_error(
                "invalid_academic_year", "Akademik yıl bulunamadı veya sizin değil."
            )
        ay_start = year.start_year

    data = grade_transition.build_preview(
        db, student,
        new_grade=new_grade,
        new_is_graduate=new_is_graduate,
        academic_year_start=ay_start,
    )
    data["archive_candidates"] = [
        ArchiveCandidateItem(**c) for c in data["archive_candidates"]
    ]
    return TransitionPreviewResponse(**data)


# =============================================================================
# Deneme sonucunu veliye duyur (2026-09-05)
# =============================================================================
#
# Program duyurusuyla aynı desen: OTOMATİK DEĞİL, koçun kasıtlı eylemi.
# İçerik kural tabanlı + KREDİSİZ (koçun AI paketi gerekmez); koça özel notlar
# ve soru-satırı detayları veliye GİTMEZ.


#: Koçun düzenleyebileceği metnin sınırları — şema (UI) ile aynı sayılar.
EXAM_NARRATIVE_MAX_LINES = 12
EXAM_NARRATIVE_MAX_LEN = 500

#: Bastırma sebebi → koça gösterilecek sade Türkçe.
_EXAM_BLOCK_LABELS = {
    "child_muted": "bu çocuk için bildirimler sessize alınmış",
    "unsubscribed": "tüm bildirimleri kapatmış",
    "pref:exam_result_enabled=False": "deneme sonucu bildirimini kapatmış",
    "inactive": "hesabı pasif",
}


def _exam_notify_recipients(db: Session, student_id: int) -> list[dict]:
    """Duyurunun gideceği veliler + gitmeyeceklerin SEBEBİ.

    Bastırma kararı `notification_producer.suppression_reason` ile alınır —
    yani gerçek gönderimle AYNI fonksiyon. Önizlemenin "gidecek" dediği veliye
    gönderim anında gitmemesi yapısal olarak mümkün değil.
    """
    from app.models import NotificationChannel, NotificationKind, ParentStudentLink
    from app.services.notification_producer import suppression_reason

    links = (
        db.query(ParentStudentLink)
        .filter(ParentStudentLink.student_id == student_id)
        .all()
    )
    out: list[dict] = []
    for link in links:
        parent = db.get(User, link.parent_id)
        if parent is None:
            continue
        reason: str | None = None
        if not parent.is_active:
            reason = "inactive"
        else:
            reason = suppression_reason(
                db,
                parent_id=parent.id,
                student_id=student_id,
                kind=NotificationKind.EXAM_RESULT,
                channel=NotificationChannel.EMAIL,
            )
        out.append({
            "parent_id": parent.id,
            "name": parent.full_name,
            "blocked": reason is not None,
            "blocked_label": (
                _EXAM_BLOCK_LABELS.get(reason, reason) if reason else None
            ),
        })
    return out


def _sent_exam_payload(db: Session, exam) -> dict | None:
    """Duyurulmuş denemede VELİYE GİDEN mail gövdesi (NotificationLog payload'ı).

    SAHA (koç 2026-09-10): "duyurulduktan sonra PDF dosyasına ulaşamıyorum."
    Duyuru sonrası önizleme/PDF, kural motorunun metnini değil KOÇUN GÖNDERDİĞİ
    metni göstermeli — aksi halde veliye giden mail ile paylaşılan PDF ayrışır.

    Eşleşme payload'daki `exam_id` ile; o alan eklenmeden önce gönderilmiş
    kayıtlar için başlık + tarih ile geriye dönük eşleşir.
    """
    import json as _json

    from app.models import NotificationKind, NotificationLog

    rows = (
        db.query(NotificationLog)
        .filter(
            NotificationLog.student_id == exam.student_id,
            NotificationLog.kind == NotificationKind.EXAM_RESULT,
        )
        .order_by(NotificationLog.id.desc())
        .limit(40)
        .all()
    )
    exam_date_iso = exam.exam_date.isoformat() if exam.exam_date else None
    for log in rows:
        try:
            payload = _json.loads(log.payload_json or "{}")
        except (ValueError, TypeError):
            continue
        if not isinstance(payload, dict):
            continue
        if payload.get("exam_id") == exam.id:
            return payload
        # Geriye uyum: exam_id alanı olmayan eski kayıtlar
        if (
            payload.get("exam_id") is None
            and payload.get("exam_title") == exam.title
            and payload.get("exam_date") == exam_date_iso
        ):
            return payload
    return None


def _clean_narrative(lines: list[str] | None) -> list[str] | None:
    """Koçun düzenlediği cümleler: boşları at, uzunluğu ve satır sayısını sınırla.

    None → düzenleme yok (kural motorunun önerisi gider).
    [] → koç tüm yorumları sildi; mail yalnız sayılarla gider (geçerli seçim).
    """
    if lines is None:
        return None
    cleaned: list[str] = []
    for raw in lines:
        text = " ".join(str(raw or "").split())
        if not text:
            continue
        cleaned.append(text[:EXAM_NARRATIVE_MAX_LEN])
        if len(cleaned) >= EXAM_NARRATIVE_MAX_LINES:
            break
    return cleaned


@router.get(
    "/exams/{exam_id}/parent-preview",
    response_model=ExamParentPreviewResponse,
)
def teacher_exam_parent_preview_v2(
    exam_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Veliye gidecek deneme e-postasının İÇERİĞİ — gönderim YOK, salt okuma.

    KOÇ İSTEĞİ (2026-09-10): "gönderim aşamasında mail içeriği önizlenmeli ve
    düzenlenebilmeli; bazı ifadeleri kaldırmak isteyebilirim." Bu uç kural
    motorunun önerdiği cümleleri + sayıları + alıcı velileri döndürür; koç
    düzenleyip POST /notify-parents gövdesiyle gönderir.
    """
    from app.services.exam_parent_summary import (
        build_parent_exam_summary,
        format_tr_date,
    )

    exam = _get_owned_exam(db, exam_id, user.id)
    student = db.get(User, exam.student_id)
    if student is None:
        raise _validation_error("student_not_found", "Öğrenci bulunamadı.")

    summary = build_parent_exam_summary(db, exam)
    # Duyuru YAPILMIŞSA önizleme, kural motorunun taze metnini değil KOÇUN
    # GÖNDERDİĞİ içeriği gösterir (koç maili sonradan PDF'leyebilsin).
    sent = _sent_exam_payload(db, exam) if exam.parent_notified_at else None
    if sent:
        for key in ("narrative", "subjects", "opportunities", "history",
                    "opportunity_total_text", "opportunity_exam_count", "goal"):
            if key in sent:
                summary[key] = sent[key]
    recipients = _exam_notify_recipients(db, student.id)

    return ExamParentPreviewResponse(
        exam_id=exam.id,
        student_id=student.id,
        student_name=student.full_name,
        exam_title=exam.title,
        exam_date=summary.get("exam_date"),
        exam_date_tr=format_tr_date(summary.get("exam_date")),
        section_label=summary.get("section_label") or "—",
        net=float(summary.get("net") or 0.0),
        net_text=summary.get("net_text") or "0,00",
        correct=int(summary.get("correct") or 0),
        wrong=int(summary.get("wrong") or 0),
        blank=int(summary.get("blank") or 0),
        total_questions=int(summary.get("total_questions") or 0),
        delta_direction=summary.get("delta_direction"),
        delta_text=summary.get("delta_text"),
        prev_title=summary.get("prev_title"),
        prev_net_text=summary.get("prev_net_text"),
        prev_date_tr=(
            format_tr_date(summary.get("prev_date"))
            if summary.get("prev_date") else None
        ),
        subjects=[
            ExamParentPreviewSubject(
                name=s.get("name", "—"),
                correct=int(s.get("correct", 0)),
                wrong=int(s.get("wrong", 0)),
                blank=int(s.get("blank", 0)),
                net=float(s.get("net", 0.0)),
                questions=int(s.get("questions", 0)),
                unmatched=bool(s.get("unmatched", False)),
                avg=s.get("avg"),
            )
            for s in summary.get("subjects", [])
        ],
        narrative=list(summary.get("narrative", [])),
        opportunities=[
            ExamParentPreviewOpportunity(**o)
            for o in summary.get("opportunities", [])
        ],
        opportunity_total_text=summary.get("opportunity_total_text"),
        opportunity_exam_count=int(summary.get("opportunity_exam_count") or 0),
        history=(
            ExamParentPreviewHistory(
                exams=[
                    ExamParentPreviewHistoryExam(**c)
                    for c in summary["history"].get("exams", [])
                ],
                rows=[
                    ExamParentPreviewHistoryRow(**r)
                    for r in summary["history"].get("rows", [])
                ],
                totals=list(summary["history"].get("totals", [])),
                has_data=bool(summary["history"].get("has_data")),
            )
            if summary.get("history") else None
        ),
        goal=(ExamParentPreviewGoal(**summary["goal"]) if summary.get("goal") else None),
        recipients=[ExamParentPreviewRecipient(**r) for r in recipients],
        deliverable_count=sum(1 for r in recipients if not r["blocked"]),
        already_notified=exam.parent_notified_at is not None,
        is_sent_snapshot=bool(sent),
        notified_at=(
            exam.parent_notified_at.isoformat() if exam.parent_notified_at else None
        ),
        max_lines=EXAM_NARRATIVE_MAX_LINES,
        max_line_length=EXAM_NARRATIVE_MAX_LEN,
    )


#: Yazdırma sayfasına eklenen yardımcı başlık — ekranda görünür, ÇIKTIDA yok.
_PRINT_HELPER = """
<div class="rotam-print-hint">
  <b>PDF olarak kaydedin.</b> Açılan yazdırma penceresinde
  <b>Hedef</b> olarak <b>&quot;PDF olarak kaydet&quot;</b> seçin.
  Kaydettiğiniz dosyayı WhatsApp'tan veliyle paylaşabilirsiniz.
</div>
<style>
  .rotam-print-hint {
    max-width: 580px; margin: 0 auto 14px; padding: 10px 14px;
    border: 1px solid #99f6e4; background: #f0fdfa; border-radius: 10px;
    font: 13px/1.5 'Segoe UI', Arial, sans-serif; color: #0f766e;
  }
  @media print {
    .rotam-print-hint { display: none !important; }
    /* Arka plan renkleri ve tablo tonları çıktıda da bassın */
    body { background: #fff !important; }
    * { -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }
  }
  @page { margin: 12mm; }
</style>
<script>
  // Sayfa açılır açılmaz yazdırma penceresi — koç tek tık uzağında olsun.
  window.addEventListener('load', function () { setTimeout(function () {
    try { window.print(); } catch (e) {}
  }, 350); });
</script>
"""


class ExamParentReportLink(BaseModel):
    url: str
    token: str
    expires_at: str
    created: bool


@router.post("/exams/{exam_id}/parent-report", response_model=ExamParentReportLink)
def teacher_exam_parent_report_link_v2(
    exam_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Denemenin veli analiz raporu bağlantısı (varsa geçerli olan, yoksa yeni — 60 gün)."""
    from app.services.exam_parent_report import get_or_create_report, report_url

    exam = _get_owned_exam(db, exam_id, user.id)
    rep, created = get_or_create_report(db, exam, user.id)
    db.commit()
    return ExamParentReportLink(
        url=report_url(rep.token), token=rep.token,
        expires_at=rep.expires_at.isoformat(), created=created,
    )


@router.post("/exams/{exam_id}/parent-report/revoke", response_model=MutationResponse)
def teacher_exam_parent_report_revoke_v2(
    exam_id: int,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Veliye gönderilen rapor bağlantısını kapat (açık bağlantılar çalışmaz olur)."""
    from datetime import datetime as _dt, timezone as _tz

    from app.models.exam_parent_report import ExamParentReport

    exam = _get_owned_exam(db, exam_id, user.id)
    n = (db.query(ExamParentReport)
         .filter(ExamParentReport.exam_id == exam.id, ExamParentReport.revoked_at.is_(None))
         .update({ExamParentReport.revoked_at: _dt.now(_tz.utc)}, synchronize_session=False))
    db.commit()
    return MutationResponse(ok=True, message=f"{n} bağlantı kapatıldı.", data=None, invalidate=[])


@router.post("/exams/{exam_id}/parent-report.pdf")
def teacher_exam_parent_report_pdf_v2(
    exam_id: int,
    body: ExamNotifyParentsBody | None = None,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Veli analiz raporunun PDF'i — koçun düzenlemesiyle (duyurulmuşsa gönderilen metin).

    Veliye giden bağlantıdaki rapor ve WhatsApp PDF'iyle AYNI standart (tek kaynak).
    """
    from fastapi.responses import Response as _Resp

    from app.services.exam_parent_report import build_report_data, pdf_filename, render_report_pdf

    exam = _get_owned_exam(db, exam_id, user.id)
    sent = exam.parent_notified_at is not None
    data = build_report_data(
        db, exam,
        narrative=None if sent else _clean_narrative(body.narrative if body else None),
        include_subjects=True if sent else (body.include_subjects if body else True),
        include_history=True if sent else (body.include_history if body else True),
        include_opportunities=True if sent else (body.include_opportunities if body else True),
        include_goal=True if sent else (body.include_goal if body else True),
    )
    pdf = render_report_pdf(data)
    return _Resp(content=pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{pdf_filename(data)}"',
        "Cache-Control": "private, max-age=0, no-store",
    })


class StudentParentReportBody(BaseModel):
    kind: str = Field(pattern="^(progress|weekly)$")
    #: gelişim raporu deneme serisi (exam_scope anahtarı; boş = varsayılan seri)
    series: str | None = Field(default=None, max_length=64)
    #: haftalık rapor haftası (herhangi bir gün → Pazartesi'ye çekilir; boş = son biten hafta)
    week_start: date | None = None


def _student_report_args(body: StudentParentReportBody) -> dict:
    from datetime import timedelta as _td

    from app.services.parent_weekly_mail import report_week

    if body.kind == "weekly":
        ws = body.week_start
        ws = (ws - _td(days=ws.weekday())) if ws else report_week(date.today())
        return {"kind": "weekly", "week_start": ws}
    return {"kind": "progress", "series": (body.series or None)}


@router.post("/students/{student_id}/parent-report-link", response_model=ExamParentReportLink)
def teacher_student_parent_report_link_v2(
    student_id: int,
    body: StudentParentReportBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Gelişim / haftalık veli raporu bağlantısı (varsa geçerli olan, yoksa yeni — 60 gün)."""
    from app.services.exam_parent_report import get_or_create_link, report_url

    student = _get_owned_student(db, student_id, user.id)
    rep, created = get_or_create_link(db, student_id=student.id, actor_id=user.id,
                                      **_student_report_args(body))
    db.commit()
    return ExamParentReportLink(url=report_url(rep.token), token=rep.token,
                                expires_at=rep.expires_at.isoformat(), created=created)


@router.post("/students/{student_id}/parent-report.pdf")
def teacher_student_parent_report_pdf_v2(
    student_id: int,
    body: StudentParentReportBody,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Gelişim / haftalık veli raporunun PDF'i (veliye giden bağlantıyla aynı içerik)."""
    from fastapi.responses import Response as _Resp

    from app.services.exam_parent_report import (
        build_progress_data, build_weekly_data, pdf_filename, render_report_pdf,
    )

    student = _get_owned_student(db, student_id, user.id)
    args = _student_report_args(body)
    data = (build_weekly_data(db, student, args["week_start"]) if args["kind"] == "weekly"
            else build_progress_data(db, student, args["series"]))
    pdf = render_report_pdf(data)
    return _Resp(content=pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{pdf_filename(data)}"',
        "Cache-Control": "private, max-age=0, no-store",
    })


@router.post("/exams/{exam_id}/parent-preview.html", response_class=HTMLResponse)
def teacher_exam_parent_preview_html_v2(
    exam_id: int,
    body: ExamNotifyParentsBody | None = None,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Veliye gidecek mailin YAZDIRILABİLİR hâli — koç PDF'e kaydeder.

    KOÇ İSTEĞİ (2026-09-10): "açılan modalda PDF olarak indir seçeneği de
    olsun; böylece WhatsApp uygulamasından da gönderilebilir olur."

    Gövde = modaldaki güncel düzenleme (narrative + include_* bayrakları), yani
    çıktı koçun ekranda gördüğüyle birebir. İçerik GERÇEK MAİL ŞABLONUNDAN
    üretilir (`build_email_context` + `parent_exam_result.html`) → PDF ile
    e-posta ayrışamaz. Hiçbir bildirim GÖNDERİLMEZ; salt okuma.
    """
    from app.services.email_service import _render
    from app.services.exam_parent_summary import build_email_context

    exam = _get_owned_exam(db, exam_id, user.id)
    student = db.get(User, exam.student_id)
    if student is None:
        raise _validation_error("student_not_found", "Öğrenci bulunamadı.")

    # Duyuru YAPILMIŞSA çıktı, veliye GERÇEKTEN giden gövdedir — gövdedeki
    # düzenleme yok sayılır. Aksi halde koç, gönderdiğinden farklı bir PDF
    # paylaşabilirdi.
    sent = _sent_exam_payload(db, exam) if exam.parent_notified_at else None
    if sent:
        ctx = dict(sent)
    else:
        ctx = build_email_context(
            db, exam,
            narrative=_clean_narrative(body.narrative if body else None),
            include_subjects=(body.include_subjects if body else True),
            include_history=(body.include_history if body else True),
            include_opportunities=(body.include_opportunities if body else True),
            include_goal=(body.include_goal if body else True),
        )
    # Veliye özel alan yok: bu çıktı koçun elinde, abonelik linki anlamsız.
    ctx["unsubscribe_token"] = ""
    # PDF, veliye giden e-postayla aynı kurumsal kimliği taşır
    from app.services import branding as _branding

    _b = _branding.brand_for_user(db, student)
    ctx["brand"] = _b.as_email_ctx() if _b else None
    _subject, html, _text = _render("parent_exam_result", ctx)

    # Kaydedilen dosyanın adı tarayıcıda <title>'dan gelir.
    title = f"{student.full_name} - {exam.title} - deneme sonucu"
    if "<head>" in html:
        html = html.replace(
            "<head>", f"<head><title>{escape(title)}</title>", 1,
        )
    if "<body" in html:
        idx = html.index("<body")
        close = html.index(">", idx) + 1
        html = html[:close] + _PRINT_HELPER + html[close:]
    return HTMLResponse(content=html)


@router.post(
    "/exams/{exam_id}/notify-parents",
    response_model=MutationResponse[ExamNotifyParentsResult],
)
def teacher_notify_parents_exam_v2(
    exam_id: int,
    body: ExamNotifyParentsBody | None = None,
    user: User = Depends(_require_teacher),
    db: Session = Depends(get_db),
):
    """Deneme sonucunu bağlı velilere e-posta ile duyur (deneme başına bir kez).

    Gövde OPSİYONEL: koç önizlemede metni düzenlediyse `narrative` +
    `include_subjects` gelir; gövdesiz istek eski davranışı korur.
    """
    from app.models import NotificationStatus, ParentStudentLink
    from app.services.notification_producers import produce_exam_result

    exam = _get_owned_exam(db, exam_id, user.id)
    student = db.get(User, exam.student_id)
    if student is None:
        raise _validation_error("student_not_found", "Öğrenci bulunamadı.")

    narrative = _clean_narrative(body.narrative if body else None)
    include_subjects = body.include_subjects if body else True
    include_history = body.include_history if body else True
    include_opportunities = body.include_opportunities if body else True
    include_goal = body.include_goal if body else True

    if exam.parent_notified_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "conflict",
                "code": "already_notified",
                "message": "Bu denemenin duyurusu zaten yapıldı.",
            },
        )

    # Sessize alınmış (muted) veli bağı atlanır — producer ayrıca velinin
    # bildirim tercihini ve abonelikten çıkışını kontrol eder.
    links = (
        db.query(ParentStudentLink)
        .filter(
            ParentStudentLink.student_id == student.id,
            ParentStudentLink.muted.is_(False),
        )
        .all()
    )
    if not links:
        raise _validation_error(
            "no_parent",
            "Bu öğrenciye bağlı (sessize alınmamış) veli yok.",
        )

    queued = 0
    suppressed = 0
    failures: list[str] = []
    for link in links:
        parent = db.get(User, link.parent_id)
        if parent is None or not parent.is_active:
            continue
        try:
            logs = produce_exam_result(
                db, parent=parent, student=student, exam=exam,
                narrative=narrative, include_subjects=include_subjects,
                include_history=include_history,
                include_opportunities=include_opportunities,
                include_goal=include_goal,
            )
            # DİKKAT: enqueue_notification, veli tercihi kapalıyken de satır
            # yazar (status=SUPPRESSED, denetim izi). Bunu "gönderildi" saymak
            # koça YALAN söylemek olur — yalnız gerçekten kuyruğa gireni say.
            for log in logs:
                if log.status == NotificationStatus.QUEUED:
                    queued += 1
                else:
                    suppressed += 1
        except Exception as e:
            # Üretim hatasını SESSİZCE yutup "tercihler kapalı" demek yanıltıcı
            # olurdu (2026-09-05: bir import hatası tam olarak böyle maskelendi).
            import logging

            logging.getLogger(__name__).exception("produce_exam_result failed")
            failures.append(f"{parent.full_name}: {type(e).__name__}")

    if failures:
        # Damga atma — koç tekrar deneyebilsin.
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "error": "server_error",
                "code": "notify_failed",
                "message": "Bildirim hazırlanamadı: " + "; ".join(failures[:3]),
            },
        )
    # Hiç gerçek gönderim yoksa DAMGA ATMA — koç "duyurdum" sanmasın, düğme
    # "Veliye duyur" olarak kalsın (tercih açılınca tekrar denenebilir).
    if queued:
        exam.parent_notified_at = datetime.now(timezone.utc)
    db.commit()

    if queued:
        msg = f"{queued} veliye deneme sonucu gönderildi."
        if suppressed:
            msg += f" ({suppressed} veli bu bildirimi kapatmış.)"
    else:
        msg = (
            "Gönderim yapılmadı — veli(ler) deneme sonucu bildirimini kapatmış."
        )
    return MutationResponse[ExamNotifyParentsResult](
        data=ExamNotifyParentsResult(
            exam_id=exam.id,
            queued=queued,
            suppressed=suppressed,
            notified_at=(
                exam.parent_notified_at.isoformat()
                if exam.parent_notified_at else None
            ),
            message=msg,
        ),
        invalidate=_invalidate_for_students(user.id, student.id)
        + [f"teacher:{user.id}:students:{student.id}:exams"],
    )

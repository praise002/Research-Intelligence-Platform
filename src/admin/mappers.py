"""Records as the admin routes show them."""

from src.admin.enums import ReviewReason, UserStatus
from src.admin.schemas import (
    AdminUserDetail,
    AdminUserSummary,
    ReviewReportRead,
    ReviewReportSummary,
)
from src.auth.models import User
from src.competitors.schemas import CompetitorSummary
from src.config import settings
from src.privacy.pipes import erase_after
from src.reports.models import Report


def _review_reasons(report: Report) -> list[ReviewReason]:
    reasons = []
    score = report.quality_score
    if score is not None and score < settings.QUALITY_SCORE_THRESHOLD:
        reasons.append(ReviewReason.low_score)
    if report.feedback and report.feedback.rating <= settings.REVIEW_MAX_RATING:
        reasons.append(ReviewReason.low_rating)
    return reasons


def _fields(report: Report) -> dict:
    """The score itself is in no response (R-REP-6)."""
    feedback = report.feedback
    return {
        "id": report.id,
        "job_id": report.job_id,
        "user_id": report.user_id,
        "competitor": CompetitorSummary.model_validate(report.competitor),
        "reasons": _review_reasons(report),
        "rating": feedback.rating if feedback else None,
        "comment": feedback.comment if feedback else None,
        "sources_count": report.sources_count,
        "created_at": report.created_at,
    }


def to_review_summary(report: Report) -> ReviewReportSummary:
    return ReviewReportSummary(**_fields(report))


def to_review_read(report: Report) -> ReviewReportRead:
    return ReviewReportRead(**_fields(report), content=report.content)


def user_status(user: User) -> UserStatus:
    """Matches the list's filters (`STATUS_FILTERS`)."""
    waiting = user.deletion_requested_at is not None
    # Inactive with no deletion waiting was disabled by hand, before disabled_at.
    if user.disabled_at or (not user.is_active and not waiting):
        return UserStatus.disabled
    return UserStatus.pending_deletion if waiting else UserStatus.active


def _user_fields(user: User) -> dict:
    requested = user.deletion_requested_at
    return {
        "id": user.id,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "email": user.email,
        "plan": user.plan,
        "is_email_verified": user.is_email_verified,
        "status": user_status(user),
        "admin_reason": user.admin_reason,
        "created_at": user.created_at,
        "disabled_at": user.disabled_at,
        "deletion_requested_at": requested,
        "erase_after": erase_after(requested) if requested else None,
    }


def to_user_summary(user: User) -> AdminUserSummary:
    return AdminUserSummary(**_user_fields(user))


def to_user_detail(user: User, **counts) -> AdminUserDetail:
    methods = {"password": user.password_hash, "google": user.google_id}
    return AdminUserDetail(
        **_user_fields(user),
        company=user.company,
        sign_in_methods=[name for name, value in methods.items() if value],
        updated_at=user.updated_at,
        **counts,
    )

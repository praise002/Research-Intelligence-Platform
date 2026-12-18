"""Reports as the review list shows them."""

from src.admin.enums import ReviewReason
from src.admin.schemas import ReviewReportRead, ReviewReportSummary
from src.competitors.schemas import CompetitorSummary
from src.config import settings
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

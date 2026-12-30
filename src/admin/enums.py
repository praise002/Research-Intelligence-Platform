from enum import StrEnum


class ReviewReason(StrEnum):
    """Why a report is on the review list."""

    low_score = "low_score"
    low_rating = "low_rating"


class UserStatus(StrEnum):
    active = "active"
    disabled = "disabled"  # by an admin
    pending_deletion = "pending_deletion"

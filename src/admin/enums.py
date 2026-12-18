from enum import StrEnum


class ReviewReason(StrEnum):
    """Why a report is on the review list."""

    low_score = "low_score"
    low_rating = "low_rating"

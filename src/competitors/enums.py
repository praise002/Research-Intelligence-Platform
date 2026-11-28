from enum import StrEnum


class DiscoveryStatus(StrEnum):
    """Where finding a competitor's pages stands."""

    pending = "pending"
    discovering = "discovering"
    ready = "ready"
    failed = "failed"


class SourceType(StrEnum):
    website = "website"
    social = "social"
    news = "news"
    review = "review"

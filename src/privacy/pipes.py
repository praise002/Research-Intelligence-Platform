"""The dates of retention and account deletion."""

from calendar import monthrange
from datetime import datetime, timedelta

from src.config import settings

# Fixed: the database refuses to delete a younger row (R-AUD-4).
AUDIT_RETENTION_MONTHS = 24


def months_before(moment: datetime, months: int) -> datetime:
    """The same day that many months earlier, or that month's last day."""
    year, month = divmod(moment.year * 12 + moment.month - 1 - months, 12)
    day = min(moment.day, monthrange(year, month + 1)[1])
    return moment.replace(year=year, month=month + 1, day=day)


def erase_after(requested_at: datetime) -> datetime:
    """When an account asked to be deleted may no longer be restored."""
    return requested_at + timedelta(days=settings.ACCOUNT_DELETION_GRACE_DAYS)

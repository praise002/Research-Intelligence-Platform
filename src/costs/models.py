from datetime import date, datetime

from sqlmodel import DateTime, Field

from src.db.base import SQLModel


class MonthlyUsage(SQLModel, table=True):
    """
    What one calendar month (UTC) of research cost (R-OPS-5). It names no user,
    and it keeps the cost of jobs that are later deleted.
    """

    month: date = Field(primary_key=True)  # its first day
    model_calls: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    input_tokens: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    output_tokens: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    cost_usd: float = Field(default=0, sa_column_kwargs={"server_default": "0"})
    unpriced_calls: int = Field(  # not included in cost_usd
        default=0, sa_column_kwargs={"server_default": "0"}
    )
    search_calls: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    firecrawl_credits: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    # Set once the budget alert for the month has gone out (or been logged).
    alerted_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),  # type: ignore[call-overload]
    )
    alert_lease_until: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),  # type: ignore[call-overload]
    )

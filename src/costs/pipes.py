"""Small helpers for cost totals."""

from datetime import date, datetime

from src.providers.usage import Usage


def month_of(moment: date | datetime) -> date:
    return date(moment.year, moment.month, 1)


def usage_columns(usage: Usage) -> dict[str, float]:
    """A measurement as the columns that jobs and months total it in."""
    return {
        "model_calls": usage.calls,
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "cost_usd": usage.cost_usd,
        "unpriced_calls": usage.unpriced_calls,
        "search_calls": usage.search_calls,
        "firecrawl_credits": usage.firecrawl_credits,
    }

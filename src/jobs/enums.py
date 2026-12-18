from enum import StrEnum


class JobTask(StrEnum):
    """The work a queue message asks for. Each has an endpoint of the same name."""

    research_step = "research-step"
    discovery = "discovery"
    report_delivery = "report-delivery"
    alert_delivery = "alert-delivery"
    report_sweep = "report-sweep"
    schedule_dispatch = "schedule-dispatch"
    retention = "retention"

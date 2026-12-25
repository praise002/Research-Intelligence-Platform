from fastapi import FastAPI, status

from src.errors import register_handlers
from src.reports.exceptions import FeedbackAlreadyExists, ReportNotResendable


def register_report_error_handlers(app: FastAPI) -> None:
    register_handlers(
        app,
        {
            FeedbackAlreadyExists: status.HTTP_409_CONFLICT,
            ReportNotResendable: status.HTTP_409_CONFLICT,
        },
    )

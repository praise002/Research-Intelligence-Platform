from src.exceptions import ARCIPError


class FeedbackAlreadyExists(ARCIPError):
    message = "You've already rated this report"
    error_code = "feedback_already_exists"


class ReportNotResendable(ARCIPError):
    message = "This report was already emailed, or is being emailed"
    error_code = "report_not_resendable"

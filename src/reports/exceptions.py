from src.exceptions import ARCIPError


class FeedbackAlreadyExists(ARCIPError):
    message = "You've already rated this report"
    error_code = "feedback_already_exists"

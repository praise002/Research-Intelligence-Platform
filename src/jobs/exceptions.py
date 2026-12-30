from src.exceptions import ARCIPError


class InvalidSignature(ARCIPError):
    message = "This endpoint accepts only signed calls from the job queue"
    error_code = "invalid_signature"


class JobStepFailed(ARCIPError):
    """The step did not finish. The queue delivers the message again."""

    message = "The job step failed and will be tried again"
    error_code = "job_step_failed"


class JobStepBusy(ARCIPError):
    """Another delivery is running this step right now."""

    message = "The job step is already running"
    error_code = "job_step_busy"

    def __init__(self, retry_after: int | None = None) -> None:
        """`retry_after` is when, in seconds, the running delivery gives up."""
        self.retry_after = retry_after
        super().__init__()

from src.exceptions import ARCIPError


class CompetitorAlreadyExists(ARCIPError):
    message = "You're already tracking a competitor with this name"
    error_code = "competitor_already_exists"


class CompetitorLimitReached(ARCIPError):
    message = "Your plan does not allow more competitors"
    error_code = "competitor_limit_reached"


class SourceDiscoveryFailed(ARCIPError):
    """
    No page at all was found; the fallback paths make this a bug upstream. Raised
    inside the discovery job, never to a client.
    """

    message = "Could not discover any pages for this competitor"
    error_code = "source_discovery_failed"


class UnsafeCompetitorUrl(ARCIPError):
    message = "Please provide the address of a public website"
    error_code = "unsafe_url"

from src.exceptions import ARCIPError


class CompetitorAlreadyExists(ARCIPError):
    message = "You're already tracking a competitor with this name"
    error_code = "competitor_already_exists"


class CompetitorLimitReached(ARCIPError):
    message = "Your plan does not allow more competitors"
    error_code = "competitor_limit_reached"


class SourceDiscoveryFailed(ARCIPError):
    """
    The site did not answer, or no page of it exists. Raised inside the
    discovery job, never to a client; the job tries again.
    """

    message = "Could not discover any pages for this competitor"
    error_code = "source_discovery_failed"


class DiscoveryInProgress(ARCIPError):
    message = "The pages of this competitor are already being searched for"
    error_code = "discovery_in_progress"


class CompetitorNotReady(ARCIPError):
    message = "The pages of this competitor are still being found: try again shortly"
    error_code = "competitor_not_ready"


class SiteForbidsDiscovery(ARCIPError):
    """
    robots.txt forbids every page discovery could save. Trying again cannot help,
    so the job ends at once.
    """

    message = "The site's robots.txt does not allow its pages to be read"
    error_code = "site_forbids_discovery"


class UnsafeCompetitorUrl(ARCIPError):
    message = "Please provide the address of a public website"
    error_code = "unsafe_url"

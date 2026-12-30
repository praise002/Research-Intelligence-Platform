"""
How far a source can be trusted, from its address alone (R-PIP-6): a checklist
of the kind a junior researcher would follow. No model is involved.
"""

import ipaddress
from urllib.parse import urlsplit

OWN_SITE = 1.0
ESTABLISHED = 0.9  # recognised press and review sites
ORDINARY = 0.6  # communities and sites nothing is known about
WEAK = 0.2

ESTABLISHED_DOMAINS = frozenset(
    "apnews.com arstechnica.com bbc.com bbc.co.uk bloomberg.com businesswire.com "
    "capterra.com cnbc.com forbes.com ft.com g2.com gartner.com getapp.com "
    "prnewswire.com reuters.com techcrunch.com theinformation.com theregister.com "
    "theverge.com trustpilot.com trustradius.com venturebeat.com wired.com "
    "wsj.com zdnet.com".split()
)
# Little readable evidence: video, image and document-dump sites
WEAK_DOMAINS = frozenset(
    "facebook.com instagram.com pinterest.com scribd.com slideshare.net "
    "tiktok.com youtu.be youtube.com".split()
)


def _host(url: str) -> str:
    """Empty for an address too malformed to have one."""
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        return ""
    return host.removeprefix("www.")


def _within(host: str, domain: str) -> bool:
    return host == domain or host.endswith(f".{domain}")


def _is_address(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def credibility(url: str, competitor_url: str) -> float:
    """From 0 to 1. Sources below CREDIBILITY_SCORE_THRESHOLD are dropped."""
    host = _host(url)
    redirect = _within(host, "google.com") and urlsplit(url).path == "/goto"
    if not host or redirect or _is_address(host):
        return WEAK
    own = _host(competitor_url)
    if own and _within(host, own):
        return OWN_SITE
    if any(_within(host, domain) for domain in WEAK_DOMAINS):
        return WEAK
    if any(_within(host, domain) for domain in ESTABLISHED_DOMAINS):
        return ESTABLISHED
    return ORDINARY

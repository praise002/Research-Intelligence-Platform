"""R-PIP-6: credibility is judged by simple rules."""

import pytest

from src.agent.scoring import credibility
from src.config import settings

COMPETITOR = "https://www.acme.com"


@pytest.mark.parametrize(
    "url",
    [
        "https://acme.com/pricing",
        "https://help.acme.com/billing",
        "https://www.reuters.com/technology/acme",
        "https://techcrunch.com/2026/acme",
        "https://www.g2.com/products/acme/reviews",
        "https://www.reddit.com/r/acme/comments/1",
        "https://news.ycombinator.com/item?id=1",
        "https://bsky.app/profile/did:plc:x/post/y",
        "https://small-blog.example/acme-review",
    ],
)
def test_credibility_usable_source_passes(url: str):
    assert credibility(url, COMPETITOR) >= settings.CREDIBILITY_SCORE_THRESHOLD


@pytest.mark.parametrize(
    "url",
    [
        "https://www.pinterest.com/pin/1",
        "https://www.youtube.com/watch?v=1",
        "https://www.tiktok.com/@a/video/1",
        "https://www.facebook.com/acme",
        "https://www.scribd.com/document/1",
        "http://203.0.113.9/acme",
        "https://www.google.com/goto?url=abc",
    ],
)
def test_credibility_weak_source_is_below_threshold(url: str):
    assert credibility(url, COMPETITOR) < settings.CREDIBILITY_SCORE_THRESHOLD


def test_credibility_ranks_the_competitor_above_press_above_others():
    own = credibility("https://acme.com/", COMPETITOR)
    press = credibility("https://reuters.com/a", COMPETITOR)
    other = credibility("https://blog.example/a", COMPETITOR)

    assert own > press > other


@pytest.mark.parametrize(
    "url", ["https://notacme.com/a", "https://acme.com.evil.example/a"]
)
def test_credibility_lookalike_domain_is_not_the_competitor(url: str):
    assert credibility(url, COMPETITOR) < credibility("https://acme.com/a", COMPETITOR)


@pytest.mark.parametrize("url", ["http://[abc", "https://[::1/x", ""])
def test_credibility_malformed_address_is_weak(url: str):
    assert credibility(url, COMPETITOR) < settings.CREDIBILITY_SCORE_THRESHOLD


def test_credibility_malformed_competitor_address_still_scores():
    assert credibility("https://a.example", "http://[abc") > 0

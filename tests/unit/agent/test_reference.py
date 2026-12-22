from src.agent.pipes import reference_for


def source(url: str, content: str = "text") -> dict:
    return {"url": url, "content": content}


def test_reference_for_takes_the_first_ranked_saved_page_among_the_sources():
    sources = [
        source("https://a.example/pricing", "pricing"),
        source("https://a.example", "home"),
    ]

    assert (
        reference_for(["https://a.example", "https://a.example/pricing"], sources)
        == "home"
    )


def test_reference_for_finds_the_page_in_an_earlier_round():
    kept = [source("https://a.example", "home")]
    new = [source("https://other.example", "other")]

    assert reference_for(["https://a.example"], [*kept, *new]) == "home"


def test_reference_for_is_empty_when_no_saved_page_was_read():
    assert reference_for([], [source("https://a.example")]) == ""
    assert reference_for(["https://a.example"], [source("https://b.example")]) == ""

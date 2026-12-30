import httpx
import pytest

from src.providers.safe_http import SafeTransport, UnsafeUrlError, check_url


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.1.2.3",
        "192.168.1.1",
        "169.254.169.254",
        "0.0.0.0",
        "100.64.0.1",
        "224.0.0.1",
        "::1",
        "fe80::1",
        "fd00::1",
        "::ffff:10.0.0.1",
        "64:ff9b::7f00:1",
        "64:ff9b::a9fe:a9fe",
        "64:ff9b:1::a00:1",
        "::127.0.0.1",
        "2002:7f00:1::",
    ],
)
def test_check_url_non_public_address_raises(address: str):
    with pytest.raises(UnsafeUrlError):
        check_url("http://example.test", lambda host: [address])


def test_check_url_any_private_address_among_several_raises():
    with pytest.raises(UnsafeUrlError):
        check_url("http://example.test", lambda host: ["93.184.216.34", "10.0.0.1"])


@pytest.mark.parametrize("url", ["ftp://example.test", "file:///etc/passwd", "http://"])
def test_check_url_wrong_scheme_or_no_host_raises(url: str):
    with pytest.raises(UnsafeUrlError):
        check_url(url, lambda host: ["93.184.216.34"])


def test_safe_transport_connects_to_the_checked_address():
    """Resolving again at connect time would let DNS change after the check."""
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(
            url_host=request.url.host,
            host_header=request.headers["host"],
            sni=request.extensions.get("sni_hostname"),
        )
        return httpx.Response(200)

    transport = SafeTransport(
        lambda host: ["93.184.216.34"], httpx.MockTransport(handler)
    )
    with httpx.Client(transport=transport) as client:
        response = client.get("https://example.test/page")

    assert seen == {
        "url_host": "93.184.216.34",
        "host_header": "example.test",
        "sni": "example.test",
    }
    assert str(response.url) == "https://example.test/page"


def test_check_url_prefers_ipv4_address():
    """Many hosts cannot connect out over IPv6, and only one address is used."""
    addresses = ["2606:4700::6810:84e5", "93.184.216.34"]

    assert check_url("https://example.test", lambda host: addresses) == "93.184.216.34"

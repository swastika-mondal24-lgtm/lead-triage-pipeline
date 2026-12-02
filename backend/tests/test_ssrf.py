import pytest

from app.services import ssrf
from app.services.ssrf import UnsafeURL, check_url


@pytest.fixture
def fake_dns(monkeypatch):
    table = {"example.com": ["93.184.215.14"], "evil.test": ["10.0.0.5"], "mixed.test": ["93.184.215.14", "127.0.0.1"],
             "metadata.test": ["169.254.169.254"], "v6local.test": ["::1"], "mapped.test": ["::ffff:192.168.1.1"]}

    def resolve(host):
        if host in table:
            return table[host]
        try:  # an IP literal resolves to itself
            import ipaddress
            ipaddress.ip_address(host)
            return [host]
        except ValueError:
            raise ssrf.socket.gaierror("not found")

    monkeypatch.setattr(ssrf, "resolve_host", resolve)


@pytest.mark.parametrize("url", [
    "http://localhost/", "http://127.0.0.1/", "http://169.254.169.254/latest/meta-data/",
    "http://10.1.2.3/", "http://192.168.0.1/", "http://[::1]/", "http://evil.test/", "http://mixed.test/",
    "http://metadata.test/", "http://v6local.test/", "http://mapped.test/", "http://100.64.0.1/",
    "file:///etc/passwd", "ftp://example.com/", "gopher://example.com/", "http://example.com:8080/",
    "http://user:pass@example.com/", "http://no-such-host.test/", "not a url",
])
def test_unsafe_urls_are_refused(fake_dns, url):
    with pytest.raises(UnsafeURL):
        check_url(url)


@pytest.mark.parametrize("url", ["https://example.com/", "http://example.com/path?q=1", "https://example.com:443/hook"])
def test_public_urls_are_allowed(fake_dns, url):
    assert check_url(url) == url


def test_redirect_to_private_address_is_blocked(fake_dns, monkeypatch):
    """The first hop is public, the redirect points at the metadata service: the second check must fail."""
    import httpx

    def handler(request):
        if request.url.host == "example.com":
            return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/"})
        return httpx.Response(200, text="secret")

    transport = httpx.MockTransport(handler)
    real_client = httpx.Client
    monkeypatch.setattr(ssrf.httpx, "Client", lambda **kw: real_client(transport=transport, **kw))
    with pytest.raises(UnsafeURL):
        ssrf.safe_request("GET", "http://example.com/", total_timeout=5, max_redirects=3, max_bytes=1000)
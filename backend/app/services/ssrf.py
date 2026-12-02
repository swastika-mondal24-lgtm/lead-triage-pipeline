"""One guard for every outbound request whose URL comes from users or from LLM output.

Blocks: non-http(s) schemes, ports other than 80/443, credentials in URLs, and any host that
resolves to a private, loopback, link-local (incl. 169.254.169.254 cloud metadata), reserved or
multicast address. Redirects are followed by hand so every hop is checked again.
Known residual risk: DNS rebinding between our check and httpx's own lookup (fix: pin the IP).
"""
import ipaddress
import socket
import time
from urllib.parse import urljoin, urlsplit

import httpx

ALLOWED_SCHEMES = {"http", "https"}
ALLOWED_PORTS = {80, 443}
USER_AGENT = "LeadTriageBot/1.0 (lead verification)"


class UnsafeURL(Exception):
    pass


def _is_public(ip_text: str) -> bool:
    ip = ipaddress.ip_address(ip_text.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def resolve_host(host: str) -> list[str]:
    """All addresses the host resolves to. Split out so tests can replace it."""
    infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    return sorted({info[4][0] for info in infos})


def check_url(url: str) -> str:
    """Return the URL if it is safe to request, else raise UnsafeURL with a short reason."""
    try:
        parts = urlsplit(url.strip())
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        raise UnsafeURL("malformed URL") from None
    if parts.scheme not in ALLOWED_SCHEMES:
        raise UnsafeURL("only http and https are allowed")
    if parts.username or parts.password:
        raise UnsafeURL("credentials in URLs are not allowed")
    if port not in ALLOWED_PORTS:
        raise UnsafeURL("only ports 80 and 443 are allowed")
    host = parts.hostname
    if not host:
        raise UnsafeURL("URL has no host")
    try:
        addresses = resolve_host(host)
    except (socket.gaierror, UnicodeError):
        raise UnsafeURL("host does not resolve") from None
    if not addresses:
        raise UnsafeURL("host does not resolve")
    for address in addresses:
        if not _is_public(address):
            raise UnsafeURL("host resolves to a private or reserved address")
    return url.strip()


def safe_request(method: str, url: str, *, total_timeout: float, max_redirects: int,
                 max_bytes: int, **kwargs) -> tuple[httpx.Response, bytes, str]:
    """Request with the guard applied to every hop. Returns (final response, first max_bytes of body, final URL).

    Raises UnsafeURL, httpx.TimeoutException or httpx.HTTPError.
    """
    deadline = time.monotonic() + total_timeout
    headers = {"User-Agent": USER_AGENT, **kwargs.pop("headers", {})}
    current = url
    with httpx.Client(follow_redirects=False) as client:
        for hop in range(max_redirects + 1):
            check_url(current)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise httpx.TimeoutException("total timeout exceeded")
            with client.stream(method, current, headers=headers, timeout=remaining, **kwargs) as response:
                location = response.headers.get("location")
                if response.is_redirect and location and hop < max_redirects:
                    current = urljoin(current, location)
                    method = "GET"            # browsers switch to GET after a redirect
                    kwargs.pop("json", None)
                    kwargs.pop("content", None)
                    continue
                body = b""
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) >= max_bytes or time.monotonic() > deadline:
                        break
                return response, body[:max_bytes], current
    raise httpx.TooManyRedirects("too many redirects")  # not reached: the last hop always returns
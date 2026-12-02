"""Live verification: DNS/MX for the email domain, and an HTTP check of the company website.

Every lookup has a timeout. A failure is written to enrichment_errors and the pipeline carries on.
"""
import html
import re
from concurrent.futures import ThreadPoolExecutor

import dns.exception
import dns.resolver
import httpx

from app.core.trace import trace_event
from app.services.ssrf import UnsafeURL, safe_request

DNS_TIMEOUT = 3.0
WEBSITE_TIMEOUT = 5.0
MAX_PAGE_BYTES = 100_000
TITLE_RE = re.compile(rb"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)

FREE_EMAIL_DOMAINS = {
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "ymail.com", "outlook.com",
    "hotmail.com", "live.com", "msn.com", "icloud.com", "me.com", "mac.com", "aol.com",
    "proton.me", "protonmail.com", "pm.me", "zoho.com", "zohomail.com", "gmx.com", "gmx.net",
    "mail.com", "yandex.com", "yandex.ru", "rediffmail.com", "tutanota.com", "fastmail.com",
    "hey.com", "qq.com", "163.com",
}


def empty_enrichment(reason: str | None = None) -> dict:
    return {
        "domain_valid": False, "is_free_email": False, "website_live": False,
        "website_status_code": None, "website_title": None,
        "enrichment_errors": [reason] if reason else [],
    }


def _doh_lookup(domain: str, record_type: str) -> list[str]:
    """DNS-over-HTTPS fallback, used only if normal DNS cannot reach a resolver."""
    response = httpx.get("https://cloudflare-dns.com/dns-query",
                         params={"name": domain, "type": record_type},
                         headers={"accept": "application/dns-json"}, timeout=DNS_TIMEOUT)
    data = response.json()
    if data.get("Status") == 3:
        raise dns.resolver.NXDOMAIN()
    wanted = 15 if record_type == "MX" else 1
    return [a["data"] for a in data.get("Answer", []) if a.get("type") == wanted]


def lookup(domain: str, record_type: str) -> list[str]:
    """Return records, [] if none. Raises NXDOMAIN if the domain does not exist."""
    resolver = dns.resolver.Resolver(configure=True)
    resolver.timeout = 2.0
    resolver.lifetime = DNS_TIMEOUT
    try:
        return [r.to_text() for r in resolver.resolve(domain, record_type)]
    except dns.resolver.NoAnswer:
        return []
    except (dns.exception.Timeout, dns.resolver.NoNameservers):
        return _doh_lookup(domain, record_type)


def check_dns(domain: str) -> tuple[bool, str | None, dict]:
    """(domain_valid, error, details). Valid = has MX records, or an A record (implicit MX, RFC 5321)."""
    try:
        mx = lookup(domain, "MX")
        if mx:
            return True, None, {"mx": mx[:3]}
        a_records = lookup(domain, "A")
        if a_records:
            return True, None, {"mx": [], "a": a_records[:3]}
        return False, f"dns: {domain} has no MX or A records", {}
    except dns.resolver.NXDOMAIN:
        return False, f"dns: {domain} does not exist", {}
    except Exception as exc:  # timeouts, network errors: record and continue
        return False, f"dns: lookup failed ({type(exc).__name__})", {}


def extract_title(body: bytes) -> str | None:
    match = TITLE_RE.search(body)
    if not match:
        return None
    title = html.unescape(match.group(1).decode("utf-8", errors="replace"))
    title = " ".join(title.split())
    return title[:200] or None


def check_website(domain: str) -> tuple[dict, str | None]:
    """Try https, then http. Live = final status 2xx or 3xx. A 403 bot wall is recorded but not live."""
    last_error = None
    for scheme in ("https", "http"):
        try:
            response, body, final_url = safe_request(
                "GET", f"{scheme}://{domain}/", total_timeout=WEBSITE_TIMEOUT,
                max_redirects=3, max_bytes=MAX_PAGE_BYTES)
        except UnsafeURL as exc:
            return {"website_live": False, "website_status_code": None, "website_title": None}, f"website: blocked ({exc})"
        except httpx.TimeoutException:
            last_error = f"website: {scheme} timed out after {WEBSITE_TIMEOUT:.0f}s"
            continue
        except httpx.HTTPError as exc:
            last_error = f"website: {scheme} failed ({type(exc).__name__})"
            continue
        status = response.status_code
        result = {"website_live": 200 <= status < 400, "website_status_code": status,
                  "website_title": extract_title(body)}
        error = None if result["website_live"] else f"website: HTTP {status} from {final_url}"
        return result, error
    return {"website_live": False, "website_status_code": None, "website_title": None}, last_error


def enrich(extracted: dict) -> tuple[dict, list[dict]]:
    """Run the DNS check (email domain) and the website check (company domain) at the same time."""
    email = extracted.get("email")
    email_domain = email.split("@", 1)[1] if email else None
    is_free = bool(email_domain and email_domain in FREE_EMAIL_DOMAINS)
    company_domain = extracted.get("company_domain")
    dns_domain = email_domain or company_domain
    website_domain = company_domain or (email_domain if email_domain and not is_free else None)

    result = empty_enrichment()
    result["is_free_email"] = is_free
    events: list[dict] = []

    with ThreadPoolExecutor(max_workers=2) as pool:
        dns_future = pool.submit(check_dns, dns_domain) if dns_domain else None
        web_future = (pool.submit(check_website, website_domain)
                      if website_domain and website_domain not in FREE_EMAIL_DOMAINS else None)

        if dns_future:
            valid, error, details = dns_future.result()
            result["domain_valid"] = valid
            if error:
                result["enrichment_errors"].append(error)
            events.append(trace_event("enrich_dns", domain=dns_domain, ok=valid, **details, error=error))
        else:
            result["enrichment_errors"].append("dns: no email or domain to check")

        if web_future:
            web, error = web_future.result()
            result.update(web)
            if error:
                result["enrichment_errors"].append(error)
            events.append(trace_event("enrich_website", domain=website_domain, ok=web["website_live"],
                                      status_code=web["website_status_code"], error=error))
        else:
            result["enrichment_errors"].append("website: no company domain to check")

    return result, events
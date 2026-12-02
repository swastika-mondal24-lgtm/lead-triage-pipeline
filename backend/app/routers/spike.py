"""TEMPORARY: checks that DNS lookups work on Vercel. Removed in the next commit."""
import dns.resolver
from fastapi import APIRouter, Query

router = APIRouter(tags=["spike"])


@router.get("/spike/dns")
def dns_spike(domain: str = Query("freightpulse.com", max_length=253)) -> dict:
    resolver = dns.resolver.Resolver(configure=False)  # do not depend on the host's DNS config
    resolver.nameservers = ["1.1.1.1", "8.8.8.8"]
    resolver.lifetime = 3  # seconds
    results = {}
    for record_type in ("MX", "A"):
        try:
            results[record_type] = [r.to_text() for r in resolver.resolve(domain, record_type)]
        except Exception as exc:  # spike only: record the failure type
            results[record_type] = f"error: {type(exc).__name__}"
    return {"domain": domain, "results": results}
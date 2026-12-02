"""All settings in one place, read from environment variables (backend/.env locally, Vercel settings live)."""
import os


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


def gemini_api_key() -> str | None:
    return (os.getenv("GEMINI_API_KEY") or "").strip() or None


def gemini_model() -> str:
    return os.getenv("GEMINI_MODEL", "gemini-flash-lite-latest")


# The second AI provider. All three speak the same "OpenAI-compatible" chat format,
# so switching is one setting: FALLBACK_PROVIDER=openrouter | mistral | groq.
# rpm/rpd are our own ceilings, a little below each free tier.
FALLBACK_PROVIDERS = {
    "openrouter": {
        "url": "https://openrouter.ai/api/v1/chat/completions",
        "model": "openrouter/free",  # OpenRouter picks a free model that supports JSON output
        "rpm": 15, "rpd": 45,        # free tier: 20 per minute, 50 per day
    },
    "mistral": {
        "url": "https://api.mistral.ai/v1/chat/completions",
        "model": "mistral-small-latest",
        "rpm": 20, "rpd": 900,
    },
    "groq": {
        "url": "https://api.groq.com/openai/v1/chat/completions",
        "model": "llama-3.1-8b-instant",
        "rpm": 6, "rpd": 900,
    },
}


def fallback_provider() -> str:
    name = os.getenv("FALLBACK_PROVIDER", "openrouter").strip().lower()
    return name if name in FALLBACK_PROVIDERS else "openrouter"


def fallback_api_key() -> str | None:
    return (os.getenv("FALLBACK_API_KEY") or "").strip() or None


def fallback_model() -> str:
    return os.getenv("FALLBACK_MODEL") or FALLBACK_PROVIDERS[fallback_provider()]["model"]


def fallback_url() -> str:
    return FALLBACK_PROVIDERS[fallback_provider()]["url"]


# Our own ceilings, set a little BELOW the providers' free-tier limits
LLM_LIMITS = {"gemini": {"minute": _int("GEMINI_RPM", 12), "day": _int("GEMINI_RPD", 450)}}
for _name, _p in FALLBACK_PROVIDERS.items():
    LLM_LIMITS[_name] = {"minute": _int("FALLBACK_RPM", _p["rpm"]), "day": _int("FALLBACK_RPD", _p["rpd"])}
INGEST_PER_IP_PER_HOUR = _int("INGEST_PER_IP_PER_HOUR", 300)
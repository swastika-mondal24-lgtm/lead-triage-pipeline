"""Thin HTTP clients for Gemini and the fallback (OpenRouter, Mistral or Groq). No SDKs: every status code is visible."""
import httpx

from app.core import config

RETRYABLE_KINDS = {"timeout", "network", "rate_limited", "server"}


class ProviderError(Exception):
    def __init__(self, kind: str, message: str, status: int | None = None, retry_after: float | None = None):
        super().__init__(message)
        self.kind = kind            # timeout | network | rate_limited | server | client | bad_response
        self.status = status
        self.retry_after = retry_after


def _retry_after_seconds(response: httpx.Response) -> float | None:
    try:
        return float(response.headers.get("retry-after", ""))
    except ValueError:
        return None


def _post_json(url: str, *, headers: dict, payload: dict, timeout: float) -> dict:
    try:
        response = httpx.post(url, headers=headers, json=payload, timeout=timeout)
    except httpx.TimeoutException as exc:
        raise ProviderError("timeout", f"no answer within {timeout:.1f}s") from exc
    except httpx.HTTPError as exc:
        raise ProviderError("network", type(exc).__name__) from exc

    if response.status_code == 429:
        raise ProviderError("rate_limited", "provider rate limit", 429, _retry_after_seconds(response))
    if response.status_code >= 500:
        raise ProviderError("server", "provider server error", response.status_code, _retry_after_seconds(response))
    if response.status_code >= 400:
        # 400/401/403/404: our request or key is wrong. Retrying will not help.
        raise ProviderError("client", response.text[:200], response.status_code)
    try:
        return response.json()
    except ValueError as exc:
        raise ProviderError("bad_response", "provider returned non-JSON") from exc


class GeminiClient:
    name = "gemini"

    @property
    def configured(self) -> bool:
        return config.gemini_api_key() is not None

    def complete(self, system: str, user: str, timeout: float) -> str:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{config.gemini_model()}:generateContent"
        data = _post_json(
            url,
            headers={"x-goog-api-key": config.gemini_api_key() or ""},
            payload={
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
            },
            timeout=timeout,
        )
        try:
            return data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as exc:
            # e.g. the response was blocked by a safety filter and has no candidates
            raise ProviderError("bad_response", "Gemini returned no text") from exc


class FallbackClient:
    """Any OpenAI-compatible chat API. Which one is set by FALLBACK_PROVIDER in config.py."""

    @property
    def name(self) -> str:
        return config.fallback_provider()  # "openrouter", "mistral" or "groq": shows in traces and rate counters

    @property
    def configured(self) -> bool:
        return config.fallback_api_key() is not None

    def complete(self, system: str, user: str, timeout: float) -> str:
        data = _post_json(
            config.fallback_url(),
            headers={"Authorization": f"Bearer {config.fallback_api_key()}"},
            payload={
                "model": config.fallback_model(),
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            },
            timeout=timeout,
        )
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("bad_response", f"{self.name} returned no text") from exc


def default_providers() -> list:
    """Order matters: Gemini first, the fallback second."""
    return [GeminiClient(), FallbackClient()]
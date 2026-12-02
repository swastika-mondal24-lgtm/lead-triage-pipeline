import httpx
import pytest

from app.services import llm_clients
from app.services.llm_clients import FallbackClient, GeminiClient, ProviderError


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini")
    monkeypatch.setenv("FALLBACK_API_KEY", "test-fallback")


def respond_with(monkeypatch, response=None, error=None):
    sent = {}

    def fake_post(url, headers, json, timeout):
        sent.update(url=url, headers=headers, json=json, timeout=timeout)
        if error:
            raise error
        return response

    monkeypatch.setattr(llm_clients.httpx, "post", fake_post)
    return sent


def test_gemini_request_and_answer(monkeypatch):
    body = {"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]}
    sent = respond_with(monkeypatch, httpx.Response(200, json=body))
    assert GeminiClient().complete("sys", "user", timeout=5) == '{"ok": true}'
    assert sent["headers"]["x-goog-api-key"] == "test-gemini"
    assert sent["json"]["generationConfig"] == {"temperature": 0, "responseMimeType": "application/json"}


def test_fallback_is_swappable(monkeypatch):
    # One setting picks the provider; the request format is the same for all three.
    monkeypatch.setenv("FALLBACK_API_KEY", "  test-fallback \n")  # stray spaces from copy-paste are trimmed
    body = {"choices": [{"message": {"content": '{"ok": true}'}}]}
    for provider, url_start in [("openrouter", "https://openrouter.ai/api/v1/"),
                                ("mistral", "https://api.mistral.ai/v1/"),
                                ("groq", "https://api.groq.com/openai/v1/")]:
        monkeypatch.setenv("FALLBACK_PROVIDER", provider)
        sent = respond_with(monkeypatch, httpx.Response(200, json=body))
        client = FallbackClient()
        assert client.name == provider
        assert client.complete("sys", "user", timeout=5) == '{"ok": true}'
        assert sent["url"].startswith(url_start)
        assert sent["json"]["response_format"] == {"type": "json_object"}
        assert sent["headers"]["Authorization"] == "Bearer test-fallback"
    monkeypatch.setenv("FALLBACK_PROVIDER", "nonsense")
    assert FallbackClient().name == "openrouter"


@pytest.mark.parametrize("response, error, kind, retry_after", [
    (httpx.Response(429, headers={"retry-after": "2"}), None, "rate_limited", 2.0),
    (httpx.Response(503), None, "server", None),
    (httpx.Response(401, text="bad key"), None, "client", None),
    (httpx.Response(200, text="<html>"), None, "bad_response", None),
    (httpx.Response(200, json={"candidates": []}), None, "bad_response", None),
    (None, httpx.ReadTimeout("slow"), "timeout", None),
    (None, httpx.ConnectError("down"), "network", None),
])
def test_failures_become_typed_errors(monkeypatch, response, error, kind, retry_after):
    respond_with(monkeypatch, response, error)
    with pytest.raises(ProviderError) as caught:
        GeminiClient().complete("sys", "user", timeout=5)
    assert caught.value.kind == kind and caught.value.retry_after == retry_after
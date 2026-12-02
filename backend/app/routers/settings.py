from fastapi import APIRouter

from app.core.errors import ApiError
from app.models.schemas import SettingsUpdate
from app.services import leads_repo, webhook
from app.services.ssrf import UnsafeURL, check_url

router = APIRouter(tags=["settings"])


@router.get("/settings")
def get_settings() -> dict:
    return {"webhook_url": leads_repo.get_setting(webhook.SETTING_KEY)}


@router.put("/settings")
def update_settings(update: SettingsUpdate) -> dict:
    url = (update.webhook_url or "").strip() or None
    if url:
        try:
            check_url(url)  # refuse localhost, private networks, odd ports at save time too
        except UnsafeURL as exc:
            raise ApiError(400, "unsafe_url", f"Webhook URL refused: {exc}.", "webhook_url") from None
    leads_repo.set_setting(webhook.SETTING_KEY, url)
    return {"webhook_url": url}


@router.post("/settings/test-webhook")
def test_webhook() -> dict:
    url = leads_repo.get_setting(webhook.SETTING_KEY)
    if not url:
        raise ApiError(400, "no_webhook", "Save a webhook URL first.", "webhook_url")
    line = "Test message from Lead Triage Pipeline: your webhook works."
    delivered, code, detail = webhook.post_json(url, {"event": "test", "text": line, "content": line}, "test")
    return {"delivered": delivered, "http_status": code, "detail": detail}
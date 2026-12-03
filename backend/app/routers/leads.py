import uuid

from fastapi import APIRouter, Query
from fastapi.responses import Response

from app.core.errors import ApiError
from app.core.trace import trace_event
from app.models.schemas import LeadEdit
from app.services import leads_repo, webhook
from app.services.csv_tools import to_csv
from app.services.extractor import NULLABLE_FIELDS, normalize_domain
from app.services.pipeline import run_stages

router = APIRouter(tags=["leads"])

FILTERS = {"ALL", "AUTO_QUALIFIED", "NEEDS_REVIEW", "APPROVED", "REJECTED"}
EXPORT_COLUMNS = [
    "lead_id", "created_at", "source", "status", "contact_name", "email", "company_name", "company_domain",
    "intent", "urgency", "budget", "confidence_score", "missing_fields", "domain_valid", "is_free_email",
    "website_live", "website_status_code", "website_title", "routing_reason", "webhook_status", "raw_text",
]


def _status_filter(status: str) -> str | None:
    status = status.upper()
    if status not in FILTERS:
        raise ApiError(400, "invalid_filter", f"status must be one of {', '.join(sorted(FILTERS))}", "status")
    return None if status == "ALL" else status


def _valid_id(lead_id: str) -> str:
    try:
        return str(uuid.UUID(lead_id))
    except ValueError:
        raise ApiError(404, "not_found", "No lead with that id.") from None


def _load(lead_id: str) -> dict:
    lead = leads_repo.get_lead(_valid_id(lead_id))
    if lead is None:
        raise ApiError(404, "not_found", "No lead with that id.")
    return lead


def _summary(row: dict) -> dict:
    ex = row.get("extracted") or {}
    return {
        "lead_id": str(row["id"]), "created_at": row["created_at"].isoformat(), "source": row["source"],
        "status": row["status"], "contact_name": ex.get("contact_name"), "email": ex.get("email"),
        "company_name": ex.get("company_name"), "intent": ex.get("intent"), "urgency": ex.get("urgency"),
        "confidence_score": ex.get("confidence_score"), "routing_reason": row["routing_reason"],
        "llm_failed": row["llm_failed"], "duplicate_count": row["duplicate_count"],
        "webhook_status": row["webhook_status"],
    }


def _detail(lead: dict) -> dict:
    out = {k: v for k, v in lead.items() if k not in ("id", "created_at", "updated_at", "webhook_last_at")}
    out["lead_id"] = str(lead["id"])
    for key in ("created_at", "updated_at", "webhook_last_at"):
        out[key] = lead[key].isoformat() if lead[key] else None
    return out


@router.get("/leads")
def list_leads(status: str = "ALL", limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)) -> dict:
    rows, total = leads_repo.list_leads(_status_filter(status), limit, offset)
    return {"items": [_summary(r) for r in rows], "total": total}



# These two must be declared before /leads/{lead_id}, or "stats" and "export.csv" would be read as ids.
@router.get("/leads/stats")
def lead_stats() -> dict:
    return leads_repo.status_counts()


@router.get("/leads/export.csv")
def export_csv(status: str = "ALL") -> Response:
    rows = []
    for lead in leads_repo.iter_leads_for_export(_status_filter(status)):
        ex, en = lead.get("extracted") or {}, lead.get("enrichment") or {}
        merged = {**ex, **en, "lead_id": lead["id"], "created_at": lead["created_at"].isoformat(),
                  "source": lead["source"], "status": lead["status"], "routing_reason": lead["routing_reason"],
                  "webhook_status": lead["webhook_status"], "raw_text": lead["raw_text"],
                  "missing_fields": ";".join(ex.get("missing_fields") or [])}
        rows.append([merged.get(col) for col in EXPORT_COLUMNS])
    filename = f"leads-{status.lower()}.csv"
    return Response(to_csv(EXPORT_COLUMNS, rows), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/leads/{lead_id}")
def get_lead(lead_id: str) -> dict:
    return _detail(_load(lead_id))


@router.patch("/leads/{lead_id}")
def edit_lead(lead_id: str, edit: LeadEdit) -> dict:
    lead = _load(lead_id)
    if lead["status"] != "NEEDS_REVIEW":
        raise ApiError(409, "not_editable", "Only leads in NEEDS_REVIEW can be edited.")
    before = dict(lead["extracted"] or {})
    changes = edit.model_dump(exclude_unset=True)
    for key in ("email",):
        if changes.get(key):
            changes[key] = changes[key].strip().lower()
    if "company_domain" in changes and changes["company_domain"]:
        domain = normalize_domain(changes["company_domain"])
        if domain is None:
            raise ApiError(400, "invalid_domain", "company_domain is not a valid domain.", "company_domain")
        changes["company_domain"] = domain
    for key, value in changes.items():
        if isinstance(value, str) and not value.strip():
            changes[key] = None
    after = {**before, **changes}
    after["missing_fields"] = [k for k in NULLABLE_FIELDS if after.get(k) is None]
    diff = {k: {"before": before.get(k), "after": after.get(k)} for k in changes if before.get(k) != after.get(k)}
    if not leads_repo.save_edit(lead["id"], after, trace_event("edited", changes=diff)):
        raise ApiError(409, "not_editable", "This lead was changed by someone else. Reload it.")
    return _detail(_load(lead_id))


@router.post("/leads/{lead_id}/approve")
def approve(lead_id: str) -> dict:
    lead = _load(lead_id)
    if not leads_repo.decide(lead["id"], "APPROVED", trace_event("approved", by="reviewer")):
        raise ApiError(409, "not_reviewable", f"Lead is {lead['status']}, not NEEDS_REVIEW, so it cannot be approved.")
    result = webhook.deliver(str(lead["id"]), "lead.approved")
    return {**_detail(_load(lead_id)), "webhook_result": result}


@router.post("/leads/{lead_id}/reject")
def reject(lead_id: str) -> dict:
    lead = _load(lead_id)
    if not leads_repo.decide(lead["id"], "REJECTED", trace_event("rejected", by="reviewer")):
        raise ApiError(409, "not_reviewable", f"Lead is {lead['status']}, not NEEDS_REVIEW, so it cannot be rejected.")
    return _detail(_load(lead_id))


@router.post("/leads/{lead_id}/retry-webhook")
def retry_webhook(lead_id: str) -> dict:
    lead = _load(lead_id)
    if lead["status"] not in ("AUTO_QUALIFIED", "APPROVED"):
        raise ApiError(409, "not_deliverable", "Only AUTO_QUALIFIED or APPROVED leads are sent to the webhook.")
    event = "lead.approved" if lead["status"] == "APPROVED" else "lead.auto_qualified"
    result = webhook.deliver(str(lead["id"]), event)
    return {**_detail(_load(lead_id)), "webhook_result": result}


@router.post("/leads/{lead_id}/reprocess")
def reprocess(lead_id: str) -> dict:
    lead = _load(lead_id)
    raw_text = leads_repo.claim_reprocess(lead["id"], trace_event("reprocess_requested"))
    if raw_text is None:
        raise ApiError(409, "not_reprocessable",
                       "Only leads whose AI step failed, or that are stuck in PROCESSING, can be reprocessed.")
    run_stages(str(lead["id"]), raw_text)
    return _detail(_load(lead_id))
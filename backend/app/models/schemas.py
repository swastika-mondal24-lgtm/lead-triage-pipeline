"""Pydantic models: the contract the LLM output must meet before we use any of it."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Intent = Literal["SALES", "PARTNERSHIP", "SUPPORT", "SPAM", "UNKNOWN"]
Urgency = Literal["HIGH", "MEDIUM", "LOW"]


class LLMExtraction(BaseModel):
    """Every key is required (no defaults): a missing key is a validation error, which triggers a retry."""

    model_config = ConfigDict(extra="ignore")

    contact_name: str | None
    email: str | None
    company_name: str | None
    company_domain: str | None
    intent: Intent
    urgency: Urgency
    budget: str | None
    summary: str
    confidence_score: float = Field(ge=0.0, le=1.0)

    @field_validator("contact_name", "email", "company_name", "company_domain", "budget", mode="before")
    @classmethod
    def blank_to_none(cls, value):
        if isinstance(value, str):
            value = value.strip()
            if value == "" or value.lower() in {"null", "none", "n/a", "unknown"}:
                return None
        return value

    @field_validator("intent", "urgency", mode="before")
    @classmethod
    def upper_case(cls, value):
        return value.strip().upper() if isinstance(value, str) else value


class LeadEdit(BaseModel):
    """Fields a reviewer may change. Anything else in the request is refused."""

    model_config = ConfigDict(extra="forbid")

    contact_name: str | None = None
    email: str | None = None
    company_name: str | None = None
    company_domain: str | None = None
    intent: Intent | None = None
    urgency: Urgency | None = None
    budget: str | None = None
    summary: str | None = Field(default=None, max_length=2000)


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    webhook_url: str | None = Field(default=None, max_length=2000)
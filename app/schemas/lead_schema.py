from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


class LeadOut(BaseModel):
    model_config = {"from_attributes": True}
    id: int; job_id: int | None = None
    organization_name: str; contact_person_name: str | None = None
    phone_raw: str | None = None; phone_e164: str | None = None; phone_validation_status: str
    location: str | None = None; website: str | None = None; industry: str | None = None
    business_description: str | None = None; source_url: str; source_evidence: str | None = None
    verification_status: str; confidence_score: float
    qualification_score: int | None = None; qualification_status: str | None = None; qualification_reason: str | None = None
    message_draft: str | None = None; whatsapp_link: str | None = None
    consent_status: str; outreach_status: str; reviewed: bool; is_demo: bool
    created_at: datetime; updated_at: datetime; last_verified_at: datetime | None = None


class LeadPatch(BaseModel):
    organization_name: str | None = Field(None, min_length=1, max_length=300)
    contact_person_name: str | None = Field(None, max_length=200)
    phone_raw: str | None = Field(None, max_length=60)
    location: str | None = Field(None, max_length=300)
    website: str | None = Field(None, max_length=500)
    industry: str | None = Field(None, max_length=200)
    business_description: str | None = None
    message_draft: str | None = Field(None, max_length=3000)
    consent_status: Literal["unknown", "consented", "no_consent", "do_not_contact"] | None = None
    outreach_status: Literal["not_contacted", "drafted", "contacted", "replied", "not_interested", "do_not_contact"] | None = None
    reviewed: bool | None = None
    verification_status: Literal["verified", "partially_verified", "unverified"] | None = None


class LeadPage(BaseModel):
    items: list[LeadOut]; total: int; page: int; page_size: int


from app.schemas.search_schema import MessageOptions


class MessageRequest(MessageOptions):
    purpose: str | None = Field(None, max_length=500)

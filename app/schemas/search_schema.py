from datetime import datetime
from pydantic import BaseModel, Field


class MessageOptions(BaseModel):
    sender_intro: str | None = Field(None, max_length=500)
    services: str | None = Field(None, max_length=500)
    tone: str | None = Field("professional and friendly", max_length=80)
    length: str | None = Field("short", max_length=80)
    cta: str | None = Field(None, max_length=300)
    portfolio_url: str | None = Field(None, max_length=300)
    contact_details: str | None = Field(None, max_length=300)
    custom_instructions: str | None = Field(None, max_length=800)


class SearchJobCreate(BaseModel):
    industry: str = Field(..., min_length=2, max_length=150)
    location: str = Field(..., min_length=2, max_length=200)
    lead_count: int = Field(10, ge=1, le=50)
    target_profile: str | None = Field(None, max_length=500)
    keywords: str | None = Field(None, max_length=200)
    purpose: str | None = Field(None, max_length=500)
    message_options: MessageOptions = Field(default_factory=MessageOptions)
    demo_mode: bool = False


class SearchJobOut(BaseModel):
    model_config = {"from_attributes": True}
    id: int; industry: str; location: str; requested_lead_count: int
    search_status: str; stage: str; progress: int
    total_discovered: int; total_verified: int; total_qualified: int
    error_message: str | None = None; is_demo: bool = False
    created_at: datetime; completed_at: datetime | None = None

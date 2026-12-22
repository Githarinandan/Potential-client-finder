from datetime import datetime, timezone
from sqlalchemy import Integer, String, Text, Float, DateTime, Boolean
from sqlalchemy.orm import Mapped, mapped_column
from app.database.database import Base


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Lead(Base):
    __tablename__ = "leads"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)
    organization_name: Mapped[str] = mapped_column(String(300))
    contact_person_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    phone_raw: Mapped[str | None] = mapped_column(String(60), nullable=True)
    phone_e164: Mapped[str | None] = mapped_column(String(20), index=True, nullable=True)
    phone_validation_status: Mapped[str] = mapped_column(String(30), default="missing")
    location: Mapped[str | None] = mapped_column(String(300), nullable=True)
    website: Mapped[str | None] = mapped_column(String(500), nullable=True)
    domain: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    industry: Mapped[str | None] = mapped_column(String(200), nullable=True)
    business_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_url: Mapped[str] = mapped_column(String(800), default="")
    source_evidence: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON
    verification_status: Mapped[str] = mapped_column(String(30), default="unverified")
    confidence_score: Mapped[float] = mapped_column(Float, default=0.0)
    qualification_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    qualification_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    qualification_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    message_draft: Mapped[str | None] = mapped_column(Text, nullable=True)
    whatsapp_link: Mapped[str | None] = mapped_column(Text, nullable=True)
    consent_status: Mapped[str] = mapped_column(String(30), default="unknown")
    outreach_status: Mapped[str] = mapped_column(String(30), default="not_contacted")
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class SearchJob(Base):
    __tablename__ = "search_jobs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    industry: Mapped[str] = mapped_column(String(200))
    location: Mapped[str] = mapped_column(String(300))
    requested_lead_count: Mapped[int] = mapped_column(Integer)
    params_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    search_status: Mapped[str] = mapped_column(String(20), default="queued")  # queued/running/completed/failed/cancelled
    stage: Mapped[str] = mapped_column(String(20), default="QUEUED")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    total_discovered: Mapped[int] = mapped_column(Integer, default=0)
    total_verified: Mapped[int] = mapped_column(Integer, default=0)
    total_qualified: Mapped[int] = mapped_column(Integer, default=0)
    activity_log: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON list of real events
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Suppression(Base):
    """Do-not-contact list. Matches on E.164 phone or domain."""
    __tablename__ = "suppression"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    phone_e164: Mapped[str | None] = mapped_column(String(20), index=True, nullable=True)
    domain: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

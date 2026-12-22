"""All DB access lives here (ORM only => no SQL injection surface)."""
import json
from sqlalchemy import select, func, or_
from sqlalchemy.orm import Session
from app.database.models import Lead, SearchJob, Suppression, now

LEAD_EDITABLE = {
    "organization_name", "contact_person_name", "phone_raw", "location", "website", "industry",
    "business_description", "message_draft", "consent_status", "outreach_status", "reviewed",
    "verification_status",
}


# ---------- suppression ----------
def is_suppressed(db: Session, phone_e164: str | None, domain: str | None) -> bool:
    conds = []
    if phone_e164: conds.append(Suppression.phone_e164 == phone_e164)
    if domain: conds.append(Suppression.domain == domain)
    if not conds: return False
    return db.scalar(select(func.count()).select_from(Suppression).where(or_(*conds))) > 0


def add_suppression(db: Session, phone_e164, domain, reason="marked do-not-contact"):
    if phone_e164 or domain:
        if not is_suppressed(db, phone_e164, domain):
            db.add(Suppression(phone_e164=phone_e164, domain=domain, reason=reason))
            db.commit()


# ---------- duplicates ----------
def find_duplicate(db: Session, phone_e164: str | None, domain: str | None, is_demo=False) -> Lead | None:
    conds = []
    if phone_e164: conds.append(Lead.phone_e164 == phone_e164)
    if domain: conds.append(Lead.domain == domain)
    if not conds: return None
    return db.scalars(select(Lead).where(or_(*conds), Lead.is_demo == is_demo)).first()


# ---------- leads ----------
def create_lead(db: Session, **fields) -> Lead:
    lead = Lead(**fields)
    db.add(lead); db.commit(); db.refresh(lead)
    return lead


def get_lead(db: Session, lead_id: int) -> Lead | None:
    return db.get(Lead, lead_id)


def update_lead(db: Session, lead: Lead, data: dict) -> Lead:
    for k, v in data.items():
        if k in LEAD_EDITABLE: setattr(lead, k, v)
    if "phone_raw" in data:
        from app.services.validation_service import validate_phone
        from app.services.whatsapp_service import build_link
        res = validate_phone(lead.phone_raw)
        lead.phone_e164, lead.phone_validation_status = res["e164"], res["status"]
        lead.whatsapp_link = build_link(res["e164"], lead.message_draft, res.get("can_whatsapp", True)) if not lead.is_demo else None
    elif "message_draft" in data and lead.phone_e164 and not lead.is_demo:
        from app.services.whatsapp_service import build_link
        lead.whatsapp_link = build_link(lead.phone_e164, lead.message_draft)
    if lead.outreach_status == "do_not_contact" or lead.consent_status == "do_not_contact":
        add_suppression(db, lead.phone_e164, lead.domain)
    db.commit(); db.refresh(lead)
    return lead


def query_leads(db: Session, q=None, location=None, industry=None, verification=None, has_phone=None,
                sort="score_desc", include_demo=True, job_id=None, page=1, page_size=50):
    stmt = select(Lead)
    if not include_demo: stmt = stmt.where(Lead.is_demo == False)  # noqa: E712
    if job_id: stmt = stmt.where(Lead.job_id == job_id)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Lead.organization_name.ilike(like), Lead.website.ilike(like), Lead.phone_e164.ilike(like),
                              Lead.business_description.ilike(like)))
    if location: stmt = stmt.where(Lead.location.ilike(f"%{location}%"))
    if industry: stmt = stmt.where(Lead.industry.ilike(f"%{industry}%"))
    if verification: stmt = stmt.where(Lead.verification_status == verification)
    if has_phone is True: stmt = stmt.where(Lead.phone_validation_status == "valid")
    if has_phone is False: stmt = stmt.where(Lead.phone_validation_status != "valid")
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    order = {"score_desc": Lead.qualification_score.desc().nullslast(), "score_asc": Lead.qualification_score.asc(),
             "newest": Lead.created_at.desc(), "name": Lead.organization_name.asc()}.get(sort, Lead.id.desc())
    items = db.scalars(stmt.order_by(order, Lead.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return items, total


def leads_for_export(db: Session, ids=None, include_demo=False):
    stmt = select(Lead).where(Lead.outreach_status != "do_not_contact", Lead.consent_status != "do_not_contact")
    if ids: stmt = stmt.where(Lead.id.in_(ids))
    stmt = stmt.where(Lead.is_demo == True) if include_demo else stmt.where(Lead.is_demo == False)  # noqa: E712
    leads = db.scalars(stmt.order_by(Lead.qualification_score.desc().nullslast(), Lead.id)).all()
    return [l for l in leads if not is_suppressed(db, l.phone_e164, l.domain)]


def stats(db: Session) -> dict:
    live = Lead.is_demo == False  # noqa: E712
    c = lambda *w: db.scalar(select(func.count()).select_from(Lead).where(live, *w))
    return {
        "total_leads": c(),
        "verified": c(Lead.verification_status == "verified"),
        "qualified": c(Lead.qualification_status == "qualified"),
        "valid_phone": c(Lead.phone_validation_status == "valid"),
        "completed_searches": db.scalar(select(func.count()).select_from(SearchJob).where(SearchJob.search_status == "completed")),
        "demo_leads": db.scalar(select(func.count()).select_from(Lead).where(Lead.is_demo == True)),  # noqa: E712
    }


# ---------- jobs ----------
def create_job(db: Session, **f) -> SearchJob:
    job = SearchJob(**f); db.add(job); db.commit(); db.refresh(job); return job


def get_job(db: Session, job_id: int) -> SearchJob | None:
    return db.get(SearchJob, job_id)


def update_job(db: Session, job_id: int, **f):
    job = db.get(SearchJob, job_id)
    for k, v in f.items(): setattr(job, k, v)
    db.commit(); return job


def log_event(db: Session, job_id: int, stage: str, message: str):
    job = db.get(SearchJob, job_id)
    events = json.loads(job.activity_log or "[]")
    events.append({"t": now().isoformat(timespec="seconds"), "stage": stage, "message": message})
    job.activity_log = json.dumps(events[-300:]); job.stage = stage
    db.commit()


def list_jobs(db: Session, page=1, page_size=50):
    return db.scalars(select(SearchJob).order_by(SearchJob.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()

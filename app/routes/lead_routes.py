from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.database.database import get_db
from app.database import repository as repo
from app.schemas.lead_schema import LeadOut, LeadPatch, LeadPage, MessageRequest
from app.services import whatsapp_service, gemini_service

router = APIRouter(prefix="/api")


@router.get("/leads", response_model=LeadPage)
def list_leads(q: str | None = None, location: str | None = None, industry: str | None = None,
               verification: str | None = None, has_phone: bool | None = None, sort: str = "score_desc",
               include_demo: bool = True, job_id: int | None = None,
               page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200), db: Session = Depends(get_db)):
    items, total = repo.query_leads(db, q, location, industry, verification, has_phone, sort, include_demo, job_id, page, page_size)
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/stats")
def stats(db: Session = Depends(get_db)):
    return repo.stats(db)


@router.get("/leads/{lead_id}", response_model=LeadOut)
def get_lead(lead_id: int, db: Session = Depends(get_db)):
    lead = repo.get_lead(db, lead_id)
    if not lead: raise HTTPException(404, "Lead not found")
    return lead


@router.patch("/leads/{lead_id}", response_model=LeadOut)
def patch_lead(lead_id: int, body: LeadPatch, db: Session = Depends(get_db)):
    lead = repo.get_lead(db, lead_id)
    if not lead: raise HTTPException(404, "Lead not found")
    return repo.update_lead(db, lead, body.model_dump(exclude_unset=True))


@router.delete("/leads/{lead_id}", status_code=204)
def delete_lead(lead_id: int, db: Session = Depends(get_db)):
    lead = repo.get_lead(db, lead_id)
    if not lead: raise HTTPException(404, "Lead not found")
    db.delete(lead); db.commit()


@router.post("/leads/{lead_id}/generate-message", response_model=LeadOut)
def generate_message(lead_id: int, body: MessageRequest, db: Session = Depends(get_db)):
    lead = repo.get_lead(db, lead_id)
    if not lead: raise HTTPException(404, "Lead not found")
    if lead.is_demo: raise HTTPException(400, "Demo records do not use live message generation")
    try:
        text = whatsapp_service.generate_whatsapp_message(
            {"organization_name": lead.organization_name, "industry": lead.industry, "location": lead.location,
             "website": lead.website, "business_description": lead.business_description}, body.model_dump())
    except gemini_service.GeminiNotConfigured as exc:
        raise HTTPException(400, str(exc))
    except gemini_service.GeminiError as exc:
        raise HTTPException(502, str(exc))
    return repo.update_lead(db, lead, {"message_draft": text, "outreach_status": "drafted"
                                       if lead.outreach_status == "not_contacted" else lead.outreach_status})

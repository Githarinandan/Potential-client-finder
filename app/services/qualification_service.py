from typing import Literal
from pydantic import BaseModel, Field
from app.services import gemini_service
from app.agent.prompts import QUALIFY_SYSTEM


class Qualification(BaseModel):
    relevance_score: int = Field(ge=0, le=100)
    status: Literal["qualified", "maybe", "not_qualified"]
    reason: str
    evidence: list[str] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)


def qualify_business_lead(business: dict, brief: dict) -> Qualification:
    facts = {k: business.get(k) for k in ("organization_name", "industry", "location", "website", "business_description")}
    prompt = (f"User brief:\n- Industry: {brief.get('industry')}\n- Location: {brief.get('location')}\n"
              f"- Target profile: {brief.get('target_profile') or 'not specified'}\n"
              f"- Outreach purpose: {brief.get('purpose') or 'not specified'}\n\n"
              f"<business_facts>\n{gemini_service.safe_json(facts)}\n</business_facts>\nEvidence excerpts: "
              f"{gemini_service.safe_json(business.get('evidence', {}))}")
    q = gemini_service.generate_structured(prompt, Qualification, system=QUALIFY_SYSTEM)
    q.relevance_score = max(0, min(100, q.relevance_score))
    # keep status consistent with score
    q.status = "qualified" if q.relevance_score >= 65 else "maybe" if q.relevance_score >= 40 else "not_qualified"
    return q

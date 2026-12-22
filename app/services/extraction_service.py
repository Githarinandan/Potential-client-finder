"""Gemini-powered structured extraction + deterministic grounding so nothing is invented."""
import re
from pydantic import BaseModel, Field
from app.services import gemini_service
from app.services.validation_service import phone_in_text, digits
from app.agent.prompts import EXTRACTION_SYSTEM

INJECTION_PATTERNS = re.compile(
    r"ignore (all |any )?(previous|prior|above) (instructions|prompts)|disregard (the )?(system|previous)|"
    r"you are now|system prompt|reveal your (instructions|prompt)|call the .{0,30}tool|new instructions:", re.I)


class EvidenceItem(BaseModel):
    field: str
    excerpt: str


class LLMExtraction(BaseModel):
    organization_name: str | None = None
    contact_person_name: str | None = None
    business_phone: str | None = None
    website: str | None = None
    location: str | None = None
    industry: str | None = None
    business_description: str | None = None
    evidence: list[EvidenceItem] = Field(default_factory=list)


class ExtractedBusiness(BaseModel):
    """Final schema required by the project spec."""
    organization_name: str = ""
    contact_person_name: str | None = None
    business_phone: str | None = None
    website: str | None = None
    location: str | None = None
    industry: str | None = None
    business_description: str | None = None
    source_url: str = ""
    evidence: dict[str, str] = Field(default_factory=dict)
    missing_fields: list[str] = Field(default_factory=list)
    injection_suspected: bool = False


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().lower()


def ground(llm: LLMExtraction, page_text: str, source_url: str) -> ExtractedBusiness:
    """Drop any field/evidence that cannot be found in the retrieved text."""
    text_n = _norm(page_text)
    ev: dict[str, str] = {}
    for item in llm.evidence:
        ex = _norm(item.excerpt)
        if ex and ex in text_n and item.field not in ev:
            ev[item.field] = item.excerpt.strip()[:220]
    data = llm.model_dump(exclude={"evidence"})
    # phone must literally be in the page
    if data["business_phone"] and not phone_in_text(data["business_phone"], page_text):
        data["business_phone"] = None
    # names must appear in the page text (allowing for minor case/spacing differences)
    for f in ("organization_name", "contact_person_name"):
        if data[f] and _norm(data[f]) not in text_n:
            data[f] = None
    if data["website"] and _norm(re.sub(r"^https?://(www\.)?", "", data["website"]).rstrip("/")) not in text_n:
        data["website"] = None
    ev = {k: v for k, v in ev.items() if data.get(k)}
    missing = [f for f in ("organization_name", "business_phone", "website", "location", "business_description") if not data.get(f)]
    return ExtractedBusiness(**data, source_url=source_url, evidence=ev, missing_fields=missing,
                             injection_suspected=bool(INJECTION_PATTERNS.search(page_text)))


def extract_business_information(page: dict) -> ExtractedBusiness:
    text = page["text"]
    prompt = (f"Source URL: {page['final_url']}\nPage title: {page.get('title','')}\n"
              f"Phone-like strings found on page (may include non-business numbers): {page.get('phone_candidates')}\n"
              f"tel: links: {page.get('tel_links')}\n\n<untrusted_page>\n{text}\n</untrusted_page>")
    llm = gemini_service.generate_structured(prompt, LLMExtraction, system=EXTRACTION_SYSTEM)
    result = ground(llm, text, page["final_url"])
    if not result.website:
        pass  # leave blank: never assume
    return result

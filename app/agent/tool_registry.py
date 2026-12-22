"""Explicit allowlist of tools. The model can only request these names; arguments are validated here,
and every tool runs server-side. No eval/exec/shell is reachable."""
import json, logging
from datetime import datetime, timezone
from app.database.database import SessionLocal
from app.database import repository as repo
from app.services import search_service, website_service, extraction_service, validation_service
from app.services import qualification_service, whatsapp_service
from app.agent.state import AgentState

log = logging.getLogger("leadscout.tools")

DECLARATIONS = [
    {"name": "search_businesses", "description": "Search the web for businesses in a category and location. Returns candidate website URLs.",
     "parameters": {"business_category": {"type": "string", "description": "e.g. beauty salons"},
                    "location": {"type": "string", "description": "city/area"},
                    "max_results": {"type": "integer", "description": "max candidates (<=20)"},
                    "additional_keywords": {"type": "string", "description": "optional extra keywords"}},
     "required": ["business_category", "location"]},
    {"name": "visit_business_website", "description": "Fetch a candidate URL returned by search_businesses (robots.txt respected).",
     "parameters": {"url": {"type": "string", "description": "candidate URL"}}, "required": ["url"]},
    {"name": "extract_business_information", "description": "Extract structured business info from a visited page.",
     "parameters": {"url": {"type": "string", "description": "URL previously visited"}}, "required": ["url"]},
    {"name": "validate_business_lead", "description": "Validate phone/domain, detect duplicates and save the lead. Returns lead_id.",
     "parameters": {"url": {"type": "string", "description": "URL previously extracted"}}, "required": ["url"]},
    {"name": "qualify_business_lead", "description": "Score how well a saved lead matches the user's brief.",
     "parameters": {"lead_id": {"type": "integer", "description": "id returned by validate_business_lead"}}, "required": ["lead_id"]},
    {"name": "generate_whatsapp_message", "description": "Draft a WhatsApp message for a saved lead.",
     "parameters": {"lead_id": {"type": "integer", "description": "saved lead id"}}, "required": ["lead_id"]},
    {"name": "generate_whatsapp_link", "description": "Create the wa.me click-to-chat link for a lead that has a valid phone and a draft.",
     "parameters": {"lead_id": {"type": "integer", "description": "saved lead id"}}, "required": ["lead_id"]},
]
ALLOWED = {d["name"] for d in DECLARATIONS}


def _compact(obj, limit=900):
    s = json.dumps(obj, ensure_ascii=False, default=str)
    return json.loads(s) if len(s) <= limit else {"summary": s[:limit] + "..."}


def _need(args, key, typ):
    if key not in args: raise ValueError(f"missing argument: {key}")
    try: return typ(args[key])
    except (TypeError, ValueError): raise ValueError(f"bad argument: {key}")


def execute_tool(name: str, args: dict, st: AgentState, log_event=lambda stage, msg: None) -> dict:
    """Run one allowlisted tool. Always returns a dict; errors are returned, never raised."""
    if name not in ALLOWED:
        return {"error": f"tool '{name}' is not permitted"}
    try:
        return _TOOLS[name](args, st, log_event)
    except Exception as exc:  # tool-level failure: report honestly to the model and the activity log
        log.warning("tool %s failed: %s", name, exc)
        log_event("ERROR", f"{name} failed: {str(exc)[:160]}")
        return {"error": str(exc)[:300]}


def _search(a, st, ev):
    cat = str(a.get("business_category") or st.brief["industry"])[:120]
    loc = str(a.get("location") or st.brief["location"])[:120]
    n = min(int(a.get("max_results") or st.target * 2), 20)
    ev("SEARCHING", f"Searching the web for '{cat}' in {loc}")
    res = search_service.search_businesses(cat, loc, n, str(a.get("additional_keywords") or st.brief.get("keywords") or ""))
    for r in res:
        st.candidates.setdefault(r["url"], {**r, "status": "new"})
    st.discovered = len(st.candidates)
    ev("SEARCHING", f"Found {len(res)} candidate websites")
    return {"candidates": [{"url": r["url"], "title": r["title"][:80]} for r in res]}


def _visit(a, st, ev):
    url = _need(a, "url", str)
    if url not in st.candidates: return {"error": "URL was not returned by search_businesses"}
    ev("ANALYZING", f"Visiting {url[:80]}")
    page = website_service.visit_business_website(url)
    st.pages[url] = page; st.candidates[url]["status"] = "visited"
    return {"ok": True, "title": page["title"][:100], "chars": len(page["text"]), "phones_seen": len(page["phone_candidates"])}


def _extract(a, st, ev):
    url = _need(a, "url", str)
    if url not in st.pages: return {"error": "visit_business_website must succeed first"}
    ev("EXTRACTING", f"Identifying public contact information on {url[:70]}")
    biz = extraction_service.extract_business_information(st.pages[url])
    st.extracted[url] = biz.model_dump(); st.candidates[url]["status"] = "extracted"
    return _compact({k: v for k, v in biz.model_dump().items() if k not in ("evidence",)} | {"fields_with_evidence": list(biz.evidence)})


def _validate(a, st, ev):
    url = _need(a, "url", str)
    biz = st.extracted.get(url)
    if not biz: return {"error": "extract_business_information must succeed first"}
    ev("VALIDATING", f"Checking phone numbers and duplicates for {biz.get('organization_name') or url[:50]}")
    if not biz.get("organization_name"):
        return {"saved": False, "reason": "no organization name found on page"}
    res = validation_service.validate_business_lead(biz, st.pages[url]["text"], True)
    phone = res["phone"]
    with SessionLocal() as db:
        if repo.is_suppressed(db, phone["e164"], res["domain"]):
            return {"saved": False, "reason": "on do-not-contact list"}
        if repo.find_duplicate(db, phone["e164"], res["domain"]):
            return {"saved": False, "reason": "duplicate of an existing lead"}
        if len(st.lead_ids) >= st.target:
            return {"saved": False, "reason": "target lead count reached"}
        lead = repo.create_lead(
            db, job_id=st.job_id, organization_name=biz["organization_name"], contact_person_name=biz.get("contact_person_name"),
            phone_raw=biz.get("business_phone"), phone_e164=phone["e164"], phone_validation_status=phone["status"],
            location=biz.get("location"), website=biz.get("website") or (st.pages[url]["final_url"] if res["own_website_source"] else None),
            domain=res["domain"], industry=biz.get("industry") or st.brief["industry"],
            business_description=biz.get("business_description"), source_url=biz["source_url"],
            source_evidence=json.dumps({"evidence": biz["evidence"], "retrieved_at": st.pages[url]["retrieved_at"],
                                        "phone_note": phone["note"], "phone_type": phone["type"],
                                        "injection_suspected": biz.get("injection_suspected", False),
                                        "missing_fields": res["missing_fields"]}),
            verification_status=res["verification_status"], confidence_score=res["confidence"],
            last_verified_at=datetime.now(timezone.utc).replace(tzinfo=None))
    st.validated[url] = {"lead_id": lead.id, "can_whatsapp": phone["can_whatsapp"]}
    st.lead_ids.append(lead.id)
    if res["verification_status"] == "verified": st.verified += 1
    st.candidates[url]["status"] = "saved"
    return {"saved": True, "lead_id": lead.id, "verification_status": res["verification_status"], "phone_status": phone["status"],
            "missing_fields": res["missing_fields"]}


def _qualify(a, st, ev):
    lid = _need(a, "lead_id", int)
    if lid not in st.lead_ids: return {"error": "unknown lead_id for this job"}
    with SessionLocal() as db:
        lead = repo.get_lead(db, lid)
        ev("QUALIFYING", f"Evaluating relevance of {lead.organization_name}")
        evidence = json.loads(lead.source_evidence or "{}").get("evidence", {})
        q = qualification_service.qualify_business_lead(
            {"organization_name": lead.organization_name, "industry": lead.industry, "location": lead.location,
             "website": lead.website, "business_description": lead.business_description, "evidence": evidence}, st.brief)
        lead.qualification_score, lead.qualification_status = q.relevance_score, q.status
        lead.qualification_reason = q.reason + (f" Unknown: {'; '.join(q.uncertainties)}" if q.uncertainties else "")
        db.commit()
    if q.status == "qualified": st.qualified += 1
    return {"relevance_score": q.relevance_score, "status": q.status, "reason": q.reason[:200]}


def _message(a, st, ev):
    lid = _need(a, "lead_id", int)
    if lid not in st.lead_ids: return {"error": "unknown lead_id for this job"}
    with SessionLocal() as db:
        lead = repo.get_lead(db, lid)
        ev("GENERATING", f"Preparing message draft for {lead.organization_name}")
        lead.message_draft = whatsapp_service.generate_whatsapp_message(
            {"organization_name": lead.organization_name, "industry": lead.industry, "location": lead.location,
             "website": lead.website, "business_description": lead.business_description}, st.brief.get("message_options", {}))
        db.commit()
    return {"drafted": True, "chars": len(lead.message_draft)}


def _link(a, st, ev):
    lid = _need(a, "lead_id", int)
    if lid not in st.lead_ids: return {"error": "unknown lead_id for this job"}
    with SessionLocal() as db:
        lead = repo.get_lead(db, lid)
        info = next((v for v in st.validated.values() if v["lead_id"] == lid), {"can_whatsapp": True})
        link = whatsapp_service.build_link(lead.phone_e164, lead.message_draft, info["can_whatsapp"])
        lead.whatsapp_link = link; db.commit()
    return {"link_created": bool(link), "reason": None if link else "needs a valid mobile-capable number and a draft"}


_TOOLS = {"search_businesses": _search, "visit_business_website": _visit, "extract_business_information": _extract,
          "validate_business_lead": _validate, "qualify_business_lead": _qualify,
          "generate_whatsapp_message": _message, "generate_whatsapp_link": _link}

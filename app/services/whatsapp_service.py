from urllib.parse import quote
from app.services import gemini_service
from app.agent.prompts import MESSAGE_SYSTEM

MAX_LINK_MESSAGE = 1800


def build_link(e164: str | None, message: str | None, can_whatsapp: bool = True) -> str | None:
    """https://wa.me/<digits>?text=<url-encoded>. Returns None for missing/invalid numbers or empty messages."""
    if not e164 or not message or not can_whatsapp:
        return None
    number = "".join(c for c in e164 if c.isdigit())
    if len(number) < 8 or len(number) > 15:
        return None
    return f"https://wa.me/{number}?text={quote(message[:MAX_LINK_MESSAGE], safe='')}"


def generate_whatsapp_message(business: dict, options: dict) -> str:
    facts = {k: business.get(k) for k in ("organization_name", "industry", "location", "website", "business_description")}
    prompt = (f"Business facts (verified from public sources):\n{gemini_service.safe_json(facts)}\n\n"
              f"Sender introduction: {options.get('sender_intro') or 'not provided'}\n"
              f"Services offered: {options.get('services') or options.get('purpose') or 'not provided'}\n"
              f"Outreach purpose: {options.get('purpose') or 'not provided'}\n"
              f"Tone: {options.get('tone') or 'professional and friendly'}\n"
              f"Length: {options.get('length') or 'short (about 60-90 words)'}\n"
              f"Call to action: {options.get('cta') or 'ask if they would like to know more'}\n"
              f"Portfolio/website URL: {options.get('portfolio_url') or 'none'}\n"
              f"Sender contact details: {options.get('contact_details') or 'none'}\n"
              f"Extra instructions: {options.get('custom_instructions') or 'none'}")
    return gemini_service.generate_text(prompt, system=MESSAGE_SYSTEM, temperature=0.7).strip().strip('"')

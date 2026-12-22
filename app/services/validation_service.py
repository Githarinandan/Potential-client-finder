"""Deterministic validation. A syntactically valid number does NOT prove ownership or WhatsApp registration."""
import re
from urllib.parse import urlparse
import phonenumbers
from phonenumbers import PhoneNumberType as PT

NOTE = "Syntactic validation only: does not prove the number belongs to this business or is registered on WhatsApp."


def validate_phone(raw: str | None, default_region: str = "IN") -> dict:
    if not raw or not str(raw).strip():
        return {"status": "missing", "e164": None, "type": None, "can_whatsapp": False, "note": "No phone found."}
    try:
        num = phonenumbers.parse(str(raw).strip(), default_region)
    except phonenumbers.NumberParseException:
        return {"status": "invalid", "e164": None, "type": None, "can_whatsapp": False, "note": "Could not parse."}
    if not phonenumbers.is_valid_number(num):
        return {"status": "invalid", "e164": None, "type": None, "can_whatsapp": False, "note": "Not a valid number."}
    t = phonenumbers.number_type(num)
    tname = {PT.MOBILE: "mobile", PT.FIXED_LINE: "landline", PT.FIXED_LINE_OR_MOBILE: "fixed_or_mobile",
             PT.TOLL_FREE: "toll_free", PT.VOIP: "voip"}.get(t, "other")
    return {"status": "valid", "e164": phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164),
            "type": tname, "can_whatsapp": t in (PT.MOBILE, PT.FIXED_LINE_OR_MOBILE, PT.UNKNOWN, PT.VOIP) and True,
            "note": NOTE}


def normalize_domain(url: str | None) -> str | None:
    if not url: return None
    u = url.strip()
    if "//" not in u: u = "http://" + u
    host = (urlparse(u).hostname or "").lower()
    host = host.removeprefix("www.")
    return host or None


def digits(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def phone_in_text(phone: str | None, text: str) -> bool:
    """Grounding check: the phone's last 10 digits must literally appear in the page digits."""
    d = digits(phone)
    return bool(d) and len(d) >= 8 and d[-10:] in digits(text)


def validate_business_lead(extracted: dict, page_text: str, source_available: bool, default_region: str = "IN") -> dict:
    phone = validate_phone(extracted.get("business_phone"), default_region)
    domain = normalize_domain(extracted.get("website")) or normalize_domain(extracted.get("source_url"))
    src_domain = normalize_domain(extracted.get("source_url"))
    missing = [f for f in ("organization_name", "business_phone", "website", "location", "business_description")
               if not extracted.get(f)]
    phone_grounded = phone_in_text(extracted.get("business_phone"), page_text) if extracted.get("business_phone") else False
    own_site = bool(domain and src_domain and domain == src_domain)
    score = 0.0
    score += 0.25 if extracted.get("organization_name") else 0
    score += 0.30 if phone["status"] == "valid" and phone_grounded else 0
    score += 0.15 if own_site else 0
    score += 0.10 if extracted.get("location") else 0
    score += 0.10 if source_available else 0
    score += 0.10 if extracted.get("evidence") else 0
    if phone["status"] == "valid" and phone_grounded and own_site and extracted.get("organization_name"):
        status = "verified"
    elif score >= 0.4:
        status = "partially_verified"
    else:
        status = "unverified"
    return {"phone": phone, "domain": domain, "missing_fields": missing, "phone_grounded": phone_grounded,
            "own_website_source": own_site, "source_available": source_available,
            "confidence": round(min(score, 1.0), 2), "verification_status": status}

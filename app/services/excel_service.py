from datetime import datetime
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

NAVY, TEAL, BAND = "0F1B2D", "10B981", "EAF3F8"
COLS = [("Serial Number", 8), ("Organization Name", 30), ("Contact Person", 20), ("Phone Number", 18), ("Location", 28),
        ("Website", 30), ("Industry", 20), ("Business Description", 50), ("Source URL", 34), ("Verification Status", 18),
        ("Qualification Score", 12), ("Personalized WhatsApp Message", 60), ("WhatsApp Link", 22),
        ("Consent Status", 16), ("Outreach Status", 16)]
thin = Side(style="thin", color="D0D7DE")


def filename(now: datetime | None = None) -> str:
    return f"LeadScout_AI_Leads_{(now or datetime.now()).strftime('%Y%m%d')}.xlsx"


def _link(cell, url, text=None):
    if url:
        cell.value = text or url
        cell.hyperlink = url
        cell.font = Font(color="0563C1", underline="single")


def export_leads_to_excel(leads: list, demo: bool = False) -> bytes:
    wb = Workbook(); ws = wb.active
    ws.title = "Demo Leads (Synthetic)" if demo else "Business Leads"
    n = len(COLS)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=n)
    ws["A1"] = "LeadScout AI - Business Leads" + ("  [DEMO: SYNTHETIC DATA, NOT REAL BUSINESSES]" if demo else "")
    ws["A1"].font = Font(size=18, bold=True, color="FFFFFF"); ws["A1"].fill = PatternFill("solid", fgColor=NAVY)
    ws["A1"].alignment = Alignment(vertical="center", indent=1); ws.row_dimensions[1].height = 32
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=n)
    ws["A2"] = (f"Generated {datetime.now().strftime('%d %b %Y, %H:%M')} | {len(leads)} leads | Drafts require human review; "
                "phone validity does not prove WhatsApp registration. Respect consent and privacy rules.")
    ws["A2"].font = Font(italic=True, color="475569")
    hdr = 4
    for i, (name, w) in enumerate(COLS, 1):
        c = ws.cell(hdr, i, name)
        c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor=NAVY if i % 2 else "17304F")
        c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.row_dimensions[hdr].height = 30
    for idx, l in enumerate(leads, 1):
        r = hdr + idx
        vals = [idx, l.organization_name, l.contact_person_name, None, l.location, None, l.industry, l.business_description,
                None, (l.verification_status or "").replace("_", " ").title(), l.qualification_score, l.message_draft, None,
                (l.consent_status or "").replace("_", " ").title(), (l.outreach_status or "").replace("_", " ").title()]
        for i, v in enumerate(vals, 1):
            c = ws.cell(r, i, v)
            c.alignment = Alignment(wrap_text=True, vertical="top"); c.border = Border(top=thin, bottom=thin, left=thin, right=thin)
            if idx % 2 == 0: c.fill = PatternFill("solid", fgColor=BAND)
        pc = ws.cell(r, 4, l.phone_e164 or l.phone_raw or ""); pc.number_format = "@"; pc.data_type = "s"
        _link(ws.cell(r, 6), l.website); _link(ws.cell(r, 9), l.source_url)
        _link(ws.cell(r, 13), l.whatsapp_link, "Open WhatsApp draft")
    ws.freeze_panes = ws.cell(hdr + 1, 1)
    ws.auto_filter.ref = f"A{hdr}:{get_column_letter(n)}{hdr + max(len(leads), 1)}"
    # summary
    s = wb.create_sheet("Summary")
    s.column_dimensions["A"].width = 38; s.column_dimensions["B"].width = 16
    s["A1"] = "Lead statistics"; s["A1"].font = Font(size=16, bold=True, color=NAVY)
    rows = [("Total leads", len(leads)),
            ("Verified", sum(l.verification_status == "verified" for l in leads)),
            ("Partially verified", sum(l.verification_status == "partially_verified" for l in leads)),
            ("Unverified", sum(l.verification_status == "unverified" for l in leads)),
            ("Qualified", sum(l.qualification_status == "qualified" for l in leads)),
            ("With valid phone number", sum(l.phone_validation_status == "valid" for l in leads)),
            ("With WhatsApp draft link", sum(bool(l.whatsapp_link) for l in leads)),
            ("Reviewed by a human", sum(bool(l.reviewed) for l in leads)),
            ("Data type", "SYNTHETIC DEMO" if demo else "Live search results"),
            ("Generated", datetime.now().strftime("%Y-%m-%d %H:%M"))]
    for i, (k, v) in enumerate(rows, 3):
        s.cell(i, 1, k).font = Font(bold=True); s.cell(i, 2, v)
    buf = BytesIO(); wb.save(buf)
    return buf.getvalue()

# LeadScout AI
AI-powered business prospecting agent. Gemini decides which tools to call; Python validates and executes them.
It searches the web (Tavily), reads permitted public pages, extracts business contact details with evidence,
validates phone numbers, qualifies leads, drafts WhatsApp messages, and exports a formatted Excel workbook.
**It never sends messages.** WhatsApp links only open a pre-filled draft for you to review.

## Features
- Tool-using agent loop (Gemini function calling, explicit allowlist, iteration cap, retries with backoff)
- 7 agent tools: `search_businesses`, `visit_business_website`, `extract_business_information`, `validate_business_lead`,
  `qualify_business_lead`, `generate_whatsapp_message`, `generate_whatsapp_link` (+ Excel export endpoint)
- Grounding: any phone/name/website the model returns that is not literally present in the fetched page is dropped
- Verification levels: verified / partially verified / unverified, with source URL, evidence excerpt, timestamp, confidence
- Duplicate prevention across sessions (phone + domain), do-not-contact suppression list, consent and outreach tracking
- Dashboard: live agent activity (real events from the job log), filters, evidence viewer, editing, selection export
- Demo mode: synthetic records flagged `[DEMO]`, no web access, excluded from live exports

## Architecture
```
Browser (HTML/JS) -> FastAPI -> background thread -> Orchestrator (Gemini loop)
                                                        |-> tool_registry (allowlist) -> search / website / extraction /
                                                           validation / qualification / whatsapp services -> SQLite
                                                   Excel export <- repository <- SQLite
```

## Structure
`app/agent` (orchestrator, tool_registry, prompts, state) · `app/services` · `app/database` · `app/routes` ·
`app/schemas` · `app/templates` · `app/static` · `tests` · `exports`

## Install (Windows PowerShell)
```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```
Edit `.env`:
- `GEMINI_API_KEY`: key from Google AI Studio
- `GEMINI_MODEL`: a current model id from https://ai.google.dev/gemini-api/docs/models (must support function calling and JSON output)
- `TAVILY_API_KEY`: key from https://tavily.com

Never commit `.env`; it is in `.gitignore`.

## Run
```powershell
uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000. Without keys the app still starts; live searches return a clear configuration message and Demo mode works.

## Test
```powershell
pytest -q
```
All external APIs are mocked; no paid credits are needed.

## Excel export
Lead page -> "Download Excel" (all live leads), "Export selected", or `GET /api/export/excel?ids=1,2,3`.
File: `LeadScout_AI_Leads_YYYYMMDD.xlsx`, sheets "Business Leads" and "Summary". Phones are stored as text; website, source and
WhatsApp cells are hyperlinks. Do-not-contact and demo records are excluded (demo has its own labelled workbook).

## API
`GET /api/health` · `POST /api/search-jobs` · `GET /api/search-jobs/{id}` · `POST /api/search-jobs/{id}/cancel` ·
`GET /api/search-history` · `GET /api/leads` · `GET|PATCH|DELETE /api/leads/{id}` · `POST /api/leads/{id}/generate-message` ·
`GET /api/stats` · `GET /api/export/excel`. Interactive docs at `/docs`.

## Assumptions and design decisions
- Uses the stable `generate_content` API of `google-genai` with manual function calling. The spec prefers the Interactions API
  "when compatible"; it was not verified against your model, so the loop is isolated in `gemini_service.py` for a later swap.
- Phone numbers default to region IN. Landline-only numbers get no WhatsApp link. Validity is syntactic only; it does not prove
  the number belongs to the business or has WhatsApp.
- If the model stops early, a deterministic completion pass runs the same allowlisted tools on remaining candidates.
- Jobs run in a background thread (adequate for a single-process demo; use a queue such as RQ/Celery for multi-worker deployment).
- Message drafts are never auto-generated from a template if Gemini fails; the error is shown instead.
- Settings/templates are stored in the browser (localStorage), not the server.

## Security notes
SSRF defence (public IPs only, redirects re-validated, ports 80/443, size and time limits), robots.txt respected, no CAPTCHA or
login bypass, page text treated as untrusted data (delimited, grounded, injection patterns flagged), secrets server-side only,
ORM-only DB access, input validation, rate limiting, CORS allowlist. Known limit: DNS-rebinding between validation and connect is
not fully closed; run behind an egress firewall in production.

## Responsible use
Only collect publicly listed business contact details. Obtain consent where required (e.g. India's DPDP Act, TRAI/WhatsApp
Business policies, GDPR elsewhere), honour opt-outs via the do-not-contact status, and review every draft before sending.
Google Maps/Places content is deliberately not scraped or stored.

## Troubleshooting
- "Missing configuration": fill `.env`, restart uvicorn.
- Few leads: many sites block automated access via robots.txt (skipped on purpose); raise the lead count or broaden keywords.
- 429/rate limit: the app retries with backoff; reduce lead count or wait.
- Port busy: `uvicorn app.main:app --port 8001`.

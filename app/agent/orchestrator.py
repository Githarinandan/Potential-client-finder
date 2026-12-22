"""Controlled agent loop: Gemini decides tool calls; Python validates and executes them.
If the model stops early (or the iteration cap is hit) a deterministic completion pass runs the *same*
allowlisted tools on any leftover candidates, so a run always finishes the pipeline for what it found."""
import json, logging, threading
from datetime import datetime, timezone
from app.config import settings
from app.database.database import SessionLocal
from app.database import repository as repo
from app.services import gemini_service
from app.agent import tool_registry as tr
from app.agent.prompts import AGENT_SYSTEM
from app.agent.state import AgentState

log = logging.getLogger("leadscout.agent")
_cancel: set[int] = set()
_lock = threading.Lock()


def request_cancel(job_id: int):
    with _lock: _cancel.add(job_id)


def cancelled(job_id: int) -> bool:
    with _lock: return job_id in _cancel


class Cancelled(Exception):
    pass


def _event(job_id):
    def ev(stage, msg):
        with SessionLocal() as db:
            repo.log_event(db, job_id, stage, msg)
    return ev


def _progress(st: AgentState):
    done = len(st.lead_ids)
    pct = min(95, int(100 * done / max(st.target, 1)))
    with SessionLocal() as db:
        repo.update_job(db, st.job_id, progress=pct, total_discovered=st.discovered,
                        total_verified=st.verified, total_qualified=st.qualified)


def run_job(job_id: int):
    ev = _event(job_id)
    with SessionLocal() as db:
        job = repo.get_job(db, job_id)
        brief = json.loads(job.params_json or "{}"); brief.update(industry=job.industry, location=job.location)
        target, demo = job.requested_lead_count, job.is_demo
        repo.update_job(db, job_id, search_status="running")
    st = AgentState(job_id=job_id, brief=brief, target=target)
    try:
        if demo:
            from app.services.demo_service import run_demo
            run_demo(st, ev)
        else:
            missing = settings.missing_config()
            if missing:
                raise RuntimeError(f"Missing configuration: {', '.join(missing)}. Add them to your .env file and restart.")
            _agent_loop(st, ev)
            _completion_pass(st, ev)
        _progress(st)
        with SessionLocal() as db:
            repo.update_job(db, job_id, search_status="completed", progress=100, stage="DONE",
                            completed_at=datetime.now(timezone.utc).replace(tzinfo=None))
        ev("DONE", f"Finished with {len(st.lead_ids)} leads ({st.verified} verified, {st.qualified} qualified)")
    except Cancelled:
        with SessionLocal() as db:
            repo.update_job(db, job_id, search_status="cancelled", stage="CANCELLED",
                            completed_at=datetime.now(timezone.utc).replace(tzinfo=None))
        _progress(st)
    except Exception as exc:
        log.exception("job %s failed", job_id)
        msg = str(exc)[:500]
        for secret in (settings.gemini_api_key, settings.tavily_api_key):
            if secret: msg = msg.replace(secret, "***")
        with SessionLocal() as db:
            repo.update_job(db, job_id, search_status="failed", stage="FAILED", error_message=msg,
                            completed_at=datetime.now(timezone.utc).replace(tzinfo=None))
        _progress(st)
    finally:
        with _lock: _cancel.discard(job_id)


def _agent_loop(st: AgentState, ev):
    tool = gemini_service.build_tool(tr.DECLARATIONS)
    b = st.brief
    contents = [gemini_service.user_content(
        f"Find {st.target} leads.\nIndustry: {b['industry']}\nLocation: {b['location']}\n"
        f"Target profile: {b.get('target_profile') or 'any'}\nKeywords: {b.get('keywords') or 'none'}\n"
        f"Outreach purpose: {b.get('purpose') or 'not specified'}\nBegin.")]
    for i in range(settings.max_iterations):
        if cancelled(st.job_id): raise Cancelled()
        if len(st.lead_ids) >= st.target and all(v.get("done") for v in st.validated.values()): break
        resp = gemini_service.generate_with_tools(contents, tool, AGENT_SYSTEM)
        calls = gemini_service.extract_function_calls(resp)
        if not calls:
            break
        contents.append(gemini_service.model_content(resp))
        results = []
        for name, args in calls:
            if cancelled(st.job_id): raise Cancelled()
            out = tr.execute_tool(name, args, st, ev)
            st.trace.append({"tool": name, "ok": "error" not in out})
            if name == "generate_whatsapp_link" and "lead_id" in args:
                for v in st.validated.values():
                    if v["lead_id"] == int(args["lead_id"]): v["done"] = True
            results.append((name, out))
        contents.append(gemini_service.function_response_content(results))
        _progress(st)


def _completion_pass(st: AgentState, ev):
    """Deterministic fallback using the same allowlisted tools."""
    if not st.candidates:
        tr.execute_tool("search_businesses", {}, st, ev)
    for url in list(st.candidates):
        if cancelled(st.job_id): raise Cancelled()
        if len(st.lead_ids) >= st.target and st.candidates[url]["status"] == "new": continue
        steps = [("visit_business_website", "new"), ("extract_business_information", "visited"), ("validate_business_lead", "extracted")]
        for name, needs in steps:
            if st.candidates[url]["status"] != needs: continue
            out = tr.execute_tool(name, {"url": url}, st, ev)
            if "error" in out or out.get("saved") is False:
                st.candidates[url]["status"] = "skipped"; break
        _progress(st)
    for url, v in st.validated.items():
        if cancelled(st.job_id): raise Cancelled()
        lid = v["lead_id"]
        with SessionLocal() as db:
            lead = repo.get_lead(db, lid); need_q = lead.qualification_score is None; need_m = not lead.message_draft
        if need_q: tr.execute_tool("qualify_business_lead", {"lead_id": lid}, st, ev)
        if need_m: tr.execute_tool("generate_whatsapp_message", {"lead_id": lid}, st, ev)
        tr.execute_tool("generate_whatsapp_link", {"lead_id": lid}, st, ev)
        _progress(st)

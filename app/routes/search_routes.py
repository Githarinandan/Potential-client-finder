import json, threading
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database.database import get_db
from app.database import repository as repo
from app.schemas.search_schema import SearchJobCreate, SearchJobOut
from app.agent import orchestrator
from app.config import settings

router = APIRouter(prefix="/api")


@router.post("/search-jobs", response_model=SearchJobOut, status_code=202)
def create_search_job(body: SearchJobCreate, db: Session = Depends(get_db)):
    if not body.demo_mode:
        missing = settings.missing_config()
        if missing:
            raise HTTPException(400, f"Missing configuration: {', '.join(missing)}. Add them to .env and restart the server.")
    params = body.model_dump(exclude={"industry", "location", "lead_count", "demo_mode"})
    params["message_options"]["purpose"] = body.purpose
    job = repo.create_job(db, industry=body.industry.strip(), location=body.location.strip(),
                          requested_lead_count=body.lead_count, params_json=json.dumps(params), is_demo=body.demo_mode)
    # Daemon thread: the API stays responsive while the agent works.
    threading.Thread(target=orchestrator.run_job, args=(job.id,), daemon=True, name=f"job-{job.id}").start()
    return job


@router.get("/search-jobs/{job_id}")
def get_search_job(job_id: int, db: Session = Depends(get_db)):
    job = repo.get_job(db, job_id)
    if not job: raise HTTPException(404, "Search job not found")
    out = SearchJobOut.model_validate(job).model_dump(mode="json")
    out["activity"] = json.loads(job.activity_log or "[]")
    return out


@router.post("/search-jobs/{job_id}/cancel")
def cancel_search_job(job_id: int, db: Session = Depends(get_db)):
    job = repo.get_job(db, job_id)
    if not job: raise HTTPException(404, "Search job not found")
    if job.search_status not in ("queued", "running"):
        raise HTTPException(409, f"Job is already {job.search_status}")
    orchestrator.request_cancel(job_id)
    return {"id": job_id, "status": "cancelling"}


@router.get("/search-history", response_model=list[SearchJobOut])
def search_history(page: int = 1, page_size: int = 50, db: Session = Depends(get_db)):
    return repo.list_jobs(db, max(page, 1), min(page_size, 100))

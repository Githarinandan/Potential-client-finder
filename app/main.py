import logging, time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from app.config import settings
from app.database.database import init_db, SessionLocal
from app.database.models import SearchJob
from app.routes import search_routes, lead_routes, export_routes

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
BASE = Path(__file__).parent


def startup():
    init_db()
    with SessionLocal() as db:  # jobs left running by a previous process can never finish
        for j in db.query(SearchJob).filter(SearchJob.search_status.in_(["running", "queued"])).all():
            j.search_status, j.error_message = "failed", "Server restarted while this search was running."
        db.commit()


@asynccontextmanager
async def lifespan(_app):
    startup()
    yield


app = FastAPI(title="LeadScout AI", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["GET", "POST", "PATCH", "DELETE"],
                   allow_headers=["Content-Type"])

_hits: dict[str, deque] = defaultdict(deque)
RATE_LIMITED = ("/api/search-jobs", "/generate-message")


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    if request.method == "POST" and any(s in request.url.path for s in RATE_LIMITED):
        ip, now = (request.client.host if request.client else "?"), time.time()
        q = _hits[ip]
        while q and now - q[0] > 60: q.popleft()
        if len(q) >= settings.rate_limit:
            return JSONResponse({"detail": "Rate limit exceeded. Try again in a minute."}, status_code=429)
        q.append(now)
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    return resp


@app.get("/api/health")
def health():
    missing = settings.missing_config()
    return {"status": "ok", "configured": not missing, "missing_config": missing, "model": settings.gemini_model or None}


app.include_router(search_routes.router)
app.include_router(lead_routes.router)
app.include_router(export_routes.router)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")


@app.get("/")
def index():
    return FileResponse(BASE / "templates" / "index.html")

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session
from app.database.database import get_db
from app.database import repository as repo
from app.services import excel_service

router = APIRouter(prefix="/api")


@router.get("/export/excel")
def export_excel(ids: str | None = Query(None, description="comma-separated lead ids"), demo: bool = False,
                 db: Session = Depends(get_db)):
    id_list = [int(i) for i in ids.split(",") if i.strip().isdigit()] if ids else None
    leads = repo.leads_for_export(db, id_list, include_demo=demo)
    data = excel_service.export_leads_to_excel(leads, demo=demo)
    name = excel_service.filename()
    if demo: name = name.replace("Leads", "DEMO_SYNTHETIC")
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})

import hmac
from typing import Optional

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import admission_service as svc
from ..auth import is_staff, require_staff
from ..db import get_db
from ..errors import DomainError
from ..models import Application, Cycle, StatusHistory, Student
from ..schemas import ApplicationIn, ApplicationUpdate, BulkDecisionIn, CycleIn

router = APIRouter()


def _applicant_app(db, app_id, token):
    app = db.get(Application, app_id)
    if app is None:
        raise DomainError(404, "Application not found")
    if not token or not hmac.compare_digest(token, app.edit_token):
        raise DomainError(403, "Invalid or missing edit token (X-Edit-Token header)")
    return app


@router.post("/cycles", status_code=201, dependencies=[Depends(require_staff)])
def create_cycle(body: CycleIn, db: Session = Depends(get_db)):
    cycle = svc.create_cycle(db, body.year, body.name, body.opens_at, body.closes_at)
    db.commit()
    return svc.cycle_out(cycle)


@router.get("/cycles")
def list_cycles(db: Session = Depends(get_db)):
    cycles = db.execute(select(Cycle).order_by(Cycle.year.desc())).scalars().all()
    return [svc.cycle_out(c) for c in cycles]


@router.get("/cycles/compare", dependencies=[Depends(require_staff)])
def compare_cycles(year_a: int, year_b: int, db: Session = Depends(get_db)):
    return svc.compare_cycles(db, year_a, year_b)


@router.post("/applications", status_code=201)
def create_application(body: ApplicationIn, db: Session = Depends(get_db)):
    app = svc.create_draft(db, body.cycle_id, body.name, body.email, body.data)
    db.commit()
    return svc.application_out(app, include_token=True)


@router.get("/applications", dependencies=[Depends(require_staff)])
def list_applications(cycle_id: Optional[int] = None, status: Optional[str] = None,
                      q: Optional[str] = None, limit: int = Query(100, ge=1, le=500),
                      offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    return [svc.application_out(a) for a in svc.list_applications(db, cycle_id, status, q, limit, offset)]


@router.post("/applications/bulk-decision", dependencies=[Depends(require_staff)])
def bulk_decision(body: BulkDecisionIn, db: Session = Depends(get_db)):
    results = svc.decide(db, body.application_ids, body.decision, body.reason)
    db.commit()
    return {"decision": body.decision, "ok": sum(1 for r in results if r["ok"]),
            "failed": sum(1 for r in results if not r["ok"]), "results": results}


@router.get("/applications/{app_id}")
def get_application(app_id: int, db: Session = Depends(get_db),
                    x_edit_token: Optional[str] = Header(default=None),
                    x_staff_key: Optional[str] = Header(default=None)):
    if is_staff(x_staff_key):
        app = db.get(Application, app_id)
        if app is None:
            raise DomainError(404, "Application not found")
    else:
        app = _applicant_app(db, app_id, x_edit_token)
    return svc.application_out(app)


@router.put("/applications/{app_id}")
def update_application(app_id: int, body: ApplicationUpdate, db: Session = Depends(get_db),
                       x_edit_token: Optional[str] = Header(default=None)):
    app = _applicant_app(db, app_id, x_edit_token)
    svc.save_draft(db, app, body.name, body.data)
    db.commit()
    return svc.application_out(app)


@router.post("/applications/{app_id}/submit")
def submit_application(app_id: int, db: Session = Depends(get_db),
                       x_edit_token: Optional[str] = Header(default=None)):
    app = _applicant_app(db, app_id, x_edit_token)
    svc.submit(db, app)
    db.commit()
    return svc.application_out(app)


@router.get("/applications/{app_id}/history", dependencies=[Depends(require_staff)])
def application_history(app_id: int, db: Session = Depends(get_db)):
    if db.get(Application, app_id) is None:
        raise DomainError(404, "Application not found")
    rows = db.execute(select(StatusHistory).where(StatusHistory.application_id == app_id)
                      .order_by(StatusHistory.id)).scalars().all()
    return [{"from": r.from_status, "to": r.to_status, "reason": r.reason, "actor": r.actor,
             "at": r.created_at} for r in rows]


@router.get("/students", dependencies=[Depends(require_staff)])
def list_students(db: Session = Depends(get_db)):
    rows = db.execute(select(Student).order_by(Student.id)).scalars().all()
    return [{"id": s.id, "application_id": s.application_id, "cycle_id": s.cycle_id,
             "name": s.name, "email": s.email} for s in rows]

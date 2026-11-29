from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import alumni_service as svc
from ..auth import require_staff
from ..db import get_db
from ..errors import DomainError
from ..models import Alumnus
from ..schemas import AliasIn, AlumnusIn, CareerIn, CareerPatch

router = APIRouter(dependencies=[Depends(require_staff)])


def _alumnus(db, alumnus_id):
    alumnus = db.get(Alumnus, alumnus_id)
    if alumnus is None:
        raise DomainError(404, "Alumnus not found")
    return alumnus


@router.post("/alumni", status_code=201)
def create_alumnus(body: AlumnusIn, db: Session = Depends(get_db)):
    alumnus = svc.create_alumnus(db, body.name, body.email, body.student_id)
    db.commit()
    return {"id": alumnus.id, "name": alumnus.name, "email": alumnus.email,
            "student_id": alumnus.student_id}


@router.get("/alumni")
def list_alumni(company: Optional[str] = None, ever: bool = False, db: Session = Depends(get_db)):
    return svc.list_alumni(db, company=company, ever=ever)


@router.get("/alumni/{alumnus_id}/profile")
def alumnus_profile(alumnus_id: int, db: Session = Depends(get_db)):
    return svc.profile_out(db, _alumnus(db, alumnus_id))


@router.post("/alumni/{alumnus_id}/career", status_code=201)
def add_career(alumnus_id: int, body: CareerIn, db: Session = Depends(get_db)):
    alumnus = _alumnus(db, alumnus_id)
    result = svc.add_career(db, alumnus, body.company, body.title, body.start_date,
                            body.end_date, body.source, body.occurred_at)
    db.commit()
    return result


@router.patch("/alumni/{alumnus_id}/career/{entry_id}")
def update_career(alumnus_id: int, entry_id: str, body: CareerPatch, db: Session = Depends(get_db)):
    alumnus = _alumnus(db, alumnus_id)
    raw = body.model_dump(exclude_unset=True)
    occurred_at = raw.pop("occurred_at", None)
    changes = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in raw.items()}
    if not changes:
        raise DomainError(422, "Nothing to change")
    svc.update_career(db, alumnus, entry_id, changes, occurred_at)
    db.commit()
    return svc.profile_out(db, alumnus)


@router.delete("/alumni/{alumnus_id}/career/{entry_id}")
def remove_career(alumnus_id: int, entry_id: str, db: Session = Depends(get_db)):
    alumnus = _alumnus(db, alumnus_id)
    svc.remove_career(db, alumnus, entry_id)
    db.commit()
    return svc.profile_out(db, alumnus)


@router.get("/companies")
def list_companies(db: Session = Depends(get_db)):
    return svc.list_companies(db)


@router.post("/companies/{company_id}/aliases")
def add_alias(company_id: int, body: AliasIn, db: Session = Depends(get_db)):
    company = svc.add_alias(db, company_id, body.alias)
    db.commit()
    return {"company_id": company.id, "name": company.canonical_name}

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import require_staff
from ..db import get_db
from ..errors import DomainError
from ..handlers import CONSUMERS
from ..models import ConsumerProgress, EmailLog, Event
from ..replay import run_replay
from ..schemas import ReplayIn

router = APIRouter(dependencies=[Depends(require_staff)])


@router.get("/events")
def list_events(after_id: int = 0, limit: int = Query(50, ge=1, le=500), order: str = "asc",
                event_type: Optional[str] = None, db: Session = Depends(get_db)):
    query = select(Event).where(Event.id > after_id)
    if event_type:
        query = query.where(Event.event_type == event_type)
    query = query.order_by(Event.id.desc() if order == "desc" else Event.id).limit(limit)
    return [{"id": e.id, "event_id": e.event_id, "aggregate_type": e.aggregate_type,
             "aggregate_id": e.aggregate_id, "event_type": e.event_type, "payload": e.payload,
             "occurred_at": e.occurred_at, "created_at": e.created_at}
            for e in db.execute(query).scalars()]


@router.post("/replay")
def replay(body: ReplayIn, db: Session = Depends(get_db)):
    handler = CONSUMERS.get(body.consumer)
    if handler is None:
        raise DomainError(404, "Unknown consumer. Available: " + ", ".join(CONSUMERS))
    try:
        return run_replay(db, body.consumer, handler, mode=body.mode, from_time=body.from_time)
    except ValueError as exc:
        raise DomainError(422, str(exc))


@router.get("/emails")
def list_emails(limit: int = Query(50, ge=1, le=500), db: Session = Depends(get_db)):
    rows = db.execute(select(EmailLog).order_by(EmailLog.id.desc()).limit(limit)).scalars().all()
    bookmarks = {p.consumer: p.bookmark for p in db.execute(select(ConsumerProgress)).scalars()}
    return {"bookmarks": bookmarks,
            "emails": [{"id": r.id, "event_id": r.event_id, "kind": r.kind, "to": r.to_email,
                        "subject": r.subject, "sent_at": r.sent_at} for r in rows]}

import uuid

from sqlalchemy import select

from .models import Event
from .utils import utcnow


def append_event(db, event_type, aggregate_type, aggregate_id, payload=None,
                 occurred_at=None, event_id=None):
    """Add an event to the CURRENT transaction (flush only, never commit).

    The caller commits once, so the business change and its event succeed or fail together.
    If an event_id is supplied and already exists, nothing is inserted (idempotent).
    """
    if event_id:
        existing = db.execute(select(Event).where(Event.event_id == event_id)).scalar_one_or_none()
        if existing is not None:
            return existing
    now = utcnow()
    event = Event(
        event_id=event_id or str(uuid.uuid4()),
        aggregate_type=aggregate_type,
        aggregate_id=str(aggregate_id),
        event_type=event_type,
        payload=payload or {},
        occurred_at=occurred_at or now,
        created_at=now,
    )
    db.add(event)
    db.flush()
    return event

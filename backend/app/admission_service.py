"""Admission rules. Every function changes data AND appends its event in the caller's
transaction; the router commits once at the end."""
import secrets

from sqlalchemy import func, select

from .errors import DomainError
from .events import append_event
from .models import Application, Cycle, StatusHistory, Student
from .utils import utcnow

STATUSES = ["draft", "submitted", "shortlisted", "selected", "rejected"]
REQUIRED_DATA = ["program"]
# decision -> (new status, statuses it may be applied from)
DECISIONS = {
    "shortlist": ("shortlisted", {"submitted"}),
    "select": ("selected", {"submitted", "shortlisted"}),
    "reject": ("rejected", {"submitted", "shortlisted"}),
}


def cycle_is_open(cycle, now=None):
    now = now or utcnow()
    return cycle.opens_at <= now < cycle.closes_at


def cycle_out(cycle):
    return {"id": cycle.id, "year": cycle.year, "name": cycle.name,
            "opens_at": cycle.opens_at, "closes_at": cycle.closes_at,
            "is_open": cycle_is_open(cycle)}


def application_out(app, include_token=False):
    out = {"id": app.id, "cycle_id": app.cycle_id, "email": app.email, "name": app.name,
           "data": app.data or {}, "status": app.status, "decision_reason": app.decision_reason,
           "created_at": app.created_at, "updated_at": app.updated_at,
           "submitted_at": app.submitted_at}
    if include_token:
        out["edit_token"] = app.edit_token
    return out


def _payload(app, **extra):
    base = {"application_id": app.id, "cycle_id": app.cycle_id, "email": app.email, "name": app.name}
    base.update(extra)
    return base


def _record(db, application_id, from_status, to_status, reason, actor):
    db.add(StatusHistory(application_id=application_id, from_status=from_status,
                         to_status=to_status, reason=reason, actor=actor, created_at=utcnow()))


def create_cycle(db, year, name, opens_at, closes_at):
    if closes_at <= opens_at:
        raise DomainError(422, "closes_at must be after opens_at")
    if db.execute(select(Cycle).where(Cycle.year == year)).scalar_one_or_none() is not None:
        raise DomainError(409, f"A cycle for {year} already exists")
    cycle = Cycle(year=year, name=name or f"Intake {year}", opens_at=opens_at, closes_at=closes_at)
    db.add(cycle)
    db.flush()
    append_event(db, "cycle.created", "cycle", cycle.id,
                 {"year": year, "opens_at": opens_at.isoformat(), "closes_at": closes_at.isoformat()})
    return cycle


def create_draft(db, cycle_id, name, email, data):
    cycle = db.get(Cycle, cycle_id)
    if cycle is None:
        raise DomainError(404, "Cycle not found")
    if not cycle_is_open(cycle):
        raise DomainError(409, "This cycle is not open for applications")
    if db.execute(select(Application.id).where(Application.cycle_id == cycle_id,
                                               Application.email == email)).first():
        raise DomainError(409, "An application with this email already exists in this cycle")
    now = utcnow()
    app = Application(cycle_id=cycle_id, email=email, name=name, data=data or {}, status="draft",
                      edit_token=secrets.token_urlsafe(24), created_at=now, updated_at=now)
    db.add(app)
    db.flush()
    _record(db, app.id, None, "draft", None, "applicant")
    append_event(db, "application.drafted", "application", app.id, _payload(app))
    return app


def save_draft(db, app, name, data):
    if app.status != "draft":
        raise DomainError(409, "Only drafts can be edited")
    if not cycle_is_open(db.get(Cycle, app.cycle_id)):
        raise DomainError(409, "This cycle has closed, the draft can no longer be edited")
    if name is not None:
        app.name = name
    if data is not None:
        app.data = data
    app.updated_at = utcnow()
    append_event(db, "application.draft_saved", "application", app.id, _payload(app))
    return app


def submit(db, app):
    if app.status != "draft":
        raise DomainError(409, "This application has already been submitted")
    if not cycle_is_open(db.get(Cycle, app.cycle_id)):
        raise DomainError(409, "Applications for this cycle are closed")
    missing = [k for k in REQUIRED_DATA if not str((app.data or {}).get(k, "")).strip()]
    if missing:
        raise DomainError(422, "Missing required fields: " + ", ".join(missing))
    _record(db, app.id, "draft", "submitted", None, "applicant")
    app.status = "submitted"
    app.submitted_at = app.updated_at = utcnow()
    append_event(db, "application.submitted", "application", app.id, _payload(app))
    return app


def decide(db, application_ids, decision, reason, actor="staff"):
    """Bulk shortlist / select / reject. Each application is handled on its own: ones that
    cannot make the move are reported, the rest succeed. Everything commits together."""
    new_status, allowed_from = DECISIONS[decision]
    results = []
    seen = set()
    for app_id in application_ids:
        if app_id in seen:
            continue
        seen.add(app_id)
        app = db.get(Application, app_id)
        if app is None:
            results.append({"id": app_id, "ok": False, "error": "Application not found"})
            continue
        if app.status not in allowed_from:
            results.append({"id": app_id, "ok": False,
                            "error": f"Cannot {decision} an application that is {app.status}"})
            continue
        old_status = app.status
        _record(db, app.id, old_status, new_status, reason, actor)
        app.status = new_status
        app.decision_reason = reason
        app.updated_at = utcnow()
        extra = {"reason": reason} if reason else {}
        if decision == "select":
            student = Student(application_id=app.id, cycle_id=app.cycle_id, name=app.name,
                              email=app.email, created_at=utcnow())
            db.add(student)
            db.flush()
            append_event(db, "student.created", "student", student.id,
                         {"student_id": student.id, **_payload(app)})
            extra["student_id"] = student.id
        append_event(db, f"application.{new_status}", "application", app.id, _payload(app, **extra))
        results.append({"id": app.id, "ok": True, "status": new_status})
    return results


def list_applications(db, cycle_id=None, status=None, q=None, limit=100, offset=0):
    query = select(Application).order_by(Application.id)
    if cycle_id is not None:
        query = query.where(Application.cycle_id == cycle_id)
    if status:
        query = query.where(Application.status == status)
    if q:
        like = f"%{q.strip().lower()}%"
        query = query.where(func.lower(Application.name).like(like) | func.lower(Application.email).like(like))
    return db.execute(query.limit(limit).offset(offset)).scalars().all()


def _cycle_stats(db, cycle):
    rows = db.execute(select(Application.status, func.count()).where(
        Application.cycle_id == cycle.id).group_by(Application.status)).all()
    by_status = {s: 0 for s in STATUSES}
    for status, count in rows:
        by_status[status] = count
    submitted_total = sum(n for s, n in by_status.items() if s != "draft")
    selected = by_status["selected"]
    rate = round(selected / submitted_total, 3) if submitted_total else 0.0
    return {"year": cycle.year, "cycle_id": cycle.id, "by_status": by_status,
            "submitted_total": submitted_total, "selected": selected, "selection_rate": rate}


def compare_cycles(db, year_a, year_b):
    cycles = []
    for year in (year_a, year_b):
        cycle = db.execute(select(Cycle).where(Cycle.year == year)).scalar_one_or_none()
        if cycle is None:
            raise DomainError(404, f"No cycle for {year}")
        cycles.append(cycle)
    a, b = _cycle_stats(db, cycles[0]), _cycle_stats(db, cycles[1])
    return {"a": a, "b": b,
            "delta": {"submitted_total": b["submitted_total"] - a["submitted_total"],
                      "selected": b["selected"] - a["selected"],
                      "selection_rate": round(b["selection_rate"] - a["selection_rate"], 3)}}

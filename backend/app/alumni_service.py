"""Alumni career tracking. Career history is stored as events; the current profile is
rebuilt by replaying them (see profile.py). Company names are resolved with fixed rules."""
import uuid

from sqlalchemy import select

from .errors import DomainError
from .events import append_event
from .models import Alumnus, Company, CompanyAlias, Event, Student
from .normalize import normalize_company
from .profile import EventView, build_profile


# ---------- companies ----------

def root_company(db, company_id):
    company = db.get(Company, company_id)
    seen = set()
    while company is not None and company.merged_into_id and company.id not in seen:
        seen.add(company.id)
        company = db.get(Company, company.merged_into_id)
    return company


def find_company(db, raw_name):
    key = normalize_company(raw_name)
    if not key:
        return None
    alias = db.execute(select(CompanyAlias).where(CompanyAlias.alias_key == key)).scalar_one_or_none()
    if alias is not None:
        return root_company(db, alias.company_id)
    company = db.execute(select(Company).where(Company.normalized_key == key)).scalar_one_or_none()
    return root_company(db, company.id) if company is not None else None


def find_or_create_company(db, raw_name):
    key = normalize_company(raw_name)
    if not key:
        raise DomainError(422, "Company name is empty")
    company = find_company(db, raw_name)
    if company is not None:
        return company
    company = Company(canonical_name=raw_name.strip(), normalized_key=key)
    db.add(company)
    db.flush()
    append_event(db, "company.created", "company", company.id,
                 {"canonical_name": company.canonical_name, "normalized_key": key})
    return company


def add_alias(db, company_id, alias_text):
    """Declare that `alias_text` is another spelling of this company. If a separate company
    already exists under that spelling, it is merged into this one."""
    target = root_company(db, company_id)
    if target is None:
        raise DomainError(404, "Company not found")
    key = normalize_company(alias_text)
    if not key:
        raise DomainError(422, "Alias is empty")
    if key == target.normalized_key:
        return target
    other = db.execute(select(Company).where(Company.normalized_key == key)).scalar_one_or_none()
    if other is not None:
        other_root = root_company(db, other.id)
        if other_root.id != target.id:
            other_root.merged_into_id = target.id
            for alias in db.execute(select(CompanyAlias).where(
                    CompanyAlias.company_id == other_root.id)).scalars():
                alias.company_id = target.id
            append_event(db, "company.merged", "company", target.id,
                         {"merged_company_id": other_root.id, "into_company_id": target.id})
    else:
        existing = db.execute(select(CompanyAlias).where(CompanyAlias.alias_key == key)).scalar_one_or_none()
        if existing is None:
            db.add(CompanyAlias(alias_key=key, company_id=target.id))
            append_event(db, "company.alias_added", "company", target.id, {"alias_key": key})
        elif existing.company_id != target.id:
            existing.company_id = target.id
    db.flush()
    return target


def list_companies(db):
    out = []
    for company in db.execute(select(Company).order_by(Company.id)).scalars():
        aliases = [a.alias_key for a in db.execute(select(CompanyAlias).where(
            CompanyAlias.company_id == company.id)).scalars()]
        out.append({"id": company.id, "name": company.canonical_name, "key": company.normalized_key,
                    "merged_into_id": company.merged_into_id, "aliases": aliases})
    return out


# ---------- alumni ----------

def create_alumnus(db, name, email, student_id):
    if student_id is not None and db.get(Student, student_id) is None:
        raise DomainError(404, "Student not found")
    if email and db.execute(select(Alumnus.id).where(Alumnus.email == email)).first():
        raise DomainError(409, "An alumnus with this email already exists")
    alumnus = Alumnus(name=name, email=email, student_id=student_id)
    db.add(alumnus)
    db.flush()
    append_event(db, "alumnus.created", "alumnus", alumnus.id,
                 {"name": name, "email": email, "student_id": student_id})
    return alumnus


def career_events(db, alumnus_id=None):
    query = select(Event).where(Event.aggregate_type == "alumnus", Event.event_type.like("career.%"))
    if alumnus_id is not None:
        query = query.where(Event.aggregate_id == str(alumnus_id))
    grouped = {}
    for ev in db.execute(query.order_by(Event.id)).scalars():
        grouped.setdefault(ev.aggregate_id, []).append(
            EventView(ev.id, ev.event_type, ev.payload, ev.occurred_at))
    return grouped


def _entry(db, alumnus_id, entry_id):
    profile = build_profile(career_events(db, alumnus_id).get(str(alumnus_id), []))
    for entry in profile["history"]:
        if entry["entry_id"] == entry_id:
            return entry
    raise DomainError(404, "Career entry not found")


def add_career(db, alumnus, company, title, start_date, end_date, source, occurred_at=None):
    if end_date is not None and end_date < start_date:
        raise DomainError(422, "end_date cannot be before start_date")
    comp = find_or_create_company(db, company)
    entry_id = str(uuid.uuid4())
    payload = {"entry_id": entry_id, "company_id": comp.id, "company_name": company.strip(),
               "title": title, "start_date": start_date.isoformat(),
               "end_date": end_date.isoformat() if end_date else None, "source": source}
    append_event(db, "career.added", "alumnus", alumnus.id, payload, occurred_at=occurred_at)
    return {"entry_id": entry_id, "company_id": comp.id, "company": comp.canonical_name}


def update_career(db, alumnus, entry_id, changes, occurred_at=None):
    entry = _entry(db, alumnus.id, entry_id)
    start = changes.get("start_date", entry["start_date"])
    end = changes.get("end_date", entry["end_date"])
    if start and end and end < start:
        raise DomainError(422, "end_date cannot be before start_date")
    append_event(db, "career.updated", "alumnus", alumnus.id,
                 {"entry_id": entry_id, **changes}, occurred_at=occurred_at)


def remove_career(db, alumnus, entry_id):
    _entry(db, alumnus.id, entry_id)
    append_event(db, "career.removed", "alumnus", alumnus.id, {"entry_id": entry_id})


def _root_cached(db, cache, company_id):
    if company_id not in cache:
        cache[company_id] = root_company(db, company_id) if company_id else None
    return cache[company_id]


def _decorate(db, cache, entry):
    if entry is None:
        return None
    root = _root_cached(db, cache, entry["company_id"])
    out = dict(entry)
    out["company_as_entered"] = entry["company_name"]
    out["company"] = root.canonical_name if root else entry["company_name"]
    out["company_id"] = root.id if root else entry["company_id"]
    out.pop("company_name", None)
    out.pop("removed", None)
    return out


def profile_out(db, alumnus):
    profile = build_profile(career_events(db, alumnus.id).get(str(alumnus.id), []))
    cache = {}
    return {
        "alumnus": {"id": alumnus.id, "name": alumnus.name, "email": alumnus.email,
                    "student_id": alumnus.student_id},
        "current": _decorate(db, cache, profile["current"]),
        "history": [_decorate(db, cache, e) for e in profile["history"]],
        "ignored_events": profile["ignored_events"],
    }


def list_alumni(db, company=None, ever=False):
    grouped = career_events(db)
    cache = {}
    target = None
    if company:
        target = find_company(db, company)
        if target is None:
            return []
    results = []
    for alumnus in db.execute(select(Alumnus).order_by(Alumnus.id)).scalars():
        profile = build_profile(grouped.get(str(alumnus.id), []))
        entries = profile["history"] if ever else profile["current_all"]
        if target is not None:
            entries = [e for e in entries
                       if getattr(_root_cached(db, cache, e["company_id"]), "id", None) == target.id]
            if not entries:
                continue
        shown = _decorate(db, cache, entries[0] if entries else None)
        results.append({"id": alumnus.id, "name": alumnus.name, "email": alumnus.email,
                        "role": shown})
    return results

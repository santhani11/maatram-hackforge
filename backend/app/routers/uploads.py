import hmac
import re
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from ..auth import is_staff
from ..config import get_settings
from ..db import get_db
from ..errors import DomainError
from ..events import append_event
from ..models import Application, Upload
from ..schemas import UploadSignIn
from ..storage import get_storage
from ..utils import utcnow

router = APIRouter()


def _authorize_owner(db, owner_type, owner_id, edit_token, staff_key):
    if is_staff(staff_key):
        return
    if owner_type != "application":
        raise DomainError(401, "Staff key required")
    app = db.get(Application, owner_id)
    if app is None:
        raise DomainError(404, "Application not found")
    if not edit_token or not hmac.compare_digest(edit_token, app.edit_token):
        raise DomainError(403, "Invalid or missing edit token (X-Edit-Token header)")


def _safe_name(filename):
    name = filename.replace("\\", "/").split("/")[-1]
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "file"
    return name[:100]


@router.post("/uploads/sign")
def sign_upload(body: UploadSignIn, db: Session = Depends(get_db), storage=Depends(get_storage),
                x_edit_token: Optional[str] = Header(default=None),
                x_staff_key: Optional[str] = Header(default=None)):
    """Step 1: the server checks type and size, then hands the browser a short-lived signed
    form. The browser uploads straight to object storage, never through this server."""
    settings = get_settings()
    _authorize_owner(db, body.owner_type, body.owner_id, x_edit_token, x_staff_key)
    if body.size_bytes <= 0:
        raise DomainError(422, "The file is empty")
    if body.size_bytes > settings.max_upload_bytes:
        raise DomainError(413, f"File is too large. The limit is {settings.max_upload_bytes} bytes")
    if body.content_type not in settings.allowed_content_types:
        raise DomainError(415, "File type not allowed. Allowed: " + ", ".join(settings.allowed_content_types))
    key = f"{body.owner_type}/{body.owner_id}/{uuid.uuid4().hex}-{_safe_name(body.filename)}"
    upload = Upload(owner_type=body.owner_type, owner_id=body.owner_id, object_key=key,
                    filename=_safe_name(body.filename), content_type=body.content_type,
                    size_bytes=body.size_bytes, status="pending", created_at=utcnow())
    db.add(upload)
    db.flush()
    if settings.s3_upload_mode == "put":
        signed = storage.presign_put(key, body.content_type, body.size_bytes)
    else:
        signed = storage.presign_post(key, body.content_type, settings.max_upload_bytes)
        signed.setdefault("method", "POST")
        signed.setdefault("headers", {})
    db.commit()
    return {"upload_id": upload.id, "object_key": key, "url": signed["url"],
            "method": signed["method"], "headers": signed["headers"],
            "fields": signed["fields"], "expires_in": settings.presign_expiry,
            "max_bytes": settings.max_upload_bytes}


@router.post("/uploads/{upload_id}/confirm")
def confirm_upload(upload_id: int, db: Session = Depends(get_db), storage=Depends(get_storage),
                   x_edit_token: Optional[str] = Header(default=None),
                   x_staff_key: Optional[str] = Header(default=None)):
    """Step 2: after the browser has uploaded, the server checks what is really in storage."""
    settings = get_settings()
    upload = db.get(Upload, upload_id)
    if upload is None:
        raise DomainError(404, "Upload not found")
    _authorize_owner(db, upload.owner_type, upload.owner_id, x_edit_token, x_staff_key)
    if upload.status == "confirmed":
        return {"upload_id": upload.id, "status": "confirmed"}
    info = storage.head(upload.object_key)
    if info is None:
        raise DomainError(409, "The file has not arrived in storage yet")
    problem = None
    if info["size"] > settings.max_upload_bytes:
        problem = (413, "Uploaded file is larger than the allowed size and was removed")
    elif info["content_type"] not in settings.allowed_content_types:
        problem = (415, "Uploaded file type is not allowed and the file was removed")
    if problem:
        storage.delete(upload.object_key)
        upload.status = "rejected"
        db.commit()
        raise DomainError(*problem)
    upload.status = "confirmed"
    upload.confirmed_at = utcnow()
    append_event(db, "upload.confirmed", upload.owner_type, upload.owner_id,
                 {"upload_id": upload.id, "filename": upload.filename, "size": info["size"]})
    db.commit()
    return {"upload_id": upload.id, "status": "confirmed", "filename": upload.filename}

import hmac
from typing import Optional

from fastapi import Header

from .config import get_settings
from .errors import DomainError


def is_staff(key: Optional[str]) -> bool:
    expected = get_settings().staff_api_key
    return bool(expected) and bool(key) and hmac.compare_digest(key, expected)


def require_staff(x_staff_key: Optional[str] = Header(default=None)):
    if not get_settings().staff_api_key:
        raise DomainError(503, "STAFF_API_KEY is not configured on the server")
    if not is_staff(x_staff_key):
        raise DomainError(401, "Staff key required (X-Staff-Key header)")

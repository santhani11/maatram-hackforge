from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import StaticPool

from .config import get_settings

Base = declarative_base()
_engine = None
_session_factory = None


def get_engine():
    global _engine, _session_factory
    if _engine is None:
        url = get_settings().database_url
        if url.startswith("sqlite"):
            kwargs = {"connect_args": {"check_same_thread": False}}
            if url in ("sqlite://", "sqlite:///:memory:"):
                kwargs["poolclass"] = StaticPool
        else:
            kwargs = {"pool_pre_ping": True, "pool_recycle": 1800}
            if get_settings().db_ssl:
                import ssl
                ctx = ssl.create_default_context()
                ctx.check_hostname = False          # encrypted, but the server certificate is not checked
                ctx.verify_mode = ssl.CERT_NONE
                kwargs["connect_args"] = {"ssl": ctx}
        _engine = create_engine(url, **kwargs)
        _session_factory = sessionmaker(bind=_engine, autoflush=False, expire_on_commit=False)
    return _engine


def new_session():
    get_engine()
    return _session_factory()


def get_db():
    db = new_session()
    try:
        yield db
    finally:
        db.close()

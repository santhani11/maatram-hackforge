import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import OperationalError

from . import models  # noqa: F401  (registers the tables)
from .db import Base, get_engine
from .config import get_settings
from .errors import DomainError
from .routers import admission, alumni, ops, uploads
from .storage import get_storage

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("hackforge")


def init_db(retries=30, delay=2):
    engine = get_engine()
    for attempt in range(retries):
        try:
            Base.metadata.create_all(engine)
            return
        except OperationalError as exc:
            log.warning("Database not ready (%s/%s): %s", attempt + 1, retries, exc.__class__.__name__)
            time.sleep(delay)
    raise RuntimeError("Database did not become ready in time")


@asynccontextmanager
async def lifespan(app):
    init_db()
    try:
        get_storage().ensure_bucket()
    except Exception as exc:  # storage may still be starting; uploads will retry later
        log.warning("Object storage not ready yet: %s", exc)
    if get_settings().run_worker_in_api:   # one-service hosting (e.g. Render free plan)
        import threading
        from .worker import loop_forever
        threading.Thread(target=loop_forever, daemon=True, name="worker").start()
    yield


app = FastAPI(title="Maatram Student Lifecycle Platform", version="1.0", lifespan=lifespan)


@app.exception_handler(DomainError)
async def domain_error_handler(request, exc):
    return JSONResponse(status_code=exc.status, content={"detail": exc.message})


app.include_router(admission.router)
app.include_router(alumni.router)
app.include_router(uploads.router)
app.include_router(ops.router)


@app.get("/health")
def health():
    return {"status": "ok"}


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="ui")

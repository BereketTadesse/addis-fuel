import logging
import anyio
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.config import settings
from app.db import close_db, get_db, init_db
from app.logging_config import configure_logging
from app.middleware.security import SecurityHeadersAndSizeLimitMiddleware
from app.routers import admin, auth, fuel_types, reports, stations


def _configure_worker_threads() -> None:
    """Size the sync-endpoint thread pool to the DB pool.

    With more threads than connections, surplus requests hold a thread while waiting
    db_pool_timeout_seconds for a connection and then fail; with a matched pool they queue.
    """
    threads = settings.worker_threads or (settings.db_pool_size + settings.db_max_overflow + 4)
    anyio.to_thread.current_default_thread_limiter().total_tokens = max(4, threads)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    _configure_worker_threads()
    init_db()
    yield
    close_db()


OPENAPI_TAGS = [
    {"name": "System", "description": "Health and service status checks."},
    {
        "name": "Auth",
        "description": "Google OAuth & registered user profile endpoints.",
    },
    {
        "name": "Stations",
        "description": "Public PostGIS station queries and authenticated station submissions.",
    },
    {
        "name": "Fuel Types",
        "description": "Supported fuel types lookup (Benzine / Nafta).",
    },
    {
        "name": "Reports",
        "description": "Fuel & queue reporting endpoints.",
    },
    {
        "name": "Admin",
        "description": "Privileged station moderation, soft-delete, user bans, and cleanup.",
    },
]

app = FastAPI(
    title="Addis Fuel Tracker API",
    description=(
        "Crowd-sourced fuel availability and queue tracking API for Addis Ababa.\n\n"
        "- **Swagger UI**: `/docs`\n"
        "- **ReDoc**: `/redoc`\n"
        "- **Auth**: Supabase Google OAuth + Email/Phone registration\n"
        "- **Database**: Supabase PostgreSQL + PostGIS (10-table SQLAlchemy 2.0 + Alembic schema)\n"
    ),
    version="1.0.0",
    docs_url="/docs" if settings.enable_api_docs else None,
    redoc_url="/redoc" if settings.enable_api_docs else None,
    openapi_url="/openapi.json" if settings.enable_api_docs else None,
    openapi_tags=OPENAPI_TAGS,
    swagger_ui_parameters={
        "persistAuthorization": True,
        "displayRequestDuration": True,
        "filter": True,
    },
    lifespan=lifespan,
)

app.add_middleware(GZipMiddleware, minimum_size=500)
app.add_middleware(SecurityHeadersAndSizeLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Admin-Key"],
)

logger = logging.getLogger("addis_fuel.app")

# Unhandled exceptions are turned into generic JSON 500/503 responses by
# SecurityHeadersAndSizeLimitMiddleware, which sits inside CORSMiddleware so the
# error responses keep their CORS headers.


app.include_router(auth.router)
app.include_router(stations.router)
app.include_router(fuel_types.router)
app.include_router(reports.router)
app.include_router(admin.router)


@app.get("/health", tags=["System"], summary="Liveness check (no DB query)")
async def health():
    return {"ok": True}


@app.get("/ready", tags=["System"], summary="Readiness check (verifies DB connectivity)")
def ready(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {"ready": True}
    except Exception as exc:
        logger.warning("readiness_failed error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Database unavailable.")

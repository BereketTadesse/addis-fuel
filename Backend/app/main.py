from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.db import close_db, init_db
from app.routers import admin, auth, fuel_types, reports, stations


@asynccontextmanager
async def lifespan(_app: FastAPI):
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
        "- **Database**: Supabase PostgreSQL + PostGIS (9-table SQLAlchemy 2.0 + Alembic schema)\n"
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    openapi_tags=OPENAPI_TAGS,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(stations.router)
app.include_router(fuel_types.router)
app.include_router(reports.router)
app.include_router(admin.router)


@app.get("/health", tags=["System"], summary="Health check")
def health():
    return {"ok": True}

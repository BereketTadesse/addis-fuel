from fastapi import APIRouter, Depends
from app.config import settings
from app.dependencies.auth import require_admin
from app.routers.admin import operations, overview, reports, stations, users
from app.routers.admin.operations import run_sync_background as _run_sync_background
from app.services.rate_limit import rate_limit_dependency

router = APIRouter(
    prefix="/api/admin",
    tags=["Admin"],
    dependencies=[
        Depends(rate_limit_dependency("admin", lambda: settings.rate_limit_admin_per_min, prefer_user_id=True)),
        Depends(require_admin),
    ],
)

router.include_router(overview.router)
router.include_router(stations.router)
router.include_router(users.router)
router.include_router(reports.router)
router.include_router(operations.router)

__all__ = ["router", "_run_sync_background"]

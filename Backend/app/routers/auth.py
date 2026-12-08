from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from app.db import get_db
from app.dependencies.auth import get_current_user, require_active_user
from app.models import Profile
from app.schemas.auth import (
    PhoneCheckRequest,
    PhoneCheckResponse,
    ProfileResponse,
    ProfileUpdateDTO,
)
from app.schemas.stations import PaginatedUserReportsResponse
from app.schemas.reputation import PaginatedTrustHistoryResponse, ReputationSummaryResponse
from app.repositories.trust_event_repository import list_user_trust_events
from app.services.auth_service import (
    is_phone_available,
    serialize_profile,
    update_profile,
)
from app.services.reporting_service import list_user_reports_service
from app.services.reputation_service import (
    serialize_reputation_summary,
    serialize_trust_event,
)

router = APIRouter(prefix="/api/auth", tags=["Auth"])


@router.post(
    "/phone-check",
    response_model=PhoneCheckResponse,
    summary="Check whether a +251 phone number is available for registration",
)
def check_phone_availability(
    payload: PhoneCheckRequest,
    db: Session = Depends(get_db),
):
    return {"available": is_phone_available(db, payload.phone_number)}


@router.get(
    "/me",
    response_model=ProfileResponse,
    summary="Get authenticated user profile",
    description="Validates Supabase JWT, auto-creates the driver profile (trust_score=0.5) if missing, and returns profile details.",
)
def get_me(profile: Profile = Depends(get_current_user)):
    return serialize_profile(profile)


@router.patch(
    "/me",
    response_model=ProfileResponse,
    summary="Update permitted profile information",
    description="Updates display_name or phone_number (+251) for the authenticated active user. Role, trust_score, and is_banned cannot be modified.",
)
def update_me(
    payload: ProfileUpdateDTO,
    profile: Profile = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    updated = update_profile(db, profile, payload)
    return serialize_profile(updated)


@router.get(
    "/me/reports",
    response_model=PaginatedUserReportsResponse,
    summary="List authenticated user's submitted fuel reports",
)
def get_my_reports(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    profile: Profile = Depends(require_active_user),
    db: Session = Depends(get_db),
):
    items, total = list_user_reports_service(db, profile.id, limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get(
    "/me/reputation",
    response_model=ReputationSummaryResponse,
    summary="Get authenticated user's trust score and reputation summary",
)
def get_my_reputation(profile: Profile = Depends(get_current_user)):
    return serialize_reputation_summary(profile)


@router.get(
    "/me/trust-history",
    response_model=PaginatedTrustHistoryResponse,
    summary="List authenticated user's trust score history",
)
def get_my_trust_history(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    profile: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    events, total = list_user_trust_events(db, profile.id, limit=limit, offset=offset)
    return {
        "items": [serialize_trust_event(ev) for ev in events],
        "total": total,
        "limit": limit,
        "offset": offset,
    }

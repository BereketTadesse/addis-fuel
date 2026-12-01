from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.db import get_db
from app.dependencies.auth import get_current_user, require_active_user
from app.models import Profile
from app.schemas.auth import ProfileResponse, ProfileUpdateDTO
from app.services.auth_service import serialize_profile, update_profile

router = APIRouter(prefix="/api/auth", tags=["Auth"])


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

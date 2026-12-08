import hmac
import logging
from fastapi import Depends, Header, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from app.config import settings
from app.db import get_db
from app.models import Profile, UserRole
from app.services.auth_service import (
    get_or_create_profile,
    verify_request_token,
    verify_supabase_jwt,
)
from app.services.rate_limit import client_ip

logger = logging.getLogger("addis_fuel.auth")

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Profile:
    """Validates Supabase JWT (non-anonymous) and returns/provisions the user's Profile."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(status_code=401, detail="Authentication required.")
    claims = verify_request_token(request, credentials.credentials)
    return get_or_create_profile(db, claims)


def require_active_user(profile: Profile = Depends(get_current_user)) -> Profile:
    """Rejects banned user accounts."""
    if profile.is_banned:
        raise HTTPException(status_code=403, detail="This account has been banned.")
    return profile


def require_registered_user(profile: Profile = Depends(require_active_user)) -> Profile:
    """Requires a valid, active, non-anonymous registered account."""
    return profile


def require_admin(
    request: Request,
    x_admin_key: str = Header(default=""),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Profile | None:
    """Requires an admin profile (role='admin') or valid X-Admin-Key for scheduled/CLI ops."""
    if settings.admin_api_key and x_admin_key and hmac.compare_digest(
        x_admin_key.encode(), settings.admin_api_key.encode()
    ):
        # The key is shared, so record where each use came from (audit rows say actor_type=api_key)
        logger.info(
            "admin_api_key_used method=%s path=%s ip=%s",
            request.method,
            request.url.path,
            client_ip(request),
        )
        return None
    if credentials and credentials.credentials:
        claims = verify_request_token(request, credentials.credentials)
        profile = get_or_create_profile(db, claims)
        if profile.is_banned:
            raise HTTPException(status_code=403, detail="This account has been banned.")
        if profile.role == UserRole.ADMIN.value:
            if settings.admin_require_mfa and claims.get("aal") != "aal2":
                raise HTTPException(
                    status_code=403,
                    detail="Administrator MFA verification (aal2) required.",
                )
            return profile
    raise HTTPException(status_code=403, detail="Administrator privileges required.")


def require_trusted_user(min_trust: float):
    """Dependency factory enforcing a minimum trust_score threshold."""

    def _check(profile: Profile = Depends(require_registered_user)) -> Profile:
        if profile.trust_score < min_trust:
            raise HTTPException(
                status_code=403,
                detail=f"Trust score {profile.trust_score:.2f} is below required {min_trust:.2f}.",
            )
        return profile

    return _check


__all__ = [
    "verify_supabase_jwt",
    "get_current_user",
    "require_active_user",
    "require_registered_user",
    "require_admin",
    "require_trusted_user",
]

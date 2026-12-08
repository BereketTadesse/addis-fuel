import logging
import uuid
from functools import lru_cache
import jwt
from jwt import PyJWKClient
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session
from app.config import settings
from app.models import Profile, UserRole
from app.schemas.auth import ProfileResponse, ProfileUpdateDTO

logger = logging.getLogger("addis_fuel.auth")

ASYMMETRIC_ALGS = {"RS256", "RS384", "RS512", "ES256", "ES384", "ES512", "EdDSA"}


@lru_cache(maxsize=4)
def _get_jwks_client(jwks_url: str) -> PyJWKClient:
    return PyJWKClient(jwks_url, cache_keys=True, lifespan=3600)


def _expected_issuer() -> str | None:
    if settings.supabase_url and "<project-ref>" not in settings.supabase_url:
        return f"{settings.supabase_url.rstrip('/')}/auth/v1"
    return None


def verify_supabase_jwt(token: str, *, log_failures: bool = True) -> dict:
    """Validate a Supabase JWT; failed attempts are logged without the token or its claims."""
    try:
        return _verify_supabase_jwt(token)
    except HTTPException as exc:
        if log_failures:
            logger.warning("auth_failed status=%s reason=%s", exc.status_code, exc.detail)
        raise


def verify_request_token(request, token: str, *, log_failures: bool = True) -> dict:
    """verify_supabase_jwt, memoised on request.state so a request verifies its token only once.

    Both outcomes are cached: the rate limiter verifies first (silently), and the auth
    dependency later re-raises the same HTTPException and logs it.
    """
    state = getattr(request, "state", None)
    cached = getattr(state, "_jwt_result", None) if state is not None else None
    if cached is not None and cached[0] == token:
        result = cached[1]
        if isinstance(result, HTTPException):
            if log_failures:
                logger.warning("auth_failed status=%s reason=%s", result.status_code, result.detail)
            raise result
        return result
    try:
        claims = verify_supabase_jwt(token, log_failures=log_failures)
    except HTTPException as exc:
        if state is not None:
            state._jwt_result = (token, exc)
        raise
    if state is not None:
        state._jwt_result = (token, claims)
    return claims


def _verify_supabase_jwt(token: str) -> dict:
    """Validate a Supabase JWT via JWKS (asymmetric) or SUPABASE_JWT_SECRET (HS256)."""
    try:
        header = jwt.get_unverified_header(token)
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Malformed access token.")

    alg = header.get("alg", "")
    issuer = _expected_issuer()
    decode_options = {"verify_aud": True, "verify_exp": True, "verify_iss": bool(issuer)}

    try:
        if alg in ASYMMETRIC_ALGS:
            if not issuer:
                raise HTTPException(
                    status_code=503,
                    detail="SUPABASE_URL must be configured to verify asymmetric JWTs via JWKS.",
                )
            jwks_client = _get_jwks_client(f"{issuer}/.well-known/jwks.json")
            signing_key = jwks_client.get_signing_key_from_jwt(token)
            payload = jwt.decode(
                token,
                signing_key.key,
                algorithms=[alg],
                audience="authenticated",
                issuer=issuer,
                options=decode_options,
            )
        elif alg == "HS256":
            if not settings.supabase_jwt_secret or "<your-supabase-jwt-secret>" in settings.supabase_jwt_secret:
                raise HTTPException(
                    status_code=503,
                    detail="SUPABASE_JWT_SECRET must be configured to verify HS256 tokens.",
                )
            payload = jwt.decode(
                token,
                settings.supabase_jwt_secret,
                algorithms=["HS256"],
                audience="authenticated",
                issuer=issuer,
                options=decode_options,
            )
        else:
            raise HTTPException(status_code=401, detail=f"Unsupported JWT algorithm: {alg}")
    except HTTPException:
        raise
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Access token has expired.")
    except jwt.InvalidAudienceError:
        raise HTTPException(status_code=401, detail="Invalid token audience.")
    except jwt.InvalidIssuerError:
        raise HTTPException(status_code=401, detail="Invalid token issuer.")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid access token.")

    if payload.get("is_anonymous") is True:
        raise HTTPException(status_code=403, detail="Anonymous accounts are not permitted.")

    amr = payload.get("amr") or []
    if isinstance(amr, list) and amr and all(
        isinstance(m, dict) and m.get("method") == "anonymous" for m in amr
    ):
        raise HTTPException(status_code=403, detail="Anonymous accounts are not permitted.")

    if not payload.get("sub"):
        raise HTTPException(status_code=401, detail="Token missing subject.")

    return payload


def get_or_create_profile(db: Session, claims: dict) -> Profile:
    """Idempotently fetch or create a Profile row (concurrency-safe via ON CONFLICT DO NOTHING)."""
    try:
        user_uuid = uuid.UUID(str(claims["sub"]))
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid user UUID in token subject.")

    profile = db.get(Profile, user_uuid)
    if profile is not None:
        return profile

    meta = claims.get("user_metadata") or {}
    display_name = (
        meta.get("full_name")
        or meta.get("name")
        or claims.get("email")
        or "Driver"
    )
    raw_phone = claims.get("phone") or meta.get("phone")
    phone_number = str(raw_phone).strip()[:20] if raw_phone else None

    values = dict(
        id=user_uuid,
        display_name=str(display_name)[:100],
        phone_number=phone_number,
        role=UserRole.DRIVER.value,
        trust_score=settings.initial_trust_score,
        is_banned=False,
    )
    try:
        db.execute(pg_insert(Profile).values(**values).on_conflict_do_nothing(index_elements=["id"]))
        db.commit()
    except IntegrityError:
        db.rollback()
        logger.warning("profile_phone_conflict user=%s; rejecting registration", user_uuid)
        raise HTTPException(status_code=409, detail="This phone number is already linked to another account.")

    return db.scalars(select(Profile).where(Profile.id == user_uuid)).one()


def is_phone_available(db: Session, phone_number: str) -> bool:
    """Return True when no existing profile uses the given phone number."""
    return db.scalar(select(Profile.id).where(Profile.phone_number == phone_number).limit(1)) is None


def update_profile(db: Session, profile: Profile, payload: ProfileUpdateDTO) -> Profile:
    if payload.display_name is not None:
        profile.display_name = payload.display_name
    if payload.phone_number is not None:
        profile.phone_number = payload.phone_number
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This phone number is already linked to another account.")
    db.refresh(profile)
    return profile


def serialize_profile(profile: Profile) -> ProfileResponse:
    return ProfileResponse(
        id=str(profile.id),
        display_name=profile.display_name,
        phone_number=profile.phone_number,
        role=profile.role,
        trust_score=profile.trust_score,
        is_banned=profile.is_banned,
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )


import re
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, field_validator

ETHIOPIAN_PHONE_RE = re.compile(r"^\+251[79]\d{8}$")


def normalize_ethiopian_phone(v: str) -> str:
    cleaned = v.strip()
    if not ETHIOPIAN_PHONE_RE.match(cleaned):
        raise ValueError("Phone number must be a valid Ethiopian number (+2519XXXXXXXX or +2517XXXXXXXX).")
    return cleaned


class PhoneCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phone_number: str = Field(..., max_length=20)

    @field_validator("phone_number")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        return normalize_ethiopian_phone(v)


class PhoneCheckResponse(BaseModel):
    available: bool


class ProfileResponse(BaseModel):
    id: str
    display_name: str | None
    phone_number: str | None
    role: str
    trust_score: float
    is_banned: bool
    created_at: datetime
    updated_at: datetime


class ProfileUpdateDTO(BaseModel):
    # Strictly forbid role, trust_score, or is_banned in updates
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    phone_number: str | None = Field(default=None, max_length=20)

    @field_validator("display_name")
    @classmethod
    def clean_display_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("display_name cannot be blank.")
        return cleaned

    @field_validator("phone_number")
    @classmethod
    def validate_ethiopian_phone(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return normalize_ethiopian_phone(v)

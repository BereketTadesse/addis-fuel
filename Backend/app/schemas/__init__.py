import uuid
from typing import Literal
from pydantic import BaseModel, Field, field_validator, model_validator
from app.schemas.auth import ProfileResponse, ProfileUpdateDTO


def _unknown_to_none(val):
    if isinstance(val, str) and val.strip().lower() in ("", "unknown", "null", "none_selected"):
        return None
    return val


class StationReportCreate(BaseModel):
    fuel_code: str = Field(default="petrol", max_length=30)
    availability: Literal["available", "unavailable"] | None = None
    queue_status: Literal["none", "short", "medium", "long"] | None = None
    queue_length: int | None = Field(default=None, ge=0, le=500)
    waiting_minutes: int | None = Field(default=None, ge=0, le=600)
    user_lat: float = Field(ge=-90, le=90)
    user_lng: float = Field(ge=-180, le=180)
    gps_accuracy_meters: float | None = Field(default=None, gt=0, le=5000)

    @field_validator("availability", "queue_status", mode="before")
    @classmethod
    def normalize_unknown(cls, v):
        return _unknown_to_none(v)

    @model_validator(mode="after")
    def require_observation(self):
        if (
            self.availability is None
            and self.queue_status is None
            and self.queue_length is None
            and self.waiting_minutes is None
        ):
            raise ValueError("At least one availability or queue observation must be provided.")
        return self


class ConfirmReportCreate(BaseModel):
    fuel_code: str = Field(default="petrol", max_length=30)
    user_lat: float = Field(ge=-90, le=90)
    user_lng: float = Field(ge=-180, le=180)
    gps_accuracy_meters: float | None = Field(default=None, gt=0, le=5000)


class FuelReportCreate(StationReportCreate):
    station_id: uuid.UUID


class StationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    brand: str | None = Field(default=None, max_length=100)
    address: str | None = Field(default=None, max_length=300)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    fuel_codes: list[str] = Field(default_factory=lambda: ["petrol", "diesel"])


class StationConfirmCreate(BaseModel):
    decision: Literal["confirm", "reject"]
    user_lat: float = Field(ge=-90, le=90)
    user_lng: float = Field(ge=-180, le=180)
    gps_accuracy_meters: float = Field(ge=0, le=5000)


class AdminStationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    brand: str | None = Field(default=None, max_length=100)
    address: str | None = Field(default=None, max_length=300)
    verification_status: Literal["pending", "verified", "under_review", "rejected"] | None = None
    is_active: bool | None = None
    is_fake: bool = False
    reason_note: str | None = Field(default=None, max_length=300)


__all__ = [
    "FuelReportCreate",
    "StationCreate",
    "StationConfirmCreate",
    "AdminStationUpdate",
    "ProfileResponse",
    "ProfileUpdateDTO",
]


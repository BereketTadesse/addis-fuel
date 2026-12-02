from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class AdminReasonDTO(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class AdminStationEditDTO(BaseModel):
    # Unknown fields (e.g. verification_status, added_by) are rejected: approval and rejection must
    # go through /approve and /reject so reputation rewards and penalties always run.
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=150)
    brand: str | None = Field(default=None, max_length=100)
    address: str | None = Field(default=None, max_length=300)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    fuel_codes: list[str] | None = None
    is_active: bool | None = None
    reason: str = Field(min_length=3, max_length=300)

    @model_validator(mode="after")
    def coordinates_together(self):
        if (self.lat is None) != (self.lng is None):
            raise ValueError("lat and lng must be provided together.")
        return self


class AdminStationRejectDTO(BaseModel):
    reason: str = Field(min_length=3, max_length=300)
    is_fake: bool = False
    mark_under_review: bool = False


class AdminDuplicateResolveDTO(BaseModel):
    action: Literal["merge", "dismiss", "approve_separate"]
    reason: str = Field(min_length=3, max_length=300)


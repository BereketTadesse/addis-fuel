from datetime import datetime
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



class AdminReportItem(BaseModel):
    id: str
    user_id: str | None = None
    user_display_name: str | None = None
    user_trust_score: float | None = None
    station_id: str
    station_name: str | None = None
    fuel_code: str
    availability: str | None = None
    queue_status: str | None = None
    queue_length: int | None = None
    waiting_minutes: int | None = None
    validation_status: str
    is_valid: bool
    created_at: datetime


class PaginatedAdminReportsResponse(BaseModel):
    items: list[AdminReportItem]
    total: int
    limit: int
    offset: int


class InvalidateReportResponse(BaseModel):
    status: str
    report_id: str
    station_id: str
    current_status: str
    queue_status: str
    penalty_applied: bool


class CleanupReportsResponse(BaseModel):
    deleted_reports: int


class AuditLogItem(BaseModel):
    id: str
    admin_id: str | None = None
    admin_name: str | None = None
    actor_type: str | None = None
    action: str
    entity_type: str
    entity_id: str | None = None
    previous_values: dict | None = None
    new_values: dict | None = None
    reason: str | None = None
    created_at: datetime


class PaginatedAuditLogsResponse(BaseModel):
    items: list[AuditLogItem]
    total: int
    limit: int
    offset: int


class SyncLogItem(BaseModel):
    id: str
    trigger_type: str
    status: str
    started_at: datetime
    finished_at: datetime | None = None
    total_fetched: int | None = None
    total_inserted: int | None = None
    total_updated: int | None = None
    total_skipped: int | None = None
    duplicates_found: int | None = None
    error_message: str | None = None


class SyncAcceptedResponse(BaseModel):
    status: str
    message: str


class SyncResultResponse(BaseModel):
    log_id: str
    status: str
    fetched: int
    inserted: int
    updated: int
    skipped: int
    duplicates: int


class StationModerationResponse(BaseModel):
    id: str
    name: str | None = None
    verification_status: str
    is_active: bool


class StationSoftDeleteResponse(BaseModel):
    id: str
    is_active: bool
    status: str


class UserBanResponse(BaseModel):
    status: str
    user_id: str
    is_banned: bool

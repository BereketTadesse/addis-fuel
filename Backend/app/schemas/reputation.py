from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


class TrustPrivilegeItem(BaseModel):
    operation: str
    label: str
    min_trust_score: float
    allowed: bool


class ReputationSummaryResponse(BaseModel):
    user_id: str
    display_name: str | None = None
    trust_score: float
    reputation_level: str
    is_banned: bool
    total_reports: int
    validated_reports: int
    invalidated_reports: int
    verified_stations_added: int
    successful_confirmations: int
    last_trust_update_at: datetime | None = None
    last_active_at: datetime | None = None
    privileges: list[TrustPrivilegeItem] = []


class TrustEventResponse(BaseModel):
    id: str
    user_id: str
    previous_score: float
    new_score: float
    score_change: float
    reason: str
    reference_id: str | None = None
    reference_type: str
    event_key: str
    evidence: dict | None = None
    performed_by: str | None = None
    reversal_of_event_id: str | None = None
    created_at: datetime


class PaginatedTrustHistoryResponse(BaseModel):
    items: list[TrustEventResponse]
    total: int
    limit: int
    offset: int


class AdminTrustAdjustmentInput(BaseModel):
    score_delta: float = Field(ge=-1.0, le=1.0)
    reason: Literal[
        "admin_adjustment",
        "false_report",
        "fake_station",
        "deliberate_manipulation",
    ] = "admin_adjustment"
    note: str = Field(min_length=3, max_length=300)


class AdminTrustReversalInput(BaseModel):
    note: str = Field(min_length=3, max_length=300)


from datetime import datetime
from pydantic import BaseModel, Field


class FuelTypeResponse(BaseModel):
    id: int
    name: str
    code: str
    is_active: bool


class StationFuelResponse(BaseModel):
    station_fuel_id: str
    fuel_code: str
    fuel_name: str
    availability: str
    queue_status: str
    queue_length: int | None = None
    waiting_minutes: int | None = None
    confidence_score: float | None = None
    has_conflicting_reports: bool = False
    last_reported_at: datetime | None = None
    queue_updated_at: datetime | None = None


class StationResponse(BaseModel):
    id: str
    name: str | None
    brand: str | None
    address: str | None
    lat: float
    lng: float
    source: str
    verification_status: str
    distance_meters: float | None = None
    fuels: list[StationFuelResponse] = []


class PaginatedStationsResponse(BaseModel):
    items: list[StationResponse]
    total: int
    limit: int
    offset: int


class StationCreateDTO(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    brand: str | None = Field(default=None, max_length=100)
    address: str | None = Field(default=None, max_length=300)
    lat: float = Field(ge=8.75, le=9.20, description="Latitude within Addis Ababa bounds")
    lng: float = Field(ge=38.55, le=39.00, description="Longitude within Addis Ababa bounds")
    fuel_codes: list[str] = Field(default_factory=list)


class StationSubmissionResponse(BaseModel):
    id: str
    name: str | None
    brand: str | None
    lat: float
    lng: float
    verification_status: str
    source: str



class PendingStationResponse(BaseModel):
    id: str
    name: str | None
    brand: str | None
    address: str | None
    lat: float
    lng: float
    added_by: str | None = None
    verification_status: str
    distance_meters: float
    confirmations: int
    rejections: int
    created_at: datetime


class StationConfirmationResponse(BaseModel):
    station_id: str
    verification_status: str
    confirmations: int
    rejections: int
    distance_meters: float


class DuplicateResolutionInput(BaseModel):
    resolution_notes: str | None = Field(default=None, max_length=500)

import enum
from sqlalchemy.dialects.postgresql import ENUM as PgEnum


class UserRole(str, enum.Enum):
    DRIVER = "driver"
    ADMIN = "admin"


class StationSource(str, enum.Enum):
    OSM = "osm"
    COMMUNITY = "community"
    ADMIN = "admin"


class VerificationStatus(str, enum.Enum):
    PENDING = "pending"
    VERIFIED = "verified"
    UNDER_REVIEW = "under_review"
    REJECTED = "rejected"


class VerificationMethod(str, enum.Enum):
    COMMUNITY = "community"
    ADMIN = "admin"
    OSM_MATCH = "osm_match"
    OSM_IMPORT = "osm_import"


class FuelAvailabilityStatus(str, enum.Enum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    UNKNOWN = "unknown"


class ReportAvailability(str, enum.Enum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"


class QueueStatus(str, enum.Enum):
    NONE = "none"
    SHORT = "short"
    MEDIUM = "medium"
    LONG = "long"
    UNKNOWN = "unknown"


class ReportQueueStatus(str, enum.Enum):
    NONE = "none"
    SHORT = "short"
    MEDIUM = "medium"
    LONG = "long"


class ConfirmationDecision(str, enum.Enum):
    CONFIRM = "confirm"
    REJECT = "reject"


class OsmElementType(str, enum.Enum):
    NODE = "node"
    WAY = "way"
    RELATION = "relation"


class SyncTriggerType(str, enum.Enum):
    SCHEDULED = "scheduled"
    MANUAL = "manual"


class SyncStatus(str, enum.Enum):
    RUNNING = "running"
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"


class DuplicateStatus(str, enum.Enum):
    PENDING = "pending"
    MERGED = "merged"
    DISMISSED = "dismissed"


class ReportValidationStatus(str, enum.Enum):
    PENDING = "pending"
    CORROBORATED = "corroborated"
    INVALIDATED = "invalidated"
    INCONCLUSIVE = "inconclusive"


class TrustEventReason(str, enum.Enum):
    FUEL_REPORT_CORROBORATED = "fuel_report_corroborated"
    QUEUE_REPORT_CORROBORATED = "queue_report_corroborated"
    STATION_VERIFIED = "station_verified"
    STATION_CONFIRMATION_VALIDATED = "station_confirmation_validated"
    FALSE_REPORT = "false_report"
    FAKE_STATION = "fake_station"
    DELIBERATE_MANIPULATION = "deliberate_manipulation"
    ADMIN_ADJUSTMENT = "admin_adjustment"
    REWARD_REVERSAL = "reward_reversal"


class TrustReferenceType(str, enum.Enum):
    FUEL_REPORT = "fuel_report"
    FUEL_STATION = "fuel_station"
    STATION_CONFIRMATION = "station_confirmation"
    MANUAL = "manual"
    TRUST_SCORE_EVENT = "trust_score_event"


def _pg_enum(enum_cls: type[enum.Enum], name: str) -> PgEnum:
    return PgEnum(
        *[m.value for m in enum_cls],
        name=name,
        create_type=True,
    )


user_role_enum = _pg_enum(UserRole, "user_role_enum")
station_source_enum = _pg_enum(StationSource, "station_source_enum")
verification_status_enum = _pg_enum(VerificationStatus, "verification_status_enum")
verification_method_enum = _pg_enum(VerificationMethod, "verification_method_enum")
fuel_availability_status_enum = _pg_enum(FuelAvailabilityStatus, "fuel_availability_status_enum")
report_availability_enum = _pg_enum(ReportAvailability, "report_availability_enum")
queue_status_enum = _pg_enum(QueueStatus, "queue_status_enum")
report_queue_status_enum = _pg_enum(ReportQueueStatus, "report_queue_status_enum")
confirmation_decision_enum = _pg_enum(ConfirmationDecision, "confirmation_decision_enum")
osm_element_type_enum = _pg_enum(OsmElementType, "osm_element_type_enum")
sync_trigger_type_enum = _pg_enum(SyncTriggerType, "sync_trigger_type_enum")
sync_status_enum = _pg_enum(SyncStatus, "sync_status_enum")
duplicate_status_enum = _pg_enum(DuplicateStatus, "duplicate_status_enum")
report_validation_status_enum = _pg_enum(ReportValidationStatus, "report_validation_status_enum")
trust_event_reason_enum = _pg_enum(TrustEventReason, "trust_event_reason_enum")
trust_reference_type_enum = _pg_enum(TrustReferenceType, "trust_reference_type_enum")


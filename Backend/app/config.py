from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = ""
    cors_origins: str = "http://localhost:3000"
    admin_api_key: str = "dev-admin-key"

    # Supabase Auth & JWT
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_jwt_secret: str = ""

    # Configurable Trust & Reputation Thresholds
    initial_trust_score: float = 0.5
    min_trust_for_report: float = 0.2
    min_trust_for_station_submit: float = 0.3
    min_trust_for_station_confirm: float = 0.4

    # Configurable Transactional Rate Limits
    daily_report_limit: int = 10
    report_cooldown_seconds: int = 60
    same_station_fuel_cooldown_minutes: int = 15
    daily_station_submit_limit: int = 2

    # Configurable GPS Proximity & Duplicate Detection (meters)
    report_max_distance_meters: float = 500.0
    confirm_max_distance_meters: float = 100.0
    confirm_max_gps_accuracy_meters: float = 50.0
    duplicate_radius_meters: float = 50.0

    # Configurable Retention, Status Expiry & Public Caching
    report_retention_days: int = 30
    status_expiry_hours: int = 4
    station_cache_ttl_seconds: int = 120

    # OpenStreetMap Overpass
    overpass_url: str = "https://overpass-api.de/api/interpreter"
    addis_bbox: str = "8.83,38.65,9.10,38.91"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()

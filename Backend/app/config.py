from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = ""
    cors_origins: str = "http://localhost:3000"
    # Empty (the default) disables X-Admin-Key access entirely; admins must then use a JWT.
    admin_api_key: str = ""

    # Supabase Auth & JWT
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_jwt_secret: str = ""

    # Configurable Trust & Reputation Thresholds
    initial_trust_score: float = 0.50
    min_trust_for_report: float = 0.30
    min_trust_for_station_submit: float = 0.50
    min_trust_for_station_confirm: float = 0.60

    # Configurable Trust Score Rewards & Penalties
    trust_reward_fuel_corroborated: float = 0.02
    trust_reward_queue_corroborated: float = 0.01
    trust_reward_station_verified: float = 0.05
    trust_reward_station_confirm: float = 0.03
    trust_penalty_false_report: float = -0.05
    trust_penalty_fake_station: float = -0.15
    trust_penalty_deliberate_manipulation: float = -0.20
    trust_daily_positive_cap: float = 0.05

    # Corroboration, Queue Tolerances & Anti-Manipulation
    corroboration_window_minutes: int = 15
    corroboration_min_other_users: int = 2
    queue_length_tolerance: int = 5
    queue_wait_minutes_tolerance: int = 10
    suspicious_pair_min_corroborations: int = 4
    trust_event_retention_days: int = 365

    # Configurable Transactional Rate Limits & Idempotency
    daily_report_limit: int = 10
    report_cooldown_seconds: int = 60
    same_station_fuel_cooldown_minutes: int = 15
    daily_station_submit_limit: int = 2
    report_idempotency_window_seconds: int = 120

    # Configurable GPS Proximity & Duplicate Detection (meters)
    report_max_distance_meters: float = 300.0
    report_max_gps_accuracy_meters: float = 50.0
    confirm_max_distance_meters: float = 100.0
    confirm_max_gps_accuracy_meters: float = 50.0
    duplicate_radius_meters: float = 50.0

    # Database Pool & Performance
    db_pool_size: int = 5
    db_max_overflow: int = 5
    db_pool_timeout_seconds: int = 15
    db_pool_recycle_seconds: int = 1800
    db_connect_timeout_seconds: int = 10
    db_transaction_pooler: bool = False
    slow_query_threshold_ms: float = 250.0

    # Configurable Retention, Status Expiry & Caching
    report_retention_days: int = 30
    sync_log_retention_days: int = 90
    status_expiry_hours: int = 4
    station_cache_ttl_seconds: int = 120
    cache_stations_ttl_seconds: int = 86400
    cache_fuel_types_ttl_seconds: int = 86400
    cache_availability_ttl_seconds: int = 45
    cache_station_detail_ttl_seconds: int = 60
    cache_db_stats_ttl_seconds: int = 300
    cache_max_entries: int = 512
    audit_retention_days: int = 365
    dashboard_cache_ttl_seconds: int = 30
    admin_require_mfa: bool = False

    # Calendar days for daily limits and caps follow this timezone (Addis is UTC+3).
    app_timezone: str = "Africa/Addis_Ababa"
    # Serve /docs, /redoc and /openapi.json. Set ENABLE_API_DOCS=false in production.
    enable_api_docs: bool = True
    # Threads for sync endpoints. 0 = db_pool_size + db_max_overflow + 4, so requests queue for a
    # thread instead of timing out while waiting for a DB connection.
    worker_threads: int = 0

    # API Rate Limiting & Request Protection
    # Public reads are keyed by client IP. Ethiopian mobile carriers put many drivers behind one
    # shared (CGNAT) IP and these responses are cached, so the per-IP limits are deliberately generous;
    # they stop floods, not normal map use. Writes and admin calls are keyed by the signed-in user.
    rate_limit_public_map_per_min: int = 600
    rate_limit_nearby_per_min: int = 300
    rate_limit_station_detail_per_min: int = 600
    rate_limit_write_per_min: int = 20
    rate_limit_admin_per_min: int = 120
    # Comma-separated IPs of reverse proxies / load balancers in front of the API. X-Forwarded-For is
    # only honoured when the direct peer is one of these; otherwise any client could fake its IP.
    trusted_proxy_ips: str = ""
    rate_limit_max_tracked_keys: int = 50000
    max_request_body_bytes: int = 65536

    # OpenStreetMap Overpass
    overpass_url: str = "https://overpass-api.de/api/interpreter"
    addis_bbox: str = "8.83,38.65,9.10,38.91"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def trusted_proxy_list(self) -> set[str]:
        return {ip.strip() for ip in self.trusted_proxy_ips.split(",") if ip.strip()}

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()

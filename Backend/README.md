# Addis Fuel Tracker — FastAPI + Supabase PostgreSQL Backend

## 1. Install Dependencies
```bash
cd Backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt   # production: requirements.txt
```

## 2. Configure Database Credentials
```bash
cp .env.example .env
```
Set `DATABASE_URL` in `Backend/.env` using your Supabase **Direct connection** (port `5432`) or **Session Pooler** string when running Alembic migrations:
```text
DATABASE_URL=postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres
```
> Keep `.env` out of Git and never expose `DATABASE_URL` or `ADMIN_API_KEY` to the Next.js frontend.

## 3. Apply Alembic Migrations to Supabase
1. Preview the SQL without touching the database (optional):
   ```bash
   alembic upgrade head --sql
   ```
2. Apply the migration to your Supabase PostgreSQL database (enables `postgis` + `pgcrypto`, creates all 9 tables, enums, indexes, RLS policies, and seeds `Benzine` / `Nafta` in `fuel_types`):
   ```bash
   alembic upgrade head
   ```
3. Verify the migration status:
   ```bash
   alembic current
   ```

## 4. Run Model & Constraint Tests
```bash
pytest tests/test_models.py
```

## 5. Run FastAPI Server Locally
```bash
uvicorn app.main:app --reload --port 8000
```


## 6. Google OAuth Setup (Supabase + Frontend + FastAPI)
1. In **Supabase Dashboard → Authentication → Providers**:
   - **Disable** *Allow anonymous sign-ins*.
   - **Enable** *Google* and paste your Google OAuth Client ID & Client Secret.
2. In **Supabase Dashboard → Authentication → URL Configuration**:
   - Add `http://localhost:3000/auth/callback` (and your production Vercel URL `https://<your-app>.vercel.app/auth/callback`) to **Redirect URLs**.
3. Set environment variables:
   - **Backend (`Backend/.env`)**:
     - `DATABASE_URL` (Supabase Session Pooler `:5432`)
     - `SUPABASE_URL=https://<project-ref>.supabase.co`
     - `SUPABASE_JWT_SECRET=<your-jwt-secret>` (for HS256; asymmetric JWKS keys use `SUPABASE_URL/auth/v1/.well-known/jwks.json` automatically)
     - `CORS_ORIGINS=http://localhost:3000`
   - **Frontend (`.env`)**:
     - `NEXT_PUBLIC_SUPABASE_URL` (or `VITE_SUPABASE_URL`)
     - `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` (or `VITE_SUPABASE_PUBLISHABLE_KEY`)
     - `NEXT_PUBLIC_API_URL=http://localhost:8000` (or `VITE_API_URL`)


## Trust Score & Reputation System

- **Database migration**: `20261202_0005_trust_score_and_reputation_system.py` adds `trust_score_events` (10th custom table) and extends `profiles` (contribution counters, `last_trust_update_at`, `last_active_at`) and `fuel_reports` (`validation_status`, `queue_validation_status`, `evaluated_at`, `trust_score_at_submission`). Apply with:
  ```bash
  .venv/bin/alembic upgrade head
  ```
- **Configurable settings** (`app/config.py`):
  - `INITIAL_TRUST_SCORE=0.50`, `MIN_TRUST_FOR_REPORT=0.30`, `MIN_TRUST_FOR_STATION_SUBMIT=0.50`, `MIN_TRUST_FOR_STATION_CONFIRM=0.60`
  - `TRUST_REWARD_FUEL_CORROBORATED=0.05`, `TRUST_REWARD_QUEUE_CORROBORATED=0.05`, `TRUST_REWARD_STATION_VERIFIED=0.05`, `TRUST_REWARD_STATION_CONFIRM=0.05`
  - `TRUST_PENALTY_FALSE_REPORT=-0.05`, `TRUST_PENALTY_FAKE_STATION=-0.15`, `TRUST_PENALTY_DELIBERATE_MANIPULATION=-0.20`
  - `TRUST_DAILY_POSITIVE_CAP=0.05`, `CORROBORATION_WINDOW_MINUTES=15`, `CORROBORATION_MIN_OTHER_USERS=2`, `QUEUE_LENGTH_TOLERANCE=5`, `QUEUE_WAIT_MINUTES_TOLERANCE=10`
- **Historical report weight policy**:
  - Aggregated station status weights use `trust_score_at_submission * freshness_weight` so historical observations remain stable as user scores evolve.
  - Reports from banned accounts and invalidated reports (`is_valid = false`) are excluded from current station aggregation.
- **Scheduled report evaluation**:
  ```bash
  .venv/bin/python scripts/evaluate_pending_reports.py
  ```
- **Security & concurrency notes**:
  - `trust_score_events` has RLS enabled and all `anon`/`authenticated` grants revoked, so it is only reachable through the FastAPI backend (never the Supabase Data API).
  - "Confirm current status" reports (`fuel_reports.is_confirmation = true`) count as corroboration for other users' reports but never earn a reward themselves; they are stored as `inconclusive` immediately.
  - A new report is committed before reputation evaluation runs. Evaluation locks the `station_fuel` row, then rewarded profiles in ascending `user_id` order, so concurrent submissions cannot deadlock. If evaluation fails, the report is kept and `scripts/evaluate_pending_reports.py` retries it.


## Administration Dashboard & Audit Logs

- **Database migration**: `20261202_0006_add_audit_logs_table.py` adds `audit_logs` (11th custom table). Apply with:
  ```bash
  .venv/bin/alembic upgrade head
  ```
- **First Administrator Setup (Trusted DB Operation)**:
  1. Sign in once with Google OAuth in the frontend so your `profiles` row exists in Supabase.
  2. In the **Supabase SQL Editor**, promote your account using its UUID:
     ```sql
     UPDATE public.profiles SET role = 'admin', is_banned = false WHERE id = '<your-user-uuid>';
     ```
  3. For production, enable Supabase MFA (TOTP) for administrator accounts and set `ADMIN_REQUIRE_MFA=true` in `Backend/.env` so `/api/admin/*` requires `aal2` JWT claims.

### 11-Table Database Relationship Diagram

```mermaid
erDiagram
    profiles ||--o{ fuel_stations : "adds / verifies"
    profiles ||--o{ fuel_reports : "submits"
    profiles ||--o{ station_confirmations : "votes"
    profiles ||--o{ trust_score_events : "earns / loses"
    profiles ||--o{ audit_logs : "performs"
    profiles ||--o{ sync_logs : "triggers"
    profiles ||--o{ duplicate_candidates : "reviews"
    fuel_stations ||--o{ station_fuels : "supports"
    fuel_stations ||--o{ station_osm_links : "links"
    fuel_stations ||--o{ station_confirmations : "receives"
    fuel_stations ||--o{ duplicate_candidates : "matches"
    fuel_types ||--o{ station_fuels : "categorizes"
    station_fuels ||--o{ fuel_reports : "aggregates"
```


## Performance, Caching, Pooling & Security Hardening

- **Database migration**: `20261202_0007_performance_indexes_and_rls_hardening.py` adds `ix_fuel_reports_user_created_at` (serves every per-user report limit), drops the two single-column `fuel_reports` indexes it and `ix_fuel_reports_station_fuel_created_at` already cover, enables Row Level Security on every custom table and revokes Data API access to `audit_logs`.
- **Supabase Connection Pool Compatibility**:
  - **Session Pooler (port 5432)**: Works with default `DB_POOL_SIZE=5`, `DB_MAX_OVERFLOW=5`, `DB_POOL_RECYCLE_SECONDS=1800`.
  - **Transaction Pooler (port 6543 / PgBouncer)**: Set `DB_TRANSACTION_POOLER=true` (or use `:6543/` in `DATABASE_URL`) to automatically disable `psycopg3` prepared statements (`prepare_threshold=None`).
- **In-Memory Caching & Rate Limiting**:
  - `BoundedTTLCache` (`CACHE_MAX_ENTRIES=512`) caches fuel types (24h), public station lists/availability (45s), station details (60s), dashboard stats (30s), and DB monitoring (5m), with targeted invalidation on writes.
  - Note: In-memory `BoundedTTLCache` and `SlidingWindowRateLimiter` are per-worker-process; if scaling horizontally across multiple backend instances, keep TTLs short (`30–60s`) or add a shared store when approved.
  - Rate limits (per minute): public map/detail 600 and nearby 300 **per IP**; contributions 20 and admin calls 120 **per signed-in user**. Public per-IP limits are deliberately generous because Ethiopian mobile carriers put many drivers behind one shared IP, and those responses are cached. Exceeding a limit returns 429 with `Retry-After`. The daily business limits (10 reports, 60 s cooldown, 15 min per station and fuel, 2 stations, 1 vote per station) are still enforced transactionally in the database.
  - `X-Forwarded-For` is ignored unless the direct peer is listed in `TRUSTED_PROXY_IPS` (comma-separated). Set it to your host's proxy or load balancer address in production, or every driver will share the proxy's IP limit.
  - The limiter tracks at most `RATE_LIMIT_MAX_TRACKED_KEYS` (50,000) subjects and sweeps idle ones, so faked identities cannot grow memory.
- **Logging & errors**: Logs go to stdout under `addis_fuel.*` (auth failures, rate limiting, slow queries over 250 ms, sync and maintenance results). Unhandled errors return a generic 500, or 503 if the database is not configured; the last warnings and errors (message and exception type only) are shown in `GET /api/admin/db-monitoring` under `recent_errors`.
- **Admin API changes**: reasons are required for approve, ban, unban, deactivate (`?reason=`) and invalidate (`?reason_note=`). `PATCH /api/admin/stations/{id}` edits details, location (`lat` and `lng` together), fuel types (a fuel with reports cannot be removed) and `is_active` only; verification goes through `/approve` and `/reject`. Removed: `POST /api/admin/sync` (use `/sync/trigger`), `/sync-logs` (use `/sync/logs`), `/duplicates/{id}/merge` and `/dismiss` (use `/resolve`), and `POST /api/auth/login` and `/register` (the frontend signs in with Supabase directly).
- **Measured on the current Supabase database (135 stations, 2 Dec 2026)**:
  - Nearby search (5 km): uses `ix_fuel_stations_location_gist`, 90 ms execution in Postgres.
  - Station list page: sequential scan of 135 rows, 1 ms (the right plan at this size).
  - Daily report count for rate limiting: index scan, 1.3 ms.
  - End to end through the service layer: 370–660 ms, mostly network round trips to Supabase. Cached responses (45–60 s) skip the database entirely.
- **Health & Monitoring Endpoints**:
  - `GET /health`: Fast liveness probe (no DB query).
  - `GET /ready`: Readiness probe (`SELECT 1` DB check).
  - `GET /api/admin/db-monitoring`: Cached PostgreSQL table/index sizes, row counts, and connection statistics.
- **Remaining Production Checklist**:
  1. Remove the local test overrides `REPORT_MAX_DISTANCE_METERS=5000.0` and `CONFIRM_MAX_DISTANCE_METERS=5000.0` from `Backend/.env`.
  2. Set `ADMIN_REQUIRE_MFA=true` and enable Supabase TOTP MFA for administrator accounts.
  3. Apply pending migrations (`alembic upgrade head`) and set `DATABASE_URL` in GitHub Actions secrets for daily OSM sync + bounded maintenance (`scripts/run_maintenance.py`).

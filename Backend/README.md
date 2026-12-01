# Addis Fuel Tracker — FastAPI + Supabase PostgreSQL Backend

## 1. Install Dependencies
```bash
cd Backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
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

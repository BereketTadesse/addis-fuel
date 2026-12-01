-- Addis Fuel Tracker — Supabase PostgreSQL Schema (7 Tables)
-- Run this in Supabase SQL Editor to initialize the database.

create extension if not exists "pgcrypto";

-- 1. Users (anonymous drivers, rate limits, trust, admin/ban flags)
create table if not exists public.users (
  id uuid primary key default gen_random_uuid(),
  auth_uid text unique not null,
  trust_score double precision not null default 1.0,
  is_banned boolean not null default false,
  is_admin boolean not null default false,
  last_report_at timestamptz,
  reports_today integer not null default 0,
  report_day date,
  created_at timestamptz not null default now()
);

-- 2. Permanent Fuel Stations (OSM + Community)
create table if not exists public.stations (
  id uuid primary key default gen_random_uuid(),
  osm_id bigint,
  osm_type text check (osm_type in ('node', 'way')),
  source text not null check (source in ('osm', 'community')),
  name varchar(120) not null,
  amharic_name varchar(120),
  brand varchar(60) not null default 'Other',
  sub_city varchar(60),
  landmark varchar(120),
  lat double precision not null,
  lng double precision not null,
  supported_fuels text[] not null default array['benzine', 'nafta'],
  verification_status text not null default 'approved'
    check (verification_status in ('approved', 'pending', 'rejected', 'merged')),
  merged_into_id uuid references public.stations(id) on delete set null,
  added_by uuid references public.users(id) on delete set null,
  last_synced_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create unique index if not exists idx_stations_osm_unique
  on public.stations (osm_id, osm_type)
  where osm_id is not null;

create index if not exists idx_stations_status_coords
  on public.stations (verification_status, lat, lng);

-- 3. Community Confirmations for Pending Stations (3 distinct users required)
create table if not exists public.station_confirmations (
  id uuid primary key default gen_random_uuid(),
  station_id uuid not null references public.stations(id) on delete cascade,
  user_id uuid not null references public.users(id) on delete cascade,
  created_at timestamptz not null default now(),
  unique (station_id, user_id)
);

-- 4. Fuel Availability & Queue Reports (separate from static station data)
create table if not exists public.fuel_reports (
  id uuid primary key default gen_random_uuid(),
  station_id uuid not null references public.stations(id) on delete cascade,
  user_id uuid references public.users(id) on delete set null,
  fuel_type text not null check (fuel_type in ('benzine', 'nafta')),
  is_available boolean not null,
  queue_level text not null check (queue_level in ('none', 'short', 'medium', 'long')),
  estimated_vehicles integer check (estimated_vehicles is null or estimated_vehicles >= 0),
  estimated_wait_minutes integer check (estimated_wait_minutes is null or estimated_wait_minutes >= 0),
  created_at timestamptz not null default now(),
  expires_at timestamptz not null default (now() + interval '48 hours')
);

create index if not exists idx_fuel_reports_lookup
  on public.fuel_reports (station_id, fuel_type, created_at desc);

-- 5. Potential Duplicate Stations (<50m radius flagged during OSM sync)
create table if not exists public.duplicate_candidates (
  id uuid primary key default gen_random_uuid(),
  existing_station_id uuid not null references public.stations(id) on delete cascade,
  osm_id bigint not null,
  osm_type text not null check (osm_type in ('node', 'way')),
  osm_name varchar(120) not null,
  osm_brand varchar(60) not null default 'Other',
  osm_lat double precision not null,
  osm_lng double precision not null,
  distance_meters double precision not null,
  status text not null default 'pending'
    check (status in ('pending', 'merged', 'kept_separate', 'dismissed')),
  reviewed_by uuid references public.users(id) on delete set null,
  reviewed_at timestamptz,
  created_at timestamptz not null default now(),
  unique (existing_station_id, osm_id, osm_type)
);

-- 6. OpenStreetMap Synchronization Logs
create table if not exists public.sync_logs (
  id uuid primary key default gen_random_uuid(),
  trigger_type text not null check (trigger_type in ('cron', 'manual')),
  status text not null check (status in ('running', 'success', 'failed')),
  fetched_count integer not null default 0,
  imported_count integer not null default 0,
  updated_count integer not null default 0,
  duplicate_count integer not null default 0,
  error_message text,
  started_at timestamptz not null default now(),
  finished_at timestamptz
);

-- 7. Station Disputes (for "Report incorrect / doesn't exist")
create table if not exists public.station_disputes (
  id uuid primary key default gen_random_uuid(),
  station_id uuid not null references public.stations(id) on delete cascade,
  user_id uuid references public.users(id) on delete set null,
  reason text not null default 'does_not_exist',
  status text not null default 'open' check (status in ('open', 'resolved', 'dismissed')),
  created_at timestamptz not null default now()
);


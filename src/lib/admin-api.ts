import { apiFetch } from "@/lib/api";

export interface DashboardOverview {
  days: number;
  stations: {
    total: number;
    verified: number;
    pending: number;
    rejected_or_inactive: number;
    fresh_fuel: number;
    outdated: number;
  };
  users: {
    total: number;
    active_contributors: number;
    restricted_or_banned: number;
  };
  reports: {
    today: number;
    in_range: number;
    daily_series: Array<{ date: string; count: number }>;
  };
  pending_duplicates: number;
  latest_sync: {
    id: string;
    trigger_type: string;
    status: string;
    started_at: string;
    finished_at: string | null;
    total_fetched: number;
    total_inserted: number;
    total_updated: number;
    duplicates_found: number;
    error_message: string | null;
  } | null;
}

export interface AdminStationRow {
  id: string;
  name: string | null;
  brand: string | null;
  address: string | null;
  lat: number;
  lng: number;
  source: string;
  verification_status: string;
  verification_method: string | null;
  is_active: boolean;
  created_at: string;
}

export interface AdminPendingStationRow {
  id: string;
  name: string | null;
  brand: string | null;
  address: string | null;
  lat: number;
  lng: number;
  verification_status: string;
  created_at: string;
  contributor: { id: string; display_name: string | null; trust_score: number } | null;
  confirmations: Array<{
    id: string;
    user_id: string;
    user_name: string | null;
    decision: string;
    distance_meters: number;
    gps_accuracy_meters: number | null;
    eligible: boolean;
  }>;
  nearby_matches: Array<{ id: string; name: string | null; distance_meters: number }>;
  osm_links: Array<{ osm_type: string; osm_id: number }>;
}

export interface AdminUserRow {
  id: string;
  display_name: string | null;
  phone_number: string | null;
  role: string;
  trust_score: number;
  reputation_level: string;
  is_banned: boolean;
  total_reports: number;
  validated_reports: number;
  invalidated_reports: number;
  verified_stations_added: number;
  successful_confirmations: number;
  created_at: string;
}

export interface AdminReportRow {
  id: string;
  user_id: string;
  user_display_name: string | null;
  user_trust_score: number | null;
  station_id: string;
  station_name: string | null;
  fuel_code: string;
  availability: string | null;
  queue_status: string | null;
  validation_status: string;
  is_valid: boolean;
  created_at: string;
}

export interface DuplicateCandidateRow {
  id: string;
  status: string;
  distance_meters: number | null;
  similarity_score: number | null;
  existing_station: {
    id: string;
    name: string | null;
    brand: string | null;
    source: string;
    verification_status: string;
    lat: number;
    lng: number;
  };
  candidate: {
    candidate_station_id: string | null;
    osm_id: number | null;
    osm_type: string | null;
    name: string | null;
    brand: string | null;
    source: string;
    lat: number;
    lng: number;
  };
  created_at: string;
}

export interface SyncLogRow {
  id: string;
  trigger_type: string;
  status: string;
  started_at: string;
  finished_at: string | null;
  total_fetched: number;
  total_inserted: number;
  total_updated: number;
  total_skipped: number;
  duplicates_found: number;
  error_message: string | null;
}

export interface AuditLogRow {
  id: string;
  admin_id: string | null;
  admin_name: string;
  action: string;
  entity_type: string;
  entity_id: string | null;
  previous_values: Record<string, unknown> | null;
  new_values: Record<string, unknown> | null;
  reason: string | null;
  created_at: string;
}

export interface ReputationOverview {
  suspicious_activity: Array<{
    user_a_id: string;
    user_a_name: string | null;
    user_b_id: string;
    user_b_name: string | null;
    shared_station_fuels: number;
    co_reports: number;
    flag_reason: string;
  }>;
  recent_events: Array<{
    id: string;
    user_id: string;
    previous_score: number;
    new_score: number;
    score_change: number;
    reason: string;
    reversal_of_event_id: string | null;
    created_at: string;
  }>;
}

export interface AdminStationDetail extends AdminStationRow {
  verification_method: string | null;
  added_by: { id: string; display_name: string | null; trust_score: number } | null;
  fuels: Array<{
    station_fuel_id: string;
    fuel_code: string;
    fuel_name: string;
    availability: string;
    queue_status: string;
    queue_length: number | null;
    waiting_minutes: number | null;
    confidence_score: number | null;
    has_conflicting_reports: boolean;
    last_reported_at: string | null;
    queue_updated_at: string | null;
  }>;
  osm_links: Array<{ id: string; osm_type: string; osm_id: number; last_synced_at: string }>;
  confirmations: Array<{
    id: string;
    user_id: string;
    user_name: string | null;
    user_trust_score: number | null;
    decision: string;
    distance_meters: number;
    gps_accuracy_meters: number | null;
    created_at: string;
  }>;
  recent_reports: Array<{
    id: string;
    user_id: string;
    user_name: string | null;
    availability: string | null;
    queue_status: string | null;
    validation_status: string;
    is_valid: boolean;
    created_at: string;
  }>;
}

export interface AdminUserDetail {
  profile: AdminUserRow & {
    reputation_level: string;
    privileges: Array<{ operation: string; label: string; min_trust_score: number; allowed: boolean }>;
  };
  trust_history: Array<{
    id: string;
    previous_score: number;
    new_score: number;
    score_change: number;
    reason: string;
    created_at: string;
  }>;
  recent_reports: Array<{
    id: string;
    station_name: string | null;
    availability: string | null;
    queue_status: string | null;
    validation_status: string;
    is_valid: boolean;
    created_at: string;
  }>;
  submitted_stations: Array<{
    id: string;
    name: string | null;
    verification_status: string;
    created_at: string;
  }>;
  station_confirmations: Array<{
    id: string;
    station_id: string;
    decision: string;
    distance_meters: number;
    created_at: string;
  }>;
}

export interface DbMonitoringInfo {
  measured_at: string;
  database_size_mb: number;
  active_connections: number | null;
  row_counts: Record<string, number>;
  note: string;
}

export const adminApi = {
  dashboard: (days = 7) =>
    apiFetch<DashboardOverview>(`/api/admin/dashboard?days=${days}`, { requireAuth: true }),
  dbMonitoring: () =>
    apiFetch<DbMonitoringInfo>("/api/admin/db-monitoring", { requireAuth: true }),
  stations: (params: URLSearchParams) =>
    apiFetch<{ items: AdminStationRow[]; total: number }>(`/api/admin/stations?${params}`, {
      requireAuth: true,
    }),
  verifiedStations: (limit = 15, offset = 0) =>
    apiFetch<{ items: AdminStationRow[]; total: number }>(
      `/api/admin/stations/verified?limit=${limit}&offset=${offset}`,
      { requireAuth: true }
    ),
  inactiveStations: (limit = 15, offset = 0) =>
    apiFetch<{ items: AdminStationRow[]; total: number }>(
      `/api/admin/stations/inactive?limit=${limit}&offset=${offset}`,
      { requireAuth: true }
    ),
  freshFuelStations: (limit = 15, offset = 0) =>
    apiFetch<{ items: AdminStationRow[]; total: number }>(
      `/api/admin/stations/fresh-fuel?limit=${limit}&offset=${offset}`,
      { requireAuth: true }
    ),
  outdatedStations: (limit = 15, offset = 0) =>
    apiFetch<{ items: AdminStationRow[]; total: number }>(
      `/api/admin/stations/outdated?limit=${limit}&offset=${offset}`,
      { requireAuth: true }
    ),
  stationDetail: (id: string) =>
    apiFetch<AdminStationDetail>(`/api/admin/stations/${id}`, { requireAuth: true }),
  pendingStations: (limit = 20, offset = 0) =>
    apiFetch<{ items: AdminPendingStationRow[]; total: number }>(
      `/api/admin/stations/pending?limit=${limit}&offset=${offset}`,
      { requireAuth: true }
    ),
  approveStation: (id: string, reason: string) =>
    apiFetch(`/api/admin/stations/${id}/approve`, {
      method: "POST",
      requireAuth: true,
      body: JSON.stringify({ reason }),
    }),
  rejectStation: (id: string, reason: string, is_fake = false) =>
    apiFetch(`/api/admin/stations/${id}/reject`, {
      method: "POST",
      requireAuth: true,
      body: JSON.stringify({ reason, is_fake }),
    }),
  editStation: (id: string, body: Record<string, unknown>) =>
    apiFetch(`/api/admin/stations/${id}`, {
      method: "PATCH",
      requireAuth: true,
      body: JSON.stringify(body),
    }),
  users: (params: URLSearchParams) =>
    apiFetch<{ items: AdminUserRow[]; total: number }>(`/api/admin/users?${params}`, {
      requireAuth: true,
    }),
  activeContributors: (limit = 15, offset = 0) =>
    apiFetch<{ items: AdminUserRow[]; total: number }>(
      `/api/admin/users/active-contributors?limit=${limit}&offset=${offset}`,
      { requireAuth: true }
    ),
  restrictedUsers: (limit = 15, offset = 0) =>
    apiFetch<{ items: AdminUserRow[]; total: number }>(
      `/api/admin/users/restricted?limit=${limit}&offset=${offset}`,
      { requireAuth: true }
    ),
  userDetail: (id: string) =>
    apiFetch<AdminUserDetail>(`/api/admin/users/${id}`, { requireAuth: true }),
  banUser: (id: string, ban: boolean, reason: string) =>
    apiFetch(`/api/admin/users/${id}/${ban ? "ban" : "unban"}`, {
      method: "POST",
      requireAuth: true,
      body: JSON.stringify({ reason }),
    }),
  reports: (params: URLSearchParams) =>
    apiFetch<{ items: AdminReportRow[]; total: number }>(`/api/admin/reports?${params}`, {
      requireAuth: true,
    }),
  reportsToday: (limit = 20, offset = 0) =>
    apiFetch<{ items: AdminReportRow[]; total: number }>(
      `/api/admin/reports/today?limit=${limit}&offset=${offset}`,
      { requireAuth: true }
    ),
  invalidateReport: (id: string, reason_note: string, apply_penalty: boolean) =>
    apiFetch(
      `/api/admin/reports/${id}/invalidate?apply_penalty=${apply_penalty}&reason_note=${encodeURIComponent(reason_note)}`,
      { method: "POST", requireAuth: true }
    ),
  reputation: () => apiFetch<ReputationOverview>("/api/admin/reputation", { requireAuth: true }),
  adjustTrust: (userId: string, score_delta: number, reason: string, note: string) =>
    apiFetch(`/api/admin/users/${userId}/trust-adjustment`, {
      method: "POST",
      requireAuth: true,
      body: JSON.stringify({ score_delta, reason, note }),
    }),
  reverseTrustEvent: (eventId: string, note: string) =>
    apiFetch(`/api/admin/trust-events/${eventId}/reverse`, {
      method: "POST",
      requireAuth: true,
      body: JSON.stringify({ note }),
    }),
  duplicates: () =>
    apiFetch<DuplicateCandidateRow[]>("/api/admin/duplicates?status=pending&limit=50", {
      requireAuth: true,
    }),
  resolveDuplicate: (id: string, action: "merge" | "dismiss" | "approve_separate", reason: string) =>
    apiFetch(`/api/admin/duplicates/${id}/resolve`, {
      method: "POST",
      requireAuth: true,
      body: JSON.stringify({ action, reason }),
    }),
  syncLogs: () =>
    apiFetch<SyncLogRow[]>("/api/admin/sync/logs?limit=25", { requireAuth: true }),
  triggerSync: () =>
    apiFetch<{ status: string; message: string }>("/api/admin/sync/trigger", {
      method: "POST",
      requireAuth: true,
    }),
  auditLogs: (params: URLSearchParams) =>
    apiFetch<{ items: AuditLogRow[]; total: number }>(`/api/admin/audit-logs?${params}`, {
      requireAuth: true,
    }),
};


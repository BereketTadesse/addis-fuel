"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useFuel } from "@/components/FuelProvider";
import {
  adminApi,
  type AdminPendingStationRow,
  type AdminReportRow,
  type AdminStationDetail,
  type AdminStationRow,
  type AdminUserDetail,
  type AdminUserRow,
  type AuditLogRow,
  type DashboardOverview,
  type DbMonitoringInfo,
  type DuplicateCandidateRow,
  type ReputationOverview,
  type SyncLogRow,
} from "@/lib/admin-api";
import { formatRelativeAge } from "@/lib/status";

type AdminTab =
  | "overview"
  | "stations"
  | "pending"
  | "users"
  | "reports"
  | "reputation"
  | "duplicates"
  | "sync"
  | "audit";

const TABS: Array<{ id: AdminTab; label: string }> = [
  { id: "overview", label: "Overview" },
  { id: "stations", label: "Stations" },
  { id: "pending", label: "Pending Verification" },
  { id: "users", label: "Users" },
  { id: "reports", label: "Fuel Reports" },
  { id: "reputation", label: "Reputation" },
  { id: "duplicates", label: "Duplicates" },
  { id: "sync", label: "OSM Sync" },
  { id: "audit", label: "Audit Logs" },
];

type Notice = { kind: "ok" | "error"; text: string };

export default function AdminDashboardPage() {
  const { refreshLive } = useFuel();
  const [tab, setTab] = useState<AdminTab>("overview");
  const [notice, setNotice] = useState<Notice | null>(null);
  const [busy, setBusy] = useState(false);

  // Overview
  const [days, setDays] = useState(7);
  const [overview, setOverview] = useState<DashboardOverview | null>(null);
  const [dbInfo, setDbInfo] = useState<DbMonitoringInfo | null>(null);

  // Stations
  const [stationPreset, setStationPreset] = useState<
    "all" | "verified" | "inactive" | "fresh_fuel" | "outdated"
  >("all");
  const [stSearch, setStSearch] = useState("");
  const [stStatusFilter, setStStatusFilter] = useState("");
  const [stPage, setStPage] = useState(0);
  const [stations, setStations] = useState<AdminStationRow[]>([]);
  const [stationsTotal, setStationsTotal] = useState(0);
  const [stationDetail, setStationDetail] = useState<AdminStationDetail | null>(null);
  const [previewStation, setPreviewStation] = useState<{ name: string; lat: number; lng: number } | null>(null);

  // Pending Verification
  const [pendingList, setPendingList] = useState<AdminPendingStationRow[]>([]);

  // Users
  const [userPreset, setUserPreset] = useState<"all" | "active_contributors" | "restricted">("all");
  const [userSearch, setUserSearch] = useState("");
  const [userPage, setUserPage] = useState(0);
  const [users, setUsers] = useState<AdminUserRow[]>([]);
  const [usersTotal, setUsersTotal] = useState(0);
  const [userDetail, setUserDetail] = useState<AdminUserDetail | null>(null);

  // Reports
  const [reportPreset, setReportPreset] = useState<"all" | "today">("all");
  const [repFuel, setRepFuel] = useState("");
  const [repPage, setRepPage] = useState(0);
  const [reports, setReports] = useState<AdminReportRow[]>([]);
  const [reportsTotal, setReportsTotal] = useState(0);

  // Reputation
  const [repOverview, setRepOverview] = useState<ReputationOverview | null>(null);

  // Duplicates
  const [duplicates, setDuplicates] = useState<DuplicateCandidateRow[]>([]);

  // Sync
  const [syncLogs, setSyncLogs] = useState<SyncLogRow[]>([]);

  // Audit logs
  const [auditAction, setAuditAction] = useState("");
  const [auditPage, setAuditPage] = useState(0);
  const [auditLogs, setAuditLogs] = useState<AuditLogRow[]>([]);
  const [auditTotal, setAuditTotal] = useState(0);

  const loadTab = useCallback(async () => {
    setBusy(true);
    try {
      if (tab === "overview") {
        const [ov, dbMon] = await Promise.all([
          adminApi.dashboard(days),
          adminApi.dbMonitoring().catch(() => null),
        ]);
        setOverview(ov);
        setDbInfo(dbMon);
      } else if (tab === "stations") {
        let res: { items: AdminStationRow[]; total: number };
        if (stationPreset === "verified") {
          res = await adminApi.verifiedStations(15, stPage * 15);
        } else if (stationPreset === "inactive") {
          res = await adminApi.inactiveStations(15, stPage * 15);
        } else if (stationPreset === "fresh_fuel") {
          res = await adminApi.freshFuelStations(15, stPage * 15);
        } else if (stationPreset === "outdated") {
          res = await adminApi.outdatedStations(15, stPage * 15);
        } else {
          const p = new URLSearchParams({ limit: "15", offset: String(stPage * 15) });
          if (stSearch.trim()) p.set("search", stSearch.trim());
          if (stStatusFilter) p.set("verification_status", stStatusFilter);
          res = await adminApi.stations(p);
        }
        setStations(res.items);
        setStationsTotal(res.total);
      } else if (tab === "pending") {
        const res = await adminApi.pendingStations(30, 0);
        setPendingList(res.items);
      } else if (tab === "users") {
        let res: { items: AdminUserRow[]; total: number };
        if (userPreset === "active_contributors") {
          res = await adminApi.activeContributors(15, userPage * 15);
        } else if (userPreset === "restricted") {
          res = await adminApi.restrictedUsers(15, userPage * 15);
        } else {
          const p = new URLSearchParams({ limit: "15", offset: String(userPage * 15) });
          if (userSearch.trim()) p.set("search", userSearch.trim());
          res = await adminApi.users(p);
        }
        setUsers(res.items);
        setUsersTotal(res.total);
      } else if (tab === "reports") {
        let res: { items: AdminReportRow[]; total: number };
        if (reportPreset === "today") {
          res = await adminApi.reportsToday(20, repPage * 20);
        } else {
          const p = new URLSearchParams({ limit: "20", offset: String(repPage * 20) });
          if (repFuel) p.set("fuel_code", repFuel);
          res = await adminApi.reports(p);
        }
        setReports(res.items);
        setReportsTotal(res.total);
      } else if (tab === "reputation") {
        setRepOverview(await adminApi.reputation());
      } else if (tab === "duplicates") {
        setDuplicates(await adminApi.duplicates());
      } else if (tab === "sync") {
        setSyncLogs(await adminApi.syncLogs());
      } else if (tab === "audit") {
        const p = new URLSearchParams({ limit: "20", offset: String(auditPage * 20) });
        if (auditAction.trim()) p.set("action", auditAction.trim());
        const res = await adminApi.auditLogs(p);
        setAuditLogs(res.items);
        setAuditTotal(res.total);
      }
    } catch (err) {
      setNotice({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to load admin data.",
      });
    } finally {
      setBusy(false);
    }
  }, [tab, days, stationPreset, stPage, stSearch, stStatusFilter, userPreset, userPage, userSearch, reportPreset, repPage, repFuel, auditPage, auditAction]);

  useEffect(() => {
    loadTab();
  }, [loadTab]);

  const askReason = (promptLabel: string): string | null => {
    const val = window.prompt(promptLabel);
    if (!val || val.trim().length < 3) {
      setNotice({ kind: "error", text: "An administrative reason (min 3 chars) is required." });
      return null;
    }
    return val.trim();
  };

  const runAction = async (fn: () => Promise<void>, successText: string) => {
    setBusy(true);
    setNotice(null);
    try {
      await fn();
      setNotice({ kind: "ok", text: successText });
      await Promise.all([loadTab(), refreshLive()]);
    } catch (err) {
      setNotice({ kind: "error", text: err instanceof Error ? err.message : "Action failed." });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="bg-white border border-[#CBD5E1] rounded-xl p-4">
        <h1 className="text-[20px] font-bold text-[#00173B]">Administration Dashboard</h1>
        <p className="text-[12px] text-[#44474F] mt-0.5">
          Manage stations, community verification, drivers, reports, reputation, OSM sync, and audit logs.
        </p>
        <div className="mt-3 flex flex-wrap gap-1.5">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => {
                setTab(t.id);
                setNotice(null);
              }}
              className={`px-3 py-1.5 rounded-lg text-[12px] font-bold border transition-colors ${
                tab === t.id
                  ? "bg-[#00173B] text-white border-[#00173B]"
                  : "bg-[#F2F3FF] text-[#00173B] border-[#CBD5E1] hover:bg-[#E2E7FF]"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
        {notice && (
          <div
            role="status"
            className={`mt-3 p-2.5 rounded-lg text-[12px] font-bold ${
              notice.kind === "ok" ? "bg-[#92F5A4] text-[#00210A]" : "bg-[#FFDAD6] text-[#93000A]"
            }`}
          >
            {notice.text}
          </div>
        )}
      </div>

      {previewStation && (
        <div className="bg-white border border-[#CBD5E1] rounded-xl p-3 flex flex-col gap-2">
          <div className="flex items-center justify-between text-[13px] font-bold text-[#00173B]">
            <span>
              Map Preview: {previewStation.name} ({previewStation.lat.toFixed(5)},{" "}
              {previewStation.lng.toFixed(5)})
            </span>
            <button
              type="button"
              onClick={() => setPreviewStation(null)}
              className="px-2 py-1 rounded bg-[#EAEDFF] text-[11px]"
            >
              Close Map
            </button>
          </div>
          <iframe
            title="Station Map Preview"
            className="w-full h-56 rounded-lg border border-[#CBD5E1]"
            src={`https://www.openstreetmap.org/export/embed.html?bbox=${previewStation.lng - 0.005}%2C${previewStation.lat - 0.005}%2C${previewStation.lng + 0.005}%2C${previewStation.lat + 0.005}&layer=mapnik&marker=${previewStation.lat}%2C${previewStation.lng}`}
          />
        </div>
      )}

      {tab === "overview" && overview && (
        <div className="flex flex-col gap-3">
          <div className="flex items-center justify-between">
            <h2 className="text-[16px] font-bold text-[#131B2E]">System Overview</h2>
            <select
              value={days}
              onChange={(e) => setDays(Number(e.target.value))}
              className="px-2.5 py-1.5 rounded-lg border border-[#CBD5E1] bg-white text-[12px] font-bold"
            >
              <option value={7}>Last 7 days</option>
              <option value={14}>Last 14 days</option>
              <option value={30}>Last 30 days</option>
            </select>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {[
              {
                label: "Total Stations",
                val: overview.stations.total,
                onClick: () => {
                  setStationPreset("all");
                  setStStatusFilter("");
                  setStPage(0);
                  setTab("stations");
                },
              },
              {
                label: "Verified Stations",
                val: overview.stations.verified,
                onClick: () => {
                  setStationPreset("verified");
                  setStPage(0);
                  setTab("stations");
                },
              },
              {
                label: "Pending Review",
                val: overview.stations.pending,
                onClick: () => setTab("pending"),
              },
              {
                label: "Inactive / Rejected",
                val: overview.stations.rejected_or_inactive,
                onClick: () => {
                  setStationPreset("inactive");
                  setStPage(0);
                  setTab("stations");
                },
              },
              {
                label: "Fresh Fuel Info",
                val: overview.stations.fresh_fuel,
                onClick: () => {
                  setStationPreset("fresh_fuel");
                  setStPage(0);
                  setTab("stations");
                },
              },
              {
                label: "Outdated Info",
                val: overview.stations.outdated,
                onClick: () => {
                  setStationPreset("outdated");
                  setStPage(0);
                  setTab("stations");
                },
              },
              {
                label: "Registered Users",
                val: overview.users.total,
                onClick: () => {
                  setUserPreset("all");
                  setUserPage(0);
                  setTab("users");
                },
              },
              {
                label: "Active Contributors",
                val: overview.users.active_contributors,
                onClick: () => {
                  setUserPreset("active_contributors");
                  setUserPage(0);
                  setTab("users");
                },
              },
              {
                label: "Restricted / Banned",
                val: overview.users.restricted_or_banned,
                onClick: () => {
                  setUserPreset("restricted");
                  setUserPage(0);
                  setTab("users");
                },
              },
              {
                label: "Reports Today",
                val: overview.reports.today,
                onClick: () => {
                  setReportPreset("today");
                  setRepPage(0);
                  setTab("reports");
                },
              },
              {
                label: `Reports (${overview.days}d)`,
                val: overview.reports.in_range,
                onClick: () => {
                  setReportPreset("all");
                  setRepFuel("");
                  setRepPage(0);
                  setTab("reports");
                },
              },
              {
                label: "Pending Duplicates",
                val: overview.pending_duplicates,
                onClick: () => setTab("duplicates"),
              },
            ].map((card) => (
              <button
                key={card.label}
                type="button"
                onClick={card.onClick}
                className="bg-white border border-[#CBD5E1] hover:border-[#00173B] hover:bg-[#F2F3FF] rounded-xl p-3 text-left transition-colors cursor-pointer"
              >
                <div className="text-[22px] font-extrabold text-[#00173B] tabular-nums">
                  {card.val}
                </div>
                <div className="text-[11px] font-semibold text-[#44474F] flex items-center justify-between">
                  <span>{card.label}</span>
                  <span className="text-[#0F2C59]">→</span>
                </div>
              </button>
            ))}
          </div>
          {overview.latest_sync && (
            <button
              type="button"
              onClick={() => setTab("sync")}
              className="bg-white border border-[#CBD5E1] hover:border-[#00173B] rounded-xl p-3 text-[12px] text-left flex items-center justify-between cursor-pointer"
            >
              <span>
                <strong>Latest OSM Sync:</strong> {overview.latest_sync.trigger_type.toUpperCase()} ·{" "}
                {overview.latest_sync.status} · Fetched {overview.latest_sync.total_fetched} ·{" "}
                {formatRelativeAge(overview.latest_sync.started_at)}
              </span>
              <span className="font-bold text-[#0F2C59]">View Logs →</span>
            </button>
          )}
          {dbInfo && (
            <div className="bg-white border border-[#CBD5E1] rounded-xl p-3 text-[12px] flex flex-col gap-1">
              <div className="font-bold text-[#00173B]">
                Database Storage: {dbInfo.database_size_mb} MB · Active Connections:{" "}
                {dbInfo.active_connections ?? "n/a"}
              </div>
              <div className="text-[#44474F]">
                Stations {dbInfo.row_counts.fuel_stations ?? 0} · Reports{" "}
                {dbInfo.row_counts.fuel_reports ?? 0} · Trust Events{" "}
                {dbInfo.row_counts.trust_score_events ?? 0} · Audit Logs{" "}
                {dbInfo.row_counts.audit_logs ?? 0}
              </div>
            </div>
          )}
        </div>
      )}

      {tab === "stations" && (
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap gap-2">
            <input
              type="text"
              placeholder="Search station name or brand..."
              value={stSearch}
              onChange={(e) => {
                setStPage(0);
                setStSearch(e.target.value);
              }}
              className="flex-1 min-w-[200px] px-3 py-2 rounded-lg border border-[#CBD5E1] bg-white text-[13px]"
            />
            <select
              value={stStatusFilter}
              onChange={(e) => {
                setStPage(0);
                setStStatusFilter(e.target.value);
              }}
              className="px-3 py-2 rounded-lg border border-[#CBD5E1] bg-white text-[13px]"
            >
              <option value="">All statuses</option>
              <option value="verified">Verified</option>
              <option value="pending">Pending</option>
              <option value="under_review">Under Review</option>
              <option value="rejected">Rejected</option>
            </select>
          </div>
          {stations.map((st) => (
            <div
              key={st.id}
              className="bg-white border border-[#CBD5E1] rounded-xl p-3 flex flex-wrap items-center justify-between gap-2 text-[12px]"
            >
              <div>
                <button
                  type="button"
                  onClick={() =>
                    adminApi
                      .stationDetail(st.id)
                      .then(setStationDetail)
                      .catch((err) =>
                        setNotice({ kind: "error", text: err instanceof Error ? err.message : "Failed to load station details." })
                      )
                  }
                  className="font-bold text-[14px] text-[#00173B] hover:underline text-left"
                >
                  {st.name ?? "Unnamed"} {st.brand ? `(${st.brand})` : ""}
                </button>
                <div className="text-[#44474F]">
                  {st.source} · {st.verification_status} · {st.is_active ? "Active" : "Inactive"} ·{" "}
                  {st.lat.toFixed(5)}, {st.lng.toFixed(5)}
                </div>
              </div>
              <div className="flex flex-wrap gap-1.5">
                <button
                  type="button"
                  onClick={() =>
                    adminApi
                      .stationDetail(st.id)
                      .then(setStationDetail)
                      .catch((err) =>
                        setNotice({ kind: "error", text: err instanceof Error ? err.message : "Failed to load station details." })
                      )
                  }
                  className="px-2.5 py-1.5 rounded-lg bg-[#00173B] text-white font-bold"
                >
                  Details
                </button>
                <button
                  type="button"
                  onClick={() => setPreviewStation({ name: st.name ?? "Station", lat: st.lat, lng: st.lng })}
                  className="px-2.5 py-1.5 rounded-lg bg-[#E2E7FF] text-[#00173B] font-bold"
                >
                  Map
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    const r = askReason(`${st.is_active ? "Deactivate" : "Reactivate"} "${st.name}" — enter reason:`);
                    if (!r) return;
                    runAction(
                      () => adminApi.editStation(st.id, { is_active: !st.is_active, reason: r }).then(() => {}),
                      `${st.is_active ? "Deactivated" : "Reactivated"} station.`
                    );
                  }}
                  className="px-2.5 py-1.5 rounded-lg bg-[#FFDAD6] text-[#93000A] font-bold"
                >
                  {st.is_active ? "Deactivate" : "Reactivate"}
                </button>
              </div>
            </div>
          ))}
          <div className="flex justify-between text-[12px]">
            <span>Total: {stationsTotal}</span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={stPage === 0}
                onClick={() => setStPage((p) => p - 1)}
                className="px-3 py-1 rounded border border-[#CBD5E1] disabled:opacity-40"
              >
                Prev
              </button>
              <button
                type="button"
                disabled={(stPage + 1) * 15 >= stationsTotal}
                onClick={() => setStPage((p) => p + 1)}
                className="px-3 py-1 rounded border border-[#CBD5E1] disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
          {stationDetail && (
            <div className="bg-white border-2 border-[#00173B] rounded-xl p-4 flex flex-col gap-2 text-[12px]">
              <div className="flex items-center justify-between">
                <h3 className="text-[15px] font-bold text-[#00173B]">
                  Station Details: {stationDetail.name ?? "Unnamed"}
                </h3>
                <button
                  type="button"
                  onClick={() => setStationDetail(null)}
                  className="px-2 py-1 rounded bg-[#EAEDFF] font-bold"
                >
                  Close
                </button>
              </div>
              <div className="text-[#44474F]">
                ID: <code>{stationDetail.id}</code> · Method: {stationDetail.verification_method ?? "n/a"} ·
                OSM links: {stationDetail.osm_links.length} · Confirmations: {stationDetail.confirmations.length}
              </div>
              <div className="font-bold text-[#00173B] mt-1">Fuel &amp; Queue Status</div>
              {stationDetail.fuels.length === 0 ? (
                <p className="text-[#44474F]">No fuel types recorded yet.</p>
              ) : (
                stationDetail.fuels.map((f) => (
                  <div key={f.station_fuel_id} className="bg-[#F2F3FF] rounded-lg p-2">
                    <strong>{f.fuel_name} ({f.fuel_code}):</strong> {f.availability} · Queue:{" "}
                    {f.queue_status}
                    {f.last_reported_at ? ` · Updated ${formatRelativeAge(f.last_reported_at)}` : ""}
                  </div>
                ))
              )}
              <div className="font-bold text-[#00173B] mt-1">
                Recent Reports ({stationDetail.recent_reports.length})
              </div>
              {stationDetail.recent_reports.map((r) => (
                <div key={r.id} className="border-b border-[#E2E8F0] py-1">
                  {r.availability ?? "—"} / {r.queue_status ?? "—"} · {r.validation_status} · by{" "}
                  {r.user_name ?? r.user_id.slice(0, 8)} · {formatRelativeAge(r.created_at)}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {tab === "pending" && (
        <div className="flex flex-col gap-3">
          {pendingList.length === 0 && (
            <p className="text-[13px] text-[#44474F]">No pending or disputed stations.</p>
          )}
          {pendingList.map((p) => (
            <div
              key={p.id}
              className="bg-white border border-[#CBD5E1] rounded-xl p-3 flex flex-col gap-2 text-[12px]"
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="font-bold text-[14px] text-[#00173B]">
                    {p.name ?? "Unnamed"} ({p.verification_status})
                  </div>
                  <div className="text-[#44474F]">
                    By {p.contributor?.display_name ?? "Unknown"} (trust{" "}
                    {p.contributor ? p.contributor.trust_score.toFixed(2) : "n/a"}) ·{" "}
                    {formatRelativeAge(p.created_at)} · {p.confirmations.length} confirmations
                  </div>
                  {p.nearby_matches.length > 0 && (
                    <div className="text-[#93000A] font-semibold mt-0.5">
                      Nearby matches: {p.nearby_matches.map((m) => `${m.name} (${m.distance_meters}m)`).join(", ")}
                    </div>
                  )}
                </div>
                <div className="flex gap-1.5 shrink-0">
                  <button
                    type="button"
                    onClick={() => setPreviewStation({ name: p.name ?? "Pending", lat: p.lat, lng: p.lng })}
                    className="px-2.5 py-1.5 rounded-lg bg-[#E2E7FF] text-[#00173B] font-bold"
                  >
                    Map
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      const r = askReason(`Approve "${p.name}" — enter reason:`);
                      if (r) runAction(() => adminApi.approveStation(p.id, r).then(() => {}), "Station approved.");
                    }}
                    className="px-2.5 py-1.5 rounded-lg bg-[#00173B] text-white font-bold"
                  >
                    Approve
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      const r = askReason(`Reject "${p.name}" — enter reason:`);
                      if (r) {
                        const isFake = window.confirm("Mark as deliberately fake (-0.15 trust penalty)?");
                        runAction(
                          () => adminApi.rejectStation(p.id, r, isFake).then(() => {}),
                          "Station rejected."
                        );
                      }
                    }}
                    className="px-2.5 py-1.5 rounded-lg bg-[#FFDAD6] text-[#93000A] font-bold"
                  >
                    Reject
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {tab === "users" && (
        <div className="flex flex-col gap-3">
          <input
            type="text"
            placeholder="Search display name or phone..."
            value={userSearch}
            onChange={(e) => {
              setUserPage(0);
              setUserSearch(e.target.value);
            }}
            className="px-3 py-2 rounded-lg border border-[#CBD5E1] bg-white text-[13px]"
          />
          {users.map((u) => (
            <div
              key={u.id}
              className="bg-white border border-[#CBD5E1] rounded-xl p-3 flex flex-wrap items-center justify-between gap-2 text-[12px]"
            >
              <div>
                <button
                  type="button"
                  onClick={() =>
                    adminApi
                      .userDetail(u.id)
                      .then(setUserDetail)
                      .catch((err) =>
                        setNotice({ kind: "error", text: err instanceof Error ? err.message : "Failed to load user details." })
                      )
                  }
                  className="font-bold text-[14px] text-[#00173B] hover:underline text-left"
                >
                  {u.display_name ?? "Unnamed User"} · {u.role} {u.is_banned ? "(BANNED)" : ""}
                </button>
                <div className="text-[#44474F]">
                  Trust {u.trust_score.toFixed(2)} ({u.reputation_level}) · Reports:{" "}
                  {u.total_reports} ({u.validated_reports} validated)
                </div>
              </div>
              <div className="flex gap-1.5">
                <button
                  type="button"
                  onClick={() =>
                    adminApi
                      .userDetail(u.id)
                      .then(setUserDetail)
                      .catch((err) =>
                        setNotice({ kind: "error", text: err instanceof Error ? err.message : "Failed to load user details." })
                      )
                  }
                  className="px-3 py-1.5 rounded-lg bg-[#00173B] text-white font-bold"
                >
                  Details
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    const r = askReason(`${u.is_banned ? "Unban" : "Ban"} user — enter reason:`);
                    if (r) {
                      runAction(
                        () => adminApi.banUser(u.id, !u.is_banned, r).then(() => {}),
                        u.is_banned ? "User unbanned." : "User banned."
                      );
                    }
                  }}
                  className="px-3 py-1.5 rounded-lg bg-[#FFDAD6] text-[#93000A] font-bold"
                >
                  {u.is_banned ? "Unban" : "Ban"}
                </button>
              </div>
            </div>
          ))}
          <div className="flex justify-between text-[12px]">
            <span>Total: {usersTotal}</span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={userPage === 0}
                onClick={() => setUserPage((p) => p - 1)}
                className="px-3 py-1 rounded border border-[#CBD5E1] disabled:opacity-40"
              >
                Prev
              </button>
              <button
                type="button"
                disabled={(userPage + 1) * 15 >= usersTotal}
                onClick={() => setUserPage((p) => p + 1)}
                className="px-3 py-1 rounded border border-[#CBD5E1] disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
          {userDetail && (
            <div className="bg-white border-2 border-[#00173B] rounded-xl p-4 flex flex-col gap-2 text-[12px]">
              <div className="flex items-center justify-between">
                <h3 className="text-[15px] font-bold text-[#00173B]">
                  User Details: {userDetail.profile.display_name ?? userDetail.profile.id}
                </h3>
                <button
                  type="button"
                  onClick={() => setUserDetail(null)}
                  className="px-2 py-1 rounded bg-[#EAEDFF] font-bold"
                >
                  Close
                </button>
              </div>
              <div className="text-[#44474F]">
                Trust: <strong>{userDetail.profile.trust_score.toFixed(2)}</strong> (
                {userDetail.profile.reputation_level}) · Stations verified:{" "}
                {userDetail.profile.verified_stations_added} · Confirmations:{" "}
                {userDetail.profile.successful_confirmations}
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    const deltaRaw = window.prompt("Enter trust score delta (e.g. 0.05 or -0.10):");
                    if (!deltaRaw) return;
                    const delta = Number(deltaRaw);
                    if (Number.isNaN(delta) || delta < -1 || delta > 1) {
                      setNotice({ kind: "error", text: "Invalid score delta (-1.0 to 1.0)." });
                      return;
                    }
                    const reason = askReason("Reason for manual trust adjustment:");
                    if (!reason) return;
                    runAction(
                      () =>
                        adminApi
                          .adjustTrust(userDetail.profile.id, delta, "admin_adjustment", reason)
                          .then(async () => {
                            setUserDetail(await adminApi.userDetail(userDetail.profile.id));
                          }),
                      "Trust score adjusted."
                    );
                  }}
                  className="px-3 py-1.5 rounded-lg bg-[#E2E7FF] text-[#00173B] font-bold"
                >
                  Adjust Trust
                </button>
              </div>
              <div className="font-bold text-[#00173B] mt-1">
                Trust Events ({userDetail.trust_history.length}) · Recent Reports (
                {userDetail.recent_reports.length})
              </div>
              {userDetail.trust_history.slice(0, 5).map((ev) => (
                <div key={ev.id} className="border-b border-[#E2E8F0] py-1">
                  {ev.reason}: {ev.score_change >= 0 ? "+" : ""}
                  {ev.score_change.toFixed(2)} ({ev.previous_score.toFixed(2)} →{" "}
                  {ev.new_score.toFixed(2)}) · {formatRelativeAge(ev.created_at)}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {tab === "reports" && (
        <div className="flex flex-col gap-3">
          <select
            value={repFuel}
            onChange={(e) => {
              setRepPage(0);
              setRepFuel(e.target.value);
            }}
            className="self-start px-3 py-2 rounded-lg border border-[#CBD5E1] bg-white text-[13px]"
          >
            <option value="">All fuels</option>
            <option value="petrol">Benzine (petrol)</option>
            <option value="diesel">Nafta (diesel)</option>
          </select>
          {reports.map((rep) => (
            <div
              key={rep.id}
              className="bg-white border border-[#CBD5E1] rounded-xl p-3 flex items-center justify-between gap-2 text-[12px]"
            >
              <div>
                <div className="font-bold text-[#00173B]">
                  {rep.station_name ?? "Station"} · {rep.fuel_code} ({rep.validation_status})
                </div>
                <div className="text-[#44474F]">
                  {rep.availability ?? "—"} / {rep.queue_status ?? "—"} · by{" "}
                  {rep.user_display_name ?? rep.user_id.slice(0, 8)} ·{" "}
                  {formatRelativeAge(rep.created_at)}
                </div>
              </div>
              {rep.is_valid && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    const r = askReason("Invalidate false report — enter reason:");
                    if (r) {
                      const pen = window.confirm("Apply -0.05 trust penalty to contributor?");
                      runAction(
                        () => adminApi.invalidateReport(rep.id, r, pen).then(() => {}),
                        "Report invalidated and station status recalculated."
                      );
                    }
                  }}
                  className="px-3 py-1.5 rounded-lg bg-[#FFDAD6] text-[#93000A] font-bold"
                >
                  Invalidate
                </button>
              )}
            </div>
          ))}
          <div className="flex justify-between text-[12px]">
            <span>Total: {reportsTotal}</span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={repPage === 0}
                onClick={() => setRepPage((p) => p - 1)}
                className="px-3 py-1 rounded border border-[#CBD5E1] disabled:opacity-40"
              >
                Prev
              </button>
              <button
                type="button"
                disabled={(repPage + 1) * 20 >= reportsTotal}
                onClick={() => setRepPage((p) => p + 1)}
                className="px-3 py-1 rounded border border-[#CBD5E1] disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        </div>
      )}

      {tab === "reputation" && repOverview && (
        <div className="flex flex-col gap-3 text-[12px]">
          <h2 className="text-[15px] font-bold text-[#00173B]">
            Suspicious Corroboration Patterns ({repOverview.suspicious_activity.length})
          </h2>
          {repOverview.suspicious_activity.map((s) => (
            <div key={`${s.user_a_id}:${s.user_b_id}`} className="bg-white border border-[#CBD5E1] rounded-xl p-3">
              <div className="font-bold text-[#93000A]">{s.flag_reason}</div>
              <div>
                {s.user_a_name ?? s.user_a_id.slice(0, 8)} ↔{" "}
                {s.user_b_name ?? s.user_b_id.slice(0, 8)} · {s.co_reports} co-reports
              </div>
            </div>
          ))}
          <h2 className="text-[15px] font-bold text-[#00173B] mt-2">
            Recent Trust Score Events ({repOverview.recent_events.length})
          </h2>
          {repOverview.recent_events.map((ev) => (
            <div
              key={ev.id}
              className="bg-white border border-[#CBD5E1] rounded-xl p-3 flex items-center justify-between gap-2"
            >
              <div>
                <div className="font-bold">
                  {ev.reason} ({ev.score_change >= 0 ? "+" : ""}
                  {ev.score_change.toFixed(2)})
                </div>
                <div className="text-[#44474F]">
                  User {ev.user_id.slice(0, 8)} · {ev.previous_score.toFixed(2)} →{" "}
                  {ev.new_score.toFixed(2)} · {formatRelativeAge(ev.created_at)}
                </div>
              </div>
              {!ev.reversal_of_event_id && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    const r = askReason("Reverse trust event — enter reason:");
                    if (r) runAction(() => adminApi.reverseTrustEvent(ev.id, r).then(() => {}), "Trust event reversed.");
                  }}
                  className="px-2.5 py-1.5 rounded-lg bg-[#E2E7FF] text-[#00173B] font-bold"
                >
                  Reverse
                </button>
              )}
            </div>
          ))}
        </div>
      )}

      {tab === "duplicates" && (
        <div className="flex flex-col gap-3 text-[12px]">
          {duplicates.length === 0 && <p className="text-[#44474F]">No pending duplicates.</p>}
          {duplicates.map((d) => (
            <div
              key={d.id}
              className="bg-white border border-[#CBD5E1] rounded-xl p-3 flex flex-wrap items-center justify-between gap-2"
            >
              <div>
                <div className="font-bold text-[#00173B]">
                  Existing: {d.existing_station.name ?? "Unnamed"} ({d.existing_station.source})
                </div>
                <div className="text-[#44474F]">
                  Candidate: {d.candidate.name ?? "Unnamed"} ({d.candidate.source}) ·{" "}
                  {d.distance_meters != null ? `${Math.round(d.distance_meters)}m apart` : ""}
                </div>
              </div>
              <div className="flex gap-1.5">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    const r = askReason("Merge duplicate — enter reason:");
                    if (r) runAction(() => adminApi.resolveDuplicate(d.id, "merge", r).then(() => {}), "Duplicate merged.");
                  }}
                  className="px-2.5 py-1.5 rounded-lg bg-[#00173B] text-white font-bold"
                >
                  Merge
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    const r = askReason("Dismiss duplicate — enter reason:");
                    if (r) runAction(() => adminApi.resolveDuplicate(d.id, "dismiss", r).then(() => {}), "Duplicate dismissed.");
                  }}
                  className="px-2.5 py-1.5 rounded-lg bg-[#E2E7FF] text-[#00173B] font-bold"
                >
                  Dismiss
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {tab === "sync" && (
        <div className="flex flex-col gap-3 text-[12px]">
          <div className="flex justify-between items-center">
            <h2 className="text-[15px] font-bold text-[#00173B]">OpenStreetMap Sync Logs</h2>
            <button
              type="button"
              disabled={busy}
              onClick={() => runAction(() => adminApi.triggerSync().then(() => {}), "OSM sync started in background.")}
              className="px-3.5 py-2 rounded-lg bg-[#00173B] text-white font-bold"
            >
              Trigger Background Sync
            </button>
          </div>
          {syncLogs.map((log) => (
            <div key={log.id} className="bg-white border border-[#CBD5E1] rounded-xl p-3 flex justify-between gap-2">
              <div>
                <div className="font-bold">
                  {log.trigger_type.toUpperCase()} · {log.status} · {formatRelativeAge(log.started_at)}
                </div>
                {log.error_message && <div className="text-[#93000A]">{log.error_message}</div>}
              </div>
              <div className="text-right text-[#44474F] shrink-0">
                Fetched {log.total_fetched} · +{log.total_inserted} · ~{log.total_updated} · dup{" "}
                {log.duplicates_found}
              </div>
            </div>
          ))}
        </div>
      )}

      {tab === "audit" && (
        <div className="flex flex-col gap-3 text-[12px]">
          <input
            type="text"
            placeholder="Filter by action (e.g. station_approved, user_banned)..."
            value={auditAction}
            onChange={(e) => {
              setAuditPage(0);
              setAuditAction(e.target.value);
            }}
            className="px-3 py-2 rounded-lg border border-[#CBD5E1] bg-white text-[13px]"
          />
          {auditLogs.map((a) => (
            <div key={a.id} className="bg-white border border-[#CBD5E1] rounded-xl p-3">
              <div className="font-bold text-[#00173B]">
                {a.action} · {a.entity_type} {a.entity_id ? `(${a.entity_id.slice(0, 8)})` : ""}
              </div>
              <div className="text-[#44474F]">
                By {a.admin_name} · {formatRelativeAge(a.created_at)}
                {a.reason ? ` · Reason: ${a.reason}` : ""}
              </div>
            </div>
          ))}
          <div className="flex justify-between">
            <span>Total: {auditTotal}</span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={auditPage === 0}
                onClick={() => setAuditPage((p) => p - 1)}
                className="px-3 py-1 rounded border border-[#CBD5E1] disabled:opacity-40"
              >
                Prev
              </button>
              <button
                type="button"
                disabled={(auditPage + 1) * 20 >= auditTotal}
                onClick={() => setAuditPage((p) => p + 1)}
                className="px-3 py-1 rounded border border-[#CBD5E1] disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

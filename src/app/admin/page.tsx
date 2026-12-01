"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/components/AuthProvider";
import { useFuel } from "@/components/FuelProvider";
import { apiFetch } from "@/lib/api";
import { formatRelativeAge } from "@/lib/status";

type Notice = { kind: "ok" | "error"; text: string };

interface AdminPendingStation {
  id: string;
  name: string | null;
  brand: string | null;
  address: string | null;
  lat: number;
  lng: number;
  added_by: string | null;
  verification_status: string;
  confirmations: number;
  rejections: number;
  created_at: string;
}

interface DuplicateCandidateRow {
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

interface SyncLogRow {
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

export default function AdminPage() {
  const { user, profile, loading, isAuthenticated, promptLogin } = useAuth();
  const { refreshLive } = useFuel();

  const [pending, setPending] = useState<AdminPendingStation[]>([]);
  const [duplicates, setDuplicates] = useState<DuplicateCandidateRow[]>([]);
  const [syncLogs, setSyncLogs] = useState<SyncLogRow[]>([]);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const isAdmin = isAuthenticated && profile?.role === "admin";

  const load = useCallback(async () => {
    if (!isAdmin) return;
    const [pendingRows, dupRows, logRows] = await Promise.all([
      apiFetch<AdminPendingStation[]>(
        "/api/stations/pending?lat=9.0108&lng=38.7613&radius=25000&limit=100"
      ),
      apiFetch<DuplicateCandidateRow[]>("/api/admin/duplicates?status=pending&limit=50", {
        requireAuth: true,
      }),
      apiFetch<SyncLogRow[]>("/api/admin/sync-logs?limit=15", {
        requireAuth: true,
      }),
    ]);

    setPending(
      (pendingRows ?? []).sort(
        (a, b) => b.rejections - a.rejections || b.created_at.localeCompare(a.created_at)
      )
    );
    setDuplicates(dupRows ?? []);
    setSyncLogs(logRows ?? []);
  }, [isAdmin]);

  useEffect(() => {
    load().catch((err) =>
      setNotice({
        kind: "error",
        text: err instanceof Error ? err.message : "Could not load admin data.",
      })
    );
  }, [load]);

  const act = async (id: string, action: () => Promise<void>, success: string) => {
    setBusyId(id);
    setNotice(null);
    try {
      await action();
      setNotice({ kind: "ok", text: success });
      await Promise.all([load(), refreshLive()]);
    } catch (err) {
      setNotice({
        kind: "error",
        text: err instanceof Error ? err.message : "The action failed.",
      });
    } finally {
      setBusyId(null);
    }
  };

  const handleApproveStation = (p: AdminPendingStation) =>
    act(
      p.id,
      async () => {
        await apiFetch(`/api/admin/stations/${p.id}`, {
          method: "PATCH",
          requireAuth: true,
          body: JSON.stringify({ verification_status: "verified" }),
        });
      },
      `Approved "${p.name ?? "Unnamed station"}". It is now live on the map.`
    );

  const handleRejectStation = (p: AdminPendingStation) =>
    act(
      p.id,
      async () => {
        await apiFetch(`/api/admin/stations/${p.id}`, {
          method: "PATCH",
          requireAuth: true,
          body: JSON.stringify({ verification_status: "rejected", is_active: false }),
        });
      },
      `Rejected and deactivated "${p.name ?? "Unnamed station"}".`
    );

  const handleMergeDuplicate = (d: DuplicateCandidateRow) =>
    act(
      d.id,
      async () => {
        await apiFetch(`/api/admin/duplicates/${d.id}/merge`, {
          method: "POST",
          requireAuth: true,
          body: JSON.stringify({ resolution_notes: "Merged via Admin dashboard" }),
        });
      },
      `Merged duplicate into "${d.existing_station.name ?? "Existing station"}".`
    );

  const handleDismissDuplicate = (d: DuplicateCandidateRow) =>
    act(
      d.id,
      async () => {
        await apiFetch(`/api/admin/duplicates/${d.id}/dismiss`, {
          method: "POST",
          requireAuth: true,
          body: JSON.stringify({ resolution_notes: "Dismissed via Admin dashboard" }),
        });
      },
      `Dismissed duplicate candidate for "${d.existing_station.name ?? "Existing station"}".`
    );

  const handleRunSync = () =>
    act(
      "osm-sync",
      async () => {
        await apiFetch("/api/admin/sync", {
          method: "POST",
          requireAuth: true,
        });
      },
      "OpenStreetMap synchronization completed."
    );

  const currentUserId = profile?.id ?? user?.id ?? "not signed in";

  return (
    <div className="px-4 pt-3 pb-10 flex flex-col gap-5">
      <div className="bg-white border border-[#CBD5E1] rounded-xl p-4">
        <h1 className="text-[20px] font-bold text-[#00173B]">Admin Moderation</h1>
        <p className="text-[13px] text-[#44474F] mt-1">
          Verify community stations, resolve OSM duplicate candidates, and trigger OpenStreetMap syncs.
          {" "}Your user id: <code className="break-all">{currentUserId}</code>
        </p>

        {!loading && !isAuthenticated && (
          <div className="mt-3 flex flex-col gap-2">
            <p className="text-[13px] text-[#44474F]">
              Sign in with your Google admin account to access moderation tools.
            </p>
            <button
              type="button"
              onClick={() => promptLogin("/admin", "access admin tools")}
              className="self-start min-h-[40px] px-4 rounded-xl bg-[#00173B] text-white text-[13px] font-bold"
            >
              Sign in with Google
            </button>
          </div>
        )}

        {!loading && isAuthenticated && profile && profile.role !== "admin" && (
          <div className="mt-3 p-3 rounded-lg bg-[#FFDCC3] text-[#2F1500] text-[12px] font-semibold">
            Your account role is currently <code>{profile.role}</code> (admin required).
            To promote this account in Supabase SQL Editor, run:{" "}
            <code className="block mt-1 break-all bg-white/70 p-1.5 rounded">
              UPDATE profiles SET role = &apos;admin&apos; WHERE id = &apos;{profile.id}&apos;;
            </code>
          </div>
        )}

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

      {isAdmin && (
        <>
          <section className="flex flex-col gap-2">
            <h2 className="text-[16px] font-bold text-[#131B2E]">
              Pending &amp; Under-Review Stations ({pending.length})
            </h2>
            {pending.length === 0 && (
              <p className="text-[13px] text-[#44474F]">No pending stations right now.</p>
            )}
            {pending.map((p) => (
              <div
                key={p.id}
                className="bg-white border border-[#CBD5E1] rounded-xl p-3 flex items-center justify-between gap-3"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-bold text-[14px] text-[#131B2E]">
                      {p.name ?? "Unnamed Station"}
                    </span>
                    <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-[#E2E7FF] text-[#00173B]">
                      {p.verification_status}
                    </span>
                    <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-[#F1F5F9] text-[#44474F]">
                      {p.confirmations}/3 confirms · {p.rejections} flags
                    </span>
                  </div>
                  <p className="text-[12px] text-[#44474F] mt-0.5">
                    {p.brand ? `${p.brand} · ` : ""}
                    {p.lat.toFixed(5)}, {p.lng.toFixed(5)} · {formatRelativeAge(p.created_at)}
                  </p>
                </div>
                <div className="flex gap-2 shrink-0">
                  <button
                    type="button"
                    disabled={busyId === p.id}
                    onClick={() => handleApproveStation(p)}
                    className="min-h-[38px] px-3 rounded-lg bg-[#00173B] text-white text-[12px] font-bold disabled:opacity-50"
                  >
                    Approve
                  </button>
                  <button
                    type="button"
                    disabled={busyId === p.id}
                    onClick={() => handleRejectStation(p)}
                    className="min-h-[38px] px-3 rounded-lg bg-[#FFDAD6] text-[#93000A] text-[12px] font-bold disabled:opacity-50"
                  >
                    Reject
                  </button>
                </div>
              </div>
            ))}
          </section>

          <section className="flex flex-col gap-2">
            <h2 className="text-[16px] font-bold text-[#131B2E]">
              Duplicate Candidates ({duplicates.length})
            </h2>
            {duplicates.length === 0 && (
              <p className="text-[13px] text-[#44474F]">No pending duplicate candidates.</p>
            )}
            {duplicates.map((d) => (
              <div
                key={d.id}
                className="bg-white border border-[#CBD5E1] rounded-xl p-3 flex items-center justify-between gap-3"
              >
                <div className="min-w-0">
                  <div className="text-[14px] font-bold text-[#131B2E]">
                    Existing: {d.existing_station.name ?? "Unnamed"} ({d.existing_station.source})
                  </div>
                  <div className="text-[12px] text-[#44474F] mt-0.5">
                    Candidate: {d.candidate.name ?? "Unnamed"} ({d.candidate.source}
                    {d.candidate.osm_type && d.candidate.osm_id
                      ? ` ${d.candidate.osm_type}/${d.candidate.osm_id}`
                      : ""}
                    ) · {d.distance_meters != null ? `${Math.round(d.distance_meters)}m apart` : "distance n/a"}
                    {d.similarity_score != null ? ` · ${Math.round(d.similarity_score * 100)}% name match` : ""}
                  </div>
                </div>
                <div className="flex gap-2 shrink-0">
                  <button
                    type="button"
                    disabled={busyId === d.id}
                    onClick={() => handleMergeDuplicate(d)}
                    className="min-h-[38px] px-3 rounded-lg bg-[#00173B] text-white text-[12px] font-bold disabled:opacity-50"
                  >
                    Merge
                  </button>
                  <button
                    type="button"
                    disabled={busyId === d.id}
                    onClick={() => handleDismissDuplicate(d)}
                    className="min-h-[38px] px-3 rounded-lg bg-[#E2E7FF] text-[#00173B] text-[12px] font-bold disabled:opacity-50"
                  >
                    Dismiss
                  </button>
                </div>
              </div>
            ))}
          </section>

          <section className="flex flex-col gap-2">
            <div className="flex items-center justify-between gap-3">
              <h2 className="text-[16px] font-bold text-[#131B2E]">OSM Sync History</h2>
              <button
                type="button"
                disabled={busyId === "osm-sync"}
                onClick={handleRunSync}
                className="min-h-[38px] px-3.5 rounded-lg bg-[#00173B] text-white text-[12px] font-bold disabled:opacity-50"
              >
                {busyId === "osm-sync" ? "Syncing..." : "Run OSM Sync Now"}
              </button>
            </div>
            {syncLogs.length === 0 && (
              <p className="text-[13px] text-[#44474F]">No sync logs recorded yet.</p>
            )}
            {syncLogs.map((log) => (
              <div
                key={log.id}
                className="bg-white border border-[#CBD5E1] rounded-xl p-3 flex items-center justify-between gap-3 text-[12px]"
              >
                <div>
                  <span className="font-bold text-[#131B2E]">
                    {log.trigger_type.toUpperCase()} · {log.status}
                  </span>
                  <span className="text-[#44474F] ml-2">{formatRelativeAge(log.started_at)}</span>
                  {log.error_message && (
                    <p className="text-[#93000A] mt-0.5">{log.error_message}</p>
                  )}
                </div>
                <div className="text-[#44474F] text-right shrink-0">
                  Fetched {log.total_fetched} · +{log.total_inserted} · ~{log.total_updated} · dup{" "}
                  {log.duplicates_found}
                </div>
              </div>
            ))}
          </section>
        </>
      )}
    </div>
  );
}

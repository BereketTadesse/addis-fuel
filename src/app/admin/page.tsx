"use client";

import React, { useCallback, useEffect, useState } from "react";
import { isPendingLive, pendingToStationId, useFuel } from "@/components/FuelProvider";
import { isFirebaseConfigured, loadFirebase } from "@/lib/firebase-config";
import { friendlyFirebaseError, CONFIRMATIONS_TO_GO_LIVE } from "@/lib/reports";
import type { AdminReportRow, PendingStation } from "@/lib/types";
import { formatRelativeAge } from "@/lib/status";

type Notice = { kind: "ok" | "error"; text: string };

function stationsJsonSnippet(p: PendingStation): string {
  return JSON.stringify(
    { id: pendingToStationId(p.id), name: p.name, brand: p.brand, lat: p.lat, lng: p.lng },
    null,
    2
  );
}

export default function AdminPage() {
  const { uid, refreshLive } = useFuel();
  const configured = isFirebaseConfigured();
  const [isAdmin, setIsAdmin] = useState<boolean | null>(null);
  const [pending, setPending] = useState<PendingStation[]>([]);
  const [reports, setReports] = useState<AdminReportRow[]>([]);
  const [snippet, setSnippet] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!configured) return;
    const fb = await loadFirebase();
    const admin = await fb.checkIsAdmin();
    setIsAdmin(admin);
    if (!admin) return;
    const [allPending, recent] = await Promise.all([fb.fetchPendingStations(), fb.fetchRecentReports(30)]);
    // Most-flagged first, then newest.
    setPending(
      (allPending ?? []).sort(
        (a, b) => b.flaggedBy.length - a.flaggedBy.length || b.createdAt.localeCompare(a.createdAt)
      )
    );
    setReports(recent);
  }, [configured]);

  useEffect(() => {
    load().catch((err) => setNotice({ kind: "error", text: friendlyFirebaseError(err, "Could not load admin data.") }));
  }, [load]);

  /** Runs an admin action and reports the real outcome (no silent failures). */
  const act = async (id: string, action: () => Promise<void>, success: string) => {
    setBusyId(id);
    setNotice(null);
    try {
      await action();
      setNotice({ kind: "ok", text: success });
      await Promise.all([load(), refreshLive()]);
    } catch (err) {
      setNotice({ kind: "error", text: friendlyFirebaseError(err, "The action failed.") });
    } finally {
      setBusyId(null);
    }
  };

  const handleApprove = (p: PendingStation) =>
    act(
      p.id,
      async () => {
        const fb = await loadFirebase();
        await fb.approvePendingStation(p.id);
        setSnippet(stationsJsonSnippet(p));
      },
      `Approved "${p.name}". It is live now. To make it permanent, add the JSON below to public/stations.json, deploy, then remove it here.`
    );

  const handleRemove = (p: PendingStation) =>
    act(
      p.id,
      async () => {
        const fb = await loadFirebase();
        await fb.deletePendingStation(p.id);
      },
      isPendingLive(p) ? `Removed "${p.name}" from the pending list.` : `Rejected "${p.name}".`
    );

  const handleBan = (reportUid: string) => {
    if (!window.confirm(`Ban user ${reportUid}? They will no longer be able to report.`)) return;
    return act(
      reportUid,
      async () => {
        const fb = await loadFirebase();
        await fb.banUserByUid(reportUid);
      },
      `Banned user ${reportUid}.`
    );
  };

  return (
    <div className="px-4 pt-3 pb-10 flex flex-col gap-5">
      <div className="bg-white border border-[#CBD5E1] rounded-xl p-4">
        <h1 className="text-[20px] font-bold text-[#00173B]">Admin Moderation</h1>
        <p className="text-[13px] text-[#44474F] mt-1">
          Approve pending stations and ban abusive reporters. Your user id: <code className="break-all">{uid}</code>
        </p>
        {!configured && (
          <p className="mt-3 text-[13px] text-[#44474F]">
            Connect Firebase in <code>.env.local</code> to use the admin tools.
          </p>
        )}
        {configured && isAdmin === false && (
          <div className="mt-3 p-2.5 rounded-lg bg-[#FFDCC3] text-[#2F1500] text-[12px] font-semibold">
            You are not an admin. Create the document <code>admins/{uid}</code> in the Firestore console, then
            reload this page.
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
        {snippet && (
          <div className="mt-3 flex flex-col gap-1.5">
            <pre className="p-3 rounded-lg bg-[#131B2E] text-white text-[11px] overflow-x-auto">{snippet}</pre>
            <button
              type="button"
              onClick={() => navigator.clipboard?.writeText(snippet).catch(() => {})}
              className="self-start min-h-[36px] px-3 rounded-lg bg-[#E2E7FF] text-[#00173B] text-[12px] font-bold"
            >
              Copy JSON
            </button>
          </div>
        )}
      </div>

      {isAdmin && (
        <>
          <section className="flex flex-col gap-2">
            <h2 className="text-[16px] font-bold text-[#131B2E]">Pending Stations ({pending.length})</h2>
            {pending.length === 0 && <p className="text-[13px] text-[#44474F]">No pending stations right now.</p>}
            {pending.map((p) => {
              const live = isPendingLive(p);
              return (
                <div
                  key={p.id}
                  className="bg-white border border-[#CBD5E1] rounded-xl p-3 flex items-center justify-between gap-3"
                >
                  <div className="min-w-0">
                    <div className="font-bold text-[15px] truncate">{p.name}</div>
                    <div className="text-[12px] text-[#44474F]">
                      {p.brand} • {Math.min(p.confirmedBy.length, CONFIRMATIONS_TO_GO_LIVE)}/
                      {CONFIRMATIONS_TO_GO_LIVE} confirmed • {formatRelativeAge(p.createdAt)}
                    </div>
                    <div className="text-[12px] font-bold flex gap-2 mt-0.5">
                      {live && <span className="text-[#15803D]">Live{p.approved ? " (approved)" : ""}</span>}
                      {p.flaggedBy.length > 0 && (
                        <span className="text-[#DC2626]">⚠ Flagged by {p.flaggedBy.length}</span>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    {live ? (
                      <button
                        type="button"
                        onClick={() => setSnippet(stationsJsonSnippet(p))}
                        className="min-h-[40px] px-3 rounded-lg bg-[#E2E7FF] text-[#00173B] text-[12px] font-bold"
                      >
                        JSON
                      </button>
                    ) : (
                      <button
                        type="button"
                        disabled={busyId !== null}
                        onClick={() => handleApprove(p)}
                        className="min-h-[40px] px-3 rounded-lg bg-[#15803D] text-white text-[12px] font-bold disabled:opacity-60"
                      >
                        Approve
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={busyId !== null}
                      onClick={() => handleRemove(p)}
                      className="min-h-[40px] px-3 rounded-lg bg-[#DC2626] text-white text-[12px] font-bold disabled:opacity-60"
                    >
                      {live ? "Remove" : "Reject"}
                    </button>
                  </div>
                </div>
              );
            })}
            <p className="text-[12px] text-[#44474F]">
              Live user-added stations are only shown to people within about 10 km. Copy their JSON into
              public/stations.json and deploy so everyone sees them, then remove them here. The id stays the same,
              so recent reports are kept.
            </p>
          </section>

          <section className="flex flex-col gap-2">
            <h2 className="text-[16px] font-bold text-[#131B2E]">Recent Reports</h2>
            {reports.length === 0 && <p className="text-[13px] text-[#44474F]">No reports in the last 48 hours.</p>}
            {reports.map((r) => (
              <div
                key={r.id}
                className="bg-white border border-[#CBD5E1] rounded-xl p-3 flex items-center justify-between gap-2 text-[12px]"
              >
                <div className="min-w-0">
                  <div className="font-bold truncate">
                    {r.stationId} • {r.fuel} → {r.status}
                  </div>
                  <div className="text-[#44474F] truncate">
                    UID: {r.uid} • {formatRelativeAge(r.createdAt)}
                  </div>
                </div>
                <button
                  type="button"
                  disabled={busyId !== null || r.uid === uid}
                  onClick={() => handleBan(r.uid)}
                  className="min-h-[36px] px-3 rounded-lg bg-[#DC2626] text-white font-bold shrink-0 disabled:opacity-60"
                >
                  Ban User
                </button>
              </div>
            ))}
          </section>
        </>
      )}
    </div>
  );
}

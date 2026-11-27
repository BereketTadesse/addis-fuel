"use client";

import React, { useEffect, useState } from "react";
import { useFuel } from "@/components/FuelProvider";
import {
  banUserByUid,
  deletePendingStation,
  fetchRecentReports,
  isFirebaseConfigured,
} from "@/lib/firebase";
import type { AdminReportRow, PendingStation } from "@/lib/types";
import { formatRelativeAge } from "@/lib/status";

export default function AdminPage() {
  const { pendingStations, refreshLive } = useFuel();
  const [reports, setReports] = useState<AdminReportRow[]>([]);
  const [approvedJson, setApprovedJson] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  useEffect(() => {
    if (isFirebaseConfigured()) {
      fetchRecentReports(30).then(setReports).catch(() => {});
    }
  }, []);

  const handleApprovePending = async (p: PendingStation) => {
    const snippet = JSON.stringify(
      {
        id: `usr_${p.id}`,
        name: p.name,
        brand: p.brand,
        lat: p.lat,
        lng: p.lng,
      },
      null,
      2
    );
    setApprovedJson(snippet);
    await deletePendingStation(p.id).catch(() => {});
    await refreshLive();
    setStatusMsg(`Approved "${p.name}". Add the JSON below to public/stations.json and deploy.`);
  };

  const handleRejectPending = async (p: PendingStation) => {
    await deletePendingStation(p.id).catch(() => {});
    await refreshLive();
    setStatusMsg(`Removed pending station "${p.name}".`);
  };

  const handleBanUser = async (uid: string) => {
    await banUserByUid(uid).catch(() => {});
    setStatusMsg(`Banned user ${uid}.`);
  };

  return (
    <div className="px-4 pt-3 pb-10 flex flex-col gap-5">
      <div className="bg-white border border-[#CBD5E1] rounded-xl p-4">
        <h1 className="text-[20px] font-bold text-[#00173B]">Admin Moderation</h1>
        <p className="text-[13px] text-[#44474F] mt-1">
          Approve pending stations and ban abusive reporters (requires your UID in Firestore{" "}
          <code>admins/</code>).
        </p>
        {statusMsg && (
          <div className="mt-3 p-2.5 rounded-lg bg-[#92F5A4] text-[#00210A] text-[12px] font-bold">
            {statusMsg}
          </div>
        )}
        {approvedJson && (
          <pre className="mt-3 p-3 rounded-lg bg-[#131B2E] text-white text-[11px] overflow-x-auto">
            {approvedJson}
          </pre>
        )}
      </div>

      {/* Pending Stations */}
      <section className="flex flex-col gap-2">
        <h2 className="text-[16px] font-bold text-[#131B2E]">
          Pending Stations ({pendingStations.length})
        </h2>
        {pendingStations.length === 0 && (
          <p className="text-[13px] text-[#44474F]">No pending stations right now.</p>
        )}
        {pendingStations.map((p) => (
          <div
            key={p.id}
            className="bg-white border border-[#CBD5E1] rounded-xl p-3 flex items-center justify-between gap-3"
          >
            <div className="min-w-0">
              <div className="font-bold text-[15px] truncate">{p.name}</div>
              <div className="text-[12px] text-[#44474F]">
                {p.brand} • {p.confirmedBy.length}/3 confirmed • {formatRelativeAge(p.createdAt)}
              </div>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <button
                type="button"
                onClick={() => handleApprovePending(p)}
                className="min-h-[40px] px-3 rounded-lg bg-[#15803D] text-white text-[12px] font-bold"
              >
                Approve
              </button>
              <button
                type="button"
                onClick={() => handleRejectPending(p)}
                className="min-h-[40px] px-3 rounded-lg bg-[#DC2626] text-white text-[12px] font-bold"
              >
                Reject
              </button>
            </div>
          </div>
        ))}
      </section>

      {/* Recent Reports */}
      <section className="flex flex-col gap-2">
        <h2 className="text-[16px] font-bold text-[#131B2E]">Recent Reports</h2>
        {!isFirebaseConfigured() && (
          <p className="text-[13px] text-[#44474F]">
            Connect Firebase in <code>.env.local</code> to load live reports from Firestore.
          </p>
        )}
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
              onClick={() => handleBanUser(r.uid)}
              className="min-h-[36px] px-3 rounded-lg bg-[#DC2626] text-white font-bold shrink-0"
            >
              Ban User
            </button>
          </div>
        ))}
      </section>
    </div>
  );
}


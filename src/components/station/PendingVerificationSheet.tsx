"use client";

import React, { useState } from "react";
import type { PendingStation } from "@/lib/types";
import { formatDistanceKm, haversineMeters } from "@/lib/geo";
import { formatRelativeAge } from "@/lib/status";
import { useFuel } from "@/components/FuelProvider";
import { useAuth } from "@/components/AuthProvider";
import { CONFIRMATIONS_TO_GO_LIVE } from "@/lib/reports";

interface PendingVerificationSheetProps {
  station: PendingStation | null;
  onClose: () => void;
}

export function PendingVerificationSheet({ station, onClose }: PendingVerificationSheetProps) {
  if (!station) return null;
  // Keyed so confirm/flag state never carries over to another station.
  return <PendingVerificationContent key={station.id} initial={station} onClose={onClose} />;
}

function PendingVerificationContent({
  initial,
  onClose,
}: {
  initial: PendingStation;
  onClose: () => void;
}) {
  const { userLocation, pendingStations, confirmPending, flagPending, uid } = useFuel();
  const { isAuthenticated, promptLogin } = useAuth();
  const [busy, setBusy] = useState<"confirm" | "flag" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmedNow, setConfirmedNow] = useState(false);

  // Read the latest copy from context so counts update after confirming.
  // If it is no longer pending, it just reached 3 confirmations and went live.
  const current = pendingStations.find((p) => p.id === initial.id);
  const wentLive = !current && confirmedNow;
  const station = current ?? initial;

  const count = wentLive
    ? CONFIRMATIONS_TO_GO_LIVE
    : Math.min(station.confirmedBy.length, CONFIRMATIONS_TO_GO_LIVE);
  const alreadyConfirmed = station.confirmedBy.includes(uid);
  const disputed = station.flaggedBy.includes(uid);
  const distMeters = haversineMeters(userLocation.lat, userLocation.lng, station.lat, station.lng);
  const pct = Math.min(100, Math.round((count / CONFIRMATIONS_TO_GO_LIVE) * 100));

  const run = async (kind: "confirm" | "flag") => {
    if (!isAuthenticated) {
      promptLogin("/", kind === "confirm" ? "verify this fuel station" : "report an invalid station");
      return;
    }
    if (busy) return;
    setBusy(kind);
    setError(null);
    try {
      if (kind === "confirm") {
        await confirmPending(station);
        setConfirmedNow(true);
      } else {
        await flagPending(station);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(null);
    }
  };
  const handleConfirm = () => {
    if (!alreadyConfirmed) void run("confirm");
  };
  return (
    <div className="fixed inset-0 z-50 bg-[#0F172A]/60 flex items-end justify-center">
      <div className="w-full max-w-2xl bg-white rounded-t-2xl border-t border-[#94A3B8] p-4 pb-8 flex flex-col gap-4">
        <div className="flex items-center justify-between">
          <div className="w-12 h-1.5 bg-[#CBD5E1] rounded-full mx-auto" />
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="min-w-[44px] min-h-[44px] rounded-full flex items-center justify-center text-[#44474F]"
          >
            ✕
          </button>
        </div>

        <div className="flex items-start justify-between gap-2">
          <div>
            <h2 className="text-[18px] font-bold text-[#131B2E]">{station.name}</h2>
            <p className="text-[13px] text-[#44474F]">
              <strong className="text-[#00173B]">{formatDistanceKm(distMeters)} away</strong> • Added{" "}
              {formatRelativeAge(station.createdAt)}
            </p>
          </div>
          <span className="px-2.5 py-1 bg-[#E2E7FF] text-[#00173B] text-[12px] font-bold rounded uppercase shrink-0">
            {station.brand}
          </span>
        </div>

        <div className="p-3 bg-[#F2F3FF] rounded-xl border border-dashed border-[#CBD5E1] flex flex-col gap-2.5">
          <div className="flex items-center justify-between text-[13px] font-bold">
            <span className="text-[#D97706]">
              ⏳ Unverified Station ({count} of 3 Confirmations)
            </span>
            <span className="text-[#00173B] tabular-nums">{pct}%</span>
          </div>
          <div className="grid grid-cols-3 gap-1.5 h-2.5">
            <div className={`rounded-sm ${count >= 1 ? "bg-[#15803D]" : "bg-[#DAE2FD]"}`} />
            <div className={`rounded-sm ${count >= 2 ? "bg-[#15803D]" : "bg-[#DAE2FD]"}`} />
            <div className={`rounded-sm ${count >= 3 ? "bg-[#15803D]" : "bg-[#DAE2FD]"}`} />
          </div>
          <p className="text-[13px] text-[#44474F]">
            {wentLive
              ? "Confirmed by 3 drivers. This station is now live on the map."
              : `${CONFIRMATIONS_TO_GO_LIVE - count} more driver${
                  CONFIRMATIONS_TO_GO_LIVE - count === 1 ? "" : "s"
                } need to confirm this station physically exists before it appears on the live public fuel tracker.`}
          </p>
          <p className="text-[12px] font-semibold text-[#131B2E]">
            📍 You are {formatDistanceKm(distMeters)} away — confirm only if you can see this station.
          </p>
        </div>

        {error && (
          <div className="p-2.5 rounded-lg bg-[#FFDAD6] text-[#93000A] text-[12px] font-semibold">
            {error}
          </div>
        )}

        <div className="flex flex-col gap-2">
          <button
            type="button"
            disabled={alreadyConfirmed || busy !== null || wentLive}
            onClick={handleConfirm}
            className={`min-h-[48px] w-full rounded-lg font-bold text-[14px] ${
              alreadyConfirmed
                ? "bg-[#15803D] text-white"
                : "bg-[#00173B] hover:bg-[#0F2C59] text-white"
            }`}
          >
            {busy === "confirm"
              ? "Confirming..."
              : alreadyConfirmed || wentLive
              ? `✓ Confirmed (${count}/${CONFIRMATIONS_TO_GO_LIVE})`
              : "✓ Confirm this station exists (አረጋግጥ)"}
          </button>

          <button
            type="button"
            disabled={disputed || busy !== null}
            onClick={() => void run("flag")}
            className="min-h-[44px] w-full rounded-lg text-[#DC2626] font-bold text-[13px] hover:bg-[#FFDAD6]/40 disabled:opacity-50"
          >
            {disputed ? "Flagged for admin review" : "⚠ Report incorrect / doesn't exist"}
          </button>
        </div>
      </div>
    </div>
  );
}


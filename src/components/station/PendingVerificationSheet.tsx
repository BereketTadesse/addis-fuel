"use client";

import React, { useState } from "react";
import type { PendingStation } from "@/lib/types";
import { formatDistanceKm, haversineMeters } from "@/lib/geo";
import { formatRelativeAge } from "@/lib/status";
import { useFuel } from "@/components/FuelProvider";

interface PendingVerificationSheetProps {
  station: PendingStation | null;
  onClose: () => void;
}

export function PendingVerificationSheet({ station, onClose }: PendingVerificationSheetProps) {
  const { userLocation, confirmPending, uid } = useFuel();
  const [confirming, setConfirming] = useState(false);
  const [disputed, setDisputed] = useState(false);

  if (!station) return null;

  const count = station.confirmedBy.length;
  const alreadyConfirmed = station.confirmedBy.includes(uid);
  const distMeters = haversineMeters(
    userLocation?.lat ?? 9.0108,
    userLocation?.lng ?? 38.7613,
    station.lat,
    station.lng
  );
  const pct = Math.min(100, Math.round((count / 3) * 100));

  const handleConfirm = async () => {
    if (alreadyConfirmed || confirming) return;
    setConfirming(true);
    try {
      await confirmPending(station);
    } finally {
      setConfirming(false);
    }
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
            {Math.max(0, 3 - count)} more driver{3 - count === 1 ? "" : "s"} need to confirm this
            station physically exists before it appears on the live public fuel tracker.
          </p>
          <p className="text-[12px] font-semibold text-[#131B2E]">
            📍 You are {Math.round(distMeters)}m away — confirm only if you can see this station.
          </p>
        </div>

        <div className="flex flex-col gap-2">
          <button
            type="button"
            disabled={alreadyConfirmed || confirming}
            onClick={handleConfirm}
            className={`min-h-[48px] w-full rounded-lg font-bold text-[14px] ${
              alreadyConfirmed
                ? "bg-[#15803D] text-white"
                : "bg-[#00173B] hover:bg-[#0F2C59] text-white"
            }`}
          >
            {alreadyConfirmed
              ? `✓ Confirmed (${count}/3)`
              : "✓ Confirm this station exists (አረጋግጥ)"}
          </button>

          <button
            type="button"
            disabled={disputed}
            onClick={() => setDisputed(true)}
            className="min-h-[44px] w-full rounded-lg text-[#DC2626] font-bold text-[13px] hover:bg-[#FFDAD6]/40 disabled:opacity-50"
          >
            {disputed ? "Flagged for admin review" : "⚠ Report incorrect / doesn't exist"}
          </button>
        </div>
      </div>
    </div>
  );
}


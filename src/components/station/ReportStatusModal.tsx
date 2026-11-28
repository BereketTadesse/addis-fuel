"use client";

import React, { useState } from "react";
import type { FuelType, ReportStatus, Station } from "@/lib/types";
import { useFuel } from "@/components/FuelProvider";

interface ReportStatusModalProps {
  station: Station | null;
  initialFuel?: FuelType;
  onClose: () => void;
}

export function ReportStatusModal({ station, initialFuel, onClose }: ReportStatusModalProps) {
  const { fuel } = useFuel();
  if (!station) return null;
  const startFuel = initialFuel ?? fuel;
  // Keyed so the fuel selection resets each time the modal opens for a station/fuel.
  return (
    <ReportStatusModalContent
      key={`${station.id}:${startFuel}`}
      station={station}
      startFuel={startFuel}
      onClose={onClose}
    />
  );
}

function ReportStatusModalContent({
  station,
  startFuel,
  onClose,
}: {
  station: Station;
  startFuel: FuelType;
  onClose: () => void;
}) {
  const { reportStatus } = useFuel();
  const [selectedFuel, setSelectedFuel] = useState<FuelType>(startFuel);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSelectStatus = async (status: ReportStatus) => {
    setSubmitting(true);
    setError(null);
    try {
      await reportStatus(station.id, selectedFuel, status);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send the report. Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-[#0F172A]/60 flex items-end sm:items-center justify-center p-0 sm:p-4">
      <div className="w-full max-w-lg bg-white rounded-t-2xl sm:rounded-xl border-t sm:border border-[#CBD5E1] p-4 pb-6 flex flex-col gap-4">
        <div className="flex items-start justify-between gap-2 border-b border-[#E2E8F0] pb-3">
          <div>
            <h3 className="text-[18px] font-bold text-[#00173B]">Report Station Status</h3>
            <p className="text-[13px] text-[#44474F]">{station.name}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="min-w-[44px] min-h-[44px] rounded-lg flex items-center justify-center text-[#44474F] hover:bg-[#EAEDFF]"
          >
            ✕
          </button>
        </div>

        {/* Fuel Type Selector */}
        <div className="flex flex-col gap-1.5">
          <span className="text-[12px] font-bold uppercase text-[#44474F]">1. Fuel Type</span>
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => setSelectedFuel("benzine")}
              className={`min-h-[44px] rounded-lg text-[13px] font-bold border ${
                selectedFuel === "benzine"
                  ? "bg-[#0F2C59] text-white border-[#0F2C59]"
                  : "bg-white text-[#131B2E] border-[#CBD5E1]"
              }`}
            >
              ⛽ Benzine (Petrol)
            </button>
            <button
              type="button"
              onClick={() => setSelectedFuel("nafta")}
              className={`min-h-[44px] rounded-lg text-[13px] font-bold border ${
                selectedFuel === "nafta"
                  ? "bg-[#0F2C59] text-white border-[#0F2C59]"
                  : "bg-white text-[#131B2E] border-[#CBD5E1]"
              }`}
            >
              🛢️ Nafta (Diesel)
            </button>
          </div>
        </div>

        {/* One-Tap Status Buttons */}
        <div className="flex flex-col gap-1.5">
          <span className="text-[12px] font-bold uppercase text-[#44474F]">
            2. Tap Current Status (Submits Immediately)
          </span>
          <div className="grid grid-cols-3 gap-2">
            <button
              type="button"
              disabled={submitting}
              onClick={() => handleSelectStatus("available")}
              className="min-h-[64px] rounded-lg bg-[#15803D] text-white flex flex-col items-center justify-center gap-1 p-2 font-bold text-[12px] active:scale-95 transition-transform disabled:opacity-60"
            >
              <span className="text-[18px]">✓</span>
              <span>Has Fuel</span>
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={() => handleSelectStatus("queue")}
              className="min-h-[64px] rounded-lg bg-[#D97706] text-white flex flex-col items-center justify-center gap-1 p-2 font-bold text-[12px] active:scale-95 transition-transform disabled:opacity-60"
            >
              <span className="text-[18px]">⏳</span>
              <span>Long Queue</span>
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={() => handleSelectStatus("empty")}
              className="min-h-[64px] rounded-lg bg-[#DC2626] text-white flex flex-col items-center justify-center gap-1 p-2 font-bold text-[12px] active:scale-95 transition-transform disabled:opacity-60"
            >
              <span className="text-[18px]">✕</span>
              <span>Empty</span>
            </button>
          </div>
        </div>

        {error && (
          <div className="p-2.5 rounded-lg bg-[#FFDAD6] text-[#93000A] text-[12px] font-semibold">
            {error}
          </div>
        )}

        <p className="text-[12px] text-[#44474F] text-center">
          Safety reminder: Please report only when parked or stopped.
        </p>
      </div>
    </div>
  );
}


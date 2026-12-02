"use client";

import React, { useState } from "react";
import type { FuelType, Station } from "@/lib/types";
import { useFuel } from "@/components/FuelProvider";
import { useAuth } from "@/components/AuthProvider";

interface ReportStatusModalProps {
  station: Station | null;
  initialFuel?: FuelType;
  onClose: () => void;
}

export function ReportStatusModal({ station, initialFuel, onClose }: ReportStatusModalProps) {
  const { fuel } = useFuel();
  if (!station) return null;
  const startFuel = initialFuel ?? fuel;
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
  const { isAuthenticated, promptLogin } = useAuth();

  const [selectedFuel, setSelectedFuel] = useState<FuelType>(startFuel);
  const [availability, setAvailability] = useState<"available" | "unavailable" | null>(null);
  const [queueStatus, setQueueStatus] = useState<"none" | "short" | "medium" | "long" | null>(null);
  const [queueLengthRaw, setQueueLengthRaw] = useState("");
  const [waitingMinutesRaw, setWaitingMinutesRaw] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const showQueueSection = availability !== "unavailable";
  const showQueueEstimates =
    showQueueSection &&
    (queueStatus === "short" || queueStatus === "medium" || queueStatus === "long");

  const handleSelectAvailability = (next: "available" | "unavailable") => {
    setAvailability((prev) => {
      const val = prev === next ? null : next;
      if (val === "unavailable") {
        setQueueStatus(null);
        setQueueLengthRaw("");
        setWaitingMinutesRaw("");
      }
      return val;
    });
  };

  const handleSelectQueue = (next: "none" | "short" | "medium" | "long") => {
    setQueueStatus((prev) => {
      const val = prev === next ? null : next;
      if (val === "none" || val === null) {
        setQueueLengthRaw("");
        setWaitingMinutesRaw("");
      }
      return val;
    });
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!isAuthenticated) {
      promptLogin("/", "report fuel availability or queue conditions");
      return;
    }

    const qLen =
      showQueueEstimates && queueLengthRaw.trim() !== ""
        ? Number.parseInt(queueLengthRaw, 10)
        : null;
    const waitMin =
      showQueueEstimates && waitingMinutesRaw.trim() !== ""
        ? Number.parseInt(waitingMinutesRaw, 10)
        : null;

    if (
      availability === null &&
      queueStatus === null &&
      (qLen === null || Number.isNaN(qLen)) &&
      (waitMin === null || Number.isNaN(waitMin))
    ) {
      setError("Select fuel availability, a queue condition, or enter an estimate.");
      return;
    }

    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      await reportStatus(station.id, selectedFuel, {
        availability,
        queueStatus,
        queueLength: qLen !== null && !Number.isNaN(qLen) ? qLen : null,
        waitingMinutes: waitMin !== null && !Number.isNaN(waitMin) ? waitMin : null,
      });
      setSuccess("Report submitted! Thank you for helping Addis drivers.");
      setTimeout(() => onClose(), 800);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send the report. Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-[#0F172A]/60 flex items-end sm:items-center justify-center p-0 sm:p-4">
      <form
        onSubmit={handleSubmit}
        className="w-full max-w-lg bg-white rounded-t-2xl sm:rounded-xl border-t sm:border border-[#CBD5E1] p-4 pb-6 flex flex-col gap-3.5 max-h-[90vh] overflow-y-auto"
      >
        <div className="flex items-start justify-between gap-2 border-b border-[#E2E8F0] pb-3">
          <div>
            <h3 className="text-[18px] font-bold text-[#00173B]">Report Fuel &amp; Queue</h3>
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

        <div className="p-2.5 rounded-lg bg-[#EAEDFF] text-[#00173B] text-[12px] font-semibold">
          Please report only when safely stopped — never while driving.
        </div>

        {/* 1. Fuel Type */}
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

        {/* 2. Fuel Availability */}
        <div className="flex flex-col gap-1.5">
          <span className="text-[12px] font-bold uppercase text-[#44474F]">
            2. Fuel Availability (Optional)
          </span>
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => handleSelectAvailability("available")}
              className={`min-h-[44px] rounded-lg text-[13px] font-bold border ${
                availability === "available"
                  ? "bg-[#15803D] text-white border-[#15803D]"
                  : "bg-white text-[#131B2E] border-[#CBD5E1]"
              }`}
            >
              ✓ Available
            </button>
            <button
              type="button"
              onClick={() => handleSelectAvailability("unavailable")}
              className={`min-h-[44px] rounded-lg text-[13px] font-bold border ${
                availability === "unavailable"
                  ? "bg-[#BA1A1A] text-white border-[#BA1A1A]"
                  : "bg-white text-[#131B2E] border-[#CBD5E1]"
              }`}
            >
              ✕ Unavailable
            </button>
          </div>
        </div>

        {/* 3. Queue Condition (hidden when Unavailable) */}
        {showQueueSection && (
          <div className="flex flex-col gap-1.5">
            <span className="text-[12px] font-bold uppercase text-[#44474F]">
              3. Queue Condition (Optional)
            </span>
            <div className="grid grid-cols-4 gap-1.5">
              {(
                [
                  { id: "none", label: "None" },
                  { id: "short", label: "Short" },
                  { id: "medium", label: "Medium" },
                  { id: "long", label: "Long" },
                ] as const
              ).map((q) => (
                <button
                  key={q.id}
                  type="button"
                  onClick={() => handleSelectQueue(q.id)}
                  className={`min-h-[42px] rounded-lg text-[12px] font-bold border ${
                    queueStatus === q.id
                      ? "bg-[#D97706] text-white border-[#D97706]"
                      : "bg-white text-[#131B2E] border-[#CBD5E1]"
                  }`}
                >
                  {q.label}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* 4. Optional Numerical Estimates (shown only when Short / Medium / Long queue is selected) */}
        {showQueueEstimates && (
          <div className="grid grid-cols-2 gap-2">
            <label className="flex flex-col gap-1 text-[12px] font-bold text-[#44474F]">
              <span>Est. Vehicles</span>
              <input
                type="number"
                min={0}
                max={500}
                inputMode="numeric"
                placeholder="e.g. 12"
                value={queueLengthRaw}
                onChange={(e) => setQueueLengthRaw(e.target.value)}
                className="min-h-[42px] px-3 rounded-lg border border-[#CBD5E1] text-[13px] text-[#131B2E]"
              />
            </label>
            <label className="flex flex-col gap-1 text-[12px] font-bold text-[#44474F]">
              <span>Est. Wait (min)</span>
              <input
                type="number"
                min={0}
                max={600}
                inputMode="numeric"
                placeholder="e.g. 20"
                value={waitingMinutesRaw}
                onChange={(e) => setWaitingMinutesRaw(e.target.value)}
                className="min-h-[42px] px-3 rounded-lg border border-[#CBD5E1] text-[13px] text-[#131B2E]"
              />
            </label>
          </div>
        )}

        {error && (
          <div className="p-2.5 rounded-lg bg-[#FFDAD6] text-[#93000A] text-[12px] font-semibold">
            {error}
          </div>
        )}
        {success && (
          <div className="p-2.5 rounded-lg bg-[#92F5A4] text-[#00210A] text-[12px] font-bold">
            {success}
          </div>
        )}

        <button
          type="submit"
          disabled={submitting}
          className="min-h-[48px] w-full rounded-xl bg-[#00173B] text-white text-[14px] font-bold disabled:opacity-50"
        >
          {submitting
            ? "Submitting..."
            : isAuthenticated
              ? "Submit Report"
              : "Sign in with Google to Report"}
        </button>
      </form>
    </div>
  );
}

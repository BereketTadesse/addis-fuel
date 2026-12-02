"use client";

import React, { useState } from "react";
import type { ComputedStatus, FuelType, LiveStationEntry, Station, StationFuelMeta } from "@/lib/types";
import { formatRelativeAge, stationStatus } from "@/lib/status";
import { formatDistanceKm, haversineMeters } from "@/lib/geo";
import { FuelStatusBadge } from "./FuelStatusBadge";
import { useFuel } from "@/components/FuelProvider";
import { useAuth } from "@/components/AuthProvider";

interface StationDetailSheetProps {
  station: Station | null;
  entry?: LiveStationEntry;
  userLocation: { lat: number; lng: number };
  onClose: () => void;
  onOpenReport: (fuel: FuelType) => void;
}

export function StationDetailSheet(props: StationDetailSheetProps) {
  if (!props.station) return null;
  // Keyed so "Still true?" state never carries over to another station.
  return <StationDetailContent key={props.station.id} {...props} station={props.station} />;
}

function StationDetailContent({
  station,
  entry,
  userLocation,
  onClose,
  onOpenReport,
}: StationDetailSheetProps & { station: Station }) {
  const { confirmFuelReport, fuelMeta } = useFuel();
  const { isAuthenticated, promptLogin } = useAuth();
  const [vouched, setVouched] = useState<Record<FuelType, boolean>>({ benzine: false, nafta: false });
  const [vouching, setVouching] = useState<FuelType | null>(null);
  const [error, setError] = useState<string | null>(null);

  const benzine = stationStatus(entry?.benzine ?? []);
  const nafta = stationStatus(entry?.nafta ?? []);
  const benzineMeta = fuelMeta[station.id]?.benzine;
  const naftaMeta = fuelMeta[station.id]?.nafta;
  const distanceMeters = haversineMeters(
    userLocation.lat,
    userLocation.lng,
    station.lat,
    station.lng
  );
  const mapsUrl = `https://www.google.com/maps/dir/?api=1&destination=${station.lat},${station.lng}`;

  /** Confirm an existing non-expired report via POST /api/stations/{id}/confirm-report. */
  const handleVouch = async (fuelType: FuelType, computed: ComputedStatus) => {
    if (!isAuthenticated) {
      promptLogin("/", "confirm this station's fuel status");
      return;
    }
    if (vouched[fuelType] || vouching || computed.status === "unknown") return;
    setVouching(fuelType);
    setError(null);
    try {
      await confirmFuelReport(station.id, fuelType);
      setVouched((v) => ({ ...v, [fuelType]: true }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send the confirmation.");
    } finally {
      setVouching(null);
    }
  };

  const renderFuelMetaDetails = (meta?: StationFuelMeta) => {
    if (!meta) {
      return (
        <p className="text-[11px] text-[#44474F]">
          Queue: Unknown (not reported) · Community estimates expire after 4 hours.
        </p>
      );
    }
    const queueLabel =
      meta.queueStatus === "unknown"
        ? "Unknown (not reported)"
        : `${meta.queueStatus.charAt(0).toUpperCase()}${meta.queueStatus.slice(1)} queue`;
    const parts: string[] = [queueLabel];
    if (meta.queueLength != null) parts.push(`~${meta.queueLength} vehicles`);
    if (meta.waitingMinutes != null) parts.push(`~${meta.waitingMinutes} min wait`);
    return (
      <div className="flex flex-col gap-1 text-[11px] text-[#44474F]">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
          {meta.confidenceScore != null && (
            <span className="font-bold text-[#00173B]">
              {Math.round(meta.confidenceScore * 100)}% weighted agreement
            </span>
          )}
          {meta.lastReportedAt && (
            <span>· Fuel updated {formatRelativeAge(meta.lastReportedAt)}</span>
          )}
        </div>
        <div>
          <span className="font-semibold text-[#131B2E]">
            Queue (community estimate): {parts.join(" · ")}
          </span>
          {meta.queueUpdatedAt && (
            <span> · Updated {formatRelativeAge(meta.queueUpdatedAt)}</span>
          )}
        </div>
        {meta.hasConflictingReports && (
          <div className="p-2 rounded-lg bg-[#FFDAD6] text-[#93000A] font-semibold">
            ⚠️ Conflicting recent reports for this fuel — check agreement before driving here.
          </div>
        )}
      </div>
    );
  };

  const vouchButton = (fuelType: FuelType, computed: ComputedStatus) =>
    computed.status === "unknown" ? null : (
      <button
        type="button"
        onClick={() => handleVouch(fuelType, computed)}
        disabled={vouched[fuelType] || vouching !== null}
        className={`min-h-[44px] px-3 rounded-lg font-bold text-[12px] border transition-colors ${
          vouched[fuelType]
            ? "bg-[#15803D] text-white border-[#15803D]"
            : "bg-white text-[#00173B] border-[#CBD5E1]"
        }`}
      >
        {vouched[fuelType] ? "✓ Confirmed!" : vouching === fuelType ? "Sending..." : "👍 Still true? (ይረጋገጣል)"}
      </button>
    );

  const handleShare = async () => {
    const shareText = `${station.name} (${station.brand}) - Check live fuel status on Addis Fuel Tracker`;
    if (navigator.share) {
      await navigator.share({ title: station.name, text: shareText, url: window.location.href }).catch(() => {});
    } else if (navigator.clipboard) {
      await navigator.clipboard.writeText(`${shareText}: ${window.location.href}`).catch(() => {});
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-[#0F172A]/60 flex items-end justify-center">
      <div className="w-full max-w-2xl bg-white rounded-t-2xl border-t border-[#94A3B8] max-h-[88vh] overflow-y-auto p-4 pb-8 flex flex-col gap-4">
        <div className="flex items-center justify-between">
          <div className="w-12 h-1.5 bg-[#CBD5E1] rounded-full mx-auto" />
          <button
            type="button"
            onClick={onClose}
            aria-label="Close details"
            className="min-w-[44px] min-h-[44px] rounded-full flex items-center justify-center text-[#44474F] hover:bg-[#EAEDFF]"
          >
            ✕
          </button>
        </div>

        {/* Station Header */}
        <div className="flex items-start justify-between gap-3">
          <div>
            <span className="inline-block px-2 py-0.5 rounded bg-[#00173B] text-white text-[11px] font-bold uppercase mb-1">
              {station.brand}
            </span>
            <h1 className="text-[22px] font-extrabold text-[#00173B] leading-tight">
              {station.name}
            </h1>
            {station.amharicName && (
              <p className="text-[15px] font-semibold text-[#44474F] mt-0.5">
                {station.amharicName}
              </p>
            )}
            <p className="text-[13px] text-[#44474F] mt-1">
              <strong className="text-[#131B2E]">{formatDistanceKm(distanceMeters)} away</strong>
              {station.subCity ? ` • ${station.subCity} Sub-City` : ""}
              {station.landmark ? ` (${station.landmark})` : ""}
            </p>
          </div>

          <a
            href={mapsUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="min-h-[48px] min-w-[64px] px-2 rounded-lg bg-[#E2E7FF] text-[#00173B] flex flex-col items-center justify-center text-[11px] font-bold shrink-0"
          >
            <span>🧭</span>
            <span>አቅጣጫ</span>
          </a>
        </div>

        {/* Benzine Card */}
        <div className="bg-[#EAEDFF] p-3 rounded-xl border border-[#CBD5E1] flex flex-col gap-2">
          <div className="flex items-center justify-between">
            <div>
              <span className="text-[15px] font-bold text-[#00173B]">Benzine (Petrol)</span>
              <span className="block text-[11px] text-[#44474F] font-semibold">ቤንዚን</span>
            </div>
            <button
              type="button"
              onClick={() => onOpenReport("benzine")}
              className="min-h-[36px] px-3 rounded-lg bg-white border border-[#CBD5E1] text-[12px] font-bold text-[#00173B]"
            >
              Update
            </button>
          </div>
          <FuelStatusBadge computed={benzine} />
          {renderFuelMetaDetails(benzineMeta)}
          {vouchButton("benzine", benzine)}
          {benzine.conflict && (
            <div className="p-2 rounded-lg bg-[#FFDAD6] text-[#93000A] text-[12px] font-semibold">
              Conflicting reports: {benzine.counts.a} available, {benzine.counts.q} queue,{" "}
              {benzine.counts.e} empty.
            </div>
          )}
        </div>

        {/* Nafta Card */}
        <div className="bg-[#EAEDFF] p-3 rounded-xl border border-[#CBD5E1] flex flex-col gap-2">
          <div className="flex items-center justify-between">
            <div>
              <span className="text-[15px] font-bold text-[#00173B]">Nafta (Diesel)</span>
              <span className="block text-[11px] text-[#44474F] font-semibold">ናፍጣ</span>
            </div>
            <button
              type="button"
              onClick={() => onOpenReport("nafta")}
              className="min-h-[36px] px-3 rounded-lg bg-white border border-[#CBD5E1] text-[12px] font-bold text-[#00173B]"
            >
              Update
            </button>
          </div>
          <FuelStatusBadge computed={nafta} />
          {renderFuelMetaDetails(naftaMeta)}
          {vouchButton("nafta", nafta)}
          {nafta.conflict && (
            <div className="p-2 rounded-lg bg-[#FFDAD6] text-[#93000A] text-[12px] font-semibold">
              Conflicting reports: {nafta.counts.a} available, {nafta.counts.q} queue,{" "}
              {nafta.counts.e} empty.
            </div>
          )}
        </div>

        {error && (
          <div className="p-2.5 rounded-lg bg-[#FFDAD6] text-[#93000A] text-[12px] font-semibold">
            {error}
          </div>
        )}

        {/* Primary & Secondary Actions */}
        <div className="flex flex-col gap-2">
          <button
            type="button"
            onClick={() => onOpenReport("benzine")}
            className="min-h-[48px] w-full bg-[#00173B] hover:bg-[#0F2C59] text-white rounded-lg font-bold text-[14px]"
          >
            REPORT FUEL STATUS • የነዳጅ ሁኔታ ሪፖርት ያድርጉ
          </button>
          <button
            type="button"
            onClick={handleShare}
            className="min-h-[48px] w-full bg-[#E2E7FF] text-[#00173B] rounded-lg font-bold text-[13px]"
          >
            Share Station
          </button>
        </div>
      </div>
    </div>
  );
}


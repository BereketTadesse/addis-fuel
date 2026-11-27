"use client";

import React, { useState } from "react";
import type { FuelType, LiveStationEntry, Station } from "@/lib/types";
import { formatRelativeAge, stationStatus } from "@/lib/status";
import { formatDistanceKm, haversineMeters } from "@/lib/geo";
import { FuelStatusBadge } from "./FuelStatusBadge";
import { useFuel } from "@/components/FuelProvider";

interface StationDetailSheetProps {
  station: Station | null;
  entry?: LiveStationEntry;
  userLocation: { lat: number; lng: number };
  onClose: () => void;
  onOpenReport: (fuel: FuelType) => void;
}

export function StationDetailSheet({
  station,
  entry,
  userLocation,
  onClose,
  onOpenReport,
}: StationDetailSheetProps) {
  const { reportStatus } = useFuel();
  const [vouched, setVouched] = useState(false);
  const [vouching, setVouching] = useState(false);

  if (!station) return null;

  const benzine = stationStatus(entry?.benzine ?? []);
  const nafta = stationStatus(entry?.nafta ?? []);
  const distanceMeters = haversineMeters(
    userLocation.lat,
    userLocation.lng,
    station.lat,
    station.lng
  );
  const mapsUrl = `https://www.google.com/maps/dir/?api=1&destination=${station.lat},${station.lng}`;

  const handleVouch = async () => {
    if (vouched || vouching) return;
    const targetStatus =
      benzine.status === "available" || benzine.status === "queue" || benzine.status === "empty"
        ? benzine.status
        : "available";
    setVouching(true);
    try {
      await reportStatus(station.id, "benzine", targetStatus);
      setVouched(true);
    } finally {
      setVouching(false);
    }
  };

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
          {nafta.conflict && (
            <div className="p-2 rounded-lg bg-[#FFDAD6] text-[#93000A] text-[12px] font-semibold">
              Conflicting reports: {nafta.counts.a} available, {nafta.counts.q} queue,{" "}
              {nafta.counts.e} empty.
            </div>
          )}
        </div>

        {/* Still True? Vouch Row */}
        <div className="bg-[#E2E7FF] p-3 rounded-xl flex items-center justify-between gap-2">
          <span className="text-[13px] font-medium text-[#131B2E]">
            {benzine.newestReportAt
              ? `Last report ${formatRelativeAge(benzine.newestReportAt)}`
              : "Help drivers verify this station"}
          </span>
          <button
            type="button"
            onClick={handleVouch}
            disabled={vouched || vouching}
            className={`min-h-[44px] px-4 rounded-lg font-bold text-[13px] border transition-colors ${
              vouched
                ? "bg-[#15803D] text-white border-[#15803D]"
                : "bg-white text-[#00173B] border-[#CBD5E1]"
            }`}
          >
            {vouched ? "✓ Confirmed!" : "👍 Still True? (ይረጋገጣል)"}
          </button>
        </div>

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


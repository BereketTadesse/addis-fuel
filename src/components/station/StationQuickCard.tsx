"use client";

import React from "react";
import type { FuelType, LiveStationEntry, Station } from "@/lib/types";
import { stationStatus } from "@/lib/status";
import { formatDistanceKm, haversineMeters } from "@/lib/geo";
import { FuelStatusBadge } from "./FuelStatusBadge";

interface StationQuickCardProps {
  station: Station;
  entry?: LiveStationEntry;
  fuel: FuelType;
  userLocation: { lat: number; lng: number };
  onOpenDetails: () => void;
  onOpenReport: () => void;
}

export function StationQuickCard({
  station,
  entry,
  fuel,
  userLocation,
  onOpenDetails,
  onOpenReport,
}: StationQuickCardProps) {
  const computed = stationStatus(entry?.[fuel] ?? []);
  const otherFuel: FuelType = fuel === "benzine" ? "nafta" : "benzine";
  const otherComputed = stationStatus(entry?.[otherFuel] ?? []);
  const distanceMeters = haversineMeters(
    userLocation.lat,
    userLocation.lng,
    station.lat,
    station.lng
  );
  const mapsUrl = `https://www.google.com/maps/dir/?api=1&destination=${station.lat},${station.lng}`;

  return (
    <div className="px-4 -mt-3 relative z-30">
      <div className="w-full bg-white border border-[#CBD5E1] rounded-xl p-4 flex flex-col gap-3">
        <div className="flex items-start justify-between gap-2">
          <button type="button" onClick={onOpenDetails} className="text-left min-w-0 flex-1">
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-[18px] font-bold text-[#00173B] truncate">{station.name}</h2>
              <span className="px-2 py-0.5 rounded bg-[#E2E7FF] text-[#00173B] text-[11px] font-bold tabular-nums shrink-0">
                {formatDistanceKm(distanceMeters)}
              </span>
            </div>
            <p className="text-[13px] text-[#44474F] truncate">
              {station.subCity ? `${station.subCity} Sub-City` : station.brand}
              {station.landmark ? ` • ${station.landmark}` : ""}
            </p>
          </button>

          <button
            type="button"
            onClick={onOpenDetails}
            className="min-h-[40px] px-3 rounded-lg bg-[#F2F3FF] text-[#00173B] text-[12px] font-bold shrink-0"
          >
            Details
          </button>
        </div>

        <FuelStatusBadge
          computed={computed}
          rightSlot={
            computed.reportCount > 0 ? (
              <span className="text-[11px] font-bold bg-white/20 px-2 py-0.5 rounded shrink-0 tabular-nums">
                {computed.confirmRatio}% Agreed
              </span>
            ) : undefined
          }
        />

        <div className="grid grid-cols-2 gap-2 text-[12px]">
          <div className="p-2.5 bg-[#F2F3FF] rounded-lg">
            <span className="text-[#44474F] block font-medium">
              {otherFuel === "nafta" ? "Nafta (Diesel)" : "Benzine (Petrol)"}
            </span>
            <span className="font-bold text-[#131B2E]">
              {otherComputed.status === "available"
                ? "Has Fuel"
                : otherComputed.status === "queue"
                ? "Long Queue"
                : otherComputed.status === "empty"
                ? "Empty"
                : "No recent reports"}
            </span>
          </div>
          <div className="p-2.5 bg-[#F2F3FF] rounded-lg">
            <span className="text-[#44474F] block font-medium">Brand</span>
            <span className="font-bold text-[#131B2E]">{station.brand}</span>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <button
            type="button"
            onClick={onOpenReport}
            className="min-h-[48px] px-3 bg-[#E2E7FF] hover:bg-[#DAE2FD] text-[#00173B] font-bold text-[14px] rounded-lg flex items-center justify-center gap-1.5"
          >
            <span>Update Status</span>
          </button>
          <a
            href={mapsUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="min-h-[48px] px-3 bg-[#00173B] hover:bg-[#0F2C59] text-white font-bold text-[14px] rounded-lg flex items-center justify-center gap-1.5"
          >
            <span>Directions</span>
          </a>
        </div>
      </div>
    </div>
  );
}


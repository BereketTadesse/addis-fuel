"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import { useFuel } from "@/components/FuelProvider";
import { LeafletMap } from "@/components/map/LeafletMap";
import { StationQuickCard } from "@/components/station/StationQuickCard";
import { StationDetailSheet } from "@/components/station/StationDetailSheet";
import { ReportStatusModal } from "@/components/station/ReportStatusModal";
import { PendingVerificationSheet } from "@/components/station/PendingVerificationSheet";
import { stationStatus } from "@/lib/status";
import { ADDIS_CENTER, ADDIS_HUBS, haversineMeters, ZONE_FILTERS } from "@/lib/geo";
import type { FuelType, PendingStation, Station } from "@/lib/types";

export default function LiveMapPage() {
  const { stations, pendingStations, liveDoc, fuel, userLocation, locationDenied, activeHub } =
    useFuel();

  const [selectedZone, setSelectedZone] = useState<string>("all");
  const [selectedStation, setSelectedStation] = useState<Station | null>(null);
  const [detailStation, setDetailStation] = useState<Station | null>(null);
  const [reportTarget, setReportTarget] = useState<{ station: Station; fuel: FuelType } | null>(
    null
  );
  const [selectedPending, setSelectedPending] = useState<PendingStation | null>(null);

  const filteredStations = useMemo(() => {
    if (selectedZone === "all") return stations;
    return stations.filter((s) => s.subCity?.toLowerCase() === selectedZone.toLowerCase());
  }, [stations, selectedZone]);

  const counts = useMemo(() => {
    let available = 0;
    let queue = 0;
    let empty = 0;
    for (const st of filteredStations) {
      const c = stationStatus(liveDoc[st.id]?.[fuel] ?? []);
      if (c.status === "available") available++;
      else if (c.status === "queue") queue++;
      else if (c.status === "empty") empty++;
    }
    return {
      available,
      queue,
      empty,
      pending: pendingStations.filter((p) => p.confirmedBy.length < 3).length,
    };
  }, [filteredStations, liveDoc, fuel, pendingStations]);

  const activeCenter = useMemo(() => {
    if (selectedZone !== "all") {
      const hub = ADDIS_HUBS.find((h) => h.subLabel.includes(selectedZone) || h.name === selectedZone);
      if (hub) return { lat: hub.lat, lng: hub.lng };
    }
    return userLocation ?? ADDIS_CENTER;
  }, [selectedZone, userLocation]);

  const nearestStation = useMemo(() => {
    if (selectedStation) return selectedStation;
    if (!filteredStations.length) return null;
    const loc = userLocation ?? ADDIS_CENTER;
    return [...filteredStations].sort(
      (a, b) =>
        haversineMeters(loc.lat, loc.lng, a.lat, a.lng) -
        haversineMeters(loc.lat, loc.lng, b.lat, b.lng)
    )[0];
  }, [selectedStation, filteredStations, userLocation]);

  return (
    <div className="flex flex-col w-full">
      {locationDenied && !activeHub && (
        <div className="mx-4 mt-2 p-2.5 rounded-lg bg-[#FFDCC3] text-[#2F1500] text-[12px] font-semibold flex items-center justify-between gap-2">
          <span>Location access blocked. Showing Addis center.</span>
          <Link href="/location" className="underline font-bold shrink-0">
            Pick Area →
          </Link>
        </div>
      )}

      {/* City Overview & Zone Chips */}
      <div className="px-4 pt-2 pb-2 flex flex-col gap-2 bg-[#FAF8FF]">
        <div className="flex items-center justify-between gap-2 py-1.5 px-3 bg-[#EAEDFF] rounded-lg border border-[#CBD5E1] text-[11px] font-bold">
          <div className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-[#15803D]" />
            <span>{counts.available} Available</span>
          </div>
          <div className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-[#D97706]" />
            <span>{counts.queue} Long Queue</span>
          </div>
          <div className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-[#DC2626]" />
            <span>{counts.empty} Empty</span>
          </div>
          {counts.pending > 0 && (
            <div className="flex items-center gap-1 text-[#D97706]">
              <span>⏳ {counts.pending}</span>
            </div>
          )}
        </div>

        <div className="flex items-center gap-1.5 overflow-x-auto no-scrollbar py-0.5">
          {ZONE_FILTERS.map((zone) => {
            const active = selectedZone === zone.id;
            return (
              <button
                key={zone.id}
                type="button"
                onClick={() => {
                  setSelectedZone(zone.id);
                  setSelectedStation(null);
                }}
                className={`min-h-[44px] px-4 rounded-full text-[13px] font-bold shrink-0 border transition-colors ${
                  active
                    ? "bg-[#00173B] text-white border-[#00173B]"
                    : "bg-white text-[#131B2E] border-[#CBD5E1] hover:bg-[#F2F3FF]"
                }`}
              >
                {zone.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* Leaflet Map */}
      <LeafletMap
        stations={filteredStations}
        pendingStations={pendingStations}
        liveDoc={liveDoc}
        fuel={fuel}
        center={activeCenter}
        userLocation={userLocation ?? ADDIS_CENTER}
        selectedStationId={nearestStation?.id ?? null}
        onSelectStation={(st) => setSelectedStation(st)}
        onSelectPending={(p) => setSelectedPending(p)}
      />

      {/* Selected Station Preview Card */}
      {nearestStation && (
        <StationQuickCard
          station={nearestStation}
          entry={liveDoc[nearestStation.id]}
          fuel={fuel}
          userLocation={userLocation ?? ADDIS_CENTER}
          onOpenDetails={() => setDetailStation(nearestStation)}
          onOpenReport={() => setReportTarget({ station: nearestStation, fuel })}
        />
      )}

      {/* Modals & Sheets */}
      <StationDetailSheet
        station={detailStation}
        entry={detailStation ? liveDoc[detailStation.id] : undefined}
        userLocation={userLocation ?? ADDIS_CENTER}
        onClose={() => setDetailStation(null)}
        onOpenReport={(f) => {
          if (detailStation) setReportTarget({ station: detailStation, fuel: f });
        }}
      />

      <ReportStatusModal
        station={reportTarget?.station ?? null}
        initialFuel={reportTarget?.fuel}
        onClose={() => setReportTarget(null)}
      />

      <PendingVerificationSheet
        station={selectedPending}
        onClose={() => setSelectedPending(null)}
      />
    </div>
  );
}


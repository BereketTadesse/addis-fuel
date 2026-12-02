"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import dynamic from "next/dynamic";
import { useFuel } from "@/components/FuelProvider";
import { useAuth } from "@/components/AuthProvider";
import { LeafletMap } from "@/components/map/LeafletMap";
import { StationQuickCard } from "@/components/station/StationQuickCard";

const StationDetailSheet = dynamic(
  () => import("@/components/station/StationDetailSheet").then((m) => m.StationDetailSheet),
  { ssr: false }
);
const ReportStatusModal = dynamic(
  () => import("@/components/station/ReportStatusModal").then((m) => m.ReportStatusModal),
  { ssr: false }
);
const PendingVerificationSheet = dynamic(
  () => import("@/components/station/PendingVerificationSheet").then((m) => m.PendingVerificationSheet),
  { ssr: false }
);
import { stationStatus } from "@/lib/status";
import {
  haversineMeters,
  NEARBY_RADIUS_M,
  withinRadius,
  ZONE_FILTERS,
  ZONE_RADIUS_M,
} from "@/lib/geo";
import type { FuelType, PendingStation, Station } from "@/lib/types";

export default function LiveMapPage() {
  const {
    stations,
    stationsLoading,
    stationsError,
    reloadStations,
    pendingStations,
    liveDoc,
    fuel,
    userLocation,
    locationDenied,
    activeHub,
    retryGeolocation,
  } = useFuel();
  const { isAuthenticated, promptLogin } = useAuth();

  const [selectedZone, setSelectedZone] = useState<string>("all");
  const [selectedStation, setSelectedStation] = useState<Station | null>(null);
  const [detailStation, setDetailStation] = useState<Station | null>(null);
  const [reportTarget, setReportTarget] = useState<{ station: Station; fuel: FuelType } | null>(
    null
  );
  const [selectedPending, setSelectedPending] = useState<PendingStation | null>(null);

  const zone = ZONE_FILTERS.find((z) => z.id === selectedZone) ?? ZONE_FILTERS[0];

  // "Near me" shows stations within 5 km of the user (spec); a zone chip shows
  // stations within 3 km of that zone's center.
  const activeCenter = zone.center ?? userLocation;
  const filteredStations = useMemo(
    () => withinRadius(stations, activeCenter, zone.center ? ZONE_RADIUS_M : NEARBY_RADIUS_M),
    [stations, activeCenter, zone.center]
  );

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
      pending: withinRadius(pendingStations, activeCenter, zone.center ? ZONE_RADIUS_M : NEARBY_RADIUS_M)
        .length,
    };
  }, [filteredStations, liveDoc, fuel, pendingStations, activeCenter, zone.center]);

  const nearestStation = useMemo(() => {
    if (selectedStation) return selectedStation;
    if (!filteredStations.length) return null;
    const loc = activeCenter;
    return [...filteredStations].sort(
      (a, b) =>
        haversineMeters(loc.lat, loc.lng, a.lat, a.lng) -
        haversineMeters(loc.lat, loc.lng, b.lat, b.lng)
    )[0];
  }, [selectedStation, filteredStations, activeCenter]);

  return (
    <div className="flex flex-col w-full">
      {locationDenied && !activeHub && (
        <div className="mx-4 mt-2 p-2.5 rounded-lg bg-[#FFDCC3] text-[#2F1500] text-[12px] font-semibold flex items-center justify-between gap-2">
          <span>Location access blocked. Showing stations near Meskel Square.</span>
          <Link href="/location" className="underline font-bold shrink-0">
            Pick Area →
          </Link>
        </div>
      )}

      {stationsLoading && (
        <div className="mx-4 mt-2 p-2.5 rounded-lg bg-[#EAEDFF] text-[#00173B] text-[12px] font-bold">
          Loading fuel stations...
        </div>
      )}

      {stationsError && (
        <div className="mx-4 mt-2 p-2.5 rounded-lg bg-[#FFDAD6] text-[#93000A] text-[12px] font-semibold flex items-center justify-between gap-2">
          <span>API offline ({stationsError}) — showing cached stations.</span>
          <button type="button" onClick={reloadStations} className="underline font-bold shrink-0">
            Retry
          </button>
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
        userLocation={userLocation}
        selectedStationId={nearestStation?.id ?? null}
        onSelectStation={(st) => setSelectedStation(st)}
        onSelectPending={(p) => setSelectedPending(p)}
        onRecenter={retryGeolocation}
      />

      {filteredStations.length === 0 && stations.length > 0 && (
        <div className="mx-4 mt-3 p-3 rounded-xl bg-white border border-[#CBD5E1] text-[13px] text-[#44474F]">
          No known stations within {zone.center ? "3" : "5"} km.{" "}
          <Link href="/location" className="font-bold text-[#00173B] underline">
            Pick another area
          </Link>{" "}
          or{" "}
          <Link href="/add" className="font-bold text-[#00173B] underline">
            add a missing station
          </Link>
          .
        </div>
      )}

      {/* Selected Station Preview Card */}
      {nearestStation && (
        <StationQuickCard
          station={nearestStation}
          entry={liveDoc[nearestStation.id]}
          fuel={fuel}
          userLocation={userLocation}
          onOpenDetails={() => setDetailStation(nearestStation)}
          onOpenReport={() => {
            if (!isAuthenticated) {
              promptLogin(`/?station=${nearestStation.id}`, "report fuel availability");
              return;
            }
            setReportTarget({ station: nearestStation, fuel });
          }}
        />
      )}

      {/* Modals & Sheets */}
      <StationDetailSheet
        station={detailStation}
        entry={detailStation ? liveDoc[detailStation.id] : undefined}
        userLocation={userLocation}
        onClose={() => setDetailStation(null)}
        onOpenReport={(f) => {
          if (!isAuthenticated) {
            promptLogin("/", "report fuel availability");
            return;
          }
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


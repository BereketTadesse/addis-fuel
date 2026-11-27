"use client";

import React, { useMemo, useState } from "react";
import { useFuel } from "@/components/FuelProvider";
import { ADDIS_CENTER, formatDistanceKm, haversineMeters } from "@/lib/geo";
import { stationStatus } from "@/lib/status";
import { FuelStatusBadge, StatusIcon } from "@/components/station/FuelStatusBadge";
import { StationDetailSheet } from "@/components/station/StationDetailSheet";
import { ReportStatusModal } from "@/components/station/ReportStatusModal";
import type { FuelType, Station } from "@/lib/types";

export default function StationListPage() {
  const { stations, liveDoc, fuel, userLocation, reportStatus } = useFuel();
  const [hasFuelOnly, setHasFuelOnly] = useState(false);
  const [detailStation, setDetailStation] = useState<Station | null>(null);
  const [reportTarget, setReportTarget] = useState<{ station: Station; fuel: FuelType } | null>(
    null
  );
  const [votedIds, setVotedIds] = useState<Record<string, boolean>>({});

  const loc = userLocation ?? ADDIS_CENTER;

  const sortedStations = useMemo(() => {
    const withMeta = stations.map((station) => {
      const distance = haversineMeters(loc.lat, loc.lng, station.lat, station.lng);
      const computed = stationStatus(liveDoc[station.id]?.[fuel] ?? []);
      return { station, distance, computed };
    });

    withMeta.sort((a, b) => a.distance - b.distance);
    if (hasFuelOnly) {
      return withMeta.filter((item) => item.computed.status === "available");
    }
    return withMeta;
  }, [stations, liveDoc, fuel, loc.lat, loc.lng, hasFuelOnly]);

  const handleQuickConfirm = async (
    e: React.MouseEvent,
    station: Station,
    status: "available" | "queue" | "empty"
  ) => {
    e.stopPropagation();
    if (votedIds[station.id]) return;
    setVotedIds((prev) => ({ ...prev, [station.id]: true }));
    await reportStatus(station.id, fuel, status).catch(() => {});
  };

  return (
    <div className="flex flex-col w-full px-4 pt-3 pb-6 gap-3">
      {/* Filter Bar */}
      <div className="flex items-center justify-between gap-2">
        <button
          type="button"
          aria-pressed={hasFuelOnly}
          onClick={() => setHasFuelOnly((v) => !v)}
          className={`min-h-[48px] px-4 rounded-full border text-[13px] font-bold flex items-center gap-1.5 transition-colors ${
            hasFuelOnly
              ? "bg-[#00173B] text-white border-[#00173B]"
              : "bg-white text-[#131B2E] border-[#CBD5E1]"
          }`}
        >
          <span>✓</span>
          <span>Has fuel only</span>
        </button>
        <span className="text-[13px] font-bold text-[#44474F] tabular-nums">
          {sortedStations.length} nearby {sortedStations.length === 1 ? "station" : "stations"}
        </span>
      </div>

      {/* Station Cards */}
      <div className="flex flex-col gap-3">
        {sortedStations.map(({ station, distance, computed }) => {
          const isStale = computed.status === "unknown";
          const iconBg =
            computed.status === "available"
              ? "bg-[#15803D]"
              : computed.status === "queue"
              ? "bg-[#D97706]"
              : computed.status === "empty"
              ? "bg-[#DC2626]"
              : "bg-[#64748B]";

          const iconName =
            computed.status === "available"
              ? "check"
              : computed.status === "queue"
              ? "clock"
              : computed.status === "empty"
              ? "ban"
              : "help";

          return (
            <article
              key={station.id}
              onClick={() => setDetailStation(station)}
              className={`w-full bg-white border border-[#CBD5E1] rounded-xl p-4 flex flex-col gap-3 cursor-pointer active:scale-[0.99] transition-transform ${
                isStale ? "opacity-85" : ""
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-start gap-3 min-w-0">
                  <div
                    className={`w-10 h-10 rounded-full ${iconBg} text-white flex items-center justify-center shrink-0 mt-0.5`}
                  >
                    <StatusIcon iconName={iconName} className="w-5 h-5" />
                  </div>
                  <div className="flex flex-col min-w-0">
                    <h2 className="text-[17px] font-bold text-[#131B2E] leading-snug truncate">
                      {station.name}
                    </h2>
                    <span className="text-[13px] text-[#44474F] truncate">
                      {station.brand}
                      {station.subCity ? ` • ${station.subCity}` : ""}
                    </span>
                  </div>
                </div>
                <span className="text-[14px] font-bold text-[#00173B] bg-[#EAEDFF] px-2.5 py-1 rounded-lg shrink-0 tabular-nums">
                  {formatDistanceKm(distance)}
                </span>
              </div>

              <FuelStatusBadge
                computed={computed}
                rightSlot={
                  !isStale ? (
                    <button
                      type="button"
                      onClick={(e) =>
                        handleQuickConfirm(
                          e,
                          station,
                          computed.status === "available" ||
                            computed.status === "queue" ||
                            computed.status === "empty"
                            ? computed.status
                            : "available"
                        )
                      }
                      className="min-h-[34px] px-2.5 rounded-md bg-white/20 text-white text-[12px] font-bold flex items-center gap-1 shrink-0 tabular-nums"
                    >
                      <span>👍</span>
                      <span>{computed.reportCount + (votedIds[station.id] ? 1 : 0)}</span>
                    </button>
                  ) : undefined
                }
              />
            </article>
          );
        })}

        {sortedStations.length === 0 && (
          <div className="bg-white border border-[#CBD5E1] rounded-xl p-8 text-center flex flex-col items-center gap-2">
            <p className="text-[15px] font-bold text-[#131B2E]">No stations match your filter.</p>
            <button
              type="button"
              onClick={() => setHasFuelOnly(false)}
              className="min-h-[44px] px-4 rounded-lg bg-[#00173B] text-white text-[13px] font-bold"
            >
              Show All Stations
            </button>
          </div>
        )}
      </div>

      <StationDetailSheet
        station={detailStation}
        entry={detailStation ? liveDoc[detailStation.id] : undefined}
        userLocation={loc}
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
    </div>
  );
}


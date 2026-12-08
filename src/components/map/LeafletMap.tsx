"use client";

import React, { useEffect, useRef, useState } from "react";
import type L from "leaflet";
import type { FuelType, LiveCityDoc, PendingStation, Station } from "@/lib/types";
import { formatRelativeAge, stationStatus, STATUS_META } from "@/lib/status";
import { escapeHtml } from "@/lib/html";

interface LeafletMapProps {
  stations: Station[];
  pendingStations: PendingStation[];
  liveDoc: LiveCityDoc;
  fuel: FuelType;
  center: { lat: number; lng: number };
  userLocation: { lat: number; lng: number };
  selectedStationId: string | null;
  onSelectStation: (station: Station) => void;
  onSelectPending: (pending: PendingStation) => void;
  onRecenter?: () => Promise<boolean> | void;
}

export function LeafletMap({
  stations,
  pendingStations,
  liveDoc,
  fuel,
  center,
  userLocation,
  selectedStationId,
  onSelectStation,
  onSelectPending,
  onRecenter,
}: LeafletMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const markersLayerRef = useRef<L.LayerGroup | null>(null);
  const leafletRef = useRef<typeof L | null>(null);
  const userMovedMapRef = useRef(false);
  const [legendOpen, setLegendOpen] = useState(false);

  // Initialize Leaflet map once on client
  useEffect(() => {
    let cancelled = false;

    async function initMap() {
      if (!containerRef.current || mapRef.current) return;
      const leaflet = (await import("leaflet")).default;
      if (cancelled || !containerRef.current) return;
      leafletRef.current = leaflet;

      const map = leaflet.map(containerRef.current, {
        center: [center.lat, center.lng],
        zoom: 13,
        zoomControl: false,
      });

      const tileUrl =
        process.env.NEXT_PUBLIC_TILE_URL || "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png";

      leaflet
        .tileLayer(tileUrl, {
          attribution: "&copy; OpenStreetMap contributors",
          maxZoom: 19,
        })
        .addTo(map);

      markersLayerRef.current = leaflet.layerGroup().addTo(map);
      // Once the driver drags the map, stop pulling it back to their moving position
      map.on("dragstart", () => {
        userMovedMapRef.current = true;
      });
      mapRef.current = map;
    }

    initMap();
    return () => {
      cancelled = true;
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Pan map when center prop changes. When the center is simply the driver's own (moving)
  // position, skip the pan if they have dragged the map away; a chosen area always pans.
  useEffect(() => {
    const followingDriver = center.lat === userLocation.lat && center.lng === userLocation.lng;
    if (followingDriver && userMovedMapRef.current) return;
    if (mapRef.current) {
      mapRef.current.setView([center.lat, center.lng], mapRef.current.getZoom(), { animate: true });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [center.lat, center.lng]);

  // Render station & pending markers whenever data/fuel/selection changes
  useEffect(() => {
    const leaflet = leafletRef.current;
    const layer = markersLayerRef.current;
    if (!leaflet || !layer) return;

    layer.clearLayers();

    // User location marker
    const userIcon = leaflet.divIcon({
      className: "leaflet-div-icon",
      html: `<div style="position:relative;width:24px;height:24px;display:flex;align-items:center;justify-content:center;">
        <div style="width:16px;height:16px;border-radius:9999px;background:#00173B;border:3px solid #FFFFFF;box-shadow:0 2px 6px rgba(0,0,0,0.3);"></div>
      </div>`,
      iconSize: [24, 24],
      iconAnchor: [12, 12],
    });
    leaflet.marker([userLocation.lat, userLocation.lng], { icon: userIcon, interactive: false }).addTo(layer);

    // Approved stations
    for (const st of stations) {
      const reports = liveDoc[st.id]?.[fuel] ?? [];
      const computed = stationStatus(reports);
      const meta = STATUS_META[computed.status];
      const isSelected = st.id === selectedStationId;
      const shortName = escapeHtml(st.name.split(" - ")[0].slice(0, 14));
      const ageLabel = computed.newestReportAt ? formatRelativeAge(computed.newestReportAt) : "4h+";
      const opacity = computed.faded ? "0.75" : "1";
      const ring = isSelected ? "box-shadow:0 0 0 3px #00173B, 0 4px 12px rgba(0,0,0,0.25);" : "box-shadow:0 2px 6px rgba(0,0,0,0.22);";

      const iconHtml = `
        <div style="display:flex;flex-direction:column;align-items:center;opacity:${opacity};cursor:pointer;">
          <div style="display:flex;align-items:center;gap:4px;background:${meta.bgHex};color:#FFFFFF;padding:4px 8px;border-radius:9999px;border:2px solid #FFFFFF;font-family:Inter,sans-serif;font-size:11px;font-weight:700;white-space:nowrap;${ring}">
            <span>${shortName} • ${ageLabel}</span>
          </div>
          <div style="width:0;height:0;border-left:6px solid transparent;border-right:6px solid transparent;border-top:7px solid ${meta.bgHex};margin-top:-1px;"></div>
        </div>
      `;

      const icon = leaflet.divIcon({
        className: "leaflet-div-icon",
        html: iconHtml,
        iconSize: [140, 36],
        iconAnchor: [70, 36],
      });

      const marker = leaflet.marker([st.lat, st.lng], { icon });
      marker.on("click", () => onSelectStation(st));
      marker.addTo(layer);
    }

    // Pending stations (waiting for 3 confirmations; live ones are already in `stations`)
    for (const p of pendingStations) {
      const iconHtml = `
        <div style="display:flex;flex-direction:column;align-items:center;cursor:pointer;">
          <div style="background:#FFFFFF;color:#D97706;border:2px dashed #D97706;border-radius:9999px;padding:3px 8px;font-family:Inter,sans-serif;font-size:11px;font-weight:800;white-space:nowrap;box-shadow:0 2px 6px rgba(0,0,0,0.2);">
            ⏳ ${escapeHtml(p.name.slice(0, 14))} (${p.confirmedBy.length}/3)
          </div>
        </div>
      `;
      const icon = leaflet.divIcon({
        className: "leaflet-div-icon",
        html: iconHtml,
        iconSize: [150, 30],
        iconAnchor: [75, 15],
      });
      const marker = leaflet.marker([p.lat, p.lng], { icon });
      marker.on("click", () => onSelectPending(p));
      marker.addTo(layer);
    }
  }, [stations, pendingStations, liveDoc, fuel, selectedStationId, userLocation, onSelectStation, onSelectPending]);

  const handleRecenter = async () => {
    userMovedMapRef.current = false;
    if (onRecenter) {
      await onRecenter();
    }
    if (mapRef.current) {
      mapRef.current.setView([userLocation.lat, userLocation.lng], 14, { animate: true });
    }
  };

  return (
    <div className="relative w-full h-[54vh] min-h-[340px] bg-[#EEF3F9] border-b border-[#CBD5E1]">
      <div ref={containerRef} className="w-full h-full z-10" />

      {/* Top-Right Recenter Button */}
      <div className="absolute right-3 top-3 z-20 flex flex-col gap-2">
        <button
          type="button"
          onClick={handleRecenter}
          title="Recenter near me"
          className="w-12 h-12 bg-white border border-[#CBD5E1] text-[#00173B] rounded-lg flex items-center justify-center shadow-sm active:scale-95 transition-transform"
        >
          <svg className="w-6 h-6" viewBox="0 0 24 24" fill="currentColor">
            <path d="M12 8c-2.21 0-4 1.79-4 4s1.79 4 4 4 4-1.79 4-4-1.79-4-4-4zm8.94 3A8.994 8.994 0 0 0 13 3.06V1h-2v2.06A8.994 8.994 0 0 0 3.06 11H1v2h2.06A8.994 8.994 0 0 0 11 20.94V23h2v-2.06A8.994 8.994 0 0 0 20.94 13H23v-2h-2.06zM12 19c-3.87 0-7-3.13-7-7s3.13-7 7-7 7 3.13 7 7-3.13 7-7 7z" />
          </svg>
        </button>
      </div>

      {/* Collapsible Bottom-Left Status Guide */}
      <div className="absolute left-3 bottom-4 z-20 max-w-[205px]">
        <div className="bg-white border border-[#CBD5E1] rounded-lg p-2 shadow-sm">
          <button
            type="button"
            onClick={() => setLegendOpen((v) => !v)}
            className="w-full flex items-center justify-between gap-2 text-left text-[12px] font-bold text-[#00173B] uppercase"
          >
            <span>Status Guide</span>
            <span>{legendOpen ? "▲" : "▼"}</span>
          </button>
          {legendOpen && (
            <div className="flex flex-col gap-1.5 pt-2 text-[11px] font-medium text-[#131B2E]">
              <div className="flex items-center gap-2">
                <span className="w-3 h-3 rounded-sm bg-[#15803D] shrink-0" />
                <span>Has Fuel</span>
              </div>
              <div className="flex items-center gap-2">
                <span className="w-3 h-3 rounded-sm bg-[#D97706] shrink-0" />
                <span>Long Queue</span>
              </div>
              <div className="flex items-center gap-2">
                <span className="w-3 h-3 rounded-sm bg-[#DC2626] shrink-0" />
                <span>Empty</span>
              </div>
              <div className="flex items-center gap-2">
                <span className="w-3 h-3 rounded-sm bg-[#64748B] shrink-0" />
                <span>No report in 4h</span>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}


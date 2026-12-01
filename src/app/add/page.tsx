"use client";

import React, { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import type L from "leaflet";
import { useFuel } from "@/components/FuelProvider";
import { useAuth } from "@/components/AuthProvider";
import { ADDIS_CENTER, isDuplicateStation } from "@/lib/geo";

const BRANDS = [
  "TotalEnergies",
  "NOC",
  "OLA Energy",
  "Yetebaberut (YBP)",
  "Gomeju",
  "Taf",
  "Shell",
  "Kobil",
  "Other",
];

export default function AddStationPage() {
  const router = useRouter();
  const { stations, pendingStations, userLocation, retryGeolocation, addStation, fuel } = useFuel();
  const { isAuthenticated, promptLogin } = useAuth();
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [coords, setCoords] = useState<{ lat: number; lng: number }>(
    userLocation ?? ADDIS_CENTER
  );
  const [name, setName] = useState("");
  const [brand, setBrand] = useState("TotalEnergies");
  const [fuelCodes, setFuelCodes] = useState<string[]>([]);
  const [initialStatus, setInitialStatus] = useState<"available" | "queue">("available");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [statusWarning, setStatusWarning] = useState<string | null>(null);

  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);

  useEffect(() => {
    if (step !== 1) return;
    let cancelled = false;

    async function initPinMap() {
      if (!mapContainerRef.current || mapRef.current) return;
      const leaflet = (await import("leaflet")).default;
      if (cancelled || !mapContainerRef.current) return;

      const map = leaflet.map(mapContainerRef.current, {
        center: [coords.lat, coords.lng],
        zoom: 16,
        zoomControl: false,
      });

      const tileUrl =
        process.env.NEXT_PUBLIC_TILE_URL || "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png";
      leaflet.tileLayer(tileUrl, { maxZoom: 19 }).addTo(map);

      map.on("moveend", () => {
        const c = map.getCenter();
        setCoords({ lat: Number(c.lat.toFixed(5)), lng: Number(c.lng.toFixed(5)) });
      });
      map.on("click", (ev) => {
        map.panTo(ev.latlng);
      });

      mapRef.current = map;
    }

    initPinMap();
    return () => {
      cancelled = true;
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (!isAuthenticated) {
      promptLogin("/add", "submit a missing fuel station");
      return;
    }

    if (!name.trim()) {
      setError("Please enter a station name.");
      return;
    }

    if (isDuplicateStation(coords.lat, coords.lng, stations, pendingStations, 50)) {
      setError(
        "A fuel station already exists within 50 meters of this spot. Please check the map."
      );
      return;
    }

    setSubmitting(true);
    try {
      const result = await addStation({
        name: name.trim(),
        brand,
        lat: coords.lat,
        lng: coords.lng,
        initialStatus,
        fuel,
        fuelCodes,
      });
      setStatusWarning(result.reportError);
      setStep(3);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not submit station.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex flex-col w-full px-4 pt-3 pb-8 gap-3">
      {/* Stepper */}
      <div className="grid grid-cols-3 gap-1 bg-[#E2E7FF] p-1 rounded-xl border border-[#CBD5E1]">
        {[
          { num: 1, label: "1: Pin Map" },
          { num: 2, label: "2: Details" },
          { num: 3, label: "3: Success" },
        ].map((item) => (
          <div
            key={item.num}
            className={`min-h-[40px] rounded-lg flex items-center justify-center text-[12px] font-bold ${
              step === item.num ? "bg-[#00173B] text-white" : "text-[#44474F]"
            }`}
          >
            {item.label}
          </div>
        ))}
      </div>

      {step === 1 && (
        <div className="flex flex-col gap-3">
          <div className="bg-white border border-[#CBD5E1] rounded-xl p-3 flex items-center justify-between gap-2">
            <div>
              <h1 className="text-[16px] font-bold text-[#131B2E]">ቦታውን ይምረጡ (Set Location)</h1>
              <p className="text-[12px] text-[#44474F]">Drag or tap map to position station</p>
            </div>
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={async () => {
                  const ok = await retryGeolocation();
                  if (ok && mapRef.current) {
                    mapRef.current.setView([userLocation.lat, userLocation.lng], 16, {
                      animate: true,
                    });
                  }
                }}
                className="min-h-[36px] px-2.5 rounded-lg bg-[#EAEDFF] text-[#00173B] text-[11px] font-bold"
              >
                📍 Use GPS
              </button>
              <button
                type="button"
                onClick={() => router.push("/")}
                className="min-w-[40px] min-h-[40px] text-[#44474F] font-bold"
              >
                ✕
              </button>
            </div>
          </div>

          <div className="relative w-full h-[50vh] min-h-[300px] rounded-xl overflow-hidden border border-[#CBD5E1]">
            <div ref={mapContainerRef} className="w-full h-full z-10" />
            {/* Fixed Center Crosshair */}
            <div className="absolute inset-0 flex items-center justify-center pointer-events-none z-20">
              <div className="flex flex-col items-center -mt-6">
                <div className="bg-[#00173B] text-white px-3 py-1 rounded-full text-[11px] font-bold shadow-md">
                  ⛽ NEW STATION
                </div>
                <div className="w-0 h-0 border-l-[6px] border-l-transparent border-r-[6px] border-r-transparent border-t-[8px] border-t-[#00173B]" />
              </div>
            </div>
            <div className="absolute bottom-3 left-3 right-3 z-20 bg-white border border-[#CBD5E1] rounded-lg p-2.5 text-[12px]">
              <span className="font-bold text-[#00173B] block">Selected Coordinates</span>
              <span className="text-[#44474F] tabular-nums">
                {coords.lat.toFixed(5)}° N, {coords.lng.toFixed(5)}° E
              </span>
            </div>
          </div>

          <button
            type="button"
            onClick={() => setStep(2)}
            className="min-h-[48px] w-full bg-[#0F2C59] hover:bg-[#00173B] text-white font-bold text-[15px] rounded-lg"
          >
            ✓ ቦታውን አረጋግጥ (Confirm Location)
          </button>
        </div>
      )}

      {step === 2 && (
        <form
          onSubmit={handleSubmit}
          className="bg-white border border-[#CBD5E1] rounded-xl p-4 flex flex-col gap-4"
        >
          <div className="flex items-center justify-between">
            <h1 className="text-[18px] font-bold text-[#131B2E]">Station Details (ዝርዝር መረጃ)</h1>
            <button
              type="button"
              onClick={() => setStep(1)}
              className="text-[12px] font-bold text-[#0F2C59] underline"
            >
              Change Pin
            </button>
          </div>

          <div className="flex flex-col gap-1">
            <div className="flex items-center justify-between text-[13px] font-bold">
              <label htmlFor="station-name">የማደያው ስም (Station Name) *</label>
              <span className="text-[#44474F] tabular-nums">{name.length} / 60</span>
            </div>
            <input
              id="station-name"
              type="text"
              maxLength={60}
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. NOC Wollo Sefer"
              className="w-full min-h-[48px] px-3 bg-[#F2F3FF] border border-[#CBD5E1] rounded-lg text-[15px] focus:outline-none focus:border-2 focus:border-[#0F2C59]"
            />
          </div>

          <div className="flex flex-col gap-1">
            <label htmlFor="station-brand" className="text-[13px] font-bold">
              የነዳጅ ኩባንያ (Fuel Brand) *
            </label>
            <select
              id="station-brand"
              value={brand}
              onChange={(e) => setBrand(e.target.value)}
              className="w-full min-h-[48px] px-3 bg-[#F2F3FF] border border-[#CBD5E1] rounded-lg text-[15px]"
            >
              {BRANDS.map((b) => (
                <option key={b} value={b}>
                  {b}
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-col gap-1.5">
            <span className="text-[13px] font-bold">Supported Fuel Types (if known)</span>
            <div className="grid grid-cols-2 gap-2">
              {[
                { code: "petrol", label: "⛽ Benzine (Petrol)" },
                { code: "diesel", label: "🛢️ Nafta (Diesel)" },
              ].map((ft) => {
                const checked = fuelCodes.includes(ft.code);
                return (
                  <button
                    key={ft.code}
                    type="button"
                    onClick={() =>
                      setFuelCodes((prev) =>
                        prev.includes(ft.code)
                          ? prev.filter((c) => c !== ft.code)
                          : [...prev, ft.code]
                      )
                    }
                    className={`min-h-[44px] px-3 rounded-lg border text-[12px] font-bold ${
                      checked
                        ? "bg-[#0F2C59] text-white border-[#0F2C59]"
                        : "bg-white text-[#131B2E] border-[#CBD5E1]"
                    }`}
                  >
                    {ft.label}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex flex-col gap-1.5">
            <span className="text-[13px] font-bold">
              Current {fuel === "benzine" ? "Benzine" : "Nafta"} Status at Site
            </span>
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                onClick={() => setInitialStatus("available")}
                className={`min-h-[48px] rounded-lg border text-[13px] font-bold ${
                  initialStatus === "available"
                    ? "bg-[#15803D] text-white border-[#15803D]"
                    : "bg-white text-[#131B2E] border-[#CBD5E1]"
                }`}
              >
                Fuel Available (አለ)
              </button>
              <button
                type="button"
                onClick={() => setInitialStatus("queue")}
                className={`min-h-[48px] rounded-lg border text-[13px] font-bold ${
                  initialStatus === "queue"
                    ? "bg-[#D97706] text-white border-[#D97706]"
                    : "bg-white text-[#131B2E] border-[#CBD5E1]"
                }`}
              >
                Long Queue (ሰልፍ)
              </button>
            </div>
          </div>

          {error && (
            <div className="p-3 rounded-lg bg-[#FFDAD6] text-[#93000A] text-[13px] font-semibold">
              {error}
            </div>
          )}

          <p className="text-[12px] text-[#44474F] bg-[#EAEDFF] p-3 rounded-lg">
            To prevent spam, new stations stay hidden until 3 drivers confirm they exist (or an
            admin approves them).
          </p>

          <button
            type="submit"
            disabled={submitting}
            className="min-h-[48px] w-full bg-[#00173B] hover:bg-[#0F2C59] text-white font-bold text-[15px] rounded-lg disabled:opacity-60"
          >
            {submitting ? "Submitting..." : "ማደያውን መዝግብ (Submit Station)"}
          </button>
        </form>
      )}

      {step === 3 && (
        <div className="bg-white border border-[#CBD5E1] rounded-xl p-6 flex flex-col items-center text-center gap-4">
          <div className="w-16 h-16 rounded-full bg-[#92F5A4] text-[#006D30] flex items-center justify-center text-[32px] font-bold">
            ✓
          </div>
          <div>
            <span className="text-[11px] font-bold uppercase text-[#15803D]">
              Submission Received
            </span>
            <h2 className="text-[22px] font-bold text-[#131B2E] mt-1">እናመሰግናለን! (Thanks!)</h2>
            <p className="text-[14px] text-[#44474F] mt-1">
              <strong>{name}</strong> has been queued for community verification.
            </p>
          </div>

          {statusWarning && (
            <div className="w-full p-3 rounded-lg bg-[#FFDCC3] text-[#2F1500] text-[12px] font-semibold text-left">
              The station was saved, but its fuel status was not: {statusWarning}
            </div>
          )}

          <div className="w-full bg-[#F2F3FF] p-3 rounded-xl border border-[#CBD5E1] text-left flex flex-col gap-2">
            <div className="flex items-center justify-between text-[13px] font-bold">
              <span>Community Trust Meter</span>
              <span className="bg-[#0F2C59] text-white px-2 py-0.5 rounded text-[11px]">
                1 of 3 Confirmed
              </span>
            </div>
            <div className="grid grid-cols-3 gap-1.5 h-2.5">
              <div className="bg-[#15803D] rounded-sm" />
              <div className="bg-[#CBD5E1] rounded-sm" />
              <div className="bg-[#CBD5E1] rounded-sm" />
            </div>
            <p className="text-[12px] text-[#44474F]">
              2 more nearby drivers must confirm this station before it goes live for everyone.
            </p>
          </div>

          <button
            type="button"
            onClick={() => router.push("/")}
            className="min-h-[48px] w-full bg-[#00173B] text-white font-bold text-[15px] rounded-lg"
          >
            ወደ ካርታው ተመለስ (Back to Map)
          </button>
        </div>
      )}
    </div>
  );
}


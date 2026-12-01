"use client";

import React, { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { useFuel } from "@/components/FuelProvider";
import { ADDIS_HUBS } from "@/lib/geo";

export default function LocationPickerPage() {
  const router = useRouter();
  const { selectHub, retryGeolocation, locationError } = useFuel();
  const [query, setQuery] = useState("");
  const [checkingGps, setCheckingGps] = useState(false);

  const filteredHubs = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return ADDIS_HUBS;
    return ADDIS_HUBS.filter(
      (h) => h.name.toLowerCase().includes(q) || h.subLabel.toLowerCase().includes(q)
    );
  }, [query]);

  const handleRetryGps = async () => {
    setCheckingGps(true);
    const ok = await retryGeolocation();
    setCheckingGps(false);
    if (ok) {
      router.push("/");
    }
  };

  const handlePickHub = (hub: (typeof ADDIS_HUBS)[number]) => {
    selectHub(hub);
    router.push("/");
  };

  return (
    <div className="px-4 pt-3 pb-8 flex flex-col gap-4 max-w-md mx-auto w-full">
      <div className="bg-[#F2F3FF] border border-[#CBD5E1] rounded-xl p-5 flex flex-col items-center text-center">
        <div className="w-14 h-14 rounded-full bg-[#DAE2FD] flex items-center justify-center text-[#0F2C59] text-[24px] mb-2">
          📍
        </div>
        <h1 className="text-[18px] font-bold text-[#131B2E]">Choose Your Location</h1>
        <p className="text-[14px] text-[#44474F] mt-1">
          Pick your nearby neighborhood to view fuel availability around you.
        </p>
        <button
          type="button"
          onClick={handleRetryGps}
          disabled={checkingGps}
          className="mt-4 min-h-[48px] px-5 bg-[#DAE2FD] hover:bg-[#CBD5E1] text-[#00173B] font-bold text-[13px] rounded-lg flex items-center justify-center gap-2 w-full sm:w-auto disabled:opacity-60"
        >
          <span>{checkingGps ? "Checking GPS..." : "Try location again"}</span>
        </button>
        {locationError && (
          <div className="mt-3 p-2.5 rounded-lg bg-[#FFDAD6] text-[#93000A] text-[12px] font-semibold w-full text-left">
            {locationError}
          </div>
        )}
      </div>

      {/* Search Box */}
      <div className="relative">
        <input
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search neighborhood..."
          className="w-full min-h-[48px] px-4 bg-white border border-[#CBD5E1] rounded-xl text-[14px] text-[#131B2E] focus:outline-none focus:border-2 focus:border-[#0F2C59]"
        />
        {query && (
          <button
            type="button"
            onClick={() => setQuery("")}
            className="absolute right-2 top-1/2 -translate-y-1/2 min-w-[36px] min-h-[36px] text-[#44474F] font-bold"
          >
            ✕
          </button>
        )}
      </div>

      <div className="flex items-center justify-between text-[11px] font-bold uppercase tracking-wider text-[#44474F]">
        <span>Select Addis Ababa Zone</span>
        <span className="text-[#15803D]">{ADDIS_HUBS.length} Hubs Active</span>
      </div>

      <div className="grid grid-cols-2 gap-2.5">
        {filteredHubs.map((hub) => (
          <button
            key={hub.id}
            type="button"
            onClick={() => handlePickHub(hub)}
            className="min-h-[64px] p-3 bg-white border border-[#CBD5E1] hover:border-[#0F2C59] active:bg-[#0F2C59] active:text-white rounded-xl flex items-center justify-between text-left transition-colors"
          >
            <div className="flex flex-col min-w-0 pr-1">
              <span className="text-[15px] font-bold truncate">{hub.name}</span>
              <span className="text-[11px] opacity-75 truncate">{hub.subLabel}</span>
            </div>
            <span className="text-[16px] shrink-0">›</span>
          </button>
        ))}
      </div>

      {filteredHubs.length === 0 && (
        <div className="py-6 text-center text-[14px] text-[#44474F]">
          No neighborhood matches your search.
        </div>
      )}

      <p className="text-[12px] text-[#44474F] text-center">
        You can enable location permissions anytime in your phone&apos;s browser settings.
      </p>
    </div>
  );
}


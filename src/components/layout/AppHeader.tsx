"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useFuel } from "@/components/FuelProvider";
import { useAuth } from "@/components/AuthProvider";

const SUBTITLE_BY_PATH: Record<string, string> = {
  "/": "Live Map",
  "/list": "Nearby List",
  "/add": "Add Station",
  "/location": "Choose Area",
  "/admin": "Admin",
  "/profile": "My Reputation",
};

export function AppHeader() {
  const pathname = usePathname();
  const { fuel, setFuel, lastUpdatedLabel, isRefreshing, refreshLive } = useFuel();
  const { isAuthenticated, user, profile, signOut } = useAuth();
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  const subtitle = SUBTITLE_BY_PATH[pathname] ?? "Addis Ababa";

  return (
    <header className="fixed top-0 left-0 right-0 z-50 pt-safe bg-[#FAF8FF] border-b border-[#CBD5E1]">
      <div className="max-w-2xl mx-auto px-4 py-2 flex flex-col gap-2">
        <div className="flex items-center justify-between gap-2">
          <Link href="/" className="flex items-center gap-2.5 min-w-0">
            <img src="/logo.svg" alt="Addis Fuel Tracker" className="w-8 h-8 rounded-lg shrink-0" />
            <div className="flex flex-col min-w-0">
              <span className="text-[13px] font-bold text-[#00173B] tracking-tight uppercase truncate">
                Addis Fuel Tracker
              </span>
              <span className="text-[11px] font-bold text-[#44474F] truncate">{subtitle}</span>
            </div>
          </Link>

          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={refreshLive}
              className="min-h-[40px] px-3 bg-[#E2E7FF] hover:bg-[#DAE2FD] text-[#00173B] flex items-center gap-1.5 rounded-full text-[11px] font-bold active:scale-95 transition-transform"
              title="Refresh live fuel status"
            >
              <svg
                className={`w-3.5 h-3.5 text-[#15803D] ${isRefreshing ? "animate-spin" : ""}`}
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.5"
              >
                <path d="M21 12a9 9 0 1 1-2.64-6.36" />
                <polyline points="21 3 21 9 15 9" />
              </svg>
              <span className="whitespace-nowrap tabular-nums">
                {mounted ? lastUpdatedLabel : "Syncing..."}
              </span>
            </button>

            <Link
              href="/location"
              aria-label="Choose location"
              className="w-9 h-9 rounded-full bg-[#0F2C59] text-white flex items-center justify-center shrink-0"
              title="Change neighborhood"
            >
              <svg className="w-4 h-4" viewBox="0 0 24 24" fill="currentColor">
                <path d="M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7zm0 9.5a2.5 2.5 0 1 1 0-5 2.5 2.5 0 0 1 0 5z" />
              </svg>
            </Link>

            {mounted && isAuthenticated ? (
              <div className="flex items-center gap-1.5">
                <Link
                  href="/profile"
                  className="min-h-[36px] px-2.5 rounded-full bg-[#E2E7FF] text-[#00173B] text-[11px] font-bold flex items-center whitespace-nowrap"
                  title="View your trust score and reputation"
                >
                  ★ {(profile?.trust_score ?? 0.5).toFixed(2)}
                </Link>
                <button
                  type="button"
                  onClick={() => signOut()}
                  className="min-h-[36px] px-2.5 rounded-full bg-white border border-[#CBD5E1] text-[#00173B] text-[11px] font-bold truncate max-w-[90px]"
                  title={`Signed in as ${profile?.display_name || user?.email || "Driver"} — click to sign out`}
                >
                  Sign out
                </button>
              </div>
            ) : (
              <Link
                href="/auth"
                className="min-h-[36px] px-3 rounded-full bg-[#00173B] text-white text-[11px] font-bold flex items-center whitespace-nowrap"
              >
                Login / Register
              </Link>
            )}
          </div>
        </div>

        {/* Fuel Type Segmented Toggle */}
        <div className="grid grid-cols-2 gap-1 bg-[#EAEDFF] p-1 rounded-lg border border-[#CBD5E1]">
          <button
            type="button"
            onClick={() => setFuel("benzine")}
            className={`min-h-[44px] w-full flex items-center justify-center gap-1.5 rounded-md text-[13px] font-bold transition-colors ${
              fuel === "benzine"
                ? "bg-[#00173B] text-white"
                : "bg-transparent text-[#44474F] hover:bg-[#E2E7FF]"
            }`}
          >
            <span>⛽</span>
            <span>Benzine (Petrol)</span>
          </button>
          <button
            type="button"
            onClick={() => setFuel("nafta")}
            className={`min-h-[44px] w-full flex items-center justify-center gap-1.5 rounded-md text-[13px] font-bold transition-colors ${
              fuel === "nafta"
                ? "bg-[#00173B] text-white"
                : "bg-transparent text-[#44474F] hover:bg-[#E2E7FF]"
            }`}
          >
            <span>🛢️</span>
            <span>Nafta (Diesel)</span>
          </button>
        </div>
      </div>
    </header>
  );
}


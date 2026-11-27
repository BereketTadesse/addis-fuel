"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";

export function AddStationFab() {
  const pathname = usePathname();
  if (pathname === "/add" || pathname === "/admin") return null;

  return (
    <div className="fixed bottom-22 right-4 z-40 pb-safe">
      <Link
        href="/add"
        className="min-h-[48px] px-4 bg-[#00173B] hover:bg-[#0F2C59] text-white rounded-full flex items-center justify-center gap-1.5 border border-white/20 shadow-md text-[14px] font-bold active:scale-95 transition-transform"
      >
        <svg className="w-5 h-5" viewBox="0 0 24 24" fill="currentColor">
          <path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm5 11h-4v4h-2v-4H7v-2h4V7h2v4h4v2z" />
        </svg>
        <span>Add Station</span>
      </Link>
    </div>
  );
}


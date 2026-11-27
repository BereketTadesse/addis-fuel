"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";

export function BottomNav() {
  const pathname = usePathname();
  const isMap = pathname === "/";
  const isList = pathname === "/list";

  return (
    <nav className="fixed bottom-0 left-0 right-0 z-50 pb-safe bg-[#FAF8FF] border-t border-[#CBD5E1]">
      <div className="flex justify-around items-center h-18 px-4 max-w-md mx-auto">
        <Link
          href="/"
          aria-current={isMap ? "page" : undefined}
          className={`flex flex-col items-center justify-center min-w-[72px] min-h-[48px] px-4 py-1.5 rounded-lg transition-colors ${
            isMap
              ? "bg-[#0F2C59] text-white font-bold"
              : "text-[#44474F] hover:text-[#131B2E] font-medium"
          }`}
        >
          <svg className="w-5 h-5" viewBox="0 0 24 24" fill="currentColor">
            <path d="M20.5 3l-.16.03L15 5.1 9 3 3.36 4.9c-.21.07-.36.25-.36.48V20.5c0 .28.22.5.5.5l.16-.03L9 18.9l6 2.1 5.64-1.9c.21-.07.36-.25.36-.48V3.5c0-.28-.22-.5-.5-.5zM15 19l-6-2.11V5l6 2.11V19z" />
          </svg>
          <span className="text-[12px] mt-0.5">Map</span>
        </Link>

        <Link
          href="/list"
          aria-current={isList ? "page" : undefined}
          className={`flex flex-col items-center justify-center min-w-[72px] min-h-[48px] px-4 py-1.5 rounded-lg transition-colors ${
            isList
              ? "bg-[#0F2C59] text-white font-bold"
              : "text-[#44474F] hover:text-[#131B2E] font-medium"
          }`}
        >
          <svg className="w-5 h-5" viewBox="0 0 24 24" fill="currentColor">
            <path d="M4 10.5c-.83 0-1.5.67-1.5 1.5s.67 1.5 1.5 1.5 1.5-.67 1.5-1.5-.67-1.5-1.5-1.5zm0-6c-.83 0-1.5.67-1.5 1.5S3.17 7.5 4 7.5 5.5 6.83 5.5 6 4.83 4.5 4 4.5zm0 12c-.83 0-1.5.68-1.5 1.5s.68 1.5 1.5 1.5 1.5-.68 1.5-1.5-.67-1.5-1.5-1.5zM7 19h14v-2H7v2zm0-6h14v-2H7v2zm0-8v2h14V5H7z" />
          </svg>
          <span className="text-[12px] mt-0.5">List</span>
        </Link>
      </div>
    </nav>
  );
}


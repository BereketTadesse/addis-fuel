"use client";

import React from "react";
import type { ComputedStatus } from "@/lib/types";
import { formatRelativeAge, STATUS_META } from "@/lib/status";

interface FuelStatusBadgeProps {
  computed: ComputedStatus;
  compact?: boolean;
  rightSlot?: React.ReactNode;
}

export function StatusIcon({
  iconName,
  className = "w-5 h-5",
}: {
  iconName: "check" | "clock" | "ban" | "help";
  className?: string;
}) {
  if (iconName === "check") {
    return (
      <svg className={className} viewBox="0 0 24 24" fill="currentColor">
        <path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm-2 15l-5-5 1.41-1.41L10 14.17l7.59-7.59L19 8l-9 9z" />
      </svg>
    );
  }
  if (iconName === "clock") {
    return (
      <svg className={className} viewBox="0 0 24 24" fill="currentColor">
        <path d="M11.99 2C6.47 2 2 6.48 2 12s4.47 10 9.99 10C17.52 22 22 17.52 22 12S17.52 2 11.99 2zM12 20c-4.42 0-8-3.58-8-8s3.58-8 8-8 8 3.58 8 8-3.58 8-8 8zm.5-13H11v6l5.25 3.15.75-1.23-4.5-2.67z" />
      </svg>
    );
  }
  if (iconName === "ban") {
    return (
      <svg className={className} viewBox="0 0 24 24" fill="currentColor">
        <path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zM4 12c0-4.42 3.58-8 8-8 1.85 0 3.55.63 4.9 1.69L5.69 16.9C4.63 15.55 4 13.85 4 12zm8 8c-1.85 0-3.55-.63-4.9-1.69L18.31 7.1C19.37 8.45 20 10.15 20 12c0 4.42-3.58 8-8 8z" />
      </svg>
    );
  }
  return (
    <svg className={className} viewBox="0 0 24 24" fill="currentColor">
      <path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 17h-2v-2h2v2zm2.07-7.75l-.9.92C13.45 12.9 13 13.5 13 15h-2v-.5c0-1.1.45-2.1 1.17-2.83l1.24-1.26c.37-.36.59-.86.59-1.41 0-1.1-.9-2-2-2s-2 .9-2 2H8c0-2.21 1.79-4 4-4s4 1.79 4 4c0 .88-.36 1.68-.93 2.25z" />
    </svg>
  );
}

export function FuelStatusBadge({ computed, compact = false, rightSlot }: FuelStatusBadgeProps) {
  const meta = STATUS_META[computed.status];
  const ageText = computed.newestReportAt
    ? `Updated ${formatRelativeAge(computed.newestReportAt)}`
    : "No reports in 4h";

  return (
    <div
      className={`w-full rounded-md px-3 py-2 flex items-center justify-between gap-2 ${meta.bgClass} ${
        meta.textClass
      } ${computed.faded ? "opacity-75" : ""} ${compact ? "min-h-[36px]" : "min-h-[44px]"}`}
    >
      <div className="flex items-center gap-2 min-w-0">
        <StatusIcon iconName={meta.iconName} className="w-5 h-5 shrink-0" />
        <div className="flex flex-col leading-tight min-w-0">
          <span className="text-[13px] font-bold uppercase tracking-wide truncate">
            {meta.label}
            {computed.conflict ? " • Reports conflict" : ""}
          </span>
          {!compact && (
            <span className="text-[11px] font-medium opacity-90 truncate">
              {ageText}
              {computed.reportCount > 0 ? ` • ${computed.reportCount} recent reports` : ""}
            </span>
          )}
        </div>
      </div>
      {rightSlot}
    </div>
  );
}


import type {
  CompactReport,
  ComputedStatus,
  DisplayStatus,
  ReportCode,
  ReportStatus,
} from "./types";

const CODE_TO_STATUS: Record<ReportCode, ReportStatus> = {
  a: "available",
  q: "queue",
  e: "empty",
};

const STATUS_TO_CODE: Record<ReportStatus, ReportCode> = {
  available: "a",
  queue: "q",
  empty: "e",
};

export function toReportCode(status: ReportStatus): ReportCode {
  return STATUS_TO_CODE[status];
}

/**
 * Computes a station's weighted fuel status from reports in the last 4 hours.
 * Mirrors the exact algorithm in project-documentation.md:
 * - 0–30 min: weight 1.0 (full color)
 * - 30–90 min: weight 0.6 (full color)
 * - 90–240 min: weight 0.3 (faded color)
 * - >240 min: weight 0 (ignored -> unknown / gray)
 * - Conflict if top status has <= 60% of total weight.
 */
export function stationStatus(
  reports: CompactReport[] = [],
  now: number = Date.now()
): ComputedStatus {
  const weights: Record<ReportCode, number> = { a: 0, q: 0, e: 0 };
  const counts: Record<ReportCode, number> = { a: 0, q: 0, e: 0 };
  let newestMs = 0;
  let newestReportAt: string | null = null;
  let activeReports = 0;

  for (const r of reports) {
    const ts = new Date(r.t).getTime();
    if (Number.isNaN(ts)) continue;
    if (ts > newestMs) {
      newestMs = ts;
      newestReportAt = r.t;
    }

    const ageMin = Math.max(0, (now - ts) / 60000);
    const w = ageMin < 30 ? 1 : ageMin < 90 ? 0.6 : ageMin < 240 ? 0.3 : 0;
    if (w > 0 && (r.s === "a" || r.s === "q" || r.s === "e")) {
      weights[r.s] += w;
      counts[r.s] += 1;
      activeReports += 1;
    }
  }

  const total = weights.a + weights.q + weights.e;
  if (total === 0) {
    return {
      status: "unknown",
      conflict: false,
      faded: false,
      newestReportAt,
      reportCount: 0,
      counts,
      confirmRatio: 0,
    };
  }

  const top = (Object.keys(weights) as ReportCode[]).sort(
    (x, y) => weights[y] - weights[x]
  )[0];
  const ratio = weights[top] / total;
  const newestAgeMin = (now - newestMs) / 60000;

  return {
    status: CODE_TO_STATUS[top],
    conflict: ratio <= 0.6,
    faded: newestAgeMin >= 90 && newestAgeMin < 240,
    newestReportAt,
    reportCount: activeReports,
    counts,
    confirmRatio: Math.round(ratio * 100),
  };
}

export function formatRelativeAge(isoTime: string | null, now: number = Date.now()): string {
  if (!isoTime) return "No reports";
  const ts = new Date(isoTime).getTime();
  if (Number.isNaN(ts)) return "No reports";
  const diffMin = Math.max(0, Math.floor((now - ts) / 60000));
  if (diffMin < 1) return "Just now";
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  return `${Math.floor(diffHr / 24)}d ago`;
}

export const STATUS_META: Record<
  DisplayStatus,
  {
    label: string;
    shortLabel: string;
    bgHex: string;
    bgClass: string;
    textClass: string;
    iconName: "check" | "clock" | "ban" | "help";
  }
> = {
  available: {
    label: "Has Fuel",
    shortLabel: "Available",
    bgHex: "#15803D",
    bgClass: "bg-[#15803D]",
    textClass: "text-white",
    iconName: "check",
  },
  queue: {
    label: "Long Queue",
    shortLabel: "Queue",
    bgHex: "#D97706",
    bgClass: "bg-[#D97706]",
    textClass: "text-white",
    iconName: "clock",
  },
  empty: {
    label: "Empty",
    shortLabel: "Empty",
    bgHex: "#DC2626",
    bgClass: "bg-[#DC2626]",
    textClass: "text-white",
    iconName: "ban",
  },
  unknown: {
    label: "No recent reports",
    shortLabel: "Stale",
    bgHex: "#64748B",
    bgClass: "bg-[#64748B]",
    textClass: "text-white",
    iconName: "help",
  },
};


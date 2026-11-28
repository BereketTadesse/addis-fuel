import type { CompactReport, FuelType, LiveStationEntry } from "./types";

export const REPORT_COOLDOWN_MS = 60_000;
export const MAX_REPORTS_PER_DAY = 30;
export const MAX_REPORTS_PER_FUEL = 5;
export const CONFIRMATIONS_TO_GO_LIVE = 3;

/**
 * UTC calendar day as an integer, e.g. 2026-11-28 -> 20261128.
 * firestore.rules computes the same value from request.time:
 *   request.time.year() * 10000 + request.time.month() * 100 + request.time.day()
 */
export function dayKey(date: Date = new Date()): number {
  return date.getUTCFullYear() * 10000 + (date.getUTCMonth() + 1) * 100 + date.getUTCDate();
}

/** Prepends a report to one fuel's list for a station and keeps only the newest 5. */
export function buildNextEntry(
  entry: LiveStationEntry | undefined,
  fuel: FuelType,
  report: CompactReport
): LiveStationEntry {
  const existing = entry ?? {};
  const next = [report, ...(existing[fuel] ?? [])].slice(0, MAX_REPORTS_PER_FUEL);
  return { ...existing, [fuel]: next };
}

export interface UserRateDoc {
  lastReportAtMs: number | null;
  day: number | null;
  reportsToday: number;
  banned: boolean;
}

/**
 * Client-side mirror of the rate-limit rules, so users get a clear message
 * instead of Firestore's generic "Missing or insufficient permissions".
 * Returns null when the report is allowed.
 */
export function rateLimitError(user: UserRateDoc | null, now: number = Date.now()): string | null {
  if (!user) return null;
  if (user.banned) return "Your account has been blocked from reporting.";
  if (user.lastReportAtMs !== null) {
    const waitMs = user.lastReportAtMs + REPORT_COOLDOWN_MS - now;
    if (waitMs > 0) {
      return `Please wait ${Math.ceil(waitMs / 1000)} seconds before sending another report.`;
    }
  }
  if (user.day === dayKey(new Date(now)) && user.reportsToday >= MAX_REPORTS_PER_DAY) {
    return `You've reached the limit of ${MAX_REPORTS_PER_DAY} reports today. Thank you for helping!`;
  }
  return null;
}

/** Turns Firebase errors into text a driver can act on. */
export function friendlyFirebaseError(err: unknown, fallback: string): string {
  const code =
    typeof err === "object" && err !== null && "code" in err ? String((err as { code: unknown }).code) : "";
  if (code.includes("permission-denied")) {
    return "The report was blocked. You may be sending reports too quickly (wait 60 seconds) or hit today's limit.";
  }
  if (code.includes("unavailable") || code.includes("network")) {
    return "No connection. Check your mobile data and try again.";
  }
  if (err instanceof Error && err.message && !code) return err.message;
  return fallback;
}

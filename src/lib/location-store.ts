/**
 * Remembers the driver's last known location in this browser only (localStorage).
 *
 * - Saved after every successful GPS fix or area choice.
 * - Tied to the signed-in account: a saved location is only reused by the same user (or by a
 *   guest for a guest location), so signing in, switching accounts or signing back in asks again.
 * - Expires after LOCATION_MAX_AGE_MS so a driver is not placed where they were days ago.
 * - Cleared on sign-out so a shared phone does not keep the previous driver's position.
 *
 * It is never sent to the backend. Reports and station votes still take a fresh GPS reading,
 * because the server checks the driver is actually at the station.
 */

const STORAGE_KEY = "addis_fuel_user_location_v1";
export const LOCATION_MAX_AGE_MS = 24 * 60 * 60 * 1000; // 24 hours

export interface StoredLocation {
  lat: number;
  lng: number;
  accuracy: number | null;
  source: "gps" | "hub";
  hubId: string | null;
  /** Supabase user id, or null for a guest. */
  userId: string | null;
  savedAt: number;
}

function isValid(value: unknown): value is StoredLocation {
  if (!value || typeof value !== "object") return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.lat === "number" &&
    typeof v.lng === "number" &&
    Number.isFinite(v.lat) &&
    Number.isFinite(v.lng) &&
    Math.abs(v.lat) <= 90 &&
    Math.abs(v.lng) <= 180 &&
    (v.source === "gps" || v.source === "hub") &&
    typeof v.savedAt === "number"
  );
}

/** Returns the saved location for this user, or null if there is none, it expired, or it belongs to someone else. */
export function loadStoredLocation(userId: string | null): StoredLocation | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    if (!isValid(parsed)) return null;
    if ((parsed.userId ?? null) !== (userId ?? null)) return null;
    if (Date.now() - parsed.savedAt > LOCATION_MAX_AGE_MS) return null;
    return parsed;
  } catch {
    return null;
  }
}

export function saveStoredLocation(location: Omit<StoredLocation, "savedAt">): void {
  if (typeof window === "undefined") return;
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...location, savedAt: Date.now() }));
  } catch {
    // Storage full or blocked (private mode): the app still works, it just asks again next visit.
  }
}

export function clearStoredLocation(): void {
  if (typeof window === "undefined") return;
  try {
    localStorage.removeItem(STORAGE_KEY);
  } catch {
    // ignore
  }
}

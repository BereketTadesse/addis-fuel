"use client";

import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type {
  AddisHub,
  FuelType,
  LiveCityDoc,
  PendingStation,
  QueueCondition,
  ReportStatus,
  ReportSubmissionInput,
  Station,
  StationFuelMeta,
} from "@/lib/types";
import { ADDIS_CENTER, ADDIS_HUBS, haversineMeters } from "@/lib/geo";
import { useAuth } from "@/components/AuthProvider";
import { clearStoredLocation, loadStoredLocation, saveStoredLocation } from "@/lib/location-store";
import { getDemoLiveDoc, getDemoPendingStations } from "@/lib/demo-data";
import { isFirebaseConfigured, loadFirebase } from "@/lib/firebase-config";
import { formatRelativeAge } from "@/lib/status";
import { CONFIRMATIONS_TO_GO_LIVE, friendlyFirebaseError } from "@/lib/reports";
import { apiFetch } from "@/lib/api";

/** Pending stations are read for this area around the user (one range query). */
const PENDING_FETCH_RADIUS_M = 10_000;
const LIVE_REFRESH_MS = 120_000;
/** While the map is open, update the driver's position only after they move this far. */
const FOLLOW_MIN_MOVE_M = 200;
/** Ignore GPS readings less precise than this while following (cell-tower guesses jump around). */
const FOLLOW_MAX_ACCURACY_M = 250;
const LIVE_CACHE_KEY = "addis_fuel_live_cache_v1";
const LIVE_TIME_KEY = "addis_fuel_live_time_v1";

/** Live-station id for a user-added station. Admins use the same id in stations.json. */
export function pendingToStationId(pendingId: string): string {
  return `usr_${pendingId}`;
}

export function isPendingLive(p: PendingStation): boolean {
  return p.approved || p.confirmedBy.length >= CONFIRMATIONS_TO_GO_LIVE;
}

interface AddStationResult {
  station: PendingStation;
  /** Set when the station was saved but its initial status report was not. */
  reportError: string | null;
}

interface FuelContextValue {
  fuel: FuelType;
  setFuel: (fuel: FuelType) => void;
  /** Approved stations from FastAPI (with stations.json fallback). */
  stations: Station[];
  stationsLoading: boolean;
  stationsError: string | null;
  reloadStations: () => Promise<void>;
  liveDoc: LiveCityDoc;
  fuelMeta: Record<string, Partial<Record<FuelType, StationFuelMeta>>>;
  /** User-added stations still waiting for confirmations. */
  pendingStations: PendingStation[];
  userLocation: { lat: number; lng: number };
  locationSource: "gps" | "hub" | "default";
  locationAccuracy: number | null;
  locationDenied: boolean;
  locationError: string | null;
  activeHub: AddisHub | null;
  selectHub: (hub: AddisHub) => void;
  retryGeolocation: () => Promise<boolean>;
  lastUpdatedLabel: string;
  isRefreshing: boolean;
  refreshLive: () => Promise<void>;
  /** Throws an Error with a user-friendly message on failure. */
  reportStatus: (
    stationId: string,
    fuelType: FuelType,
    statusOrPayload: ReportStatus | ReportSubmissionInput
  ) => Promise<void>;
  confirmFuelReport: (stationId: string, fuelType: FuelType) => Promise<void>;
  addStation: (input: {
    name: string;
    brand: string;
    lat: number;
    lng: number;
    initialStatus: ReportStatus;
    fuel: FuelType;
    fuelCodes?: string[];
  }) => Promise<AddStationResult>;
  confirmPending: (station: PendingStation) => Promise<PendingStation>;
  flagPending: (station: PendingStation) => Promise<PendingStation>;
  uid: string;
  usingDemoData: boolean;
}

const FuelContext = createContext<FuelContextValue | null>(null);

export function FuelProvider({ children }: { children: React.ReactNode }) {
  const [fuel, setFuel] = useState<FuelType>("benzine");
  const [baseStations, setBaseStations] = useState<Station[]>([]);
  const [stationsLoading, setStationsLoading] = useState(true);
  const [stationsError, setStationsError] = useState<string | null>(null);
  const [liveDoc, setLiveDoc] = useState<LiveCityDoc>({});
  const [fuelMeta, setFuelMeta] = useState<
    Record<string, Partial<Record<FuelType, StationFuelMeta>>>
  >({});
  const [allPending, setAllPending] = useState<PendingStation[]>([]);
  const [userLocation, setUserLocation] = useState<{ lat: number; lng: number } | null>(null);
  const [locationSource, setLocationSource] = useState<"gps" | "hub" | "default">("default");
  const [locationAccuracy, setLocationAccuracy] = useState<number | null>(null);
  const [locationDenied, setLocationDenied] = useState(false);
  const [locationError, setLocationError] = useState<string | null>(null);
  const [activeHub, setActiveHub] = useState<AddisHub | null>(null);
  const { user: authUser, loading: authLoading } = useAuth();
  const currentUserId = authUser?.id ?? null;
  // Who the saved location belongs to (null = guest); kept in a ref so callbacks stay stable
  const userIdRef = useRef<string | null>(null);
  const [lastUpdatedIso, setLastUpdatedIso] = useState<string | null>(null);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [uid, setUid] = useState<string>("local_demo_user");
  const [usingDemoData] = useState(() => !isFirebaseConfigured());
  // Re-render every 30s so "Updated X ago" and report ages stay current.
  const [, setTick] = useState(0);

  const liveDocRef = useRef(liveDoc);
  liveDocRef.current = liveDoc;
  const locationRef = useRef(userLocation);
  locationRef.current = userLocation;

  const fetchPending = useCallback(async () => {
    const center = locationRef.current ?? ADDIS_CENTER;
    try {
      const rows = await apiFetch<
        Array<{
          id: string;
          name: string | null;
          brand: string | null;
          lat: number;
          lng: number;
          verification_status: string;
          confirmations: number;
          created_at: string;
        }>
      >(
        `/api/stations/pending?lat=${center.lat}&lng=${center.lng}&radius_meters=${PENDING_FETCH_RADIUS_M}`
      );
      const mapped: PendingStation[] = rows.map((r) => ({
        id: r.id,
        name: r.name || "Unnamed Fuel Station",
        brand: r.brand || "Unknown",
        lat: r.lat,
        lng: r.lng,
        addedBy: "", // not exposed by the public API; the backend blocks self-confirmation
        confirmedBy: Array.from({ length: r.confirmations }, (_, i) => `voter_${i}`),
        flaggedBy: [],
        approved: r.verification_status === "verified",
        createdAt: r.created_at,
      }));
      setAllPending(mapped);
    } catch {
      if (!isFirebaseConfigured()) {
        setAllPending((prev) => (prev.length ? prev : getDemoPendingStations()));
      }
    }
  }, []);

  const retryGeolocation = useCallback(async (): Promise<boolean> => {
    if (typeof navigator === "undefined" || !("geolocation" in navigator)) {
      setLocationDenied(true);
      setLocationError("Your browser does not support geolocation. Please pick an area below.");
      return false;
    }
    setLocationError(null);
    return new Promise((resolve) => {
      const onSuccess = (pos: GeolocationPosition) => {
        setUserLocation({ lat: pos.coords.latitude, lng: pos.coords.longitude });
        setLocationSource("gps");
        setLocationAccuracy(Math.round(pos.coords.accuracy));
        setActiveHub(null);
        setLocationDenied(false);
        setLocationError(null);
        saveStoredLocation({
          lat: pos.coords.latitude,
          lng: pos.coords.longitude,
          accuracy: Math.round(pos.coords.accuracy),
          source: "gps",
          hubId: null,
          userId: userIdRef.current,
        });
        resolve(true);
      };

      const onFinalError = (err: GeolocationPositionError) => {
        setLocationDenied(true);
        if (err.code === err.PERMISSION_DENIED) {
          setLocationError(
            "Location permission is blocked. Click the lock/tune icon in your browser's address bar to allow Location, or pick your area below."
          );
        } else if (err.code === err.TIMEOUT) {
          setLocationError("GPS timed out. Try again or pick your neighborhood below.");
        } else {
          setLocationError("Could not detect your location. Pick your neighborhood below.");
        }
        resolve(false);
      };

      navigator.geolocation.getCurrentPosition(
        onSuccess,
        (err) => {
          // On laptops/desktops or indoors, enableHighAccuracy: true often times out;
          // fall back to standard network/Wi-Fi location unless permission was denied.
          if (err.code === err.PERMISSION_DENIED) {
            onFinalError(err);
            return;
          }
          navigator.geolocation.getCurrentPosition(onSuccess, onFinalError, {
            enableHighAccuracy: false,
            timeout: 10000,
            maximumAge: 60000,
          });
        },
        { enableHighAccuracy: true, timeout: 8000, maximumAge: 30000 }
      );
    });
  }, []);

  const loadStationsFromApi = useCallback(async () => {
    setStationsLoading(true);
    setStationsError(null);
    if (typeof window !== "undefined") {
      try {
        const cachedRaw = localStorage.getItem("addis_fuel_stations_cache_v1");
        if (cachedRaw) {
          const cached = JSON.parse(cachedRaw) as Station[];
          if (cached.length) setBaseStations((prev) => (prev.length ? prev : cached));
        }
      } catch {
        // ignore cache read errors
      }
    }
    try {
      type StationsPage = {
        items: Array<{
          id: string;
          name: string | null;
          brand: string | null;
          address: string | null;
          lat: number;
          lng: number;
          fuels?: Array<{
            fuel_code: string;
            availability: string;
            queue_status: string;
            queue_length?: number | null;
            waiting_minutes?: number | null;
            confidence_score?: number | null;
            has_conflicting_reports?: boolean;
            last_reported_at?: string | null;
            queue_updated_at?: string | null;
          }>;
        }>;
      } & { total?: number };
      // The API caps a page at 200 stations, so keep paging until every station is loaded
      const PAGE_SIZE = 200;
      const first = await apiFetch<StationsPage>(`/api/stations?limit=${PAGE_SIZE}&offset=0`);
      // Copy before appending: apiFetch shares one response object between identical concurrent GETs
      const allItems = [...first.items];
      const total = first.total ?? first.items.length;
      for (let offset = PAGE_SIZE; offset < total && offset < 5000; offset += PAGE_SIZE) {
        const page = await apiFetch<StationsPage>(`/api/stations?limit=${PAGE_SIZE}&offset=${offset}`);
        if (!page.items.length) break;
        allItems.push(...page.items);
      }
      const res = { items: allItems };

      const mapped: Station[] = res.items.map((s) => ({
        id: s.id,
        name: s.name || "Unnamed Fuel Station",
        brand: s.brand || "Unknown",
        landmark: s.address || undefined,
        lat: s.lat,
        lng: s.lng,
      }));

      const nextLive: LiveCityDoc = {};
      const nextMeta: Record<string, Partial<Record<FuelType, StationFuelMeta>>> = {};
      const fallbackIso = new Date().toISOString();
      for (const s of res.items) {
        if (!s.fuels?.length) continue;
        for (const f of s.fuels) {
          const feFuel: FuelType | null =
            f.fuel_code === "petrol" ? "benzine" : f.fuel_code === "diesel" ? "nafta" : null;
          if (!feFuel) continue;

          if (!nextMeta[s.id]) nextMeta[s.id] = {};
          nextMeta[s.id][feFuel] = {
            availability:
              f.availability === "available" || f.availability === "unavailable"
                ? f.availability
                : "unknown",
            queueStatus: (["none", "short", "medium", "long"].includes(f.queue_status)
              ? f.queue_status
              : "unknown") as QueueCondition,
            queueLength: f.queue_length ?? null,
            waitingMinutes: f.waiting_minutes ?? null,
            confidenceScore: f.confidence_score ?? null,
            hasConflictingReports: Boolean(f.has_conflicting_reports),
            lastReportedAt: f.last_reported_at ?? null,
            queueUpdatedAt: f.queue_updated_at ?? null,
          };

          // Marker color rule: Green=Available (no long queue), Orange=Available+Long queue, Red=Unavailable, Gray=Unknown/Expired
          let code: "a" | "q" | "e" | null = null;
          if (f.availability === "unavailable") {
            code = "e";
          } else if (f.availability === "available") {
            code = f.queue_status === "long" ? "q" : "a";
          }
          if (!code) continue;
          if (!nextLive[s.id]) nextLive[s.id] = {};
          const ts = f.last_reported_at || f.queue_updated_at || fallbackIso;
          nextLive[s.id][feFuel] = [{ s: code, t: ts, u: "db" }];
        }
      }

      setBaseStations(mapped);
      setLiveDoc(nextLive);
      setFuelMeta(nextMeta);
      setLastUpdatedIso(fallbackIso);
      if (typeof window !== "undefined") {
        try {
          localStorage.setItem("addis_fuel_stations_cache_v1", JSON.stringify(mapped));
        } catch {
          // ignore storage quota errors
        }
      }
    } catch (err) {
      setStationsError(
        err instanceof Error ? err.message : "Could not load stations from API."
      );
      // Graceful fallback to static stations.json if backend is unreachable
      try {
        const fallbackRes = await fetch("/stations.json");
        const data = (await fallbackRes.json()) as Station[];
        setBaseStations(data);
        if (!isFirebaseConfigured()) setLiveDoc(getDemoLiveDoc(data));
      } catch {
        // ignore
      }
    } finally {
      setStationsLoading(false);
    }
  }, []);

  const fetchLive = useCallback(async () => {
    await loadStationsFromApi();
  }, [loadStationsFromApi]);

  /** Manual refresh: live statuses and nearby pending stations. */
  const refreshLive = useCallback(async () => {
    setIsRefreshing(true);
    try {
      await Promise.all([fetchLive(), fetchPending()]);
    } catch {
      // Offline: keep showing cached data with its "Updated X ago" label.
    } finally {
      setIsRefreshing(false);
    }
  }, [fetchLive, fetchPending]);

  useEffect(() => {
    // Service worker only in production builds; in dev unregister any stale worker & clear caches.
    if (typeof window !== "undefined" && "serviceWorker" in navigator) {
      const isLocal =
        window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1";
      if (isLocal || process.env.NODE_ENV !== "production") {
        navigator.serviceWorker
          .getRegistrations()
          .then((regs) => regs.forEach((r) => r.unregister()))
          .catch(() => {});
        if ("caches" in window) {
          caches.keys().then((keys) => keys.forEach((k) => caches.delete(k))).catch(() => {});
        }
      } else {
        navigator.serviceWorker.register("/sw.js").catch(() => {});
      }
    }

    // Show cached live data first, then refresh in the background.
    if (isFirebaseConfigured()) {
      try {
        const cached = localStorage.getItem(LIVE_CACHE_KEY);
        const cachedTime = localStorage.getItem(LIVE_TIME_KEY);
        if (cached) {
          setLiveDoc(JSON.parse(cached) as LiveCityDoc);
          if (cachedTime) setLastUpdatedIso(cachedTime);
        }
      } catch {
        // Ignore unreadable cache
      }
    }

    loadStationsFromApi();
    if (isFirebaseConfigured()) {
      loadFirebase()
        .then((fb) => fb.ensureSignedInUid())
        .then(setUid)
        .catch(() => {});
    }
    fetchLive().catch(() => {});
    // Location is resolved by the effect below once we know who is signed in.
  }, [fetchLive, loadStationsFromApi]);

  // Location on each visit: reuse the location saved in this browser for this user; if there is
  // none (first visit, expired after 24h, signed out, or a different / newly signed-in account),
  // ask the browser for GPS. Runs once per signed-in identity, not on every render.
  const resolvedForRef = useRef<string | undefined>(undefined);
  const prevUserIdRef = useRef<string | null | undefined>(undefined);
  useEffect(() => {
    if (authLoading) return;
    const identity = currentUserId ?? "guest";
    if (resolvedForRef.current === identity) return;

    // Signed out: forget the previous driver's location (shared phones)
    if (prevUserIdRef.current && !currentUserId) clearStoredLocation();
    prevUserIdRef.current = currentUserId;
    resolvedForRef.current = identity;
    userIdRef.current = currentUserId;

    const stored = loadStoredLocation(currentUserId);
    if (stored) {
      setUserLocation({ lat: stored.lat, lng: stored.lng });
      setLocationSource(stored.source);
      setLocationAccuracy(stored.accuracy);
      setActiveHub(stored.hubId ? ADDIS_HUBS.find((h) => h.id === stored.hubId) ?? null : null);
      setLocationDenied(false);
      setLocationError(null);
      return;
    }
    retryGeolocation();
  }, [authLoading, currentUserId, retryGeolocation]);

  // Follow the driver while the app is open and they are using GPS (not a hand-picked area).
  // Runs only while the tab is visible, keeps nothing but the latest position (saved in this
  // browser), and sends no movement trail to the server.
  useEffect(() => {
    if (locationSource !== "gps") return;
    if (typeof navigator === "undefined" || !("geolocation" in navigator)) return;

    let watchId: number | null = null;
    const stop = () => {
      if (watchId !== null) {
        navigator.geolocation.clearWatch(watchId);
        watchId = null;
      }
    };
    const start = () => {
      if (watchId !== null || document.visibilityState !== "visible") return;
      watchId = navigator.geolocation.watchPosition(
        (pos) => {
          if (pos.coords.accuracy > FOLLOW_MAX_ACCURACY_M) return;
          const next = { lat: pos.coords.latitude, lng: pos.coords.longitude };
          const prev = locationRef.current;
          if (prev && haversineMeters(prev.lat, prev.lng, next.lat, next.lng) < FOLLOW_MIN_MOVE_M) {
            return;
          }
          setUserLocation(next);
          setLocationAccuracy(Math.round(pos.coords.accuracy));
          saveStoredLocation({
            ...next,
            accuracy: Math.round(pos.coords.accuracy),
            source: "gps",
            hubId: null,
            userId: userIdRef.current,
          });
        },
        (err) => {
          // Permission revoked mid-session: stop quietly; the re-centre button explains it
          if (err.code === err.PERMISSION_DENIED) stop();
        },
        { enableHighAccuracy: true, maximumAge: 30_000, timeout: 30_000 }
      );
    };
    const onVisibility = () => (document.visibilityState === "visible" ? start() : stop());

    start();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      stop();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [locationSource]);

  // Pending stations are area-based: read them when the user's area changes,
  // not on the 2-minute timer (each pending doc costs one read).
  const locationKey = userLocation
    ? `${userLocation.lat.toFixed(2)},${userLocation.lng.toFixed(2)}`
    : "none";

  useEffect(() => {
    fetchPending().catch(() => {});
  }, [locationKey, fetchPending]);

  // Background refresh of the single live document every 2 minutes, only while visible.
  useEffect(() => {
    const id = setInterval(() => {
      setTick((t) => t + 1);
    }, 30_000);
    const liveId = setInterval(() => {
      const isOnline = typeof navigator === "undefined" || navigator.onLine !== false;
      if (document.visibilityState === "visible" && isOnline) {
        fetchLive().catch(() => {});
      }
    }, LIVE_REFRESH_MS);
    return () => {
      clearInterval(id);
      clearInterval(liveId);
    };
  }, [fetchLive]);

  const selectHub = useCallback((hub: AddisHub) => {
    setActiveHub(hub);
    setUserLocation({ lat: hub.lat, lng: hub.lng });
    setLocationSource("hub");
    setLocationAccuracy(null);
    setLocationDenied(false);
    saveStoredLocation({
      lat: hub.lat,
      lng: hub.lng,
      accuracy: null,
      source: "hub",
      hubId: hub.id,
      userId: userIdRef.current,
    });
  }, []);

  const stations = useMemo<Station[]>(() => {
    const promoted = allPending.filter(isPendingLive).map((p) => ({
      id: pendingToStationId(p.id),
      name: p.name,
      brand: p.brand,
      lat: p.lat,
      lng: p.lng,
    }));
    const known = new Set(baseStations.map((s) => s.id));
    return [...baseStations, ...promoted.filter((s) => !known.has(s.id))];
  }, [baseStations, allPending]);

  const pendingStations = useMemo(() => allPending.filter((p) => !isPendingLive(p)), [allPending]);

  const _resolveCoordsForReport = async (): Promise<{
    lat: number;
    lng: number;
    accuracy: number | null;
  }> => {
    let coords = locationRef.current ?? ADDIS_CENTER;
    let accuracy: number | null = null;
    if (typeof navigator !== "undefined" && "geolocation" in navigator) {
      try {
        const pos = await new Promise<GeolocationPosition>((resolve, reject) =>
          navigator.geolocation.getCurrentPosition(resolve, reject, {
            enableHighAccuracy: true,
            timeout: 8000,
            maximumAge: 15000,
          })
        );
        coords = { lat: pos.coords.latitude, lng: pos.coords.longitude };
        accuracy = pos.coords.accuracy;
      } catch {
        // Fall back to current locationRef if GPS prompt is dismissed or times out
      }
    }
    return { ...coords, accuracy };
  };

  const reportStatus = useCallback(
    async (
      stationId: string,
      fuelType: FuelType,
      statusOrPayload: ReportStatus | ReportSubmissionInput
    ) => {
      const coords = await _resolveCoordsForReport();
      const fuelCode = fuelType === "benzine" ? "petrol" : "diesel";

      const payloadBody =
        typeof statusOrPayload === "string"
          ? {
              fuel_code: fuelCode,
              availability: statusOrPayload === "empty" ? "unavailable" : "available",
              queue_status: statusOrPayload === "queue" ? "medium" : "none",
              user_lat: coords.lat,
              user_lng: coords.lng,
              ...(coords.accuracy != null ? { gps_accuracy_meters: coords.accuracy } : {}),
            }
          : {
              fuel_code: fuelCode,
              availability: statusOrPayload.availability ?? null,
              queue_status: statusOrPayload.queueStatus ?? null,
              queue_length: statusOrPayload.queueLength ?? null,
              waiting_minutes: statusOrPayload.waitingMinutes ?? null,
              user_lat: coords.lat,
              user_lng: coords.lng,
              ...(coords.accuracy != null ? { gps_accuracy_meters: coords.accuracy } : {}),
            };

      const res = await apiFetch<{
        current_status: string;
        queue_status: string;
        created_at: string;
      }>(`/api/stations/${stationId}/reports`, {
        method: "POST",
        requireAuth: true,
        body: JSON.stringify(payloadBody),
      });

      const code: "a" | "q" | "e" | null =
        res.current_status === "unavailable"
          ? "e"
          : res.current_status === "available"
            ? res.queue_status === "long"
              ? "q"
              : "a"
            : null;

      if (code) {
        setLiveDoc((prev) => ({
          ...prev,
          [stationId]: {
            ...prev[stationId],
            [fuelType]: [{ s: code, t: res.created_at || new Date().toISOString(), u: uid }],
          },
        }));
      }
      setLastUpdatedIso(new Date().toISOString());
      await loadStationsFromApi();
    },
    [uid, loadStationsFromApi]
  );

  const confirmFuelReport = useCallback(
    async (stationId: string, fuelType: FuelType) => {
      const coords = await _resolveCoordsForReport();
      const fuelCode = fuelType === "benzine" ? "petrol" : "diesel";

      await apiFetch(`/api/stations/${stationId}/confirm-report`, {
        method: "POST",
        requireAuth: true,
        body: JSON.stringify({
          fuel_code: fuelCode,
          user_lat: coords.lat,
          user_lng: coords.lng,
          ...(coords.accuracy != null ? { gps_accuracy_meters: coords.accuracy } : {}),
        }),
      });
      setLastUpdatedIso(new Date().toISOString());
      await loadStationsFromApi();
    },
    [loadStationsFromApi]
  );

  const addStation = useCallback(
    async (input: {
      name: string;
      brand: string;
      lat: number;
      lng: number;
      initialStatus: ReportStatus;
      fuel: FuelType;
      fuelCodes?: string[];
    }): Promise<AddStationResult> => {
      const createdApi = await apiFetch<{
        id: string;
        name: string | null;
        brand: string | null;
        lat: number;
        lng: number;
      }>("/api/stations", {
        method: "POST",
        requireAuth: true,
        body: JSON.stringify({
          name: input.name,
          brand: input.brand || undefined,
          lat: input.lat,
          lng: input.lng,
          fuel_codes: input.fuelCodes ?? [],
        }),
      });

      const created: PendingStation = {
        id: createdApi.id,
        name: createdApi.name || input.name,
        brand: createdApi.brand || input.brand,
        lat: createdApi.lat,
        lng: createdApi.lng,
        addedBy: uid,
        confirmedBy: [uid],
        flaggedBy: [],
        approved: false,
        createdAt: new Date().toISOString(),
      };
      setAllPending((prev) => [created, ...prev]);
      return { station: created, reportError: null };
    },
    [uid]
  );

  const _getFreshGpsForVerification = (): Promise<{
    lat: number;
    lng: number;
    accuracy: number;
  }> => {
    if (typeof navigator === "undefined" || !("geolocation" in navigator)) {
      return Promise.reject(
        new Error("Browser geolocation is required to verify a station's physical location.")
      );
    }
    return new Promise((resolve, reject) => {
      navigator.geolocation.getCurrentPosition(
        (pos) =>
          resolve({
            lat: pos.coords.latitude,
            lng: pos.coords.longitude,
            accuracy: pos.coords.accuracy ?? 999,
          }),
        (err) => {
          if (err.code === err.PERMISSION_DENIED) {
            reject(
              new Error(
                "Location permission is blocked. Enable GPS in your browser to verify stations."
              )
            );
          } else {
            reject(new Error("Could not get a GPS fix. Move outdoors and try again."));
          }
        },
        { enableHighAccuracy: true, timeout: 8000, maximumAge: 0 }
      );
    });
  };

  const _submitVerificationVote = useCallback(
    async (station: PendingStation, decision: "confirm" | "reject"): Promise<PendingStation> => {
      const gps = await _getFreshGpsForVerification();
      const res = await apiFetch<{
        station_id: string;
        verification_status: string;
        confirmations: number;
        rejections: number;
      }>(`/api/stations/${station.id}/confirm`, {
        method: "POST",
        requireAuth: true,
        body: JSON.stringify({
          decision,
          user_lat: gps.lat,
          user_lng: gps.lng,
          gps_accuracy_meters: gps.accuracy,
        }),
      });

      const updated: PendingStation = {
        ...station,
        confirmedBy:
          decision === "confirm" ? [...station.confirmedBy, uid] : station.confirmedBy,
        flaggedBy: decision === "reject" ? [...station.flaggedBy, uid] : station.flaggedBy,
        approved: res.verification_status === "verified",
      };

      setAllPending((prev) =>
        res.verification_status === "verified"
          ? prev.filter((p) => p.id !== station.id)
          : prev.map((p) => (p.id === station.id ? updated : p))
      );

      if (res.verification_status === "verified") {
        loadStationsFromApi();
      }
      return updated;
    },
    [uid, loadStationsFromApi]
  );

  const confirmPending = useCallback(
    (station: PendingStation) => _submitVerificationVote(station, "confirm"),
    [_submitVerificationVote]
  );

  const flagPending = useCallback(
    (station: PendingStation) => _submitVerificationVote(station, "reject"),
    [_submitVerificationVote]
  );

  return (
    <FuelContext.Provider
      value={{
        fuel,
        setFuel,
        stations,
        stationsLoading,
        stationsError,
        reloadStations: loadStationsFromApi,
        liveDoc,
        fuelMeta,
        pendingStations,
        userLocation: userLocation ?? ADDIS_CENTER,
        locationSource,
        locationAccuracy,
        locationDenied,
        locationError,
        activeHub,
        selectHub,
        retryGeolocation,
        lastUpdatedLabel: lastUpdatedIso ? `Updated ${formatRelativeAge(lastUpdatedIso)}` : "Syncing...",
        isRefreshing,
        refreshLive,
        reportStatus,
        confirmFuelReport,
        addStation,
        confirmPending,
        flagPending,
        uid,
        usingDemoData,
      }}
    >
      {children}
    </FuelContext.Provider>
  );
}

export function useFuel() {
  const ctx = useContext(FuelContext);
  if (!ctx) throw new Error("useFuel must be used inside FuelProvider");
  return ctx;
}

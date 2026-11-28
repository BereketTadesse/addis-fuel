"use client";

import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { AddisHub, FuelType, LiveCityDoc, PendingStation, ReportStatus, Station } from "@/lib/types";
import { ADDIS_CENTER } from "@/lib/geo";
import { getDemoLiveDoc, getDemoPendingStations } from "@/lib/demo-data";
import { isFirebaseConfigured, loadFirebase } from "@/lib/firebase-config";
import { formatRelativeAge } from "@/lib/status";
import { CONFIRMATIONS_TO_GO_LIVE, friendlyFirebaseError } from "@/lib/reports";

/** Pending stations are read for this area around the user (one range query). */
const PENDING_FETCH_RADIUS_M = 10_000;
const LIVE_REFRESH_MS = 120_000;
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
  /** Approved stations: stations.json plus user-added stations that went live. */
  stations: Station[];
  liveDoc: LiveCityDoc;
  /** User-added stations still waiting for confirmations. */
  pendingStations: PendingStation[];
  userLocation: { lat: number; lng: number };
  locationDenied: boolean;
  activeHub: AddisHub | null;
  selectHub: (hub: AddisHub) => void;
  retryGeolocation: () => Promise<boolean>;
  lastUpdatedLabel: string;
  isRefreshing: boolean;
  refreshLive: () => Promise<void>;
  /** Throws an Error with a user-friendly message on failure. */
  reportStatus: (stationId: string, fuelType: FuelType, status: ReportStatus) => Promise<void>;
  addStation: (input: {
    name: string;
    brand: string;
    lat: number;
    lng: number;
    initialStatus: ReportStatus;
    fuel: FuelType;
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
  const [liveDoc, setLiveDoc] = useState<LiveCityDoc>({});
  const [allPending, setAllPending] = useState<PendingStation[]>([]);
  const [userLocation, setUserLocation] = useState<{ lat: number; lng: number } | null>(null);
  const [locationDenied, setLocationDenied] = useState(false);
  const [activeHub, setActiveHub] = useState<AddisHub | null>(null);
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

  const fetchLive = useCallback(async () => {
    if (!isFirebaseConfigured()) {
      setLastUpdatedIso(new Date().toISOString());
      return;
    }
    const fb = await loadFirebase();
    const live = await fb.fetchLiveAddis();
    if (!live) return;
    const nowIso = new Date().toISOString();
    setLiveDoc(live);
    setLastUpdatedIso(nowIso);
    try {
      localStorage.setItem(LIVE_CACHE_KEY, JSON.stringify(live));
      localStorage.setItem(LIVE_TIME_KEY, nowIso);
    } catch {
      // Storage full or blocked; the in-memory copy still works.
    }
  }, []);

  const fetchPending = useCallback(async () => {
    if (!isFirebaseConfigured()) {
      setAllPending((prev) => (prev.length ? prev : getDemoPendingStations()));
      return;
    }
    const fb = await loadFirebase();
    const pending = await fb.fetchPendingStations({
      center: locationRef.current ?? ADDIS_CENTER,
      radiusMeters: PENDING_FETCH_RADIUS_M,
    });
    if (pending) setAllPending(pending);
  }, []);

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

  const retryGeolocation = useCallback(async (): Promise<boolean> => {
    if (typeof navigator === "undefined" || !("geolocation" in navigator)) {
      setLocationDenied(true);
      return false;
    }
    return new Promise((resolve) => {
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          setUserLocation({ lat: pos.coords.latitude, lng: pos.coords.longitude });
          setActiveHub(null);
          setLocationDenied(false);
          resolve(true);
        },
        () => {
          setLocationDenied(true);
          resolve(false);
        },
        { enableHighAccuracy: false, timeout: 6000, maximumAge: 60000 }
      );
    });
  }, []);

  useEffect(() => {
    // Service worker only in production builds; in dev it would serve stale code.
    if (process.env.NODE_ENV === "production" && "serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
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

    fetch("/stations.json")
      .then((res) => res.json())
      .then((data: Station[]) => {
        setBaseStations(data);
        if (!isFirebaseConfigured()) setLiveDoc(getDemoLiveDoc(data));
      })
      .catch(() => {});

    if (isFirebaseConfigured()) {
      loadFirebase()
        .then((fb) => fb.ensureSignedInUid())
        .then(setUid)
        .catch(() => {});
    }
    fetchLive().catch(() => {});
    retryGeolocation();
  }, [fetchLive, retryGeolocation]);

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
      if (document.visibilityState === "visible") fetchLive().catch(() => {});
    }, LIVE_REFRESH_MS);
    return () => {
      clearInterval(id);
      clearInterval(liveId);
    };
  }, [fetchLive]);

  const selectHub = useCallback((hub: AddisHub) => {
    setActiveHub(hub);
    setUserLocation({ lat: hub.lat, lng: hub.lng });
    setLocationDenied(false);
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

  const reportStatus = useCallback(
    async (stationId: string, fuelType: FuelType, status: ReportStatus) => {
      try {
        const fb = await loadFirebase();
        const nextDoc = await fb.submitFuelReport(stationId, fuelType, status, liveDocRef.current);
        setLiveDoc(nextDoc);
        setLastUpdatedIso(new Date().toISOString());
      } catch (err) {
        throw new Error(friendlyFirebaseError(err, "Could not send the report. Please try again."));
      }
    },
    []
  );

  const addStation = useCallback(
    async (input: {
      name: string;
      brand: string;
      lat: number;
      lng: number;
      initialStatus: ReportStatus;
      fuel: FuelType;
    }): Promise<AddStationResult> => {
      let created: PendingStation;
      try {
        const fb = await loadFirebase();
        created = await fb.createPendingStation(input);
      } catch (err) {
        throw new Error(friendlyFirebaseError(err, "Could not submit the station."));
      }
      setAllPending((prev) => [created, ...prev]);

      // The status is stored under the id the station will have once it goes live.
      let reportError: string | null = null;
      try {
        await reportStatus(pendingToStationId(created.id), input.fuel, input.initialStatus);
      } catch (err) {
        reportError = err instanceof Error ? err.message : "Could not save the initial status.";
      }
      return { station: created, reportError };
    },
    [reportStatus]
  );

  const confirmPending = useCallback(async (station: PendingStation) => {
    try {
      const fb = await loadFirebase();
      const updated = await fb.confirmPendingStation(station);
      setAllPending((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
      return updated;
    } catch (err) {
      throw new Error(friendlyFirebaseError(err, "Could not confirm the station."));
    }
  }, []);

  const flagPending = useCallback(async (station: PendingStation) => {
    try {
      const fb = await loadFirebase();
      const updated = await fb.flagPendingStation(station);
      setAllPending((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
      return updated;
    } catch (err) {
      throw new Error(friendlyFirebaseError(err, "Could not send the flag."));
    }
  }, []);

  return (
    <FuelContext.Provider
      value={{
        fuel,
        setFuel,
        stations,
        liveDoc,
        pendingStations,
        userLocation: userLocation ?? ADDIS_CENTER,
        locationDenied,
        activeHub,
        selectHub,
        retryGeolocation,
        lastUpdatedLabel: lastUpdatedIso ? `Updated ${formatRelativeAge(lastUpdatedIso)}` : "Syncing...",
        isRefreshing,
        refreshLive,
        reportStatus,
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

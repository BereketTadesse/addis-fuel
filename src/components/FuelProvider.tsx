"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import type { AddisHub, FuelType, LiveCityDoc, PendingStation, ReportStatus, Station } from "@/lib/types";
import { ADDIS_CENTER } from "@/lib/geo";
import { getDemoLiveDoc, getDemoPendingStations } from "@/lib/demo-data";
import {
  confirmPendingStation,
  createPendingStation,
  ensureSignedInUid,
  fetchLiveAddis,
  fetchPendingStations,
  isFirebaseConfigured,
  submitFuelReport,
} from "@/lib/firebase";
import { formatRelativeAge } from "@/lib/status";

interface FuelContextValue {
  fuel: FuelType;
  setFuel: (fuel: FuelType) => void;
  stations: Station[];
  liveDoc: LiveCityDoc;
  pendingStations: PendingStation[];
  userLocation: { lat: number; lng: number } | null;
  locationDenied: boolean;
  activeHub: AddisHub | null;
  selectHub: (hub: AddisHub) => void;
  retryGeolocation: () => Promise<boolean>;
  lastUpdatedLabel: string;
  isRefreshing: boolean;
  refreshLive: () => Promise<void>;
  reportStatus: (stationId: string, fuelType: FuelType, status: ReportStatus) => Promise<void>;
  addStation: (input: {
    name: string;
    brand: string;
    lat: number;
    lng: number;
    initialStatus: "available" | "queue";
  }) => Promise<PendingStation>;
  confirmPending: (station: PendingStation) => Promise<PendingStation>;
  uid: string;
  usingDemoData: boolean;
}

const FuelContext = createContext<FuelContextValue | null>(null);

const LIVE_CACHE_KEY = "addis_fuel_live_cache_v1";
const LIVE_TIME_KEY = "addis_fuel_live_time_v1";

export function FuelProvider({ children }: { children: React.ReactNode }) {
  const [fuel, setFuel] = useState<FuelType>("benzine");
  const [stations, setStations] = useState<Station[]>([]);
  const [liveDoc, setLiveDoc] = useState<LiveCityDoc>({});
  const [pendingStations, setPendingStations] = useState<PendingStation[]>([]);
  const [userLocation, setUserLocation] = useState<{ lat: number; lng: number } | null>(null);
  const [locationDenied, setLocationDenied] = useState(false);
  const [activeHub, setActiveHub] = useState<AddisHub | null>(null);
  const [lastUpdatedIso, setLastUpdatedIso] = useState<string | null>(null);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [uid, setUid] = useState<string>("local_demo_user");
  const [usingDemoData, setUsingDemoData] = useState(true);

  const refreshLive = useCallback(async () => {
    setIsRefreshing(true);
    try {
      if (isFirebaseConfigured()) {
        const [live, pending] = await Promise.all([fetchLiveAddis(), fetchPendingStations()]);
        if (live) {
          setLiveDoc(live);
          setUsingDemoData(false);
          const nowIso = new Date().toISOString();
          setLastUpdatedIso(nowIso);
          try {
            localStorage.setItem(LIVE_CACHE_KEY, JSON.stringify(live));
            localStorage.setItem(LIVE_TIME_KEY, nowIso);
          } catch {
            // ignore quota errors
          }
        }
        if (pending) {
          setPendingStations(pending);
        }
      } else {
        setLiveDoc((prev) => (Object.keys(prev).length ? prev : getDemoLiveDoc()));
        setPendingStations((prev) => (prev.length ? prev : getDemoPendingStations()));
        setLastUpdatedIso(new Date().toISOString());
        setUsingDemoData(true);
      }
    } finally {
      setIsRefreshing(false);
    }
  }, []);

  const retryGeolocation = useCallback(async (): Promise<boolean> => {
    if (typeof navigator === "undefined" || !("geolocation" in navigator)) {
      setLocationDenied(true);
      return false;
    }
    return new Promise((resolve) => {
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          setUserLocation({ lat: pos.coords.latitude, lng: pos.coords.longitude });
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
    // Register service worker for PWA & offline caching
    if (typeof window !== "undefined" && "serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }

    // Load cached live data immediately for <5s perceived load
    try {
      const cached = localStorage.getItem(LIVE_CACHE_KEY);
      const cachedTime = localStorage.getItem(LIVE_TIME_KEY);
      if (cached) {
        setLiveDoc(JSON.parse(cached) as LiveCityDoc);
        if (cachedTime) setLastUpdatedIso(cachedTime);
      }
    } catch {
      // ignore
    }

    fetch("/stations.json")
      .then((res) => res.json())
      .then((data: Station[]) => setStations(data))
      .catch(() => {});

    ensureSignedInUid().then(setUid).catch(() => {});
    refreshLive();
    retryGeolocation();
  }, [refreshLive, retryGeolocation]);

  // Background refresh every 2 minutes per spec
  useEffect(() => {
    const id = setInterval(() => {
      refreshLive();
    }, 120000);
    return () => clearInterval(id);
  }, [refreshLive]);

  const selectHub = useCallback((hub: AddisHub) => {
    setActiveHub(hub);
    setUserLocation({ lat: hub.lat, lng: hub.lng });
    setLocationDenied(false);
  }, []);

  const reportStatus = useCallback(
    async (stationId: string, fuelType: FuelType, status: ReportStatus) => {
      const nextDoc = await submitFuelReport(stationId, fuelType, status, liveDoc);
      setLiveDoc(nextDoc);
      setLastUpdatedIso(new Date().toISOString());
    },
    [liveDoc]
  );

  const addStation = useCallback(
    async (input: {
      name: string;
      brand: string;
      lat: number;
      lng: number;
      initialStatus: "available" | "queue";
    }) => {
      const created = await createPendingStation({
        name: input.name,
        brand: input.brand,
        lat: input.lat,
        lng: input.lng,
      });
      setPendingStations((prev) => [created, ...prev]);
      return created;
    },
    []
  );

  const confirmPending = useCallback(async (station: PendingStation) => {
    const updated = await confirmPendingStation(station);
    setPendingStations((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
    return updated;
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


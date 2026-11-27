import { initializeApp, getApps, type FirebaseApp } from "firebase/app";
import { getAuth, signInAnonymously, type Auth } from "firebase/auth";
import { initializeAppCheck, ReCaptchaV3Provider } from "firebase/app-check";
import {
  collection,
  deleteDoc,
  doc,
  getDoc,
  getDocs,
  getFirestore,
  limit,
  orderBy,
  query,
  serverTimestamp,
  Timestamp,
  writeBatch,
  updateDoc,
  addDoc,
  type Firestore,
} from "firebase/firestore";
import type {
  AdminReportRow,
  CompactReport,
  FuelType,
  LiveCityDoc,
  PendingStation,
  ReportStatus,
} from "./types";
import { toReportCode } from "./status";

const firebaseConfig = {
  apiKey: process.env.NEXT_PUBLIC_FIREBASE_API_KEY,
  authDomain: process.env.NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN,
  projectId: process.env.NEXT_PUBLIC_FIREBASE_PROJECT_ID,
  storageBucket: process.env.NEXT_PUBLIC_FIREBASE_STORAGE_BUCKET,
  messagingSenderId: process.env.NEXT_PUBLIC_FIREBASE_MESSAGING_SENDER_ID,
  appId: process.env.NEXT_PUBLIC_FIREBASE_APP_ID,
};

export function isFirebaseConfigured(): boolean {
  return Boolean(firebaseConfig.apiKey && firebaseConfig.projectId);
}

let appInstance: FirebaseApp | null = null;
let dbInstance: Firestore | null = null;
let authInstance: Auth | null = null;
let appCheckInitialized = false;

function getFirebaseServices(): { app: FirebaseApp; db: Firestore; auth: Auth } | null {
  if (!isFirebaseConfigured() || typeof window === "undefined") return null;

  if (!appInstance) {
    appInstance = getApps().length ? getApps()[0] : initializeApp(firebaseConfig);
    dbInstance = getFirestore(appInstance);
    authInstance = getAuth(appInstance);

    if (!appCheckInitialized && process.env.NEXT_PUBLIC_RECAPTCHA_SITE_KEY) {
      try {
        initializeAppCheck(appInstance, {
          provider: new ReCaptchaV3Provider(process.env.NEXT_PUBLIC_RECAPTCHA_SITE_KEY),
          isTokenAutoRefreshEnabled: true,
        });
        appCheckInitialized = true;
      } catch {
        // Ignore duplicate initialization in dev
      }
    }
  }

  return { app: appInstance!, db: dbInstance!, auth: authInstance! };
}

export async function ensureSignedInUid(): Promise<string> {
  const services = getFirebaseServices();
  if (!services) return "local_demo_user";
  if (services.auth.currentUser) return services.auth.currentUser.uid;
  const cred = await signInAnonymously(services.auth);
  return cred.user.uid;
}

export async function fetchLiveAddis(): Promise<LiveCityDoc | null> {
  const services = getFirebaseServices();
  if (!services) return null;
  const snap = await getDoc(doc(services.db, "live", "addis"));
  if (!snap.exists()) return {};
  return snap.data() as LiveCityDoc;
}

export async function fetchPendingStations(): Promise<PendingStation[] | null> {
  const services = getFirebaseServices();
  if (!services) return null;
  const snap = await getDocs(collection(services.db, "pendingStations"));
  return snap.docs.map((d) => {
    const data = d.data();
    const createdAt =
      data.createdAt instanceof Timestamp
        ? data.createdAt.toDate().toISOString()
        : String(data.createdAt ?? new Date().toISOString());
    return {
      id: d.id,
      name: String(data.name ?? ""),
      brand: String(data.brand ?? "Other"),
      lat: Number(data.lat),
      lng: Number(data.lng),
      addedBy: String(data.addedBy ?? ""),
      confirmedBy: Array.isArray(data.confirmedBy) ? data.confirmedBy : [],
      createdAt,
    };
  });
}

/**
 * Batched write matching firestore.rules:
 * 1) reports/{id}
 * 2) users/{uid} rate-limit update/create
 * 3) live/addis station field update (last 5 reports per fuel)
 */
export async function submitFuelReport(
  stationId: string,
  fuel: FuelType,
  status: ReportStatus,
  currentLiveDoc: LiveCityDoc
): Promise<LiveCityDoc> {
  const nowIso = new Date().toISOString();
  const uid = await ensureSignedInUid();
  const newCompact: CompactReport = { s: toReportCode(status), t: nowIso, u: uid };

  const existingEntry = currentLiveDoc[stationId] ?? {};
  const existingFuelReports = existingEntry[fuel] ?? [];
  const nextFuelReports = [newCompact, ...existingFuelReports].slice(0, 5);
  const nextEntry = { ...existingEntry, [fuel]: nextFuelReports };

  const services = getFirebaseServices();
  if (!services) {
    return { ...currentLiveDoc, [stationId]: nextEntry };
  }

  const { db } = services;
  const batch = writeBatch(db);
  const reportRef = doc(collection(db, "reports"));
  const expireAt = Timestamp.fromDate(new Date(Date.now() + 48 * 60 * 60 * 1000));

  batch.set(reportRef, {
    stationId,
    fuel,
    status,
    uid,
    createdAt: serverTimestamp(),
    expireAt,
  });

  const userRef = doc(db, "users", uid);
  const userSnap = await getDoc(userRef);
  const todayStr = nowIso.slice(0, 10);

  if (!userSnap.exists()) {
    batch.set(userRef, {
      banned: false,
      trust: 1.0,
      lastReportAt: serverTimestamp(),
      dayStart: todayStr,
      reportsToday: 1,
    });
  } else {
    const prev = userSnap.data();
    const isSameDay = prev.dayStart === todayStr;
    batch.update(userRef, {
      banned: prev.banned ?? false,
      trust: prev.trust ?? 1.0,
      lastReportAt: serverTimestamp(),
      dayStart: todayStr,
      reportsToday: isSameDay ? Number(prev.reportsToday ?? 0) + 1 : 1,
    });
  }

  batch.update(doc(db, "live", "addis"), {
    [stationId]: nextEntry,
  });

  await batch.commit();
  return { ...currentLiveDoc, [stationId]: nextEntry };
}

export async function createPendingStation(input: {
  name: string;
  brand: string;
  lat: number;
  lng: number;
}): Promise<PendingStation> {
  const uid = await ensureSignedInUid();
  const nowIso = new Date().toISOString();
  const services = getFirebaseServices();

  if (!services) {
    return {
      id: `pending_${Date.now()}`,
      name: input.name.trim().slice(0, 60),
      brand: input.brand,
      lat: input.lat,
      lng: input.lng,
      addedBy: uid,
      confirmedBy: [uid],
      createdAt: nowIso,
    };
  }

  const docRef = await addDoc(collection(services.db, "pendingStations"), {
    name: input.name.trim().slice(0, 60),
    brand: input.brand,
    lat: input.lat,
    lng: input.lng,
    addedBy: uid,
    confirmedBy: [uid],
    createdAt: serverTimestamp(),
  });

  return {
    id: docRef.id,
    name: input.name.trim().slice(0, 60),
    brand: input.brand,
    lat: input.lat,
    lng: input.lng,
    addedBy: uid,
    confirmedBy: [uid],
    createdAt: nowIso,
  };
}

export async function confirmPendingStation(station: PendingStation): Promise<PendingStation> {
  const uid = await ensureSignedInUid();
  if (station.confirmedBy.includes(uid)) return station;
  const nextConfirmed = [...station.confirmedBy, uid];

  const services = getFirebaseServices();
  if (services) {
    await updateDoc(doc(services.db, "pendingStations", station.id), {
      confirmedBy: nextConfirmed,
    });
  }

  return { ...station, confirmedBy: nextConfirmed };
}

export async function deletePendingStation(id: string): Promise<void> {
  const services = getFirebaseServices();
  if (!services) return;
  await deleteDoc(doc(services.db, "pendingStations", id));
}

export async function fetchRecentReports(maxRows: number = 30): Promise<AdminReportRow[]> {
  const services = getFirebaseServices();
  if (!services) return [];
  const q = query(collection(services.db, "reports"), orderBy("createdAt", "desc"), limit(maxRows));
  const snap = await getDocs(q);
  return snap.docs.map((d) => {
    const data = d.data();
    return {
      id: d.id,
      stationId: String(data.stationId ?? ""),
      fuel: (data.fuel as FuelType) ?? "benzine",
      status: (data.status as ReportStatus) ?? "available",
      uid: String(data.uid ?? ""),
      createdAt:
        data.createdAt instanceof Timestamp
          ? data.createdAt.toDate().toISOString()
          : String(data.createdAt ?? ""),
    };
  });
}

export async function banUserByUid(uid: string): Promise<void> {
  const services = getFirebaseServices();
  if (!services || !uid) return;
  await updateDoc(doc(services.db, "users", uid), { banned: true });
}


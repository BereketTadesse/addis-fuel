// Firebase SDK access. Import this module only through loadFirebase()
// (src/lib/firebase-config.ts) so the SDK stays out of the first-load bundle.

import { getApps, initializeApp, type FirebaseApp } from "firebase/app";
import { getAuth, signInAnonymously, type Auth } from "firebase/auth";
import { initializeAppCheck, ReCaptchaV3Provider } from "firebase/app-check";
import {
  addDoc,
  collection,
  deleteDoc,
  doc,
  getDoc,
  getDocs,
  getFirestore,
  limit,
  orderBy,
  query,
  runTransaction,
  serverTimestamp,
  setDoc,
  Timestamp,
  updateDoc,
  where,
  type DocumentData,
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
import { buildNextEntry, dayKey, rateLimitError, type UserRateDoc } from "./reports";
import { boundingBox } from "./geo";
import { firebaseConfig, isFirebaseConfigured } from "./firebase-config";

let appInstance: FirebaseApp | null = null;
let dbInstance: Firestore | null = null;
let authInstance: Auth | null = null;

function getFirebaseServices(): { app: FirebaseApp; db: Firestore; auth: Auth } | null {
  if (!isFirebaseConfigured() || typeof window === "undefined") return null;

  if (!appInstance) {
    appInstance = getApps().length ? getApps()[0] : initializeApp(firebaseConfig);

    if (process.env.NEXT_PUBLIC_RECAPTCHA_SITE_KEY) {
      try {
        initializeAppCheck(appInstance, {
          provider: new ReCaptchaV3Provider(process.env.NEXT_PUBLIC_RECAPTCHA_SITE_KEY),
          isTokenAutoRefreshEnabled: true,
        });
      } catch {
        // Already initialized (dev fast refresh)
      }
    }

    dbInstance = getFirestore(appInstance);
    authInstance = getAuth(appInstance);
  }

  return { app: appInstance, db: dbInstance!, auth: authInstance! };
}

export async function ensureSignedInUid(): Promise<string> {
  const services = getFirebaseServices();
  if (!services) return "local_demo_user";
  await services.auth.authStateReady();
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

function isoFrom(value: unknown): string {
  if (value instanceof Timestamp) return value.toDate().toISOString();
  if (typeof value === "string") return value;
  return new Date().toISOString();
}

function toPendingStation(id: string, data: DocumentData): PendingStation {
  return {
    id,
    name: String(data.name ?? ""),
    brand: String(data.brand ?? "Other"),
    lat: Number(data.lat),
    lng: Number(data.lng),
    addedBy: String(data.addedBy ?? ""),
    confirmedBy: Array.isArray(data.confirmedBy) ? data.confirmedBy.map(String) : [],
    flaggedBy: Array.isArray(data.flaggedBy) ? data.flaggedBy.map(String) : [],
    approved: data.approved === true,
    createdAt: isoFrom(data.createdAt),
  };
}

/**
 * Pending stations near a point (one range query on lat, lng filtered here),
 * or every pending station when `area` is omitted (admin page only).
 * Reads cost one per returned document, so the app calls this only when the
 * user's area changes or they tap refresh, not on the 2-minute timer.
 */
export async function fetchPendingStations(area?: {
  center: { lat: number; lng: number };
  radiusMeters: number;
}): Promise<PendingStation[] | null> {
  const services = getFirebaseServices();
  if (!services) return null;
  const col = collection(services.db, "pendingStations");

  if (!area) {
    const snap = await getDocs(col);
    return snap.docs.map((d) => toPendingStation(d.id, d.data()));
  }

  const box = boundingBox(area.center, area.radiusMeters);
  const snap = await getDocs(
    query(col, where("lat", ">=", box.minLat), where("lat", "<=", box.maxLat), limit(100))
  );
  return snap.docs
    .map((d) => toPendingStation(d.id, d.data()))
    .filter((p) => p.lng >= box.minLng && p.lng <= box.maxLng);
}

function toUserRateDoc(data: DocumentData | undefined): UserRateDoc | null {
  if (!data) return null;
  return {
    lastReportAtMs: data.lastReportAt instanceof Timestamp ? data.lastReportAt.toMillis() : null,
    day: typeof data.day === "number" ? data.day : null,
    reportsToday: Number(data.reportsToday ?? 0),
    banned: data.banned === true,
  };
}

// Demo mode (no Firebase) still enforces the cooldown so it behaves like production.
let demoLastReportAt: number | null = null;

/**
 * Writes a report in one transaction that matches firestore.rules:
 * 1) reports/{id}
 * 2) users/{uid} rate-limit create/update
 * 3) live/addis: this station's entry, rebuilt from the *current* server copy
 *    so reports other people sent since our last refresh are kept.
 * Returns the fresh live document including the new report.
 */
export async function submitFuelReport(
  stationId: string,
  fuel: FuelType,
  status: ReportStatus,
  localLiveDoc: LiveCityDoc
): Promise<LiveCityDoc> {
  const uid = await ensureSignedInUid();
  const now = Date.now();
  const newCompact: CompactReport = { s: toReportCode(status), t: new Date(now).toISOString(), u: uid };

  const services = getFirebaseServices();
  if (!services) {
    const err = rateLimitError(
      demoLastReportAt === null
        ? null
        : { lastReportAtMs: demoLastReportAt, day: dayKey(), reportsToday: 0, banned: false },
      now
    );
    if (err) throw new Error(err);
    demoLastReportAt = now;
    return { ...localLiveDoc, [stationId]: buildNextEntry(localLiveDoc[stationId], fuel, newCompact) };
  }

  const { db } = services;
  const liveRef = doc(db, "live", "addis");
  const userRef = doc(db, "users", uid);
  const reportRef = doc(collection(db, "reports"));

  return runTransaction(db, async (tx) => {
    const [liveSnap, userSnap] = await Promise.all([tx.get(liveRef), tx.get(userRef)]);
    if (!liveSnap.exists()) {
      throw new Error("The live/addis document is missing. Create it in the Firestore console (setup step 8).");
    }

    const user = toUserRateDoc(userSnap.data());
    const limitMsg = rateLimitError(user, now);
    if (limitMsg) throw new Error(limitMsg);

    const liveDoc = liveSnap.data() as LiveCityDoc;
    const nextEntry = buildNextEntry(liveDoc[stationId], fuel, newCompact);
    const today = dayKey(new Date(now));

    tx.set(reportRef, {
      stationId,
      fuel,
      status,
      uid,
      createdAt: serverTimestamp(),
      expireAt: Timestamp.fromMillis(now + 48 * 60 * 60 * 1000),
    });

    if (!userSnap.exists()) {
      tx.set(userRef, {
        banned: false,
        trust: 1.0,
        lastReportAt: serverTimestamp(),
        day: today,
        reportsToday: 1,
      });
    } else {
      tx.update(userRef, {
        lastReportAt: serverTimestamp(),
        day: today,
        reportsToday: user && user.day === today ? user.reportsToday + 1 : 1,
      });
    }

    tx.update(liveRef, { [stationId]: nextEntry });
    return { ...liveDoc, [stationId]: nextEntry };
  });
}

export async function createPendingStation(input: {
  name: string;
  brand: string;
  lat: number;
  lng: number;
}): Promise<PendingStation> {
  const uid = await ensureSignedInUid();
  const services = getFirebaseServices();
  const fields = {
    name: input.name.trim().slice(0, 60),
    brand: input.brand.slice(0, 40),
    lat: input.lat,
    lng: input.lng,
    addedBy: uid,
    confirmedBy: [uid],
  };

  if (!services) {
    return {
      id: `pending_${Date.now()}`,
      ...fields,
      flaggedBy: [],
      approved: false,
      createdAt: new Date().toISOString(),
    };
  }

  const docRef = await addDoc(collection(services.db, "pendingStations"), {
    ...fields,
    createdAt: serverTimestamp(),
  });
  return { id: docRef.id, ...fields, flaggedBy: [], approved: false, createdAt: new Date().toISOString() };
}

export async function confirmPendingStation(station: PendingStation): Promise<PendingStation> {
  const uid = await ensureSignedInUid();
  if (station.confirmedBy.includes(uid)) return station;
  const services = getFirebaseServices();
  if (!services) return { ...station, confirmedBy: [...station.confirmedBy, uid] };

  // Read the current list first: the rule requires appending exactly our uid
  // to what is stored, which may include confirmations we haven't seen yet.
  const ref = doc(services.db, "pendingStations", station.id);
  return runTransaction(services.db, async (tx) => {
    const snap = await tx.get(ref);
    if (!snap.exists()) throw new Error("This station was already removed or approved.");
    const current = toPendingStation(snap.id, snap.data());
    if (current.confirmedBy.includes(uid)) return current;
    const confirmedBy = [...current.confirmedBy, uid];
    tx.update(ref, { confirmedBy });
    return { ...current, confirmedBy };
  });
}

export async function flagPendingStation(station: PendingStation): Promise<PendingStation> {
  const uid = await ensureSignedInUid();
  if (station.flaggedBy.includes(uid)) return station;
  const services = getFirebaseServices();
  if (!services) return { ...station, flaggedBy: [...station.flaggedBy, uid] };

  const ref = doc(services.db, "pendingStations", station.id);
  return runTransaction(services.db, async (tx) => {
    const snap = await tx.get(ref);
    if (!snap.exists()) throw new Error("This station was already removed.");
    const current = toPendingStation(snap.id, snap.data());
    if (current.flaggedBy.includes(uid)) return current;
    const flaggedBy = [...current.flaggedBy, uid];
    tx.update(ref, { flaggedBy });
    return { ...current, flaggedBy };
  });
}

// ---- Admin ----

/** True when admins/{uid} exists. The rules let a user read only their own admin doc. */
export async function checkIsAdmin(): Promise<boolean> {
  const services = getFirebaseServices();
  if (!services) return false;
  const uid = await ensureSignedInUid();
  const snap = await getDoc(doc(services.db, "admins", uid));
  return snap.exists();
}

export async function approvePendingStation(id: string): Promise<void> {
  const services = getFirebaseServices();
  if (!services) return;
  await updateDoc(doc(services.db, "pendingStations", id), { approved: true });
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
      createdAt: isoFrom(data.createdAt),
    };
  });
}

/** Works even if the user has never reported (no users/{uid} doc yet). */
export async function banUserByUid(uid: string): Promise<void> {
  const services = getFirebaseServices();
  if (!services) throw new Error("Firebase is not configured.");
  if (!uid) throw new Error("Missing user id.");
  await setDoc(doc(services.db, "users", uid), { banned: true }, { merge: true });
}

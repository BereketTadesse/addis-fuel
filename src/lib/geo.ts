import type { AddisHub, PendingStation, Station } from "./types";

export const ADDIS_CENTER = { lat: 9.0108, lng: 38.7613 }; // Meskel Square

export const ADDIS_HUBS: AddisHub[] = [
  { id: "bole", name: "Bole", subLabel: "Airport / Atlas", lat: 8.9972, lng: 38.7868 },
  { id: "piassa", name: "Piassa", subLabel: "Arada", lat: 9.0338, lng: 38.7518 },
  { id: "megenagna", name: "Megenagna", subLabel: "Yeka", lat: 9.0205, lng: 38.8012 },
  { id: "cmc", name: "CMC", subLabel: "Ayat Line", lat: 9.0238, lng: 38.8421 },
  { id: "kazanchis", name: "Kazanchis", subLabel: "Kirkos", lat: 9.0181, lng: 38.7689 },
  { id: "mexico", name: "Mexico", subLabel: "Lideta", lat: 9.0102, lng: 38.7453 },
  { id: "sarbet", name: "Sarbet", subLabel: "Old Airport", lat: 8.9997, lng: 38.7369 },
  { id: "ayat", name: "Ayat", subLabel: "Tafo Direct.", lat: 9.0189, lng: 38.8712 },
  { id: "summit", name: "Summit", subLabel: "Bole Sub-City", lat: 9.0044, lng: 38.8364 },
  { id: "merkato", name: "Merkato", subLabel: "Addis Ketema", lat: 9.0308, lng: 38.7346 },
];

export const ZONE_FILTERS = [
  { id: "all", label: "All Addis" },
  { id: "Bole", label: "Bole (ቦሌ)" },
  { id: "Kirkos", label: "Kirkos (ቂርቆስ)" },
  { id: "Yeka", label: "Yeka (የካ)" },
  { id: "Arada", label: "Arada (አራዳ)" },
];

export function haversineMeters(lat1: number, lng1: number, lat2: number, lng2: number): number {
  const R = 6371000;
  const toRad = (deg: number) => (deg * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLng = toRad(lng2 - lng1);
  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
  return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

export function formatDistanceKm(meters: number): string {
  if (meters < 1000) {
    return `${(meters / 1000).toFixed(1)} km`;
  }
  return `${(meters / 1000).toFixed(1)} km`;
}

export function isDuplicateStation(
  lat: number,
  lng: number,
  stations: Station[],
  pendingStations: PendingStation[],
  thresholdMeters: number = 50
): boolean {
  for (const s of stations) {
    if (haversineMeters(lat, lng, s.lat, s.lng) <= thresholdMeters) return true;
  }
  for (const p of pendingStations) {
    if (haversineMeters(lat, lng, p.lat, p.lng) <= thresholdMeters) return true;
  }
  return false;
}


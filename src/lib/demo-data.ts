import type { CompactReport, LiveCityDoc, PendingStation, ReportCode, Station } from "./types";

function minsAgo(m: number, now: number): string {
  return new Date(now - m * 60000).toISOString();
}

/** Small deterministic hash so each station gets the same demo story on every load. */
function hash(text: string): number {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

const CODES: ReportCode[] = ["a", "a", "a", "q", "q", "e"];
// Report ages (minutes) cover every weight band, including >4h (gray) and 90-240 (faded).
const AGES = [3, 8, 14, 22, 35, 55, 80, 110, 150, 300];

/**
 * Builds fake live reports for demo mode (no Firebase config).
 * Works with whatever stations.json contains, so it never goes stale when the
 * station list is refreshed from OpenStreetMap.
 */
export function getDemoLiveDoc(stations: Station[], now: number = Date.now()): LiveCityDoc {
  const doc: LiveCityDoc = {};
  for (const st of stations) {
    const h = hash(st.id);
    if (h % 5 === 0) continue; // ~20% of stations have no reports at all
    const make = (salt: number): CompactReport[] => {
      const n = 1 + ((h >>> salt) % 3);
      const base = CODES[(h >>> (salt + 2)) % CODES.length];
      const reports: CompactReport[] = [];
      for (let i = 0; i < n; i++) {
        const age = AGES[((h >>> (salt + 4 + i)) + i * 3) % AGES.length];
        const code = i === 2 ? CODES[(h >>> (salt + 7)) % CODES.length] : base;
        reports.push({ s: code, t: minsAgo(age + i * 4, now), u: `demo_${salt}_${i}` });
      }
      return reports.sort((x, y) => y.t.localeCompare(x.t));
    };
    doc[st.id] = { benzine: make(1), nafta: make(9) };
  }
  return doc;
}

export function getDemoPendingStations(now: number = Date.now()): PendingStation[] {
  return [
    {
      id: "pending_gomeju_bole",
      name: "Gomeju - Bole Airport Road",
      brand: "Gomeju",
      lat: 8.9961,
      lng: 38.786,
      addedBy: "demo_driver_1",
      confirmedBy: ["demo_driver_1"],
      flaggedBy: [],
      approved: false,
      createdAt: minsAgo(18, now),
    },
  ];
}

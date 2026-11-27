import type { LiveCityDoc, PendingStation } from "./types";

function minsAgo(m: number): string {
  return new Date(Date.now() - m * 60000).toISOString();
}

export function getDemoLiveDoc(): LiveCityDoc {
  return {
    osm_412558901: {
      benzine: [
        { s: "a", t: minsAgo(4), u: "demo_1" },
        { s: "a", t: minsAgo(11), u: "demo_2" },
        { s: "a", t: minsAgo(19), u: "demo_3" },
      ],
      nafta: [{ s: "q", t: minsAgo(25), u: "demo_4" }],
    },
    osm_412558902: {
      benzine: [
        { s: "q", t: minsAgo(12), u: "demo_5" },
        { s: "q", t: minsAgo(28), u: "demo_6" },
      ],
      nafta: [{ s: "a", t: minsAgo(15), u: "demo_7" }],
    },
    osm_412558903: {
      benzine: [
        { s: "a", t: minsAgo(12), u: "demo_8" },
        { s: "a", t: minsAgo(22), u: "demo_9" },
      ],
      nafta: [
        { s: "q", t: minsAgo(18), u: "demo_10" },
        { s: "e", t: minsAgo(24), u: "demo_11" },
      ],
    },
    osm_412558904: {
      benzine: [{ s: "e", t: minsAgo(18), u: "demo_12" }],
      nafta: [{ s: "e", t: minsAgo(35), u: "demo_13" }],
    },
    osm_412558905: {
      benzine: [{ s: "a", t: minsAgo(22), u: "demo_14" }],
      nafta: [{ s: "a", t: minsAgo(40), u: "demo_15" }],
    },
    osm_412558906: {
      benzine: [{ s: "a", t: minsAgo(8), u: "demo_16" }],
      nafta: [{ s: "a", t: minsAgo(16), u: "demo_17" }],
    },
    osm_412558907: {
      benzine: [{ s: "q", t: minsAgo(31), u: "demo_18" }],
      nafta: [{ s: "q", t: minsAgo(55), u: "demo_19" }],
    },
    osm_412558908: {
      benzine: [{ s: "a", t: minsAgo(300), u: "demo_20" }], // >4h stale
      nafta: [{ s: "q", t: minsAgo(32), u: "demo_21" }],
    },
    osm_412558909: {
      benzine: [{ s: "e", t: minsAgo(60), u: "demo_22" }],
      nafta: [{ s: "a", t: minsAgo(20), u: "demo_23" }],
    },
    osm_412558910: {
      benzine: [{ s: "a", t: minsAgo(110), u: "demo_24" }], // 90-240 min faded
    },
  };
}

export function getDemoPendingStations(): PendingStation[] {
  return [
    {
      id: "pending_gomeju_bole",
      name: "Gomeju - Bole Airport Road",
      brand: "Gomeju",
      lat: 8.9961,
      lng: 38.786,
      addedBy: "demo_driver_1",
      confirmedBy: ["demo_driver_1"],
      createdAt: minsAgo(18),
    },
  ];
}


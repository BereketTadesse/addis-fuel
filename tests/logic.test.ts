import test from "node:test";
import assert from "node:assert/strict";
import { stationStatus } from "../src/lib/status.ts";
import { haversineMeters, isDuplicateStation } from "../src/lib/geo.ts";

test("stationStatus returns unknown when no reports or all >4h old", () => {
  const now = Date.now();
  assert.equal(stationStatus([], now).status, "unknown");

  const stale = [{ s: "a" as const, t: new Date(now - 250 * 60000).toISOString(), u: "u1" }];
  assert.equal(stationStatus(stale, now).status, "unknown");
});

test("stationStatus weights newer reports higher and flags conflicts <= 60%", () => {
  const now = Date.now();
  // 10m ago: available (w=1.0), 100m ago: empty (w=0.3) => 1.0 / 1.3 = 76.9% (>60%, no conflict)
  const clear = [
    { s: "a" as const, t: new Date(now - 10 * 60000).toISOString(), u: "u1" },
    { s: "e" as const, t: new Date(now - 100 * 60000).toISOString(), u: "u2" },
  ];
  const res1 = stationStatus(clear, now);
  assert.equal(res1.status, "available");
  assert.equal(res1.conflict, false);
  assert.equal(res1.faded, false);

  // Two equal recent reports: 1.0 vs 1.0 => 50% <= 60% => conflict = true
  const tied = [
    { s: "q" as const, t: new Date(now - 5 * 60000).toISOString(), u: "u1" },
    { s: "e" as const, t: new Date(now - 6 * 60000).toISOString(), u: "u2" },
  ];
  const res2 = stationStatus(tied, now);
  assert.equal(res2.conflict, true);

  // Report 100m ago only => faded = true
  const faded = [{ s: "q" as const, t: new Date(now - 100 * 60000).toISOString(), u: "u1" }];
  const res3 = stationStatus(faded, now);
  assert.equal(res3.status, "queue");
  assert.equal(res3.faded, true);
});

test("isDuplicateStation blocks stations within 50 meters", () => {
  const stations = [
    { id: "s1", name: "Test", brand: "NOC", lat: 9.0108, lng: 38.7613 },
  ];
  assert.equal(isDuplicateStation(9.0109, 38.7613, stations, [], 50), true);
  assert.equal(isDuplicateStation(9.02, 38.77, stations, [], 50), false);
  assert.ok(haversineMeters(9.0108, 38.7613, 9.0109, 38.7613) < 50);
});


// ---- Added with the rules/report fixes ----
import {
  buildNextEntry,
  dayKey,
  friendlyFirebaseError,
  rateLimitError,
} from "../src/lib/reports.ts";
import { boundingBox, formatDistanceKm, withinRadius } from "../src/lib/geo.ts";
import { escapeHtml } from "../src/lib/html.ts";
import { getDemoLiveDoc } from "../src/lib/demo-data.ts";

test("dayKey is the UTC date as yyyymmdd (what firestore.rules computes)", () => {
  assert.equal(dayKey(new Date("2026-11-28T23:59:59Z")), 20261128);
  assert.equal(dayKey(new Date("2026-01-05T00:00:00Z")), 20260105);
  assert.equal(typeof dayKey(), "number");
});

test("buildNextEntry prepends, keeps 5 newest, and leaves the other fuel alone", () => {
  const old = Array.from({ length: 5 }, (_, i) => ({ s: "a" as const, t: `t${i}`, u: `u${i}` }));
  const nafta = [{ s: "e" as const, t: "n0", u: "x" }];
  const next = buildNextEntry({ benzine: old, nafta }, "benzine", { s: "q", t: "new", u: "me" });
  assert.equal(next.benzine?.length, 5);
  assert.equal(next.benzine?.[0].t, "new");
  assert.equal(next.benzine?.[4].t, "t3");
  assert.deepEqual(next.nafta, nafta);
  assert.deepEqual(buildNextEntry(undefined, "nafta", { s: "a", t: "x", u: "me" }), {
    nafta: [{ s: "a", t: "x", u: "me" }],
  });
});

test("rateLimitError mirrors the 60s cooldown, 30/day limit and bans", () => {
  const now = Date.parse("2026-11-28T10:00:00Z");
  const today = dayKey(new Date(now));
  assert.equal(rateLimitError(null, now), null);
  const base = { lastReportAtMs: now - 61_000, day: today, reportsToday: 3, banned: false };
  assert.equal(rateLimitError(base, now), null);
  assert.match(rateLimitError({ ...base, lastReportAtMs: now - 20_000 }, now) ?? "", /wait 40 seconds/);
  assert.match(rateLimitError({ ...base, reportsToday: 30 }, now) ?? "", /limit of 30/);
  assert.equal(rateLimitError({ ...base, reportsToday: 30, day: today - 1 }, now), null);
  assert.match(rateLimitError({ ...base, banned: true }, now) ?? "", /blocked/);
});

test("friendlyFirebaseError explains permission-denied and keeps our own messages", () => {
  assert.match(friendlyFirebaseError({ code: "permission-denied" }, "x"), /60 seconds/);
  assert.equal(friendlyFirebaseError(new Error("Please wait 5 seconds"), "x"), "Please wait 5 seconds");
  assert.equal(friendlyFirebaseError("weird", "fallback"), "fallback");
});

test("formatDistanceKm shows metres under 1 km", () => {
  assert.equal(formatDistanceKm(300), "300 m");
  assert.equal(formatDistanceKm(4), "10 m");
  assert.equal(formatDistanceKm(1500), "1.5 km");
});

test("withinRadius keeps only stations inside the 5 km circle; boundingBox contains it", () => {
  const center = { lat: 9.0108, lng: 38.7613 };
  const near = { lat: 9.03, lng: 38.77 }; // ~2.3 km
  const far = { lat: 9.08, lng: 38.85 }; // ~12 km
  assert.deepEqual(withinRadius([near, far], center, 5000), [near]);
  const box = boundingBox(center, 5000);
  assert.ok(box.minLat < near.lat && near.lat < box.maxLat && box.minLng < near.lng && near.lng < box.maxLng);
  assert.ok(far.lat > box.maxLat);
});

test("escapeHtml neutralises markup in station names", () => {
  assert.equal(escapeHtml(`<img src=x onerror="a">&'`), "&lt;img src=x onerror=&quot;a&quot;&gt;&amp;&#39;");
});

test("getDemoLiveDoc works for any station ids and is deterministic", () => {
  const stations = Array.from({ length: 20 }, (_, i) => ({
    id: `osm_${1000 + i}`,
    name: "S",
    brand: "B",
    lat: 9,
    lng: 38.7,
  }));
  const now = Date.now();
  const a = getDemoLiveDoc(stations, now);
  const b = getDemoLiveDoc(stations, now);
  assert.deepEqual(a, b);
  assert.ok(Object.keys(a).length > 0);
  for (const id of Object.keys(a)) {
    assert.ok(stations.some((s) => s.id === id));
    const benzine = a[id].benzine ?? [];
    assert.ok(benzine.length >= 1 && benzine.length <= 5);
    assert.equal(stationStatus(benzine, now).reportCount <= benzine.length, true);
  }
});

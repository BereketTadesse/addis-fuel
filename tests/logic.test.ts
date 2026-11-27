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


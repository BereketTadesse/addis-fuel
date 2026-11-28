#!/usr/bin/env node
// Downloads Addis Ababa fuel stations from OpenStreetMap (Overpass API)
// and writes them to public/stations.json.
//
// Usage: npm run stations            (writes public/stations.json)
//        node scripts/fetch-stations.mjs path/to/output.json

import { readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import path from "node:path";

const OVERPASS_URL = "https://overpass-api.de/api/interpreter";
// Same bounding box as project-documentation.md (south, west, north, east)
const BBOX = "8.83,38.65,9.10,38.91";
const QUERY = `[out:json][timeout:60];
(
  node["amenity"="fuel"](${BBOX});
  way["amenity"="fuel"](${BBOX});
);
out center tags;`;

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const outFile = process.argv[2] ?? path.join(root, "public", "stations.json");

function clean(value) {
  return typeof value === "string" ? value.trim() : "";
}

// Known Ethiopian fuel brands, matched against brand/operator/name tags.
const BRAND_PATTERNS = [
  [/total/i, "TotalEnergies"],
  [/\bnoc\b|national oil/i, "NOC"],
  [/\bola\b|oil ?libya|oilibya/i, "OLA Energy"],
  [/yetebaberut|\bybp\b/i, "Yetebaberut (YBP)"],
  [/gomeju/i, "Gomeju"],
  [/\btaf\b/i, "Taf"],
  [/shell/i, "Shell"],
  [/kobil/i, "Kobil"],
  [/dalol/i, "Dalol"],
];

function detectBrand(...texts) {
  for (const text of texts) {
    for (const [pattern, brand] of BRAND_PATTERNS) {
      if (text && pattern.test(text)) return brand;
    }
  }
  return clean(texts[0]) || "Other";
}

function toStation(el) {
  const tags = el.tags ?? {};
  const lat = el.lat ?? el.center?.lat;
  const lng = el.lon ?? el.center?.lon;
  if (typeof lat !== "number" || typeof lng !== "number") return null;

  const rawName = clean(tags["name:en"]) || clean(tags.name);
  const brand = detectBrand(clean(tags.brand), clean(tags.operator), rawName);
  const name = rawName || (brand === "Other" ? "Fuel station" : `${brand} station`);
  const station = {
    // Nodes keep the documented "osm_<id>" form; ways get a "w" so ids never collide.
    id: el.type === "node" ? `osm_${el.id}` : `osm_w${el.id}`,
    name: name.slice(0, 60),
    brand: brand.slice(0, 40),
    lat: Number(lat.toFixed(6)),
    lng: Number(lng.toFixed(6)),
  };
  const amharic = clean(tags["name:am"]) || (/[ሀ-፿]/.test(clean(tags.name)) ? clean(tags.name) : "");
  if (amharic && amharic !== station.name) station.amharicName = amharic.slice(0, 60);
  const subCity = clean(tags["addr:subcity"]) || clean(tags["addr:district"]);
  if (subCity) station.subCity = subCity;
  const street = clean(tags["addr:street"]);
  if (street) station.landmark = street;
  return station;
}

const res = await fetch(OVERPASS_URL, {
  method: "POST",
  headers: {
    "Content-Type": "application/x-www-form-urlencoded",
    "User-Agent": "addis-fuel-station-import/1.0",
  },
  body: new URLSearchParams({ data: QUERY }),
});
if (!res.ok) {
  console.error(`Overpass request failed: ${res.status} ${res.statusText}`);
  process.exit(1);
}

const data = await res.json();
const stations = (data.elements ?? [])
  .map(toStation)
  .filter(Boolean)
  .sort((a, b) => a.id.localeCompare(b.id));

if (stations.length === 0) {
  console.error("Overpass returned no stations; leaving the existing file untouched.");
  process.exit(1);
}

// Preserve any admin-approved user-submitted stations (id starting with "usr_")
let customStations = [];
try {
  const existing = JSON.parse(await readFile(outFile, "utf8"));
  if (Array.isArray(existing)) {
    customStations = existing.filter((s) => typeof s?.id === "string" && s.id.startsWith("usr_"));
  }
} catch {
  // File may not exist yet
}

const merged = [...stations, ...customStations].sort((a, b) => a.id.localeCompare(b.id));
await writeFile(outFile, JSON.stringify(merged, null, 2) + "\n");
console.log(
  `Wrote ${merged.length} stations (${customStations.length} custom preserved) to ${
    path.relative(process.cwd(), outFile) || outFile
  }`
);

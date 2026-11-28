// Bump APP_CACHE when changing this file's caching behavior.
const APP_CACHE = "addis-fuel-app-v2";
const TILE_CACHE = "addis-fuel-tiles-v1";
const MAX_TILES = 400; // roughly 6-8 MB of OSM tiles
const PRECACHE = ["/", "/list", "/add", "/location", "/stations.json", "/logo.svg", "/manifest.json"];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(APP_CACHE)
      // Cache each URL on its own so one missing page can't stop the worker installing.
      .then((cache) => Promise.allSettled(PRECACHE.map((url) => cache.add(url))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(keys.filter((k) => k !== APP_CACHE && k !== TILE_CACHE).map((k) => caches.delete(k)))
      )
      .then(() => self.clients.claim())
  );
});

async function trimCache(name, maxEntries) {
  const cache = await caches.open(name);
  const keys = await cache.keys();
  // Oldest entries come first; delete the overflow.
  await Promise.all(keys.slice(0, Math.max(0, keys.length - maxEntries)).map((k) => cache.delete(k)));
}

/** Network first, falling back to cache when offline. Used for pages and data. */
async function networkFirst(request) {
  const cache = await caches.open(APP_CACHE);
  try {
    const res = await fetch(request);
    if (res.ok) cache.put(request, res.clone());
    return res;
  } catch (err) {
    const cached = (await cache.match(request)) || (request.mode === "navigate" && (await cache.match("/")));
    if (cached) return cached;
    throw err;
  }
}

/** Cache first. Safe for files whose URL changes when their content changes. */
async function cacheFirst(request, cacheName) {
  const cache = await caches.open(cacheName);
  const cached = await cache.match(request);
  if (cached) return cached;
  const res = await fetch(request);
  if (res.ok || res.type === "opaque") {
    await cache.put(request, res.clone());
    if (cacheName === TILE_CACHE) trimCache(TILE_CACHE, MAX_TILES);
  }
  return res;
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);

  // Never cache Firebase / Google APIs: live data must be fresh.
  if (url.hostname.endsWith("googleapis.com") || url.hostname.includes("firebase") || url.hostname.includes("gstatic")) {
    return;
  }

  if (url.hostname.endsWith("tile.openstreetmap.org") || url.pathname.match(/\/\d+\/\d+\/\d+(@2x)?\.png$/)) {
    event.respondWith(cacheFirst(request, TILE_CACHE));
    return;
  }

  if (url.origin !== self.location.origin) return;

  // Next.js build files have content hashes in their names, so they never go stale.
  if (url.pathname.startsWith("/_next/static/")) {
    event.respondWith(cacheFirst(request, APP_CACHE));
    return;
  }

  // Pages, stations.json and everything else: fresh when online, cached when offline.
  event.respondWith(networkFirst(request));
});

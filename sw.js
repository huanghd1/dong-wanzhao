// Service Worker for 东东设计万物 — eliminates repeat GitHub Pages 10-min cache-expiry stalls
const SHELL_CACHE = "ddv-shell-v19";
const IMG_CACHE = "ddv-img-v1";
const DATA_CACHE = "ddv-data-v2";
const MAX_IMG_ENTRIES = 500;

self.addEventListener("install", () => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  const keep = new Set([SHELL_CACHE, IMG_CACHE, DATA_CACHE]);
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => !keep.has(k)).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

async function trimCache(cacheName, maxEntries) {
  const cache = await caches.open(cacheName);
  const keys = await cache.keys();
  if (keys.length <= maxEntries) return;
  const excess = keys.length - maxEntries;
  for (let i = 0; i < excess; i++) {
    await cache.delete(keys[i]);
  }
}

async function cacheFirst(request, cacheName, maxEntries = 0) {
  const cache = await caches.open(cacheName);
  const hit = await cache.match(request);
  if (hit) return hit;
  const res = await fetch(request);
  if (res && res.status === 200 && res.type === "basic") {
    cache.put(request, res.clone()).then(() => {
      if (maxEntries > 0) trimCache(cacheName, maxEntries);
    });
  }
  return res;
}

async function networkFirst(request, cacheName, cacheKey = request) {
  const cache = await caches.open(cacheName);
  try {
    const res = await fetch(request, { cache: "no-store" });
    if (res && res.status === 200 && res.type === "basic") {
      cache.put(cacheKey, res.clone());
    }
    return res;
  } catch {
    const hit = await cache.match(cacheKey);
    if (hit) return hit;
    throw new Error("Network unavailable and no cached fallback");
  }
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  // 1. Immutable media assets (thumbs, animated WebP, HD JPG/PNG/SVG): CacheFirst (0ms repeat!)
  if (url.pathname.includes("/assets/refs/")) {
    event.respondWith(cacheFirst(request, IMG_CACHE, MAX_IMG_ENTRIES));
    return;
  }

  // 2. Daily feed JSON: NetworkFirst with canonical cache key (strips ?t= timestamp so cache never leaks & fallback always works)
  if (url.pathname.endsWith("/daily-feed.json")) {
    const canonicalKey = url.origin + url.pathname;
    event.respondWith(networkFirst(request, DATA_CACHE, canonicalKey));
    return;
  }

  // 3. HTML navigation: NetworkFirst (always latest, offline resilient)
  if (request.mode === "navigate") {
    event.respondWith(networkFirst(request, DATA_CACHE));
    return;
  }

  // 3. Versioned static JS/CSS (?v=): CacheFirst
  if (url.search.includes("v=") && (request.destination === "script" || request.destination === "style")) {
    event.respondWith(cacheFirst(request, SHELL_CACHE));
  }
});

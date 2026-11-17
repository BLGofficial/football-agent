/* Квантов +EV Футболен Агент — PWA Service Worker */
const CACHE_SHELL = "quant-ev-shell-v3";
const CACHE_LOGOS = "quant-ev-logos-v3";

const PRECACHE_URLS = [
  "/",
  "/manifest.webmanifest",
  "/static/styles.css",
  "/static/app.js",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
  "/static/icons/apple-touch-icon.png",
  "/static/icons/favicon.svg",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE_SHELL)
      .then((cache) => cache.addAll(PRECACHE_URLS))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((k) => k !== CACHE_SHELL && k !== CACHE_LOGOS)
            .map((k) => caches.delete(k))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Cache-first for team crests & icons (super fast visual load)
  if (url.pathname === "/api/logo-proxy" || url.pathname.startsWith("/static/icons/")) {
    event.respondWith(
      caches.open(CACHE_LOGOS).then(async (cache) => {
        const cached = await cache.match(req);
        if (cached) return cached;
        try {
          const netResp = await fetch(req);
          if (netResp && netResp.status === 200) {
            cache.put(req, netResp.clone());
          }
          return netResp;
        } catch (_) {
          return new Response("", { status: 404 });
        }
      })
    );
    return;
  }

  // Network-first with offline cache fallback for app shell & read-only GET endpoints
  event.respondWith(
    fetch(req)
      .then((netResp) => {
        if (netResp && netResp.status === 200) {
          const clone = netResp.clone();
          caches.open(CACHE_SHELL).then((c) => c.put(req, clone));
        }
        return netResp;
      })
      .catch(async () => {
        const cached = await caches.match(req);
        if (cached) return cached;
        if (req.mode === "navigate") {
          return caches.match("/");
        }
        return new Response(
          JSON.stringify({ ok: false, offline: true, error: "Офлайн режим — показани са кешираните данни." }),
          { status: 503, headers: { "Content-Type": "application/json; charset=utf-8" } }
        );
      })
  );
});

/* Квантов +EV Футболен Агент — PWA Service Worker */
const CACHE_SHELL = "quant-ev-shell-v4";
const CACHE_ASSETS = "quant-ev-assets-v5";
// v5: fonts moved from Inter to Sofia Sans; dropping v4 evicts the Inter files.
// v4: crests are now 128px WebP; dropping v3 evicts the old 500px PNGs.
const CACHE_LOGOS = "quant-ev-logos-v4";

const PRECACHE_URLS = [
  "/",
  "/manifest.webmanifest",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
  "/static/icons/apple-touch-icon.png",
  "/static/icons/favicon.svg",
];

// Versioned CSS/JS (?v=<content hash>) and fonts are immutable: serve from cache without a round trip.
function isImmutableAsset(url) {
  return url.pathname.startsWith("/static/") && (url.searchParams.has("v") || url.pathname.startsWith("/static/fonts/"));
}

/** Precache the versioned assets the current HTML references and the fonts they name, so the shell works offline on first install. */
async function precacheVersionedAssets() {
  const html = await (await fetch("/", { cache: "no-cache" })).text();
  const urls = new Set(html.match(/\/static\/[^"'\s?]+\?v=[\w-]+/g) || []);
  const cache = await caches.open(CACHE_ASSETS);
  await cache.addAll([...urls]);
  // Only some faces are preloaded in the HTML; the stylesheets name the rest, which offline needs too.
  const fonts = new Set();
  const scanFonts = (text) => (text.match(/\/static\/fonts\/[^"'\s)]+\.woff2/g) || []).forEach((u) => fonts.add(u));
  scanFonts(html);
  for (const u of urls) {
    if (/\.css\?/.test(u)) scanFonts(await (await cache.match(u)).text());
  }
  await cache.addAll([...fonts]);
}

/** Drop older versions of the same file so the assets cache doesn't grow with every deploy. */
async function pruneOldVersions(cache, url) {
  const keys = await cache.keys();
  await Promise.all(
    keys
      .filter((k) => {
        const u = new URL(k.url);
        return u.pathname === url.pathname && u.search !== url.search;
      })
      .map((k) => cache.delete(k))
  );
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE_SHELL)
      .then((cache) => cache.addAll(PRECACHE_URLS))
      .then(() => precacheVersionedAssets().catch(() => {}))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  const keep = new Set([CACHE_SHELL, CACHE_ASSETS, CACHE_LOGOS]);
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => !keep.has(k)).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  if (isImmutableAsset(url)) {
    event.respondWith(
      caches.open(CACHE_ASSETS).then(async (cache) => {
        const cached = await cache.match(req);
        if (cached) return cached;
        const netResp = await fetch(req);
        if (netResp && netResp.status === 200) {
          await cache.put(req, netResp.clone());
          if (url.searchParams.has("v")) pruneOldVersions(cache, url);
        }
        return netResp;
      })
    );
    return;
  }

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

  // Network-first with offline cache fallback for app shell & read-only GET endpoints.
  // "?refresh=1" variants share one cache entry so the offline cache cannot grow per click.
  const cacheKey = url.searchParams.has("refresh")
    ? new Request(url.origin + url.pathname, { headers: req.headers })
    : req;
  event.respondWith(
    fetch(req)
      .then((netResp) => {
        if (netResp && netResp.status === 200) {
          const clone = netResp.clone();
          caches.open(CACHE_SHELL).then((c) => c.put(cacheKey, clone));
        }
        return netResp;
      })
      .catch(async () => {
        const cached = await caches.match(cacheKey);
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

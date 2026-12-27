/* TreeRing 离线壳：缓存静态资源与页面外壳，数据接口始终走网络。 */
const VERSION = "treering-shell-v1";

const SHELL = [
  "/",
  "/timeline",
  "/topics",
  "/settings",
  "/trash",
  "/chapter",
  "/static/chat.html",
  "/static/index.html",
  "/static/topics.html",
  "/static/settings.html",
  "/static/trash.html",
  "/static/chapter.html",
  "/static/style.css",
  "/static/common.js",
  "/static/chat.js",
  "/static/app.js",
  "/static/topics.js",
  "/static/settings.js",
  "/static/trash.js",
  "/static/chapter.js",
  "/manifest.webmanifest",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(VERSION)
      .then((cache) => cache.addAll(SHELL))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== VERSION).map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (
    url.pathname.startsWith("/api/") ||
    url.pathname === "/health" ||
    url.pathname === "/healthz" ||
    url.pathname === "/sw.js"
  ) {
    return;
  }

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response.ok) {
            const copy = response.clone();
            caches.open(VERSION).then((cache) => cache.put(request, copy));
          }
          return response;
        })
        .catch(() =>
          caches.match(request, { ignoreSearch: true }).then((hit) => hit || caches.match("/")),
        ),
    );
    return;
  }

  event.respondWith(
    fetch(request)
      .then((response) => {
        if (
          response.ok &&
          (url.pathname.startsWith("/static/") || url.pathname === "/manifest.webmanifest")
        ) {
          const copy = response.clone();
          caches.open(VERSION).then((cache) => cache.put(request, copy));
        }
        return response;
      })
      .catch(() => caches.match(request).then((hit) => hit || Response.error())),
  );
});

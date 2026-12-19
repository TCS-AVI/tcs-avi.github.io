// Service worker: opens the site offline and lets it install as an app.
// Pages and data are fetched network-first (so daily updates show up); images are cache-first.
var V = "tcs-v115";
var CORE = ["./", "index.html", "data.js", "bank-core.js", "reviewed.js", "thoughts.js", "feedback.js", "logo.png", "icon-192.png", "manifest.webmanifest"];
self.addEventListener("install", function (e) {
  e.waitUntil(caches.open(V).then(function (c) {
    return Promise.all(CORE.map(function (u) { return c.add(u).catch(function () { return null; }); }));
  }));
  self.skipWaiting();
});
self.addEventListener("activate", function (e) {
  e.waitUntil(caches.keys().then(function (ks) {
    return Promise.all(ks.filter(function (k) { return k !== V; }).map(function (k) { return caches.delete(k); }));
  }));
  self.clients.claim();
});
self.addEventListener("fetch", function (e) {
  var req = e.request, url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin) return;
  if (/\/bank(-core|-t-[a-z0-9]+)?\.js$/.test(url.pathname)) {
    // The big question bank changes rarely: show the saved copy at once, refresh it quietly for next time.
    e.respondWith(caches.open(V).then(function (c) {
      return c.match(req).then(function (m) {
        var net = fetch(req).then(function (r) { if (r && r.ok) c.put(req, r.clone()); return r; }).catch(function () { return m; });
        return m || net;
      });
    }));
  } else if (/\.(png|webmanifest)$/.test(url.pathname)) {
    e.respondWith(caches.match(req).then(function (m) { return m || fetch(req); }));
  } else {
    // Network first so daily updates show up, but on a slow connection use the saved copy after 2.5 seconds so the app still opens fast.
    var fallback = function () { return caches.match(req).then(function (m) { return m || caches.match("index.html"); }); };
    var net = fetch(req).then(function (r) {
      var copy = r.clone(); caches.open(V).then(function (c) { c.put(req, copy); }); return r;
    });
    var slow = new Promise(function (res) { setTimeout(function () { caches.match(req).then(function (m) { res(m || null); }); }, 2500); });
    e.respondWith(Promise.race([net.catch(fallback), slow.then(function (m) { return m || net.catch(fallback); })]));
  }
});

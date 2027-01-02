// The network always comes first, so an installed copy never shows an old list while online.
// The saved copy is used only when the network fails or takes longer than WAIT.
const CACHE = 'dnb.show';
const WAIT = 5000;
const FILES = ['/', '/regularity.html', '/privacy.html', '/style.css', '/share.js', '/filter.js', '/app.js',
  '/favicon.svg', '/app.webmanifest', '/icon-192.png', '/fonts/archivo.woff2'];

self.addEventListener('install', event => {
  self.skipWaiting();
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(FILES)));
});

self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));

self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  const path = url.pathname === '/index.html' ? '/' : url.pathname;
  // A listing's own page, such as /bassdrive, is saved once opened.
  const listing = event.request.mode === 'navigate' && !path.includes('.');
  // Streams, analytics and everything else go straight to the network.
  if (event.request.method !== 'GET' || url.origin !== location.origin || !(listing || FILES.includes(path))) return;
  const fresh = fetch(event.request).then(async response => {
    if (response.ok) {
      const copy = response.clone();
      await caches.open(CACHE).then(cache => cache.put(path, copy)).catch(() => {});
    }
    return response;
  });
  event.waitUntil(fresh.catch(() => {}));
  event.respondWith((async () => {
    const late = new Promise((_, reject) => setTimeout(reject, WAIT, new Error('slow network')));
    try {
      return await Promise.race([fresh, late]);
    } catch {
      // Offline on a listing never opened before: show the saved list instead.
      return await caches.match(path) || await fresh.catch(async error => (listing && await caches.match('/')) || Promise.reject(error));
    }
  })());
});

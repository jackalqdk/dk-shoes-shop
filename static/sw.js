const CACHE_NAME = 'DKM-v2';
const urlsToCache = [
  '/',
  '/shop',
  '/static/css/style.css',
  '/static/manifest.json',
  '/static/images/logo.png',
  '/static/images/icon-192.png'
];

self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE_NAME).then(cache => cache.addAll(urlsToCache))
  );
});

self.addEventListener('fetch', event => {
  event.respondWith(
    caches.match(event.request).then(response => {
      return response || fetch(event.request);
    })
  );
});
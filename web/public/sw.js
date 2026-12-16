// Bele's service worker: it keeps the app shell (the page, its scripts, styles, fonts and icons) so the app opens on
// a weak network. It never stores an /api answer: prices, offers, money and the case file are always read live.
const SHELL = 'bele-shell-v1'
const CORE = ['/', '/manifest.webmanifest', '/bele.svg', '/icon-192.png', '/icon-512.png']

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(SHELL).then((c) => c.addAll(CORE)).then(() => self.skipWaiting()))
})
self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== SHELL).map((k) => caches.delete(k)))).then(() => self.clients.claim()))
})
self.addEventListener('fetch', (e) => {
  const req = e.request
  if (req.method !== 'GET') return
  const url = new URL(req.url)
  // never the API, never another site's request except the font files
  if (url.origin === self.location.origin && url.pathname.startsWith('/api')) return
  const font = /^https:\/\/fonts\.(googleapis|gstatic)\.com$/.test(url.origin)
  if (url.origin !== self.location.origin && !font) return
  if (req.mode === 'navigate') {
    // the page: the network first (a new build shows at once), the kept copy when there is no network
    e.respondWith(fetch(req).then((r) => { const copy = r.clone(); caches.open(SHELL).then((c) => c.put('/', copy)); return r }).catch(() => caches.match('/')))
    return
  }
  // built files carry a hash in their name, so a kept copy is always the right one
  e.respondWith(caches.match(req).then((hit) => hit || fetch(req).then((r) => {
    if (r.ok || r.type === 'opaque') { const copy = r.clone(); caches.open(SHELL).then((c) => c.put(req, copy)) }
    return r
  })))
})

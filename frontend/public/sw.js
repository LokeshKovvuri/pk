// Network-first service worker: always fresh when online, app shell still opens offline.
const CACHE = 'pk-web-v1';
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(
  caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())
));
self.addEventListener('fetch', e => {
  const req = e.request, url = new URL(req.url);
  if (req.method !== 'GET' || url.origin !== location.origin || url.pathname.startsWith('/api') || url.pathname === '/ws') return;
  e.respondWith(
    fetch(req).then(res => { const copy = res.clone(); caches.open(CACHE).then(c => c.put(req, copy)); return res; })
      .catch(() => caches.match(req).then(r => r || caches.match('/')))
  );
});
self.addEventListener('push', e => {
  let data = {};
  try { data = e.data ? e.data.json() : {}; } catch { data = { body: 'You have a reminder.' }; }
  const url = new URL(typeof data.url === 'string' ? data.url : '/', self.location.origin);
  const path = url.origin === self.location.origin ? url.pathname + url.search + url.hash : '/';
  e.waitUntil(self.registration.showNotification(
    typeof data.title === 'string' ? data.title : 'Promise Keeper',
    { body: typeof data.body === 'string' ? data.body : 'You have promises that need your attention.',
      icon: '/icon-192.png', data: { path } }
  ));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const target = new URL(e.notification.data && e.notification.data.path || '/', self.location.origin);
  const path = target.origin === self.location.origin ? target.href : self.location.origin + '/';
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(clients => {
    const client = clients.find(c => new URL(c.url).origin === self.location.origin);
    return client ? client.focus().then(() => client.navigate(path)) : self.clients.openWindow(path);
  }));
});

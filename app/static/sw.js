/* ทำอย่างเดียว: เปิดหน้าไม่ได้เพราะไม่มีเน็ต -> แสดงหน้า offline
   ห้ามเก็บหน้าอื่นหรือข้อมูลลงแคช (มีข้อมูลนักเรียน/บุคลากร และผู้ใช้ต้องเห็นข้อมูลล่าสุดเสมอ) */
const CACHE = 'ekkasan-offline-v1', OFFLINE = '/static/offline.html';
self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.add(new Request(OFFLINE, { cache: 'reload' }))).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys()
    .then(ks => Promise.all(ks.filter(k => k.startsWith('ekkasan-') && k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  if (e.request.mode !== 'navigate' || e.request.method !== 'GET') return;
  e.respondWith(fetch(e.request).catch(() => caches.match(OFFLINE).then(r => r || Response.error())));
});

/* AI 사무실 서비스 워커
   - 설치 요건 충족용 최소 구현
   - 네트워크 우선: 항상 최신 파일을 먼저 시도하고, 실패했을 때만 캐시로 대체
   - status.json 은 캐시에 저장하지 않아 화면이 항상 최신 상태를 읽습니다 */
const CACHE = 'ai-office-v45';
const PRECACHE = [
  './',
  './index.html',
  './room.html',
  './room.webmanifest',
  './tools.html',
  './tools.webmanifest',
  './trends.html',
  './trends.webmanifest',
  './work-log.html',
  './invites.html',
  './limits.html',
  './limits.webmanifest',
  './allinone.html',
  './allinone-manifest.json',
  './assets/allinone-icon.svg',
  './assets/allinone-180.png',
  './assets/allinone-192.png',
  './assets/allinone-512.png',
  './assets/allinone-maskable-192.png',
  './assets/allinone-maskable-512.png',
  './gudocam.html',
  './deck-studio.html',
  './manifest-gudocam.json',
  './assets/gudocam-180.png',
  './assets/gudocam-192.png',
  './assets/gudocam-512.png',
  './assets/gudocam-maskable-192.png',
  './assets/gudocam-maskable-512.png',
  './assets/limits-180.png',
  './assets/limits-192.png',
  './assets/limits-512.png',
  './assets/limits-maskable-192.png',
  './assets/limits-maskable-512.png',
  './english.html',
  './english-data.js',
  './english-manifest.json',
  './assets/gene-english-180.png',
  './assets/gene-english-192.png',
  './assets/gene-english-512.png',
  './manifest.json',
  './favicon.ico',
  './assets/favicon-96.png',
  './assets/icon-180.png',
  './assets/icon-192.png',
  './assets/icon-512.png',
  './assets/icon-maskable-192.png',
  './assets/icon-maskable-512.png',
  './assets/office-topdown-map.png',
  './assets/office-real-day.jpg',
  './assets/office-real-night.jpg',
  './office3d.js',
  './assets/vendor/three.min.js',
  './body.html',
  './body-manifest.json',
  './body-icon.svg',
  './assets/body-180.png',
  './assets/body-192.png',
  './assets/body-512.png',
  './assets/body-maskable-192.png',
  './assets/body-maskable-512.png',
  './docs.html',
  './docs-manifest.json',
  './docs-icon.svg',
  './assets/docs-180.png',
  './assets/docs-192.png',
  './assets/docs-512.png',
  './assets/docs-maskable-192.png',
  './assets/docs-maskable-512.png',
  './vendor/xlsx.full.min.js',
  './vendor/fflate.min.js',
  './assets/vendor/pdf.min.js',
  './assets/vendor/pdf.worker.min.js'
];

self.addEventListener('install', (e) => {
  self.skipWaiting();
  e.waitUntil(
    caches.open(CACHE)
      .then((c) => Promise.all(PRECACHE.map((u) => c.add(u).catch(() => {}))))
      .catch(() => {})
  );
});

self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  e.respondWith(
    fetch(req, { cache: 'no-store' })
      .then((res) => {
        const noStore = url.pathname.endsWith('/status.json') || url.pathname.endsWith('work-log-data.json') || url.pathname.endsWith('sw.js');
        if (res && res.ok && !noStore) {
          const copy = res.clone();
          caches.open(CACHE).then((c) => c.put(req, copy)).catch(() => {});
        }
        return res;
      })
      .catch(() =>
        caches.match(req).then((hit) => {
          if (hit) return hit;
          if (req.mode === 'navigate') return caches.match('./index.html');
          return Response.error();
        })
      )
  );
});

const CACHE_NAME = 'openreel-shell-v1';

const BYPASS_PREFIXES = [
  '/api/',
  '/05_output/',
  '/02_video_tho/',
  '/04_workspace/',
  '/files/',
  '/assets/',
  '/01_video_mau/',
  '/03_voice_clone/',
  '/style_frames/',
];

const OFFLINE_HTML = `<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />
  <title>OpenReel AI — Mất kết nối</title>
  <style>
    body { margin:0; min-height:100vh; display:flex; align-items:center; justify-content:center;
      background:#09090b; color:#f4f4f5; font-family:Inter,system-ui,-apple-system,sans-serif; padding:24px; }
    .card { max-width:360px; width:100%; background:#18181d; border:1px solid #27272f;
      border-radius:16px; padding:24px; text-align:center; }
    h1 { font-size:18px; margin:0 0 8px; }
    p { font-size:14px; color:#a1a1aa; line-height:1.5; margin:0 0 18px; }
    button { min-height:44px; padding:10px 20px; border:0; border-radius:10px;
      background:#10b981; color:#09090b; font-weight:700; font-size:14px; cursor:pointer; }
  </style>
</head>
<body>
  <div class="card">
    <h1>Không kết nối được máy PC</h1>
    <p>Hãy kiểm tra máy tính chạy TikTok OpenReel AI còn mở và điện thoại đang cùng mạng Wi‑Fi hoặc Tunnel.</p>
    <button onclick="location.reload()">↻ Thử kết nối lại</button>
  </div>
</body>
</html>`;

self.addEventListener('install', (event) => {
  self.skipWaiting();
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(['/static/pwa/icon-192.png', '/static/pwa/icon-512.png'])).catch(() => {})
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  if (req.headers.get('range')) return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (BYPASS_PREFIXES.some((p) => url.pathname.startsWith(p))) return;

  if (req.mode === 'navigate') {
    event.respondWith(
      fetch(req).catch(() =>
        new Response(OFFLINE_HTML, {
          status: 503,
          headers: { 'Content-Type': 'text/html; charset=utf-8' },
        })
      )
    );
    return;
  }

  // Network-first for static PWA icons / shell assets (never serve stale API or media)
  if (url.pathname.startsWith('/static/pwa/')) {
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res.ok) {
            const copy = res.clone();
            caches.open(CACHE_NAME).then((c) => c.put(req, copy)).catch(() => {});
          }
          return res;
        })
        .catch(() => caches.match(req))
    );
  }
});

/* 리코스 서비스 워커: 앱 화면(껍데기)을 캐시해 오프라인에서도 열리게 합니다.
   구글 시트(Apps Script) 같은 다른 도메인 요청과 POST는 건드리지 않습니다. */
var CACHE = 'recourse-app-v101';
var SHELL = [
  './', 'index.html', 're-ad-app.css', 'config.js', 'tex.js', 'mascot.js', 'api.js', 'headlines.js', 'slides.js', 'vendor/compromise-two.mjs', 'runner.js', 'pwa.js', 'pdf-import.js', 'course.js', 'recall.js', 'server.js', 'backup.js', 'sample-data.js', 'sample-more.js', 'app.js',
  'manifest.webmanifest', 'icons/cosmo.svg', 'icons/cosmo-black.svg', 'icons/icon-192.png', 'icons/icon-512.png'
];

self.addEventListener('install', function (e) {
  e.waitUntil(caches.open(CACHE).then(function (c) {
    // 하나가 실패해도 설치는 계속
    return Promise.all(SHELL.map(function (u) { return c.add(new Request(u, { cache: 'reload' })).catch(function () {}); }));
  }).then(function () { return self.skipWaiting(); }));
});

self.addEventListener('activate', function (e) {
  e.waitUntil(caches.keys().then(function (keys) {
    return Promise.all(keys.filter(function (k) { return k !== CACHE; }).map(function (k) { return caches.delete(k); }));
  }).then(function () { return self.clients.claim(); }));
});

self.addEventListener('fetch', function (e) {
  var req = e.request;
  if (req.method !== 'GET') return;
  var url = new URL(req.url);
  if (url.origin !== location.origin) return;       // CDN 글꼴, Apps Script 등은 브라우저에 맡김
  if (url.pathname.indexOf('/api/') === 0) return;   // AI 생성 요청과 상태는 캐시하지 않음

  // 화면과 스크립트는 네트워크 우선, 실패하면 캐시.
  // no-cache: 브라우저에 남은 예전 파일을 그대로 쓰지 않고 서버에 바뀌었는지 확인한다 (새 화면과 옛 스크립트가 섞이지 않게)
  e.respondWith(
    fetch(req, { cache: 'no-cache' }).then(function (res) {
      if (res.ok) {
        keep(req, res.clone(), res.clone());
        return res;
      }
      // 서버가 꺼졌을 때 오는 오류 화면은 저장하지 않고, 저장해 둔 앱이 있으면 그것을 보여 준다
      return fromCache(req).then(function (hit) { return hit || res; });
    }).catch(function () {
      return fromCache(req).then(function (hit) { return hit || Response.error(); });
    })
  );
});

// 정상 응답이어도 HTML은 리코스 화면일 때만 저장한다 (와이파이 로그인 화면 같은 다른 페이지가 저장본을 덮지 않게)
function keep(req, copy, check) {
  var html = (copy.headers.get('content-type') || '').indexOf('text/html') >= 0;
  var isApp = html ? check.text().then(function (text) { return text.indexOf('id="todayTitle"') >= 0; }) : Promise.resolve(true);
  isApp.then(function (yes) {
    if (yes) caches.open(CACHE).then(function (c) { c.put(req, copy); });
  });
}

// 화면 이동일 때만 index.html로 대신한다 (스크립트 자리에 HTML을 주면 앱이 깨진다)
function fromCache(req) {
  var page = req.mode === 'navigate';
  return caches.match(req, { ignoreSearch: page }).then(function (hit) {
    return hit || (page ? caches.match('index.html') : undefined);
  });
}

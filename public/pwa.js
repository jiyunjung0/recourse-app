/* 리코스 앱 설치(PWA) 도우미: 서비스 워커 등록 + 설치 버튼 */
(function () {
    // 서비스 워커는 https 또는 localhost에서만 동작합니다.
    if ('serviceWorker' in navigator && (location.protocol === 'https:' || location.hostname === 'localhost')) {
        window.addEventListener('load', function () {
            navigator.serviceWorker.register('sw.js').catch(function () { /* 등록 실패해도 사이트는 정상 */ });
        });
    }

    var deferred = null;
    window.addEventListener('beforeinstallprompt', function (e) {
        e.preventDefault();
        deferred = e;
        document.querySelectorAll('[data-install]').forEach(function (b) { b.hidden = false; });
    });
    window.addEventListener('appinstalled', function () {
        deferred = null;
        document.querySelectorAll('[data-install]').forEach(function (b) { b.hidden = true; });
        if (window.ReadAd) ReadAd.track('share', '', 'installed');
    });

    document.addEventListener('click', function (e) {
        var btn = e.target.closest && e.target.closest('[data-install]');
        if (!btn || !deferred) return;
        deferred.prompt();
        deferred.userChoice.finally(function () { deferred = null; btn.hidden = true; });
    });

    window.ReadAdPwa = {
        isStandalone: function () {
            return (window.matchMedia && matchMedia('(display-mode: standalone)').matches) || window.navigator.standalone === true;
        },
        isIos: function () { return /iphone|ipad|ipod/i.test(navigator.userAgent); }
    };
})();

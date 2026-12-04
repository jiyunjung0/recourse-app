/*
 리코스 공통 API: 구글 시트(Apps Script 웹 앱)로 이벤트·설문·가입을 보내고, 토큰으로 자료를 불러옵니다.
 APPS_SCRIPT_URL이 비어 있으면 데모 모드(localStorage만 사용)로 동작합니다.
*/
(function () {
    var cfg = window.READD_CONFIG || {};
    // 이 컴퓨터(localhost)나 파일로 열었을 때는 기록을 시트로 보내지 않는다. 시험과 평가 때의 접속이 지표에 섞이지 않게 한다
    var LOCAL = /^(localhost|127\.0\.0\.1|\[::1\]|)$/.test(location.hostname);
    var live = !!cfg.APPS_SCRIPT_URL && !LOCAL;

    function uid() {
        if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
        return 'x' + Date.now().toString(36) + Math.random().toString(36).slice(2, 12);
    }

    function lsGet(k, fallback) {
        try { var v = localStorage.getItem(k); return v ? JSON.parse(v) : fallback; } catch (e) { return fallback; }
    }
    function lsSet(k, v) {
        try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* 저장 불가 환경은 무시 */ }
    }

    function sessionId() {
        try {
            var s = sessionStorage.getItem('readd_sid');
            if (!s) { s = uid(); sessionStorage.setItem('readd_sid', s); }
            return s;
        } catch (e) { return 'nosession'; }
    }

    function device() { return /Mobi|Android|iPhone|iPad/i.test(navigator.userAgent) ? 'mobile' : 'desktop'; }

    function param(name) {
        try { return new URLSearchParams(location.search).get(name) || ''; } catch (e) { return ''; }
    }

    // 이 브라우저를 구분하는 무작위 번호 (이름이나 이메일과 연결하지 않는다)
    function userId() {
        var id = lsGet('recourse_uid', '');
        if (!id) { id = uid(); lsSet('recourse_uid', id); }
        return id;
    }

    // 시험용 기기의 기록은 번호 앞에 "test-"를 붙여 요약에서 뺀다
    function isTester() { return !!lsGet('recourse_tester', false); }

    // 모든 POST는 text/plain + no-cors (Apps Script는 CORS 사전요청을 받지 않음)
    function post(action, payload) {
        var body = Object.assign({ action: action, uid: (isTester() ? 'test-' : '') + userId(), session: sessionId(), device: device() }, payload || {});
        if (!live) {
            var log = lsGet('readd_demo_log', []);
            log.push(Object.assign({ ts: new Date().toISOString() }, body));
            lsSet('readd_demo_log', log.slice(-200));
            return Promise.resolve({ ok: true, demo: true });
        }
        return fetch(cfg.APPS_SCRIPT_URL, {
            method: 'POST',
            mode: 'no-cors',
            headers: { 'Content-Type': 'text/plain;charset=utf-8' },
            body: JSON.stringify(body)
        }).then(function () { return { ok: true }; })
          .catch(function (err) { return { ok: false, error: String(err) }; });
    }

    function track(event, token, detail) {
        return post('event', { event: event, token: token || '', detail: detail === undefined ? '' : detail });
    }

    // 유입 경로: ?src=... 또는 광고의 utm_source/utm_campaign/utm_content. 마지막으로 받은 값을 이 기기에 기억
    function src() {
        var s = param('src');
        if (!s) s = [param('utm_source'), param('utm_campaign'), param('utm_content')].filter(Boolean).join('/');
        if (s) { s = s.slice(0, 40); lsSet('readd_src', s); return s; }
        return lsGet('readd_src', '');
    }

    // 인스타·카카오톡·네이버 등 앱 안의 브라우저인지 (홈 화면 추가가 안 됨)
    function inApp() {
        var ua = navigator.userAgent;
        if (/Instagram/i.test(ua)) return 'instagram';
        if (/FBAN|FBAV|FB_IAB/i.test(ua)) return 'facebook';
        if (/KAKAOTALK/i.test(ua)) return 'kakaotalk';
        if (/NAVER\(inapp/i.test(ua)) return 'naver';
        return '';
    }

    // 같은 세션에서 방문은 한 번만 기록한다. 화면을 누르거나 스크롤하는 등 사람의 조작이 있을 때만 센다.
    // (채팅창의 링크 미리보기나 검색 로봇처럼 페이지만 열어 본 자동 방문이 "앱을 연 사람"에 섞이지 않게)
    var INTERACTIONS = ['pointerdown', 'keydown', 'touchstart', 'scroll'];
    function trackVisitOnce() {
        var s = src();      // 유입 경로는 조작이 없어도 이 기기에 기억해 둔다
        try {
            if (sessionStorage.getItem('readd_visited')) return;
        } catch (e) { /* 무시 */ }
        var fired = false;
        function fire() {
            if (fired) return;
            fired = true;
            INTERACTIONS.forEach(function (type) { window.removeEventListener(type, fire, true); });
            try { sessionStorage.setItem('readd_visited', '1'); } catch (e) { /* 무시 */ }
            var ref = '';
            try { ref = document.referrer ? new URL(document.referrer).hostname : ''; } catch (e) { /* 무시 */ }
            track('visit', '', 'src=' + s + ';ref=' + ref + ';inapp=' + inApp());
        }
        INTERACTIONS.forEach(function (type) { window.addEventListener(type, fire, { capture: true, passive: true }); });
    }

    // 이 기기에 저장된 가입 정보 → 없으면 서버(시트)에서 토큰으로 조회
    function getEntry(token) {
        var local = lsGet('readd_entry_' + token, null);
        if (local) return Promise.resolve(local);
        if (!live) return Promise.resolve(null);
        return fetch(cfg.APPS_SCRIPT_URL + '?action=entry&t=' + encodeURIComponent(token))
            .then(function (r) { return r.json(); })
            .then(function (j) { return j && j.ok ? j.entry : null; })
            .catch(function () { return null; });
    }

    window.ReadAd = {
        isTester: isTester,
        setTester: function (on) { lsSet('recourse_tester', !!on); },
        live: live,
        uid: uid,
        param: param,
        src: src,
        inApp: inApp,
        post: post,
        track: track,
        trackVisitOnce: trackVisitOnce,
        getEntry: getEntry,
        saveLocalEntry: function (token, entry) {
            lsSet('readd_entry_' + token, entry);
            var list = lsGet('readd_tokens', []);
            if (list.indexOf(token) < 0) { list.push(token); lsSet('readd_tokens', list); }
        },
        // 이 기기에 저장된 자료 목록 (앱 화면용)
        listEntries: function () {
            return lsGet('readd_tokens', []).map(function (t) {
                var e = lsGet('readd_entry_' + t, null);
                return e ? Object.assign({ token: t }, e) : null;
            }).filter(Boolean);
        },
        deleteLocalEntry: function (token) {
            try { localStorage.removeItem('readd_entry_' + token); } catch (e) { /* 무시 */ }
            lsSet('readd_tokens', lsGet('readd_tokens', []).filter(function (t) { return t !== token; }));
        },
        getEmail: function () { return lsGet('readd_email', ''); },
        setEmail: function (email) { lsSet('readd_email', email); },
        // 복습 완료 기록 { "토큰|회차": 시각 }
        getDone: function () { return lsGet('readd_done', {}); },
        // 코스를 다시 짤 때 해당 자료의 완료 기록을 지운다
        clearDone: function (token) {
            var d = lsGet('readd_done', {});
            Object.keys(d).forEach(function (k) { if (k.indexOf(token + '|') === 0) delete d[k]; });
            lsSet('readd_done', d);
        },
        markDone: function (token, round) {
            var d = lsGet('readd_done', {});
            d[token + '|' + round] = new Date().toISOString();
            lsSet('readd_done', d);
        }
    };
})();

/*
 FastAPI 서버 연결.
 서버 주소: 설정 탭에서 입력한 값 -> config.js의 SERVER_URL -> 비어 있으면 앱을 연 주소와 같은 곳.
 (Colab+ngrok으로 앱까지 열면 입력할 것이 없다. ngrok 주소는 실행할 때마다 달라질 수 있어 앱에서 바꿀 수 있게 했다.)
 주소는 사용자가 직접 입력할 때만 바뀐다. 링크의 값으로는 바꾸지 않는다 (자료가 엉뚱한 서버로 가지 않게).
*/
(function () {
    var KEY = 'recourse_server';
    var HEALTH_TIMEOUT = 8000;
    var REQUEST_TIMEOUT = 30000;     // 상태 확인 한 번
    var GENERATE_TIMEOUT = 150000;   // 배포 서버는 이 요청 한 번에 결과를 돌려준다
    var POLL_EVERY = 3000;           // 상태를 확인하는 간격
    var JOB_LIMIT = 8 * 60000;       // 이 시간이 지나도 끝나지 않으면 그만 기다린다
    var MAX_MISSES = 10;             // 연속으로 이만큼 확인에 실패하면 연결이 끊긴 것으로 본다

    function stored() {
        try { return localStorage.getItem(KEY) || ''; } catch (e) { return ''; }
    }

    // 쓸 수 있는 주소면 정리해서 돌려주고, 아니면 null. https 이거나 이 컴퓨터(localhost)만 허용한다.
    function normalize(value) {
        var text = String(value || '').trim().replace(/\/+$/, '');
        if (!text) return '';
        try {
            var url = new URL(text);
            var local = url.hostname === 'localhost' || url.hostname === '127.0.0.1';
            if (url.protocol === 'https:' || (url.protocol === 'http:' && local)) return url.origin;
        } catch (e) { /* 주소가 아님 */ }
        return null;
    }

    function base() {
        var cfg = window.READD_CONFIG || {};
        return stored() || normalize(cfg.SERVER_URL) || '';
    }

    function setBase(value) {
        var clean = normalize(value);
        if (clean === null) return false;
        try {
            if (clean) localStorage.setItem(KEY, clean); else localStorage.removeItem(KEY);
        } catch (e) { /* 저장 불가 */ }
        return true;
    }

    function request(path, options, timeout) {
        var ctl = new AbortController();
        var timer = setTimeout(function () { ctl.abort(); }, timeout);
        var headers = Object.assign({ 'ngrok-skip-browser-warning': '1' }, options.headers || {});
        return fetch(base() + path, Object.assign({}, options, { headers: headers, signal: ctl.signal, cache: 'no-store' }))
            .finally(function () { clearTimeout(timer); });
    }

    // 결과: { backend: 'ai' | 'kiwi', model, services, needsCode } 또는 null(서버 없음)
    function health() {
        return request('/api/health', {}, HEALTH_TIMEOUT)
            .then(function (r) { return r.ok ? r.json() : null; })
            .then(function (j) {
                return j && j.ok ? { backend: j.backend, model: j.model || '', services: Array.isArray(j.services) ? j.services : [], needsCode: !!j.needs_code } : null;
            })
            .catch(function () { return null; });
    }

    var STOP = {
        locked: '접근 코드를 여러 번 틀려 잠시 잠겼습니다. 1분 뒤에 다시 시도하시기 바랍니다.',
        rate_limited: '요청이 많습니다. 1분 뒤에 다시 시도하시기 바랍니다.',
        busy: '서버에 대기 중인 작업이 많습니다. 잠시 뒤에 다시 시도하시기 바랍니다.',
        bad_code: '접근 코드가 맞지 않습니다.',
        bad_origin: '이 주소에서는 AI 서버를 쓸 수 없습니다.',
        too_large: '자료가 너무 큽니다.'
    };

    function wait(ms) { return new Promise(function (resolve) { setTimeout(resolve, ms); }); }

    // 작업이 끝날 때까지 확인한다. 잠깐 끊겨도 서버의 작업은 계속되므로 다시 묻는다.
    function follow(job, onStatus, started, misses) {
        if (Date.now() - started > JOB_LIMIT) return Promise.resolve({ reason: '서버의 작업이 8분 안에 끝나지 않았습니다' });
        return wait(POLL_EVERY).then(function () {
            return request('/api/jobs/' + encodeURIComponent(job), {}, REQUEST_TIMEOUT);
        }).then(function (r) {
            if (r.status === 404) return { reason: '서버가 다시 켜져 작업이 사라졌습니다' };
            return r.json().then(function (j) {
                if (!r.ok || !j.ok) throw new Error('status');
                if (j.status !== 'done') {
                    if (onStatus) onStatus({ status: j.status, ahead: j.ahead, seconds: Math.round((Date.now() - started) / 1000) });
                    return follow(job, onStatus, started, 0);
                }
                if (j.result && j.result.ok) return { data: j.result };
                return { reason: '서버에서 만들지 못했습니다' };
            });
        }).catch(function () {
            if (misses + 1 >= MAX_MISSES) return { reason: '서버와 연결이 끊겼습니다' };
            return follow(job, onStatus, started, misses + 1);
        });
    }

    // 결과: { data } 성공 / { stop: 안내 } 입력을 고쳐 다시 시도 / { reason } 브라우저의 규칙 방식으로 대체
    // 요청이 서버에 닿기 전에 끊기면(휴대폰 앱 안 브라우저에서 드물게 생긴다, 2026-12-07 기록) 잠깐 뒤 한 번 더 보낸다.
    // 시간 초과(abort)는 서버가 이미 만들고 있을 수 있어 다시 보내지 않는다.
    var RETRY_WAIT = 1500;
    function generate(payload, onStatus, retried) {
        var started = Date.now(), waiting = true;
        // 응답을 기다리는 동안에도 지난 시간을 보여 준다
        var ticker = setInterval(function () {
            if (waiting && onStatus) onStatus({ status: 'running', ahead: 0, seconds: Math.round((Date.now() - started) / 1000) });
        }, 1000);
        function stopTicker() { waiting = false; clearInterval(ticker); }
        return request('/api/generate', {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload)
        }, GENERATE_TIMEOUT).then(function (r) {
            return r.json().then(function (j) {
                stopTicker();
                if (r.status === 202 && j.job) return follow(j.job, onStatus, Date.now(), 0);
                if (r.status === 200 && j.ok && Array.isArray(j.headlines) && Array.isArray(j.quiz)) return { data: j };
                if (STOP[j.error]) return { stop: STOP[j.error], code: j.error };
                return { reason: '서버에서 만들지 못했습니다' };
            });
        }, function (error) {
            stopTicker();
            if (!retried && !(error && error.name === 'AbortError')) {
                return wait(RETRY_WAIT).then(function () { return generate(payload, onStatus, true); });
            }
            return { reason: '서버의 응답을 받지 못했습니다' };
        }).catch(function () {
            return { reason: '서버의 응답을 받지 못했습니다' };
        }).finally(stopTicker);
    }

    /*
     서술형 첨삭: 내 답과 채점 항목을 보내 항목별 판정을 받는다.
     결과: { data } 성공 / { stop: 안내 } 입력을 고쳐야 함 / { reason } 첨삭을 받지 못함 (직접 표시해 채점하면 된다)
    */
    var GRADE_TIMEOUT = 60000;
    function grade(payload) {
        return request('/api/grade', {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload)
        }, GRADE_TIMEOUT).then(function (r) {
            return r.json().then(function (j) {
                if (r.status === 200 && j.ok && Array.isArray(j.items)) return { data: j };
                if (STOP[j.error]) return { stop: STOP[j.error], code: j.error };
                if (j.error === 'quota') return { reason: '오늘 AI 첨삭 한도를 모두 썼습니다' };
                if (j.error === 'no_ai') return { reason: '연결한 서버에 AI 모델이 없습니다' };
                return { reason: 'AI가 첨삭하지 못했습니다' };
            });
        }).catch(function () {
            return { reason: '서버의 응답을 받지 못했습니다' };
        });
    }

    /*
     그림·수식 읽기: PDF 한 쪽의 그림(JPEG, base64)을 보내 그림·그래프·표·수식을 글로 옮긴 것을 받는다. 쓴 토큰 수도 온다.
     결과: { data: { page, items, tokens } } / { stop, code } 멈추고 안내 / { reason, code } 이 쪽을 읽지 못함
    */
    var SEE_TIMEOUT = 60000;
    function see(payload) {
        return request('/api/vision', {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload)
        }, SEE_TIMEOUT).then(function (r) {
            return r.json().then(function (j) {
                if (r.status === 200 && j.ok && Array.isArray(j.items)) return { data: j };
                if (STOP[j.error]) return { stop: STOP[j.error], code: j.error };
                if (j.error === 'quota') return { stop: '오늘 그림 읽기 한도를 모두 썼습니다.', code: 'quota' };
                if (j.error === 'no_vision') return { stop: '연결한 서버에서는 그림을 읽을 수 없습니다.', code: 'no_vision' };
                return { reason: 'AI가 이 쪽을 읽지 못했습니다', code: j.error || '' };
            });
        }).catch(function () {
            return { reason: '서버의 응답을 받지 못했습니다', code: 'network' };
        });
    }

    window.RecourseServer = { base: base, setBase: setBase, normalize: normalize, health: health, generate: generate, grade: grade, see: see };
})();

/*
 리코스 앱 화면.
 일정과 회차별 자료를 고르는 규칙은 course.js에 있고, 여기서는 화면과 저장만 다룬다.
 자료와 진행 상태는 이 기기(localStorage)에 저장한다.
 자료를 추가할 때 FastAPI 서버(server.js)가 연결되어 있으면 서버에서 만들고, 아니면 브라우저의 규칙 방식으로 만든다.
*/
(function () {
    if (!window.ReadAd || !window.Headlines || !window.Course) return;

    Headlines.rules = false;   // AI로 만든 자료만 쓴다
    var MAX_TEXT = 100000;   // 한 번에 넣는 자료. 길면 Course.splitParts가 서버 한도(12,000자) 안의 묶음으로 나눈다
    var DOW = ['일', '월', '화', '수', '목', '금', '토'];

    function $(id) { return document.getElementById(id); }
    function el(tag, cls, text) {
        var n = document.createElement(tag);
        if (cls) n.className = cls;
        if (text !== undefined) n.textContent = window.Tex ? Tex.plain(text) : text;
        return n;
    }
    function button(cls, text, onClick) {
        var b = el('button', cls, text);
        b.type = 'button';
        if (onClick) b.addEventListener('click', onClick);
        return b;
    }
    function pad(n) { return n < 10 ? '0' + n : '' + n; }
    function ymd(d) { return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); }
    function md(s) { var p = s.split('-'); return (+p[1]) + '/' + (+p[2]); }
    function mdw(s) { var p = s.split('-'); return md(s) + ' (' + DOW[new Date(+p[0], +p[1] - 1, +p[2]).getDay()] + ')'; }

    var today = '';
    function setToday() {
        var now = new Date();
        today = ymd(now);
        $('appDate').textContent = (now.getMonth() + 1) + '월 ' + now.getDate() + '일 ' + DOW[now.getDay()] + '요일';
    }

    // ---------- 저장 ----------
    function save(entry) {
        var copy = Object.assign({}, entry);
        delete copy.token;
        ReadAd.saveLocalEntry(entry.token, copy);
    }
    function loadEntries() {
        return ReadAd.listEntries().map(function (e) {
            if (!e.plan) {
                e.plan = Course.createPlan(e.created || today, e.exam_date);
                e.memory = {};
                e.sessions = 0;
                save(e);
            }
            return e;
        });
    }
    function findEntry(token) { return loadEntries().filter(function (e) { return e.token === token; })[0]; }

    // ---------- 과목과 단원 ----------
    // 저장 항목 하나 = 단원 하나(큰 자료면 한 묶음). 단원마다 일정이 따로 있고, group이 같으면 한 과목이다
    // 단원이 하나뿐이고 이름이 자동으로 붙은 "단원 1"이면 과목 이름만 쓴다
    function courseTitle(e) {
        if (!e.unit) return e.subject;
        if (/^단원 \d+$/.test(e.unit) && membersOf(e).length <= 1) return e.subject;
        return e.subject + ' · ' + unitLabel(e);
    }

    /*
     긴 자료는 묶음으로 나뉘어 저장되고 이름은 "단원 1 3/6"이 된다. 묶음은 단원 하나의 일부라서, 화면에서는 단원 하나로 묶고 그 안에 묶음을 보여 준다.
     한 단원의 묶음이 1/n부터 n/n까지 빠짐없이 있을 때만 하나로 묶는다 (이름에 우연히 "2/3"이 들어간 단원과 구분하려고).
    */
    var PART_NAME = /^(.*\S)\s+(\d{1,3})\/(\d{1,3})$/;
    function partOf(e) { return partIn(e.unit); }
    function partIn(unit) {
        var m = PART_NAME.exec(unit || '');
        var i = m ? parseInt(m[2], 10) : 0, n = m ? parseInt(m[3], 10) : 0;
        return m && n >= 2 && i >= 1 && i <= n ? { base: m[1], i: i, n: n } : null;
    }
    // 단원이 하나뿐이고 이름이 자동으로 붙은 "단원 1"이면 화면에 적지 않는다 (과목 이름만으로 충분하다)
    function hideUnit(e, count) { return count <= 1 && /^단원 \d+$/.test(e.unit || ''); }
    function unitLabel(e) {
        var p = partOf(e);
        return p ? p.base + ' · 묶음 ' + p.i + '/' + p.n : (e.unit || '');
    }
    // list: 항목({ e }) 또는 저장 항목의 목록. 돌려주는 값: [{ name, parts: [항목…] }] (묶이지 않은 단원은 parts가 하나이고 name이 없다)
    function unitGroups(list) {
        function entryOf(x) { return x.e || x; }
        var by = {};
        list.forEach(function (x) {
            var p = partOf(entryOf(x));
            if (p) (by[p.base + '\n' + p.n] = by[p.base + '\n' + p.n] || []).push({ x: x, i: p.i, n: p.n, base: p.base });
        });
        var whole = {};
        Object.keys(by).forEach(function (k) {
            var got = by[k], n = got[0].n;
            var seen = {};
            got.forEach(function (g) { seen[g.i] = true; });
            if (got.length === n && Object.keys(seen).length === n) whole[k] = got.sort(function (a, b) { return a.i - b.i; }).map(function (g) { return g.x; });
        });
        var out = [], used = {};
        list.forEach(function (x) {
            var p = partOf(entryOf(x)), k = p ? p.base + '\n' + p.n : '';
            if (k && whole[k]) {
                if (!used[k]) { used[k] = true; out.push({ name: p.base, parts: whole[k] }); }
            } else out.push({ name: '', parts: [x] });
        });
        return out;
    }
    function countUnits(list) { return unitGroups(list).length; }

    /*
     과목은 폴더, 단원은 그 안의 파일로 보이게 한다. 과목 줄에는 폴더 아이콘, 단원 줄에는 문서 아이콘을 붙이고,
     화면 위쪽에는 "과목 › 단원" 경로를 보여 준다.
    */
    var ICON_PATH = {
        folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z"/>',
        file: '<path d="M7 3h7l5 5v11a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M14 3v5h5"/>'
    };
    function icon(kind) {
        var s = el('span', 'ico ico-' + kind);
        s.setAttribute('aria-hidden', 'true');
        s.innerHTML = '<svg viewBox="0 0 24 24" focusable="false">' + ICON_PATH[kind] + '</svg>';
        return s;
    }
    // unit이 없으면 과목만 보여 준다. unitText는 "새 단원"처럼 아직 이름이 없는 경우의 글
    function crumb(subject, unitText) {
        var box = el('div', 'crumb');
        box.setAttribute('aria-label', unitText ? '과목 ' + subject + ', 단원 ' + unitText : '과목 ' + subject);
        box.appendChild(icon('folder'));
        box.appendChild(el('b', '', subject));
        if (unitText) {
            box.appendChild(el('span', 'sep', '›'));
            box.appendChild(icon('file'));
            box.appendChild(el('b', '', unitText));
        }
        return box;
    }
    function groupKey(e) { return e.group || e.token; }

    /*
     과목마다 다른 색 (연한 파스텔). 한 번 정한 색은 기기에 적어 두어 과목을 추가하거나 지워도 바뀌지 않는다.
     새 과목은 아직 쓰지 않는 색 중 앞의 것을 받는다. 색이 모자라면 처음부터 다시 쓴다.
    */
    var SUBJECT_COLORS = ['#a99fd8', '#86bde0', '#7fc4b3', '#a8cf8a', '#e0a8c6', '#cbc47c', '#93a3d9', '#c4a9d6'];
    var COLOR_KEY = 'recourse_subject_colors';
    function subjectColor(key) {
        var map = {};
        try { map = JSON.parse(localStorage.getItem(COLOR_KEY) || '{}') || {}; } catch (err) { map = {}; }
        if (typeof map[key] !== 'number') {
            var live = {};
            loadEntries().forEach(function (e) { live[groupKey(e)] = true; });
            var used = {}, next = {};
            Object.keys(map).forEach(function (k) { if (live[k] && typeof map[k] === 'number') { next[k] = map[k]; used[map[k]] = true; } });
            var pick = 0;
            while (used[pick] && pick < SUBJECT_COLORS.length) pick++;
            next[key] = pick < SUBJECT_COLORS.length ? pick : Object.keys(next).length % SUBJECT_COLORS.length;
            map = next;
            try { localStorage.setItem(COLOR_KEY, JSON.stringify(map)); } catch (err) { /* 저장이 막혀 있어도 색은 쓴다 */ }
        }
        return SUBJECT_COLORS[map[key] % SUBJECT_COLORS.length];
    }
    function membersOf(e) {
        var key = groupKey(e);
        return loadEntries().filter(function (x) { return groupKey(x) === key; });
    }
    // ---------- 과목(프로젝트) ----------
    // 단원이 하나도 없는 과목은 저장 항목이 없어서 따로 적어 둔다. 단원이 생기면 과목명과 목표일은 단원이 들고 있다
    var SUBJECT_KEY = 'recourse_subjects';
    function subjectRecords() {
        try {
            var list = JSON.parse(localStorage.getItem(SUBJECT_KEY) || '[]');
            return Array.isArray(list) ? list.filter(function (r) {
                return r && typeof r.id === 'string' && typeof r.name === 'string' && typeof r.exam_date === 'string';
            }) : [];
        } catch (e) { return []; }
    }
    function saveSubjectRecord(rec) {
        var list = subjectRecords().filter(function (r) { return r.id !== rec.id; });
        list.push({ id: rec.id, name: rec.name, exam_date: rec.exam_date });
        try { localStorage.setItem(SUBJECT_KEY, JSON.stringify(list)); return true; } catch (e) { return false; }
    }
    function dropSubjectRecord(id) {
        try { localStorage.setItem(SUBJECT_KEY, JSON.stringify(subjectRecords().filter(function (r) { return r.id !== id; }))); } catch (e) { /* 무시 */ }
    }
    /*
     과목 전체 복습(모의고사). 단원 복습(작은 복습)이 이어지는 사이사이에, 과목에 넣은 모든 단원에서 20문제를 한 번에 푼다.
     날짜는 과목에 첫 단원을 넣은 날과 목표일로 정해지고(Course.mockDates), 끝낸 기록만 기기에 적어 둔다.
     과목 전체 복습이 있으면 단원의 마지막 회차(목표일 직전)는 전체 복습이 대신한다.
    */
    var MOCK_KEY = 'recourse_mocks';
    function loadMocks() {
        try { return JSON.parse(localStorage.getItem(MOCK_KEY) || '{}') || {}; } catch (err) { return {}; }
    }
    function saveMocks(all) {
        try { localStorage.setItem(MOCK_KEY, JSON.stringify(all)); } catch (err) { /* 저장이 막혀 있으면 이번 기록은 남지 않는다 */ }
    }
    function groupStart(members) {
        return members.reduce(function (min, e) { var c = e.created || today; return c < min ? c : min; }, today);
    }
    // members: 그 과목의 저장 항목들. 돌려주는 값: { items: [전체 복습 회차], current: 지금 할 회차 또는 null }
    function mocksOf(group, members) {
        var none = { items: [], current: null };
        if (!members.length || Course.daysBetween(today, members[0].exam_date) < 0) return none;
        var done = loadMocks()[group] || {};
        var current = null;
        var items = Course.mockDates(groupStart(members), members[0].exam_date).map(function (d, i) {
            var r = done[d];
            var m = { id: 'm' + (i + 1), mock: true, date: d, index: i, doneOn: r ? r.doneOn : null, result: r || null,
                state: r ? 'done' : (d < today ? 'missed' : (d === today ? 'today' : 'upcoming')) };
            if (d <= today) current = r ? null : m;
            return m;
        });
        return { items: items, current: current };
    }
    // 단원의 마지막 회차가 목표일 직전이고 과목 전체 복습이 있으면 그 회차를 뺀다
    function trimFinal(plan, exam, start) {
        if (plan.length < 2 || !Course.mockDates(start, exam).length) return plan;
        var last = plan[plan.length - 1];
        return !last.doneOn && last.date >= Course.addDays(exam, -4) ? plan.slice(0, -1) : plan;
    }
    // 단원의 남은 복습 날짜를 과목 일정(작은 복습과 전체 복습이 번갈아 가는 일정)에 맞춘다
    function fit(plan, exam, members, load) {
        return Course.fitPlan(plan, exam, groupStart(members), today, load);
    }
    // 예전에 만든 단원도 한 번 같은 규칙으로 맞춘다
    function trimLegacyFinals() {
        var KEY = 'recourse_layout_v3';
        try { if (localStorage.getItem(KEY)) return; } catch (err) { return; }
        var all = ReadAd.listEntries();
        var by = {};
        all.forEach(function (e) { (by[groupKey(e)] = by[groupKey(e)] || []).push(e); });
        Object.keys(by).forEach(function (g) {
            var start = groupStart(by[g]);
            by[g].forEach(function (e) {
                if (e.sample || !e.plan) return;
                var plan = Course.fitPlan(e.plan, e.exam_date, start, today, null);
                if (plan !== e.plan) { e.plan = plan; save(e); }
            });
        });
        try { localStorage.setItem(KEY, '1'); } catch (err) { /* 무시 */ }
    }

    // 과목 하나: 단원들과 과목명·목표일. 단원이 없어도 적어 둔 과목은 찾는다
    function subjectInfo(id) {
        var members = loadEntries().filter(function (x) { return groupKey(x) === id; });
        var rec = subjectRecords().filter(function (r) { return r.id === id; })[0];
        var base = members[0];
        if (!base && !rec) return null;
        return {
            id: id, name: base ? base.subject : rec.name, exam_date: base ? base.exam_date : rec.exam_date,
            type: base ? base.type : 'concept', members: members
        };
    }
    // 단원을 아직 넣지 않은 과목
    function emptySubjects() {
        var used = {};
        loadEntries().forEach(function (e) { used[groupKey(e)] = true; });
        return subjectRecords().filter(function (r) { return !used[r.id]; });
    }

    // 과목별로 묶는다. 목록의 순서는 유지한다
    function byGroup(list, entryOf) {
        var keys = [], map = {};
        list.forEach(function (x) {
            var key = groupKey(entryOf ? entryOf(x) : x.e);
            if (!map[key]) { map[key] = []; keys.push(key); }
            map[key].push(x);
        });
        return keys.map(function (key) { return map[key]; });
    }
    // 오늘 복습할 단원이 많으면 단원마다 낼 문제 수를 줄인다 (0이면 그대로). loadItems가 그날의 단원 수로 정한다
    var capToday = 0;
    function roundSize(it) {
        var n = Math.min(it.quiz.length, Course.FINAL_LIMIT);
        return it.st.kind === 'due' && capToday ? Math.min(n, capToday) : n;
    }
    function totalSize(list) { return list.reduce(function (sum, it) { return sum + roundSize(it); }, 0); }
    // 시험까지 2일 이상 남아야 새 단원의 복습 날짜를 잡을 수 있다
    function canAddUnit(it) { return !it.e.sample && it.st.examIn >= 2; }

    // 이미 잡힌 복습(끝내지 않은 것)을 날짜별로 센다. 새 단원의 복습 날짜를 한가한 날로 나누는 데 쓴다 (skip: 뺄 단원의 번호)
    function pendingLoad(skip) {
        var load = {};
        loadEntries().forEach(function (e) {
            if (!e.sample && !(skip && skip[e.token])) Course.addLoad(load, e.plan, today);
        });
        return load;
    }

    function loadItems() {
        var items = loadEntries().map(function (e) {
            return { e: e, st: Course.stateOf(e.plan, e.exam_date, today), headlines: Headlines.build(e), notes: Headlines.notes(e), quiz: Headlines.quiz(e) };
        });
        capToday = Course.dailyCap(items.filter(function (i) { return i.st.kind === 'due'; }).length);
        return items;
    }

    function notice(text) {
        var n = $('todayNotice');
        n.textContent = text || '';
        n.hidden = !text;
    }


    // ["이유", ...] -> "이유 2, 다른 이유 1"
    function countReasons(list) {
        var count = {};
        list.forEach(function (r) { count[r] = (count[r] || 0) + 1; });
        return Object.keys(count).sort(function (a, b) { return count[b] - count[a]; }).map(function (r) { return r + ' ' + count[r]; }).join(', ');
    }

    function dateList(reviews) { return reviews.map(function (r) { return md(r.date); }).join(', '); }

    // ---------- 코스 지도: 출발선 -> 체크포인트(복습 회차) -> 결승선(목표일) ----------
    function svgEl(name, attrs, text) {
        var n = document.createElementNS('http://www.w3.org/2000/svg', name);
        Object.keys(attrs || {}).forEach(function (k) {
            // var(--색)은 SVG 속성에 직접 쓸 수 없어 style로 넣는다
            if (String(attrs[k]).indexOf('var(') === 0) n.style.setProperty(k, attrs[k]);
            else n.setAttribute(k, attrs[k]);
        });
        if (text !== undefined) n.textContent = text;
        return n;
    }

    // 날짜가 붙어 있으면 동그라미가 겹치므로 최소 간격만큼 벌린다 (순서는 유지)
    function spread(xs, min, left, right) {
        var out = xs.slice();
        for (var i = 0; i < out.length; i++) out[i] = Math.max(out[i], i ? out[i - 1] + min : left + min);
        for (var j = out.length - 1; j >= 0; j--) out[j] = Math.min(out[j], j < out.length - 1 ? out[j + 1] - min : right);
        return out;
    }

    function courseMap(it) {
        var e = it.e, st = it.st;
        var start = e.created || today;
        var D = Math.max(2, Course.daysBetween(start, e.exam_date));
        var offset = Math.max(0, Math.min(D, Course.daysBetween(start, today)));
        var W = 340, H = 98, padL = 25, padR = 24, y = 46;
        function x(d) { return padL + d / D * (W - padL - padR); }
        var xs = spread(st.items.map(function (r) { return x(Course.daysBetween(start, r.date)); }), 32, x(0), x(D) - 14);
        function label(px, dy, text, color, size, weight) {
            return svgEl('text', { x: px, y: y + dy, 'text-anchor': 'middle', 'font-size': size, 'font-weight': weight, fill: color }, text);
        }

        var doneAt = -1;
        st.items.forEach(function (r, i) { if (r.state === 'done') doneAt = i; });
        var myX = doneAt >= 0 ? xs[doneAt] : x(0);

        var summary = st.items.map(function (r) { return Course.roundName(r) + ' ' + md(r.date) + (r.state === 'done' ? ' 완료' : (r.state === 'missed' ? ' 놓침' : '')); }).join(', ');
        var svg = svgEl('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'aria-label': courseTitle(e) + ' 복습 코스: ' + summary + ', 목표일 ' + md(e.exam_date) });
        svg.setAttribute('class', 'course-svg');
        svg.appendChild(svgEl('line', { x1: x(0), x2: x(D), y1: y, y2: y, stroke: 'var(--track)', 'stroke-width': 5, 'stroke-linecap': 'round' }));
        svg.appendChild(svgEl('line', { x1: x(0), x2: myX, y1: y, y2: y, stroke: 'var(--mid)', 'stroke-width': 5, 'stroke-linecap': 'round' }));
        svg.appendChild(svgEl('circle', { cx: x(0), cy: y, r: 4.5, fill: 'var(--mid)' }));

        var todayOnPoint = false;
        st.items.forEach(function (r, i) {
            var done = r.state === 'done', missed = r.state === 'missed', now = r.date === today && !done;
            if (r.date === today) todayOnPoint = true;
            var circle = svgEl('circle', {
                cx: xs[i], cy: y, r: 9, 'stroke-width': 2.2,
                fill: done ? 'var(--mid)' : (now ? 'var(--mid)' : (missed ? 'var(--warn-soft)' : '#ffffff')),
                stroke: done || now ? 'var(--mid)' : (missed ? 'var(--warn)' : 'var(--pin)')
            });
            if (missed) circle.setAttribute('stroke-dasharray', '3.4 2.6');
            if (now) svg.appendChild(svgEl('circle', { cx: xs[i], cy: y, r: 13, fill: 'none', stroke: 'var(--mid)', 'stroke-width': 1.4, opacity: 0.35 }));
            svg.appendChild(circle);
            if (done) svg.appendChild(svgEl('path', { d: 'M' + (xs[i] - 4) + ' ' + y + ' l3 3.2 l5.4 -6', fill: 'none', stroke: '#ffffff', 'stroke-width': 2.2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }));
            svg.appendChild(label(xs[i], 28, (i + 1) + '차', now ? 'var(--accent)' : (missed ? 'var(--warn-ink)' : 'var(--ink)'), 11.5, 700));
            svg.appendChild(label(xs[i], 43, r.date === today ? '오늘' : (missed ? '놓침' : md(r.date)), r.date === today ? 'var(--accent)' : (missed ? 'var(--warn-ink)' : 'var(--sub)'), 10.5, r.date === today ? 800 : 500));
        });

        // 오늘이 복습일이 아니면 길 위의 짧은 눈금으로 위치를 보여 준다
        // 체크포인트와 너무 가까우면 글자가 겹치므로 그리지 않는다
        var tx = x(offset);
        if (!todayOnPoint && !xs.some(function (v) { return Math.abs(v - tx) < 24; })) {
            svg.appendChild(svgEl('line', { x1: tx, x2: tx, y1: y - 7, y2: y + 7, stroke: 'var(--ink)', 'stroke-width': 2, 'stroke-linecap': 'round' }));
            svg.appendChild(label(tx, 28, '오늘', 'var(--ink)', 10.5, 800));
        }

        // 결승선(목표일): 작은 깃발. 펫이 깃발 옆까지 오면 글자가 가려지므로 깃발만 둔다
        var fx = x(D);
        svg.appendChild(svgEl('line', { x1: fx, x2: fx, y1: y - 20, y2: y + 4, stroke: 'var(--ink)', 'stroke-width': 1.8, 'stroke-linecap': 'round' }));
        svg.appendChild(svgEl('path', { d: 'M' + fx + ' ' + (y - 20) + ' h13 l-4 5 l4 5 h-13 z', fill: 'var(--mid)' }));
        if (myX < fx - 40) svg.appendChild(svgEl('text', { x: fx + 14, y: y - 26, 'text-anchor': 'end', 'font-size': 10, 'font-weight': 800, fill: 'var(--ink)' }, '목표일 ' + md(e.exam_date)));

        // 내 위치: 마지막으로 끝낸 체크포인트(원) 바로 위에 선 펫. 아직 없으면 출발점 위
        if (window.Runner) svg.appendChild(Runner.make(myX, y - (doneAt >= 0 ? 10 : 5), 1.05));
        return svg;
    }

    // 색 섞기: f > 0이면 흰색 쪽으로, f < 0이면 검정 쪽으로
    function shade(hex, f) {
        var n = parseInt(hex.slice(1), 16), out = '#';
        [n >> 16, (n >> 8) & 255, n & 255].forEach(function (c) {
            var v = f < 0 ? c * (1 + f) : c + (255 - c) * f;
            out += ('0' + Math.round(v).toString(16)).slice(-2);
        });
        return out;
    }
    // 과목 색으로 칠한 물범. 로고는 검정이고 코스 위의 물범만 과목 색을 따른다
    var petCount = 0;
    function petSvg(color, size) {
        var svg = svgEl('svg', { viewBox: '13 24 74 74', width: size, height: size });
        petCount += 1;
        svg.innerHTML = Mascot.markup(window.RECOURSE_CHARACTER, 'pet-' + petCount, { stroke: shade(color, -0.12), line: 3.6 });
        return svg;
    }

    // 코스 길: 점선이 굽이치며 이어지고, 원 크기로 종류를 나눈다.
    // 단원 복습은 작은 원, 과목 전체 복습은 "전체"가 적힌 큰 원, 끝낸 복습은 체크, 지금 할 복습은 색이 찬 원, 맨 끝은 목표일 별.
    // 작은 물범이 지금 할 복습 옆에 있다. 접어 둔 복습은 "이후 복습" 줄을 눌러 펼친다
    function coursePath(events, finished, examDate, name, color, expanded, onMore) {
        var upcoming = events.filter(function (ev) { return ev.state !== 'done'; });
        var steps = [];
        if (expanded) {
            events.forEach(function (ev) { steps.push({ kind: ev.big ? 'big' : 'small', ev: ev }); });
            if (finished || upcoming.length > 3) steps.push({ kind: 'more', title: '접기', up: true });
        } else {
            if (finished) steps.push({ kind: 'done', title: '완료 ' + finished + '번' });
            upcoming.slice(0, 3).forEach(function (ev) { steps.push({ kind: ev.big ? 'big' : 'small', ev: ev }); });
            if (upcoming.length > 3) steps.push({ kind: 'more', title: '이후 복습 ' + (upcoming.length - 3) + '번' });
        }
        steps.push({ kind: 'goal' });

        var W = 300, CX = 160, SWAY = 34, STEP = 64, TOP = 74;
        var H = TOP + (steps.length - 1) * STEP + 36;
        var pos = steps.map(function (st, i) { return { x: CX + [0, -1, 0, 1][i % 4] * SWAY, y: TOP + i * STEP }; });
        var nowAt = -1;
        steps.forEach(function (st, i) { if (nowAt < 0 && st.ev && st.ev.state !== 'done') nowAt = i; });
        var rim = shade(color, -0.12);
        var LINE = '#c9ccd3';

        var svg = svgEl('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'aria-label': name + ' 복습 코스: ' + steps.map(function (st) {
            return st.kind === 'goal' ? '목표일 ' + md(examDate) : (st.title || (md(st.ev.date) + (st.ev.big ? ' 전체 복습' : ' 단원 복습')));
        }).join(', ') });
        svg.setAttribute('class', 'path-svg');

        // 점선 길: 점과 점 사이를 S자 곡선으로 잇는다. 지나온 구간은 과목 색
        function curve(i) {
            var p = pos[i], q = pos[i + 1], my = (p.y + q.y) / 2;
            return 'M' + p.x + ' ' + p.y + ' C' + p.x + ' ' + my + ' ' + q.x + ' ' + my + ' ' + q.x + ' ' + q.y;
        }
        var ahead = '', behind = '';
        for (var k = 0; k < pos.length - 1; k++) {
            if (nowAt < 0 || k < nowAt) behind += curve(k); else ahead += curve(k);
        }
        var dots = { fill: 'none', 'stroke-width': 3.4, 'stroke-linecap': 'round', 'stroke-dasharray': '0.1 8.5' };
        if (ahead) svg.appendChild(svgEl('path', Object.assign({ d: ahead, stroke: LINE }, dots)));
        if (behind) svg.appendChild(svgEl('path', Object.assign({ d: behind, stroke: color }, dots)));

        function node(x, y, r, face, edge) {
            svg.appendChild(svgEl('circle', { cx: x, cy: y, r: r, fill: face, stroke: edge, 'stroke-width': 2.6 }));
        }
        function check(x, y, k) {
            svg.appendChild(svgEl('path', { d: 'M' + (x - 4.2 * k) + ' ' + (y + 0.4 * k) + ' l' + (3 * k) + ' ' + (3.2 * k) + ' l' + (5.6 * k) + ' ' + (-6.2 * k), fill: 'none', stroke: '#ffffff', 'stroke-width': 2.4, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }));
        }
        function side(x, r, y, t1, t2, c1) {
            var tx = x - r - 14;
            svg.appendChild(svgEl('text', { x: tx, y: y - 1, 'text-anchor': 'end', 'font-size': 13.5, 'font-weight': 800, fill: c1 || 'var(--ink)' }, t1));
            if (t2) svg.appendChild(svgEl('text', { x: tx, y: y + 14, 'text-anchor': 'end', 'font-size': 11.5, 'font-weight': 600, fill: 'var(--sub)' }, t2));
        }

        steps.forEach(function (st, i) {
            var x = pos[i].x, y = pos[i].y;
            if (st.kind === 'more') {
                node(x, y, 5, '#ffffff', LINE);
                svg.appendChild(svgEl('text', { x: x - 20, y: y + 5, 'text-anchor': 'end', 'font-size': 12.5, 'font-weight': 700, fill: 'var(--sub)' }, st.title + (st.up ? ' ▴' : ' ▾')));
                var hit = svgEl('rect', { x: 0, y: y - 22, width: W, height: 44, fill: 'transparent' });
                hit.style.cursor = 'pointer';
                hit.addEventListener('click', onMore);
                svg.appendChild(hit);
                return;
            }
            if (st.kind === 'done') {
                node(x, y, 12, color, rim); check(x, y, 1);
                side(x, 12, y, '완료', finished + '번');
                return;
            }
            if (st.kind === 'goal') {
                node(x, y, 20, '#2b2b31', '#2b2b31');
                svg.appendChild(svgEl('path', { transform: 'translate(' + x + ' ' + y + ') scale(0.62) translate(' + (-x) + ' ' + (-y) + ')', d: 'M' + x + ' ' + (y - 12) + ' l3.6 7.4 l8.1 1.2 l-5.9 5.7 l1.4 8 L' + x + ' ' + (y + 8) + ' l-7.2 3.8 l1.4 -8 l-5.9 -5.7 l8.1 -1.2 z', fill: '#ffd35c' }));
                side(x, 20, y, mdw(examDate), '목표일 · ' + whenText(examDate));
                return;
            }
            var ev = st.ev, big = st.kind === 'big', r = big ? 20 : 12, isDone = ev.state === 'done', missed = ev.state === 'missed', now = i === nowAt;
            if (isDone) {
                node(x, y, r, color, rim); check(x, y, big ? 1.3 : 1);
            } else if (now) {
                svg.appendChild(svgEl('circle', { cx: x, cy: y, r: r + 6, fill: 'none', stroke: color, 'stroke-width': 2.4, opacity: 0.45 }));
                node(x, y, r, color, rim);
                if (big) svg.appendChild(svgEl('text', { x: x, y: y + 4.5, 'text-anchor': 'middle', 'font-size': 12.5, 'font-weight': 800, fill: '#ffffff' }, '전체'));
            } else if (missed) {
                node(x, y, r, '#fbe9c7', '#d9a557');
                if (big) svg.appendChild(svgEl('text', { x: x, y: y + 4.5, 'text-anchor': 'middle', 'font-size': 12.5, 'font-weight': 800, fill: '#8a5a12' }, '전체'));
            } else {
                node(x, y, r, '#ffffff', big ? color : LINE);
                if (big) svg.appendChild(svgEl('text', { x: x, y: y + 4.5, 'text-anchor': 'middle', 'font-size': 12.5, 'font-weight': 800, fill: rim }, '전체'));
            }
            side(x, r, y, ev.date === today ? '오늘' : mdw(ev.date), ev.date === today ? (big ? '전체 복습' : '시작하기') : (big ? '전체 복습 · ' + whenText(ev.date) : whenText(ev.date)), now ? rim : (missed ? 'var(--warn-ink)' : null));
        });

        // 물범: 지금 할 복습 원 위에 올라서서 게임 캐릭터처럼 웅크렸다 뛰고 착지한다
        if (nowAt >= 0) {
            var np = pos[nowAt], rr = steps[nowAt].kind === 'big' ? 20 : 12, size = 36;
            var feet = svgEl('g', { transform: 'translate(' + np.x + ' ' + (np.y - rr + 3) + ')' });
            var shadow = svgEl('ellipse', { cx: 0, cy: 1, rx: 11, ry: 3, fill: '#000000', opacity: 0.16 });
            feet.appendChild(shadow);
            var hop = svgEl('g', {});
            var squash = svgEl('g', {});
            var body = svgEl('g', { transform: 'translate(' + (-size / 2) + ' ' + (-size + 2) + ')' });
            body.appendChild(petSvg(color, size));
            squash.appendChild(body);
            hop.appendChild(squash);
            feet.appendChild(hop);
            if (!(window.Runner && Runner.reduced)) {
                var T = { dur: '1.7s', repeatCount: 'indefinite', calcMode: 'spline' };
                function anim(parent, type, keyTimes, values) {
                    var n = values.split(';').length - 1;
                    parent.appendChild(svgEl('animateTransform', Object.assign({ attributeName: 'transform', type: type, keyTimes: keyTimes, values: values,
                        keySplines: new Array(n).fill('0.4 0 0.6 1').join(';') }, T)));
                }
                anim(hop, 'translate', '0;0.14;0.4;0.7;1', '0 0;0 0;0 -15;0 0;0 0');
                anim(squash, 'scale', '0;0.12;0.4;0.7;0.8;1', '1 1;1.1 0.88;0.94 1.08;1.12 0.86;1 1;1 1');
                anim(shadow, 'scale', '0;0.14;0.4;0.7;1', '1 1;1 1;0.7 0.7;1 1;1 1');
            }
            svg.appendChild(feet);
        }
        return svg;
    }

    // 과목 일정 요약: 목표 막대 하나, 그리고 바로 아래 전체 일정이 없는 화면에서는 코스 길
    // withList가 false면 막대만 그린다 (바로 아래에 전체 일정이 있는 화면)
    function whenText(date) {
        var d = Course.daysBetween(today, date);
        return d < 0 ? '밀림' : (d === 0 ? '오늘' : (d === 1 ? '내일' : d + '일 뒤'));
    }
    var pathOpen = {};
    function subjectMap(group, examDate, name, withList) {
        var gkey = groupKey(group[0].e);
        var color = subjectColor(gkey);
        // 캐릭터는 복습을 끝낼 때마다 앞으로 간다 (날짜가 아니라 끝낸 복습의 비율)
        var total = 0, finished = 0;
        var mockItems = mocksOf(gkey, group.map(function (i) { return i.e; })).items;
        group.forEach(function (i) { i.st.items.forEach(function (r) { total++; if (r.state === 'done') finished++; }); });
        mockItems.forEach(function (m) { total++; if (m.state === 'done') finished++; });
        var progress = total ? finished / total : 0;
        var byDate = {};
        group.forEach(function (i) {
            i.st.items.forEach(function (r) {
                var ev = byDate[r.date] || (byDate[r.date] = { date: r.date, big: false, open: 0, missed: false, state: 'done' });
                if (r.state !== 'done') { ev.open++; ev.state = ev.missed ? 'missed' : r.state; }
                if (r.state === 'missed') { ev.missed = true; ev.state = 'missed'; }
            });
        });
        mockItems.forEach(function (m) { byDate[m.date] = { date: m.date, big: true, open: m.state === 'done' ? 0 : 1, missed: m.state === 'missed', state: m.state === 'done' ? 'done' : m.state }; });
        var events = Object.keys(byDate).sort().map(function (k) { return byDate[k]; });
        var upcoming = events.filter(function (ev) { return ev.state !== 'done'; });

        var box = el('div', 'course-map');
        var goal = el('div', 'goal-row');
        goal.setAttribute('role', 'img');
        goal.setAttribute('aria-label', name + ' 복습 목표: ' + total + '번 중 ' + finished + '번 완료');
        var top = el('div', 'goal-top');
        top.appendChild(el('span', '', '복습 목표'));
        top.appendChild(el('strong', '', finished + ' / ' + total));
        goal.appendChild(top);
        var showPath = withList && upcoming.length;
        if (!showPath) {
            var track = el('div', 'goal-bar');
            var fill = el('span', 'goal-fill');
            fill.style.width = Math.max(progress * 100, finished ? 6 : 0) + '%';
            track.appendChild(fill);
            var pet = el('span', 'goal-pet');
            pet.style.left = 'calc(' + Math.max(progress * 100, 4) + '% - 17px)';
            pet.appendChild(petSvg(color, 34));
            track.appendChild(pet);
            var star = el('i', 'goal-star' + (total && finished === total ? ' on' : ''));
            star.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3.6l2.5 5.2 5.7.8-4.1 4 1 5.7L12 16.6 6.9 19.3l1-5.7-4.1-4 5.7-.8z" fill="currentColor"/></svg>';
            track.appendChild(star);
            goal.appendChild(track);
        } else {
            top.style.marginBottom = '2px';
        }
        box.appendChild(goal);

        if (showPath) {
            var wrap = el('div', 'path-wrap');
            var draw = function () {
                var open = !!pathOpen[gkey];
                wrap.textContent = '';
                wrap.appendChild(coursePath(events, finished, examDate, name, color, open, function () { pathOpen[gkey] = !pathOpen[gkey]; draw(); }));
                        };
            draw();
            box.appendChild(wrap);
        }
        return box;
    }

    // 과목 전체 복습 날짜: 그날 복습할 단원과 범위를 날짜마다 적는다
    function subjectSchedule(group, examDate) {
        var card = el('div', 'card');
        var ol = el('ol', 'timeline');
        var by = {}, order = [];
        group.forEach(function (i) {
            i.st.items.forEach(function (r) {
                if (!by[r.date]) { by[r.date] = []; order.push(r.date); }
                by[r.date].push({ unit: hideUnit(i.e, group.length) ? '' : (i.e.unit || ''), round: Course.roundName(r), state: r.state });
            });
        });
        var mocks = mocksOf(groupKey(group[0].e), group.map(function (i) { return i.e; })).items;
        mocks.forEach(function (m) {
            if (!by[m.date]) { by[m.date] = []; order.push(m.date); }
            by[m.date].push({ mock: true, unit: '', round: '전체 복습', state: m.state });
        });
        order.sort().forEach(function (date) {
            var vs = by[date];
            var all = vs.every(function (v) { return v.state === 'done'; });
            var miss = vs.some(function (v) { return v.state === 'missed'; });
            var now = vs.some(function (v) { return v.state === 'today'; });
            var cls = all ? 'ok' : (miss ? 'miss' : (now ? 'late' : ''));
            var tail = all ? '  완료' : (miss ? '  놓침' : (now ? '  오늘' : ''));
            ol.appendChild(el('li', cls, mdw(date) + '  ' + (scopeText(vs) || '복습') + tail));
        });
        ol.appendChild(el('li', 'exam', mdw(examDate) + '  목표일'));
        card.appendChild(ol);
        return card;
    }

    // 놓친 일정은 같은 과목에서 놓친 단원을 한꺼번에 다시 짠다
    function replan(token) {
        var e = findEntry(token);
        if (!e) return;
        var late = membersOf(e).filter(function (x) { return Course.stateOf(x.plan, x.exam_date, today).canReplan; });
        var what = late.length > 1 ? '"' + e.subject + '"의 놓친 단원 ' + late.length + '개' : '"' + courseTitle(e) + '"';
        if (!late.length || !confirm(what + '의 남은 복습 일정을 오늘부터 다시 짭니다. 완료한 기록은 그대로 둡니다. 진행하시겠습니까?')) return;
        var skip = {};
        late.forEach(function (x) { skip[x.token] = true; });
        var load = pendingLoad(skip);
        late.forEach(function (x) {
            x.plan = fit(Course.replan(x.plan, x.exam_date, today, load), x.exam_date, membersOf(x), load);
            Course.addLoad(load, x.plan, today);
            x.reruns = (x.reruns || 0) + 1;
            save(x);
        });
        ReadAd.track('reschedule', token, '');
        notice(late.length > 1 ? '단원 ' + late.length + '개의 일정을 다시 짰습니다.'
            : '일정을 다시 짰습니다. 남은 복습일: ' + dateList(late[0].plan.filter(function (r) { return !r.doneOn; })));
        render();
        show('today');
    }

    // ---------- 오늘 탭 ----------
    var ORDER = { due: 0, done_today: 1, waiting: 2, complete: 3, finished: 4 };

    // 오늘 이 문제를 기억하고 있을 가능성 (ts-fsrs)
    function chanceToday(record) { return window.Recall ? Recall.chance(record.card, today) : null; }

    // 답한 결과를 기록한다
    function remember(entry, q, right, sessionNo) {
        var before = entry.memory[Course.questionKey(q)];
        var card = window.Recall ? Recall.review(before && before.card, right, today) : undefined;
        entry.memory = Course.recordAnswer(entry.memory, q, right, sessionNo, card);
    }

    // 그 회차에 제공할 것: 풀 문제와 진행 순서
    function sessionPlan(e, reviews, item, quiz) {
        return {
            questions: Course.pickQuestions(quiz, e.memory, item.final, Course.learnRoundsLeft(reviews, item.index), chanceToday, capToday),
            steps: Course.sessionSteps(quiz.length > 0)
        };
    }

    var ESSAY_NAME = { explain: '설명하기', compare: '비교하기', argument: '논증 정리하기', process: '순서 말하기' };
    function isEssay(q) { return q.kind === 'essay'; }
    function isJudge(q) { return q.kind === 'judge'; }
    function isCalc(q) { return q.kind === 'calc'; }

    // 빈칸만 있으면 "빈칸 N문제", 다른 유형이 섞이면 "문제 N개(O/X j, 서술형 k)"
    var CARD_NAME = { term: '뜻을 보고 용어 떠올리기', concept: '설명을 보고 개념 떠올리기', list: '제목 아래 항목 떠올리기' };
    function questionLabel(quiz) {
        var essays = quiz.filter(isEssay).length, judges = quiz.filter(isJudge).length, calcs = quiz.filter(isCalc).length;
        if (!quiz.some(function (q) { return q.kind; })) return '빈칸 ' + quiz.length + '문제';
        var blanks = quiz.length - essays - judges - calcs;      // 빈칸과 용어·개념 카드. 빠뜨리면 괄호의 합이 전체 문제 수와 맞지 않는다
        var parts = [blanks ? '빈칸 ' + blanks : '', judges ? 'O/X ' + judges : '', calcs ? '계산 ' + calcs : '', essays ? '서술형 ' + essays : ''].filter(Boolean);
        return '문제 ' + quiz.length + '개' + (parts.length ? '(' + parts.join(', ') + ')' : '');
    }
    function readingLabel(it) {
        return it.notes.length ? '복습 정리 ' + it.notes.length + '묶음' : '읽을거리 ' + it.headlines.length + '개';
    }

    function taskText(it, item) {
        if (it.e.pending) return '문제를 만든 뒤 복습합니다';
        var p = sessionPlan(it.e, it.st.items, item, it.quiz);
        if (p.steps[0] === 'read') return readingLabel(it) + ' 읽기';
        return questionLabel(p.questions) + ' → 틀린 부분만 다시 보고 다시 풀기';
    }

    function resultText(result) {
        if (!result) return '';
        return result.n ? result.n + '문제 중 ' + result.right + '문제 기억' : '읽기 완료';
    }

    // inDetail: 코스 상세 화면 안에서는 상세로 가는 링크를 빼고, 미리 보기는 아래 목록에 둔다
    function courseCard(it, inDetail, group) {
        var e = it.e, st = it.st;
        var card = el('article', 'course-card ' + st.kind);
        // 과목마다 다른 연한 색은 이 카드의 지도·점·막대에만 쓴다
        card.style.setProperty('--mid', subjectColor(groupKey(e)));
        card.style.setProperty('--bar-from', subjectColor(groupKey(e)));

        var head = el('div', 'cc-head');
        var name = el('div', 'cc-name');
        name.appendChild(el('h2', '', inDetail ? e.subject : courseTitle(e)));
        if (e.sample) name.appendChild(el('span', 'cc-tag', '샘플'));
        head.appendChild(name);
        head.appendChild(el('span', 'cc-dday', st.examIn > 0 ? 'D-' + st.examIn : (st.examIn === 0 ? 'D-DAY' : '종료')));
        card.appendChild(head);

        // 과목의 복습 일정은 하나다. 단원이 여럿이면 과목 전체의 날짜를 한 지도에 모아 보여 준다
        var shared = group && group.length > 0;
        if (st.kind !== 'finished') card.appendChild(shared ? subjectMap(group, e.exam_date, e.subject, !inDetail) : courseMap(it));
        if (inDetail && e.unit && !hideUnit(e, group ? group.length : 1)) card.appendChild(el('p', 'cc-unit', '지금 보는 단원 · ' + unitLabel(e)));

        var title, body;
        if (st.kind === 'due') {
            title = (st.current.state === 'missed' ? '밀린 ' : '오늘 ') + Course.roundName(st.current);
            body = taskText(it, st.current);
        } else if (st.kind === 'done_today') {
            var last = st.items.filter(function (r) { return r.doneOn === today; }).pop();
            title = Course.roundName(last) + ' 완료';
            body = resultText(last.result) + (st.next ? ' · 다음 복습 ' + mdw(st.next.date) : '');
        } else if (st.kind === 'waiting') {
            title = '다음 복습 ' + mdw(st.next.date);
            body = Course.roundName(st.next) + ' · ' + taskText(it, st.next);
        } else if (st.kind === 'complete') {
            title = '모든 복습을 마쳤습니다';
            body = '목표일 ' + mdw(e.exam_date);
        } else {
            title = '목표일이 지난 코스입니다';
            body = '목표일 ' + mdw(e.exam_date);
        }
        var task = el('div', 'cc-task');
        task.appendChild(el('strong', '', title));
        task.appendChild(el('p', '', body));
        card.appendChild(task);
        if (e.pending) {
            card.appendChild(el('p', 'note rule-note', '문제와 정리는 아직 만들지 못했습니다. 복습 일정은 먼저 잡아 두었습니다.'));
            card.appendChild(button('btn block', '문제 만들기', function () { makeLater(e.token, false); }));
        } else if (inDetail && e.mode !== 'ai' && !e.sample) card.appendChild(el('p', 'note rule-note', 'AI로 만든 자료가 없는 단원입니다. 문제와 읽을거리가 나오지 않으니, 지우고 AI 서버에서 다시 올려 주세요.'));

        // 만든 직후처럼 아직 복습한 적이 없고 복습일이 오지 않았으면, 바로 풀어 볼 수 있는 버튼을 둔다
        var firstTry = st.kind === 'waiting' && !e.sessions && it.quiz.length > 0;
        if (st.kind === 'due') card.appendChild(button('btn block', '복습 시작', function () { startSession(e.token); }));
        else if (firstTry) card.appendChild(button('btn ghost block', '지금 한 번 풀어 보기', function () { startPractice(e.token); }));

        var links = el('div', 'cc-links');
        if (st.canReplan) {
            links.appendChild(el('span', 'cc-missed', '놓친 복습 ' + st.missed + '회'));
            links.appendChild(button('text-btn', '남은 일정 다시 짜기', function () { replan(e.token); }));
        }
        if (!inDetail) {
            if (canAddUnit(it)) links.appendChild(button('text-btn', '+ 단원 추가', function () { openAddUnit(e.token); }));
            if (!e.pending && ((st.kind === 'waiting' && (!firstTry || it.notes.length)) || st.kind === 'done_today')) links.appendChild(button('text-btn', it.notes.length ? '복습 정리 보기' : '읽을거리 보기', function () { startPreview(e.token); }));
            links.appendChild(button('text-btn more', '일정·자료 보기', function () { openCourse(e.token); }));
        }
        if (links.childNodes.length) card.appendChild(links);
        return card;
    }

    function progressBar(label, value, pct) {
        var row = el('div', 'pg-row');
        var top = el('div', 'pg-top');
        top.appendChild(el('span', '', label));
        top.appendChild(el('strong', '', value));
        var bar = el('div', 'pg-bar');
        var fill = el('span');
        fill.style.width = Math.max(0, Math.min(100, pct)) + '%';
        bar.appendChild(fill);
        row.appendChild(top);
        row.appendChild(bar);
        return row;
    }

    // 날짜별로 남은 복습, 끝낸 복습, 놓친 복습, 목표일을 모은다 (일주일 줄과 달력이 같이 쓴다)
    function scheduleDays(items) {
        var days = {};
        function at(date) { return days[date] || (days[date] = emptyDay()); }
        var size = {};
        items.forEach(function (it) { size[groupKey(it.e)] = (size[groupKey(it.e)] || 0) + 1; });
        items.forEach(function (it) {
            it.st.items.forEach(function (r) {
                var isNow = it.st.current && it.st.current.id === r.id;
                var one = { token: it.e.token, group: groupKey(it.e), course: it.e.subject, subject: hideUnit(it.e, size[groupKey(it.e)]) ? it.e.subject : courseTitle(it.e), unit: hideUnit(it.e, size[groupKey(it.e)]) ? '' : (it.e.unit || ''), round: Course.roundName(r), name: Course.roundName(r), count: roundSize(it) };
                if (r.doneOn) { at(r.doneOn).done.push(one); return; }
                // 놓친 회차는 원래 날짜에 남기고, 그중 지금 할 것은 오늘에도 올린다
                if (r.date < today) at(r.date).missed.push(one);
                if (it.st.kind === 'finished' || (r.date < today && !isNow)) return;
                var late = isNow && r.state === 'missed' ? '밀린 ' : '';
                at(isNow ? today : r.date).reviews.push(Object.assign({}, one, { name: late + one.name, round: late + one.round }));
            });
            var exams = at(it.e.exam_date).exams;
            if (!exams.some(function (x) { return x.group === groupKey(it.e); })) exams.push({ token: it.e.token, group: groupKey(it.e), subject: it.e.subject });
        });
        // 과목 전체 복습(모의고사)
        byGroup(items).forEach(function (list) {
            var g = groupKey(list[0].e), m = mocksOf(g, list.map(function (i) { return i.e; }));
            m.items.forEach(function (r) {
                var one = { token: 'mock:' + g, group: g, course: list[0].e.subject, subject: list[0].e.subject + ' 전체 복습', unit: '', round: '전체 복습', name: '전체 복습', count: Course.MOCK_LIMIT, mock: true };
                if (r.doneOn) { at(r.doneOn).done.push(one); return; }
                if (r.date < today) at(r.date).missed.push(one);
                if (r.date > today || (m.current && m.current.id === r.id)) at(m.current && m.current.id === r.id ? today : r.date).reviews.push(one);
            });
        });
        return days;
    }
    function emptyDay() { return { reviews: [], done: [], missed: [], exams: [] }; }

    // 화면 읽기 도구와 설명에 쓰는 하루 요약
    function dayText(date, info) {
        var parts = [mdw(date)];
        function names(list, key) {
            var seen = [];
            list.forEach(function (v) { if (seen.indexOf(v[key]) < 0) seen.push(v[key]); });
            return seen.join(', ');
        }
        if (info.reviews.length) parts.push(names(info.reviews, 'course') + ' 복습');
        if (info.done.length) parts.push(names(info.done, 'course') + ' 완료');
        if (info.missed.length) parts.push(names(info.missed, 'course') + ' 놓침');
        if (info.exams.length) parts.push(names(info.exams, 'subject') + ' 목표일');
        if (parts.length === 1) parts.push('복습 없음');
        return parts.join(', ');
    }

    // 앞으로 7일: 복습이 있는 날은 점, 목표일은 "목표", 오늘 끝냈으면 체크
    function renderWeek(items) {
        var box = $('weekStrip');
        box.innerHTML = '';
        box.hidden = !items.length;
        if (!items.length) return;
        var days = scheduleDays(items);
        var doneToday = items.some(function (it) { return it.st.items.some(function (r) { return r.doneOn === today; }); });
        for (var i = 0; i < 7; i++) {
            (function (date, first) {
                var info = days[date] || emptyDay();
                var p = date.split('-');
                var weekday = DOW[new Date(+p[0], +p[1] - 1, +p[2]).getDay()];
                var checked = first && doneToday && !info.reviews.length;
                var cell = button('day' + (first ? ' now' : '') + (info.reviews.length ? ' has' : ''), undefined, function () { openDate(date); });
                cell.appendChild(el('span', 'day-name', first ? '오늘' : weekday));
                cell.appendChild(el('span', 'day-num', String(+p[2])));
                var mark = el('span', 'day-mark');
                if (info.reviews.length) {
                    dayDots({ reviews: info.reviews, missed: [], done: [] }).slice(0, 3).forEach(function (d) {
                        var dot = el('i');
                        dot.style.background = subjectColor(d.group);
                        mark.appendChild(dot);
                    });
                } else if (checked) mark.appendChild(el('b', '', '✓'));
                else if (info.exams.length) mark.appendChild(el('b', '', '목표'));
                cell.appendChild(mark);
                cell.disabled = !info.reviews.length && !info.exams.length;
                cell.setAttribute('aria-label', mdw(date) + (info.reviews.length ? ', 복습 ' + info.reviews.length + '개' : (checked ? ', 복습 완료' : ', 복습 없음')) + (info.exams.length ? ', 목표일' : ''));
                box.appendChild(cell);
            })(Course.addDays(today, i), i === 0);
        }
    }

    function openDate(date) {
        pickDate(date);
        show('materials');
    }

    function ddayText(examIn) { return examIn > 0 ? 'D-' + examIn : (examIn === 0 ? 'D-DAY' : '종료'); }

    function rowText(it) {
        var st = it.st;
        if (st.kind === 'due') return (st.current.state === 'missed' ? '밀린 ' : '오늘 ') + Course.roundName(st.current);
        if (st.kind === 'done_today') return '오늘 완료' + (st.next ? ' · 다음 ' + mdw(st.next.date) : '');
        if (st.kind === 'waiting') return '다음 복습 ' + mdw(st.next.date) + ' · ' + Course.roundName(st.next);
        return st.kind === 'complete' ? '모든 복습 완료' : '목표일이 지난 코스';
    }

    // 목록 한 줄: 과목, 다음에 할 일, 회차 진행 점. 누르면 코스 상세
    function courseRow(it, unitOnly) {
        var st = it.st;
        var row = button('row course-row', undefined, function () { openCourse(it.e.token); });
        row.style.setProperty('--mid', subjectColor(groupKey(it.e)));
        row.appendChild(icon('file'));
        var main = el('span', 'row-main');
        main.appendChild(el('strong', '', unitOnly && it.e.unit ? (typeof unitOnly === 'string' ? unitOnly : unitLabel(it.e)) : courseTitle(it.e)));
        main.appendChild(el('span', 'row-sub', rowText(it) + (st.canReplan ? ' · 놓친 복습 ' + st.missed + '회' : '')));
        var dots = el('span', 'row-dots');
        st.items.forEach(function (r) { dots.appendChild(el('i', r.state === 'done' ? 'ok' : (r.state === 'missed' ? 'miss' : (r.state === 'today' ? 'now' : '')))); });
        main.appendChild(dots);
        row.appendChild(main);
        row.appendChild(el('span', 'cc-dday', ddayText(st.examIn)));
        row.appendChild(el('span', 'row-arrow', '›'));
        return row;
    }

    // 같은 과목의 단원이 여럿이면 목록에서는 한 줄로. 누르면 그 과목의 단원 목록이 있는 상세로 간다
    // shown: 위 큰 카드에 이미 나온 과목들. 같은 과목의 나머지 단원은 "다른 단원"으로 적는다
    function groupRow(list, shown) {
        var first = list[0];
        if (list.length === 1 && !first.e.group) return courseRow(first);
        var due = list.filter(function (i) { return i.st.kind === 'due'; });
        var coming = list.filter(function (i) { return i.st.next; }).sort(function (a, b) { return a.st.next.date.localeCompare(b.st.next.date); });
        var text;
        if (due.length) text = '오늘 복습 ' + due.length + '개 · ' + totalSize(due) + '문제';
        else if (coming.length) {
            var same = coming.filter(function (i) { return i.st.next.date === coming[0].st.next.date; });
            text = '다음 복습 ' + mdw(coming[0].st.next.date) + ' · ' + same.length + '개 · ' + totalSize(same) + '문제';
        } else text = first.st.kind === 'finished' ? '목표일이 지난 코스' : '모든 복습 완료';
        var row = button('row course-row', undefined, function () { openSubject(groupKey(first.e)); });
        row.appendChild(icon('folder'));
        var main = el('span', 'row-main');
        main.appendChild(el('strong', '', first.e.subject));
        main.appendChild(el('span', 'row-sub', text));
        row.appendChild(main);
        row.appendChild(el('span', 'cc-dday', ddayText(first.st.examIn)));
        row.appendChild(el('span', 'row-arrow', '›'));
        return row;
    }

    // 오늘 이어서 할 복습: 누르면 바로 시작한다
    function startRow(it) {
        var row = button('row course-row', undefined, function () { startSession(it.e.token); });
        row.appendChild(icon('file'));
        var main = el('span', 'row-main');
        main.appendChild(el('strong', '', courseTitle(it.e)));
        main.appendChild(el('span', 'row-sub', rowText(it) + ' · ' + roundSize(it) + '문제'));
        row.appendChild(main);
        row.appendChild(el('span', 'row-go', '시작'));
        return row;
    }

    function renderToday(items) {
        var active = items.filter(function (i) { return i.st.kind !== 'finished'; });
        var past = items.filter(function (i) { return i.st.kind === 'finished'; })
            .sort(function (a, b) { return b.e.exam_date.localeCompare(a.e.exam_date); });
        // 오늘 할 것 -> 목표일이 가까운 순
        var sorted = active.slice().sort(function (a, b) {
            return ORDER[a.st.kind] - ORDER[b.st.kind] || a.e.exam_date.localeCompare(b.e.exam_date);
        });
        var mockDue = mocksDueList(items);
        var due = items.filter(function (i) { return i.st.kind === 'due'; }).length + mockDue.length;
        var doneToday = items.filter(function (i) { return i.st.items.some(function (r) { return r.doneOn === today; }) && i.st.kind !== 'due'; }).length;

        $('todayDot').hidden = !due;
        var empties = emptySubjects();
        $('emptyToday').hidden = items.length > 0 || empties.length > 0;
        $('sampleBar').hidden = !items.some(function (i) { return i.e.sample; });
        $('todayTitle').textContent = !items.length ? '오늘의 복습'
            : (!active.length ? '진행 중인 코스가 없습니다' : (!due ? '오늘 할 복습이 없습니다'
                : (due === 1 ? '오늘 할 복습이 1개 있습니다' : '오늘 복습 ' + due + '개 · ' + (totalSize(sorted.filter(function (i) { return i.st.kind === 'due'; })) + mockDue.length * Course.MOCK_LIMIT) + '문제')));
        renderWeek(active);

        // 오늘 할 코스가 둘 이상일 때만 진행률을 보여 준다
        var box = $('progressCard');
        box.innerHTML = '';
        var total = due + doneToday;
        box.hidden = total < 2;
        if (total > 1) box.appendChild(progressBar('오늘 복습', doneToday + ' / ' + total + '개', doneToday / total * 100));

        // 큰 카드는 지금 할 코스에만. 할 것이 없으면 가장 앞선 코스 하나를 보여 주고, 나머지는 목록으로
        var dueList = sorted.filter(function (i) { return i.st.kind === 'due'; });
        var main = (dueList.length ? dueList : sorted).slice(0, 1);
        var later = dueList.slice(1);
        // 단원이 많이 겹치면 줄였다고 알린다
        var capNote = $('capNote');
        capNote.hidden = !capToday || !dueList.length;
        capNote.textContent = '오늘 복습할 단원이 ' + dueList.length + '개라서 단원마다 틀렸거나 잊었을 가능성이 높은 문제부터 ' + capToday + '문제만 냅니다. 못 푼 문제는 다음 복습에 나옵니다.';
        $('dueBox').hidden = !later.length;
        $('dueList').innerHTML = '';
        later.forEach(function (it) { $('dueList').appendChild(startRow(it)); });
        var feed = $('feed');
        feed.innerHTML = '';
        mockDue.forEach(function (m) { feed.appendChild(mockCard(m)); });
        main.forEach(function (it) { feed.appendChild(courseCard(it, false, items.filter(function (i) { return groupKey(i.e) === groupKey(it.e); }))); });
        if (items.length && !active.length) {
            var again = el('div', 'card');
            again.appendChild(el('p', 'card-text', '다음 시험이 생기면 새 과목을 만듭니다. 지난 과목에서 목표일을 새로 정하면 같은 자료를 다시 쓸 수 있습니다.'));
            again.appendChild(button('btn block', '새 과목 만들기', function () { openNewCourse(); }));
            feed.appendChild(again);
        }
        $('pastBox').hidden = !past.length;
        $('pastList').innerHTML = '';
        byGroup(past).forEach(function (same) { $('pastList').appendChild(groupRow(same)); });
        $('subjectBox').hidden = !empties.length;
        $('subjectList').innerHTML = '';
        empties.forEach(function (rec) {
            var row = button('row course-row', undefined, function () { openSubject(rec.id); });
            row.appendChild(icon('folder'));
            var main = el('span', 'row-main');
            main.appendChild(el('strong', '', rec.name));
            main.appendChild(el('span', 'row-sub', '단원 없음 · 목표일 ' + mdw(rec.exam_date)));
            row.appendChild(main);
            row.appendChild(el('span', 'cc-dday', ddayText(Course.daysBetween(today, rec.exam_date))));
            row.appendChild(el('span', 'row-arrow', '›'));
            $('subjectList').appendChild(row);
        });

        var rest = sorted.filter(function (i) { return main.indexOf(i) < 0 && later.indexOf(i) < 0; });
        $('otherBox').hidden = !rest.length;
        var list = $('otherList');
        list.innerHTML = '';
        var shown = main.map(function (i) { return groupKey(i.e); });
        byGroup(rest).forEach(function (same) { list.appendChild(groupRow(same, shown)); });
    }

    // ---------- 일정 탭: 달력 ----------
    // 달 단위로 보여 주고 앞뒤 달로 넘길 수 있다. 날짜 칸에는 과목마다 다른 색의 점만 찍고,
    // 무슨 과목의 어디를 복습하는지는 고른 날 아래에 과목과 범위로 적는다.
    var cal = { day: '', month: '', days: {} };

    function pickDate(date) {
        cal.day = date;
        cal.month = date.slice(0, 7);
        drawCalendar();
    }

    function shiftMonth(step) {
        var y = +cal.month.slice(0, 4), m = +cal.month.slice(5, 7) - 1 + step;
        y += Math.floor(m / 12);
        m = ((m % 12) + 12) % 12;
        cal.month = y + '-' + (m < 9 ? '0' : '') + (m + 1);
        drawCalendar();
    }

    function drawCalendar() {
        var y = +cal.month.slice(0, 4), m = +cal.month.slice(5, 7);
        var lead = new Date(y, m - 1, 1).getDay();
        var last = new Date(y, m, 0).getDate();
        $('calTitle').textContent = y + '년 ' + m + '월';
        var grid = $('calGrid');
        grid.innerHTML = '';
        for (var k = 0; k < lead; k++) grid.appendChild(el('span', 'cal-blank'));
        for (var day = 1; day <= last; day++) grid.appendChild(calendarCell(cal.month + '-' + (day < 10 ? '0' : '') + day, String(day)));
        $('calToday').hidden = cal.day === today;
        drawLegend();
        drawDay();
    }

    // 달력 아래 안내: 과목 색 + 완료·놓침·목표일 표시
    function drawLegend() {
        var box = $('calLegend');
        box.innerHTML = '';
        var seen = {}, subjects = [];
        Object.keys(cal.days).forEach(function (date) {
            var info = cal.days[date];
            info.reviews.concat(info.done, info.missed).forEach(function (v) {
                if (!seen[v.group]) { seen[v.group] = true; subjects.push(v); }
            });
        });
        subjects.forEach(function (v) {
            var li = el('li');
            var dot = el('i', 'plan');
            dot.style.background = subjectColor(v.group);
            li.appendChild(dot);
            li.appendChild(document.createTextNode(v.course));
            box.appendChild(li);
        });
        var done = el('li');
        done.appendChild(el('i', 'ok'));
        done.appendChild(document.createTextNode('완료'));
        box.appendChild(done);
        var miss = el('li');
        miss.appendChild(el('i', 'miss'));
        miss.appendChild(document.createTextNode('놓침'));
        box.appendChild(miss);
        var goal = el('li');
        goal.appendChild(el('b', '', '목표'));
        goal.appendChild(document.createTextNode('목표일'));
        box.appendChild(goal);
    }

    // 그날 점을 찍을 과목: 과목마다 하나 (복습 > 놓침 > 완료 순으로 상태를 정한다)
    function dayDots(info) {
        var by = {}, order = [];
        function add(kind, list) {
            list.forEach(function (v) {
                if (!by[v.group]) { by[v.group] = kind; order.push(v.group); }
            });
        }
        add('plan', info.reviews);
        add('miss', info.missed);
        add('ok', info.done);
        return order.map(function (g) { return { group: g, kind: by[g] }; });
    }

    function calendarCell(date, label) {
        var info = cal.days[date] || emptyDay();
        var cls = 'cal-day' + (date === today ? ' today' : '') + (date === cal.day ? ' picked' : '') +
            (date < today ? ' past' : '') + (info.exams.length ? ' exam' : '') + (info.reviews.length ? ' has' : '');
        var cell = button(cls, undefined, function () { pickDate(date); });
        cell.setAttribute('data-date', date);
        if (info.exams.length) cell.style.setProperty('--sc', subjectColor(info.exams[0].group));
        cell.setAttribute('aria-pressed', String(date === cal.day));
        cell.setAttribute('aria-label', dayText(date, info));
        cell.appendChild(el('span', 'cal-num', label));
        var marks = el('span', 'cal-marks');
        dayDots(info).slice(0, 4).forEach(function (d) {
            var dot = el('i', d.kind);
            dot.style.setProperty('--sc', subjectColor(d.group));
            marks.appendChild(dot);
        });
        cell.appendChild(marks);
        cell.appendChild(el('span', 'cal-goal', info.exams.length ? '목표' : ''));
        return cell;
    }

    // "1, 2, 3, 5" -> "1–3, 5"
    function rangeText(nums) {
        var sorted = nums.slice().sort(function (a, b) { return a - b; }), out = [];
        for (var i = 0; i < sorted.length; i++) {
            var j = i;
            while (j + 1 < sorted.length && sorted[j + 1] === sorted[j] + 1) j++;
            out.push(j > i ? sorted[i] + (j > i + 1 ? '–' : ', ') + sorted[j] : String(sorted[i]));
            i = j;
        }
        return out.join(', ');
    }

    // 같은 과목에서 그날 복습할 범위: "단원 1 묶음 1–3, 단원 2 · 2차 복습"
    function scopeText(values) {
        var order = [], by = {}, rounds = [], hasMock = false;
        values.forEach(function (v) {
            if (v.mock) { hasMock = true; return; }
            if (!v.unit) return;
            var raw = v.unit;
            var p = partIn(raw);
            var key = p ? p.base : raw;
            if (!by[key]) { by[key] = { parts: [], n: p ? p.n : 0 }; order.push(key); }
            if (p) by[key].parts.push(p.i);
            if (v.round && rounds.indexOf(v.round) < 0) rounds.push(v.round);
        });
        var scopes = order.map(function (key) {
            var one = by[key];
            if (!one.parts.length) return key;
            var all = one.parts.filter(function (x, i, a) { return a.indexOf(x) === i; });
            return all.length === one.n ? key + ' 전체' : key + ' 묶음 ' + rangeText(all);
        });
        return (hasMock ? ['전체 복습 (모의고사)'] : []).concat(scopes).join(', ');
    }

    // 고른 날의 복습. 과목마다 한 줄, 누르면 그 과목(단원이 여럿이면 과목 화면)으로 간다
    function drawDay() {
        var date = cal.day;
        var info = cal.days[date] || emptyDay();
        $('dayTitle').textContent = (date === today ? '오늘 ' : '') + mdw(date);
        var list = $('dayList');
        list.innerHTML = '';
        function add(cls, group, title, sub, open) {
            var li = el('li');
            var b = button('agenda-item ' + cls, undefined, open);
            b.style.setProperty('--sc', subjectColor(group));
            var text = el('span', 'agenda-text');
            text.appendChild(el('strong', '', title));
            if (sub) text.appendChild(el('span', 'agenda-sub', sub));
            b.appendChild(text);
            li.appendChild(b);
            list.appendChild(li);
        }
        function addGroups(cls, values, tail) {
            byGroup(values, function (v) { return v; }).forEach(function (same) {
                var one = same[0];
                var open = same.length > 1 || one.group !== one.token ? function () { openSubject(one.group); } : function () { openCourse(one.token); };
                add(cls, one.group, one.course + tail, scopeText(same), open);
            });
        }
        addGroups('plan', info.reviews, '');
        addGroups('ok', info.done, ' · 완료');
        addGroups('miss', info.missed, ' · 놓침');
        info.exams.forEach(function (v) { add('exam', v.group, v.subject + ' 목표일', '', function () { openCourse(v.token); }); });
        if (!list.childNodes.length) list.appendChild(el('li', 'day-empty', '이 날은 복습이 없습니다.'));
    }

    $('calToday').addEventListener('click', function () { pickDate(today); });
    $('calPrev').addEventListener('click', function () { shiftMonth(-1); });
    $('calNext').addEventListener('click', function () { shiftMonth(1); });

    function renderSchedule(items) {
        cal.days = scheduleDays(items);
        if (!cal.day) cal.day = today;
        if (!cal.month) cal.month = cal.day.slice(0, 7);
        drawCalendar();

        $('scheduleEmpty').hidden = items.length > 0;
        $('scheduleBody').hidden = !items.length;
        var box = $('materialList');
        box.innerHTML = '';
        if (!items.length) return;
        var rows = el('div', 'list');
        byGroup(items.slice().sort(function (a, b) { return ORDER[a.st.kind] - ORDER[b.st.kind] || a.e.exam_date.localeCompare(b.e.exam_date); }))
            .forEach(function (same) { rows.appendChild(groupRow(same)); });
        box.appendChild(rows);
    }

    // ---------- 코스 상세: 지도, 날짜, 만든 자료, 관리 ----------
    var courseToken = '';
    var courseMessage = '';
    var courseFrom = '';        // 'subject'면 뒤로 가기가 과목 화면으로 돌아간다

    function openCourse(token, from) {
        courseToken = token;
        courseFrom = from || '';
        courseMessage = '';
        if (drawCourse(loadItems())) show('course');
    }

    // 복습 날짜 목록
    function timelineCard(it) {
        var dates = el('div', 'card');
        var ol = el('ol', 'timeline');
        it.st.items.forEach(function (r) {
            var cls = r.state === 'done' ? 'ok' : (r.state === 'missed' ? 'miss' : (r.state === 'today' ? 'late' : ''));
            var tail = r.state === 'done' ? '  완료 · ' + resultText(r.result) : (r.state === 'missed' ? '  놓침' : (r.state === 'today' ? '  오늘' : ''));
            ol.appendChild(el('li', cls, mdw(r.date) + '  ' + Course.roundName(r) + tail));
        });
        ol.appendChild(el('li', 'exam', mdw(it.e.exam_date) + '  목표일'));
        dates.appendChild(ol);
        return dates;
    }

    // 무엇으로 만들었는지
    function madeCard(it) {
        var e = it.e;
        var made = el('div', 'card');
        made.appendChild(el('p', 'card-title', (Headlines.TYPE_NAME[e.type] || '') + ' · ' + questionLabel(it.quiz) + ' · ' + readingLabel(it)));
        return made;
    }

    function validExam(exam) {
        if (!exam) return '목표일을 선택해야 합니다.';
        var D = Course.daysBetween(today, exam);
        return D < 3 || D > 45 ? '목표일은 오늘로부터 3일 이후, 45일 이내여야 합니다.' : '';
    }

    // 과목명과 목표일 바꾸기. 목표일이 바뀌면 끝내지 않은 날짜를 새로 잡는다
    function editForm(it) {
        var e = it.e, over = it.st.kind === 'finished';
        var form = el('form', 'card edit-form');
        form.noValidate = true;
        form.hidden = true;
        function field(label, type, value) {
            var wrap = el('label', 'field');
            wrap.appendChild(el('span', '', label));
            var input = el('input');
            input.type = type;
            input.value = value;
            wrap.appendChild(input);
            form.appendChild(wrap);
            return input;
        }
        var name = field('과목명', 'text', e.subject);
        name.maxLength = 40;
        // 묶음으로 나뉜 단원은 단원 이름 하나만 고치면 묶음 모두에 적용된다
        var thisPart = partOf(e);
        var unitName = e.unit ? field('단원 이름', 'text', thisPart ? thisPart.base : e.unit) : null;
        if (unitName) unitName.maxLength = 30;
        var siblings = membersOf(e).length;
        var date = field(over ? '새 목표일' : '목표일', 'date', over ? '' : e.exam_date);
        date.min = Course.addDays(today, 3);
        date.max = Course.addDays(today, 45);
        form.appendChild(el('p', 'note edit-note', '목표일을 바꾸면 남은 복습 날짜를 새로 잡습니다. 완료한 기록과 틀린 문제 기록은 남습니다.'
            + (siblings > 1 ? ' 과목명과 목표일은 이 과목의 단원 ' + siblings + '개에 함께 적용됩니다.' : '')));
        var error = el('p', 'error');
        error.hidden = true;
        error.setAttribute('role', 'alert');
        form.appendChild(error);
        var save1 = el('button', 'btn block', '저장');
        save1.type = 'submit';
        form.appendChild(save1);
        form.appendChild(button('text-btn edit-cancel', '취소', function () { form.hidden = true; }));
        form.addEventListener('submit', function (ev) {
            ev.preventDefault();
            var subject = name.value.trim();
            var exam = date.value;
            var changed = exam !== e.exam_date;
            var message = !subject ? '과목명 입력이 필요합니다.' : (changed || over ? validExam(exam) : '');
            if (message) { error.textContent = message; error.hidden = false; return; }
            var members = membersOf(e);
            var skip = {};
            members.forEach(function (m) { skip[m.token] = true; });
            var load = pendingLoad(skip);
            members.forEach(function (entry) {
                entry.subject = subject;
                var newName = unitName ? unitName.value.trim() : '';
                if (newName && thisPart) {
                    var mine = partOf(entry);
                    if (mine && mine.base === thisPart.base && mine.n === thisPart.n) entry.unit = (newName + ' ' + mine.i + '/' + mine.n).slice(0, 40);
                } else if (newName && entry.token === e.token) entry.unit = newName;
                if (changed) {
                    entry.plan = fit(Course.reschedule(entry.plan, exam, today, load), exam, membersOf(entry), load);
                    Course.addLoad(load, entry.plan, today);
                    entry.exam_date = exam;
                    entry.reruns = (entry.reruns || 0) + 1;
                }
                save(entry);
            });
            if (subjectRecords().some(function (r) { return r.id === groupKey(e); })) saveSubjectRecord({ id: groupKey(e), name: subject, exam_date: exam });
            if (changed) ReadAd.track('reschedule', e.sample ? '' : e.token, 'exam');
            courseMessage = changed ? '목표일을 바꾸고 복습 날짜를 새로 잡았습니다.' : '저장했습니다.';
            render();
            window.scrollTo(0, 0);
        });
        return form;
    }

    function drawCourse(items) {
        var it = items.filter(function (i) { return i.e.token === courseToken; })[0];
        var body = $('courseBody');
        body.innerHTML = '';
        if (!it) return false;
        var e = it.e;

        if (courseMessage) {
            var said = el('p', 'notice', courseMessage);
            said.setAttribute('role', 'status');
            body.appendChild(said);
        }
        body.appendChild(crumb(e.subject, unitLabel(e) || '단원 1'));
        var siblings = items.filter(function (i) { return groupKey(i.e) === groupKey(e); });
        body.appendChild(courseCard(it, true, siblings));

        if (siblings.length > 1) {
            var sibLabel = el('h2', 'group-label with-ico');
            sibLabel.appendChild(icon('folder'));
            sibLabel.appendChild(document.createTextNode(e.subject + '의 단원 ' + countUnits(siblings) + '개'));
            body.appendChild(sibLabel);
            var sibBox = el('div', 'list unit-list in-folder');
            unitList(sibBox, siblings, function (other, part) {
                var row = courseRow(other, part || true);
                if (other.e.token === e.token) { row.classList.add('current'); row.setAttribute('aria-current', 'true'); }
                return row;
            });
            body.appendChild(sibBox);
        }

        // 과목의 복습 날짜는 하나로 보여 주고, 날짜마다 어느 단원의 어디를 복습하는지 적는다
        body.appendChild(el('h2', 'group-label', siblings.length > 1 ? e.subject + '의 복습 날짜' : '복습 날짜'));
        body.appendChild(siblings.length > 1 ? subjectSchedule(siblings, e.exam_date) : timelineCard(it));

        body.appendChild(el('h2', 'group-label', '만든 자료'));
        var made = madeCard(it);
        if (it.quiz.length) {
            var met = it.quiz.length - Course.unseenOf(it.quiz, e.memory).length;
            made.appendChild(el('p', 'note', '지금까지 풀어 본 문제 ' + met + ' / ' + it.quiz.length + '개'));
        }
        var source = el('details', 'source');
        source.appendChild(el('summary', '', '넣은 원문 보기'));
        source.appendChild(el('p', 'source-text', e.material));
        made.appendChild(source);
        body.appendChild(made);

        var edit = editForm(it);
        body.appendChild(edit);

        var manage = el('div', 'list');
        // 어려운 단원: 남은 복습 날짜를 더 촘촘하게 다시 잡는다 (오늘 할 복습이 있으면 그것부터)
        if (!e.sample && it.st.kind !== 'due' && it.st.examIn >= Course.MIN_DENSE_DAYS) manage.appendChild(button('row action', '어려워서 재복습 (일정 촘촘하게)', function () {
            var skip = {};
            skip[e.token] = true;
            e.plan = trimFinal(Course.intensify(e.plan, e.exam_date, today, pendingLoad(skip)), e.exam_date, groupStart(membersOf(e)));
            save(e);
            ReadAd.track('reschedule', e.token, 'harder');
            courseMessage = '복습 날짜를 더 촘촘하게 다시 잡았습니다. 남은 복습 ' + e.plan.filter(function (r) { return !r.doneOn; }).length + '번입니다.';
            render();
            window.scrollTo(0, 0);
        }));
        // 과목명·목표일 바꾸기는 과목 화면에 있다. 여기에는 지난 코스를 다시 쓰는 버튼만 둔다
        if (it.st.kind === 'finished') manage.appendChild(button('row action', '새 목표일 정해 다시 쓰기', function () {
            edit.hidden = false;
            edit.scrollIntoView({ block: 'center' });
        }));
        function removeAll(list, message, whole) {
            if (!confirm(message)) return;
            list.forEach(function (x) { ReadAd.deleteLocalEntry(x.token); });
            if (whole) dropSubjectRecord(groupKey(e));
            if (courseFrom === 'subject' && subjectInfo(subjectId)) show('subject');
            else show('materials');
            render();
        }
        manage.appendChild(button('row action quiet', '이 단원 지우기', function () {
            removeAll([e], '이 기기에서 "' + courseTitle(e) + '" 자료와 복습 일정을 삭제하시겠습니까?');
        }));
        body.appendChild(manage);
        return true;
    }

    // ---------- 과목 화면: 단원 목록과 관리 ----------
    var subjectId = '';
    var subjectMessage = '';

    function openSubject(id, message) {
        subjectId = id;
        subjectMessage = message || '';
        if (drawSubject(loadItems())) show('subject');
    }

    // 단원 목록: 묶음으로 나뉜 단원은 단원 하나로 묶고, 그 안에 묶음마다 일정을 보여 준다 (makeRow: 항목 -> 줄)
    function unitList(box, items, makeRow) {
        unitGroups(items).forEach(function (g) {
            if (!g.name) return box.appendChild(makeRow(g.parts[0], null));
            var due = g.parts.filter(function (i) { return i.st.kind === 'due'; }).length;
            var next = g.parts.filter(function (i) { return i.st.next; }).map(function (i) { return i.st.next.date; }).sort()[0];
            var wrap = el('div', 'unit-group');
            var head = el('div', 'ug-head');
            head.appendChild(icon('file'));
            var text = el('span', 'row-main');
            text.appendChild(el('strong', '', g.name));
            text.appendChild(el('span', 'row-sub', '긴 자료라 묶음 ' + g.parts.length + '개로 나눴습니다 · '
                + (due ? '오늘 복습 ' + due + '개' : (next ? '다음 복습 ' + mdw(next) : '복습 완료')) + ' · ' + totalSize(g.parts) + '문제'));
            head.appendChild(text);
            wrap.appendChild(head);
            var inner = el('div', 'ug-parts');
            g.parts.forEach(function (i) { inner.appendChild(makeRow(i, '묶음 ' + partOf(i.e).i + '/' + partOf(i.e).n)); });
            wrap.appendChild(inner);
            box.appendChild(wrap);
        });
    }

    function unitRow(it, label) {
        var st = it.st;
        var row = button('row course-row', undefined, function () { openCourse(it.e.token, 'subject'); });
        row.appendChild(icon('file'));
        var main = el('span', 'row-main');
        main.appendChild(el('strong', '', label || unitLabel(it.e) || '단원 1'));
        main.appendChild(el('span', 'row-sub', rowText(it) + ' · ' + questionLabel(it.quiz) + (st.canReplan ? ' · 놓친 복습 ' + st.missed + '회' : '')));
        var dots = el('span', 'row-dots');
        st.items.forEach(function (r) { dots.appendChild(el('i', r.state === 'done' ? 'ok' : (r.state === 'missed' ? 'miss' : (r.state === 'today' ? 'now' : '')))); });
        main.appendChild(dots);
        row.appendChild(main);
        row.appendChild(el('span', 'row-arrow', '›'));
        return row;
    }

    // 과목명과 목표일 바꾸기: 과목의 모든 단원에 함께 적용한다
    function subjectEditForm(sub) {
        var over = Course.daysBetween(today, sub.exam_date) < 0;
        var form = el('form', 'card edit-form');
        form.noValidate = true;
        form.hidden = true;
        function field(label, type, value) {
            var wrap = el('label', 'field');
            wrap.appendChild(el('span', '', label));
            var input = el('input');
            input.type = type;
            input.value = value;
            wrap.appendChild(input);
            form.appendChild(wrap);
            return input;
        }
        var name = field('과목명', 'text', sub.name);
        name.maxLength = 40;
        var date = field(over ? '새 목표일' : '목표일', 'date', over ? '' : sub.exam_date);
        date.min = Course.addDays(today, 3);
        date.max = Course.addDays(today, 45);
        form.appendChild(el('p', 'note edit-note', '목표일을 바꾸면 남은 복습 날짜를 새로 잡습니다. 완료한 기록과 틀린 문제 기록은 남습니다.'
            + (sub.members.length > 1 ? ' 과목명과 목표일은 이 과목의 단원 ' + sub.members.length + '개에 함께 적용됩니다.' : '')));
        var error = el('p', 'error');
        error.hidden = true;
        error.setAttribute('role', 'alert');
        form.appendChild(error);
        var done = el('button', 'btn block', '저장');
        done.type = 'submit';
        form.appendChild(done);
        form.appendChild(button('text-btn edit-cancel', '취소', function () { form.hidden = true; }));
        form.addEventListener('submit', function (ev) {
            ev.preventDefault();
            var subject = name.value.trim();
            var exam = date.value;
            var changed = exam !== sub.exam_date;
            var message = !subject ? '과목명 입력이 필요합니다.' : (changed || over ? validExam(exam) : '');
            if (message) { error.textContent = message; error.hidden = false; return; }
            var skip = {};
            sub.members.forEach(function (m) { skip[m.token] = true; });
            var load = pendingLoad(skip);
            sub.members.forEach(function (entry) {
                entry.subject = subject;
                if (changed) {
                    entry.plan = fit(Course.reschedule(entry.plan, exam, today, load), exam, membersOf(entry), load);
                    Course.addLoad(load, entry.plan, today);
                    entry.exam_date = exam;
                    entry.reruns = (entry.reruns || 0) + 1;
                }
                save(entry);
            });
            saveSubjectRecord({ id: sub.id, name: subject, exam_date: exam });
            if (changed && sub.members.length) ReadAd.track('reschedule', sub.members[0].token, 'exam');
            subjectMessage = changed ? '목표일을 바꾸고 복습 날짜를 새로 잡았습니다.' : '저장했습니다.';
            render();
            window.scrollTo(0, 0);
        });
        return form;
    }

    function drawSubject(items) {
        var body = $('subjectBody');
        body.innerHTML = '';
        var sub = subjectInfo(subjectId);
        if (!sub) return false;
        var units = items.filter(function (i) { return groupKey(i.e) === subjectId; });
        var examIn = Course.daysBetween(today, sub.exam_date);
        var canAdd = examIn >= 2;

        if (subjectMessage) {
            var said = el('p', 'notice', subjectMessage);
            said.setAttribute('role', 'status');
            body.appendChild(said);
        }

        var head = el('article', 'course-card');
        head.style.setProperty('--mid', subjectColor(sub.id));
        head.style.setProperty('--bar-from', subjectColor(sub.id));
        var top = el('div', 'cc-head');
        var name = el('div', 'cc-name subject-name');
        name.appendChild(icon('folder'));
        var nameText = el('div');
        nameText.appendChild(el('span', 'subject-tag', '과목'));
        nameText.appendChild(el('h2', '', sub.name));
        name.appendChild(nameText);
        top.appendChild(name);
        top.appendChild(el('span', 'cc-dday', ddayText(examIn)));
        head.appendChild(top);
        if (units.length && examIn >= 0) head.appendChild(subjectMap(units, sub.exam_date, sub.name, true));
        var due = units.filter(function (i) { return i.st.kind === 'due'; });
        var coming = units.filter(function (i) { return i.st.next; }).sort(function (a, b) { return a.st.next.date.localeCompare(b.st.next.date); });
        var summary;
        if (!units.length) summary = '아직 단원이 없습니다. 공부한 단원의 자료를 넣으면 복습 날짜와 문제가 만들어집니다.';
        else if (due.length) summary = '오늘 복습 ' + due.length + '개 · ' + totalSize(due) + '문제';
        else if (coming.length) summary = '다음 복습 ' + mdw(coming[0].st.next.date) + ' · ' + unitLabel(coming[0].e);
        else summary = examIn < 0 ? '목표일이 지난 과목입니다' : '모든 복습을 마쳤습니다';
        var task = el('div', 'cc-task');
        task.appendChild(el('strong', '', '목표일 ' + mdw(sub.exam_date) + ' · 단원 ' + countUnits(units) + '개'));
        task.appendChild(el('p', '', summary));
        head.appendChild(task);
        body.appendChild(head);

        var mockNow = mocksOf(sub.id, units.map(function (i) { return i.e; })).current;
        if (mockNow) body.appendChild(button('btn block', (mockNow.state === 'missed' ? '밀린 ' : '오늘 ') + '전체 복습 시작 (' + Course.MOCK_LIMIT + '문제)', function () { startMock(sub.id); }));
        if (due.length) body.appendChild(button(mockNow ? 'btn ghost block' : 'btn block', due.length > 1 ? '오늘 단원 복습 시작 (첫 단원부터)' : '오늘 복습 시작', function () { startSession(due[0].e.token); }));
        // 단원 추가는 화면 아래 바에 둔다 (스크롤해도 늘 보인다)
        var addBar = $('subjectAddBar');
        addBar.hidden = !canAdd;
        $('view-subject').classList.toggle('has-add-bar', canAdd);
        $('subjectAddBtn').onclick = function () { openAddUnitTo(sub.id, 'subject'); };
        if (!canAdd) body.appendChild(el('p', 'note', examIn < 0 ? '목표일이 지났습니다. 아래에서 새 목표일을 정하면 단원을 더 넣을 수 있습니다.' : '시험까지 2일 이상 남아야 새 단원의 복습 날짜를 잡을 수 있습니다.'));

        if (units.length) {
            var label = el('h2', 'group-label with-ico');
            label.appendChild(icon('file'));
            label.appendChild(document.createTextNode('이 과목의 단원 ' + countUnits(units) + '개'));
            body.appendChild(label);
            var list = el('div', 'list unit-list in-folder');
            unitList(list, units, unitRow);
            body.appendChild(list);
            body.appendChild(el('h2', 'group-label', '복습 날짜'));
            body.appendChild(subjectSchedule(units, sub.exam_date));
        }

        var edit = subjectEditForm(sub);
        body.appendChild(edit);
        var manage = el('div', 'list');
        manage.appendChild(button('row action', examIn < 0 ? '새 목표일 정하기' : '과목명·목표일 바꾸기', function () {
            edit.hidden = false;
            edit.scrollIntoView({ block: 'center' });
        }));
        manage.appendChild(button('row action quiet', '이 과목 지우기', function () {
            var many = units.length ? '과목 "' + sub.name + '"과 단원 ' + countUnits(units) + '개, 복습 기록을 모두 삭제하시겠습니까?' : '과목 "' + sub.name + '"을 삭제하시겠습니까?';
            if (!confirm(many)) return;
            sub.members.forEach(function (x) { ReadAd.deleteLocalEntry(x.token); });
            dropSubjectRecord(sub.id);
            subjectId = '';
            show(lastTab);
            render();
        }));
        body.appendChild(manage);
        return true;
    }

    // ---------- 알림(종): 복습 자료가 도착한 기록 ----------
    // 복습일이 되어 자료가 열리면 한 줄이 쌓이고, 종을 누르면 읽을 수 있다. 읽지 않은 것이 있으면 종에 점이 뜬다.
    var NOTE_KEY = 'recourse_notes', NOTE_SEEN_KEY = 'recourse_notes_seen', NOTE_LIMIT = 30;
    function loadJson(key, fallback) {
        try { return JSON.parse(localStorage.getItem(key) || 'null') || fallback; } catch (err) { return fallback; }
    }
    function saveJson(key, value) {
        try { localStorage.setItem(key, JSON.stringify(value)); } catch (err) { /* 무시 */ }
    }
    function noteCandidates(items) {
        var out = [];
        mocksDueList(items).forEach(function (m) {
            var e = m.list[0].e;
            out.push({ id: 'mock:' + m.group + '|' + m.mock.date, date: m.mock.date, t: 'mock', group: m.group,
                text: e.subject + ' 전체 복습 자료가 도착했습니다', sub: '모의고사 ' + Course.MOCK_LIMIT + '문제' });
        });
        items.forEach(function (it) {
            if (it.e.sample || it.st.kind !== 'due' || !it.st.current) return;
            var r = it.st.current;
            out.push({ id: it.e.token + '|' + r.id, date: r.date, t: 'course', token: it.e.token,
                text: courseTitle(it.e) + ' ' + Course.roundName(r) + ' 자료가 도착했습니다', sub: '읽을거리와 문제 ' + roundSize(it) + '개' });
        });
        return out;
    }
    var notesOpen = false, noteActive = {};
    function renderNotes(items) {
        var log = loadJson(NOTE_KEY, []);
        var have = {};
        log.forEach(function (n) { have[n.id] = true; });
        var cands = noteCandidates(items);
        noteActive = {};
        cands.forEach(function (c) {
            noteActive[c.id] = true;
            if (!have[c.id]) { log.unshift(c); have[c.id] = true; }
        });
        log = log.slice(0, NOTE_LIMIT);
        saveJson(NOTE_KEY, log);
        var seen = loadJson(NOTE_SEEN_KEY, {});
        var unread = log.filter(function (n) { return !seen[n.id]; });
        $('bellDot').hidden = !unread.length;
        $('bell').setAttribute('aria-label', unread.length ? '알림 ' + unread.length + '개' : '알림');
        var panel = $('notePanel');
        panel.innerHTML = '';
        panel.appendChild(el('h2', '', '알림'));
        if (!log.length) {
            panel.appendChild(el('p', 'note-empty', '아직 도착한 자료가 없습니다. 복습일이 되면 여기에 알려 드립니다.'));
        } else {
            var ul = el('ul', 'note-list');
            log.forEach(function (n) {
                var on = !!noteActive[n.id];
                var li = el('li');
                var row = button('note-row' + (on ? ' on' : ' off') + (seen[n.id] ? '' : ' fresh'), undefined, function () {
                    if (!on) return;
                    closeNotes();
                    if (n.t === 'mock') startMock(n.group); else startSession(n.token);
                });
                row.appendChild(el('i', 'note-dot'));
                var main = el('span', 'note-main');
                main.appendChild(el('strong', '', n.text));
                main.appendChild(el('em', '', mdw(n.date) + ' · ' + n.sub + (on ? '' : ' · 지난 알림')));
                row.appendChild(main);
                if (on) row.appendChild(el('span', 'note-go', '시작'));
                li.appendChild(row);
                ul.appendChild(li);
            });
            panel.appendChild(ul);
        }
        panel.hidden = !notesOpen;
        $('bell').setAttribute('aria-expanded', String(notesOpen));
    }
    function openNotes() {
        notesOpen = !notesOpen;
        var panel = $('notePanel');
        panel.hidden = !notesOpen;
        $('bell').setAttribute('aria-expanded', String(notesOpen));
        if (notesOpen) {
            // 연 순간에 읽음으로 표시한다 (이번에 연 목록에서는 새 알림이 굵게 보인다)
            var seen = loadJson(NOTE_SEEN_KEY, {});
            loadJson(NOTE_KEY, []).forEach(function (n) { seen[n.id] = true; });
            saveJson(NOTE_SEEN_KEY, seen);
            $('bellDot').hidden = true;
        }
    }
    function closeNotes() {
        notesOpen = false;
        $('notePanel').hidden = true;
        $('bell').setAttribute('aria-expanded', 'false');
        render();
    }

    function render() {
        var items = loadItems();
        renderToday(items);
        renderSchedule(items);
        if (courseToken) drawCourse(items);
        if (subjectId) drawSubject(items);
        buildPracticeSetup();
        hasCourse = items.length > 0 || emptySubjects().length > 0;
        renderNotes(items);
        drawFab();
    }

    // ---------- 과목 전체 복습 ----------
    // 오늘(또는 밀린) 전체 복습이 있는 과목들
    function mocksDueList(items) {
        return byGroup(items).map(function (list) {
            var g = groupKey(list[0].e), m = mocksOf(g, list.map(function (i) { return i.e; }));
            return m.current ? { group: g, list: list, mock: m.current } : null;
        }).filter(Boolean);
    }

    function mockCard(m) {
        var e = m.list[0].e;
        var card = el('article', 'course-card due');
        card.style.setProperty('--mid', subjectColor(m.group));
        card.style.setProperty('--bar-from', subjectColor(m.group));
        var head = el('div', 'cc-head');
        var name = el('div', 'cc-name');
        name.appendChild(el('h2', '', e.subject));
        head.appendChild(name);
        head.appendChild(el('span', 'cc-dday', ddayText(Course.daysBetween(today, e.exam_date))));
        card.appendChild(head);
        card.appendChild(subjectMap(m.list, e.exam_date, e.subject, true));
        var task = el('div', 'cc-task');
        task.appendChild(el('strong', '', (m.mock.state === 'missed' ? '밀린 ' : '오늘 ') + '전체 복습'));
        task.appendChild(el('p', '', '이 과목의 모든 단원에서 ' + Course.MOCK_LIMIT + '문제를 모의고사처럼 풉니다. 틀린 문제는 다시 보고 다시 풉니다.'));
        card.appendChild(task);
        card.appendChild(button('btn block', '전체 복습 시작', function () { startMock(m.group); }));
        return card;
    }

    // 단원마다 문제를 한 줄씩 번갈아 섞는다 (한 단원에서만 나오지 않게)
    function interleave(lists) {
        var out = [], i = 0, more = true;
        while (more) {
            more = false;
            lists.forEach(function (list) { if (i < list.length) { out.push(list[i]); more = true; } });
            i++;
        }
        return out;
    }

    function startMock(group) {
        var members = loadEntries().filter(function (e) { return groupKey(e) === group; });
        var m = mocksOf(group, members).current;
        if (!m) return render();
        loadItems();
        var pool = interleave(members.map(function (e) {
            return Headlines.quiz(e).map(function (q) { return Object.assign({}, q, { token: e.token }); });
        }));
        var memory = {};
        members.forEach(function (e) { Object.assign(memory, e.memory || {}); });
        // 틀렸던 문제, 아직 안 푼 문제, 오래된 문제 순으로 20문제
        var questions = Course.pickQuestions(pool, memory, true, 0, chanceToday, 0, Course.MOCK_LIMIT);
        if (!questions.length) { notice('전체 복습에 쓸 문제가 아직 없습니다.'); return render(); }
        S = {
            token: 'mock:' + group, mock: true, group: group, item: m, subject: members[0].subject,
            headlines: [].concat.apply([], members.map(function (e) { return Headlines.build(e); })),
            first: false, notes: [].concat.apply([], members.map(function (e) { return Headlines.notes(e); })),
            explains: [].concat.apply([], members.map(function (e) { return Headlines.explains(e); })),
            material: members.map(function (e) { return e.material; }).join('\n'), missed: {},
            questions: questions, steps: Course.sessionSteps(true), step: 0,
            sessionNo: Math.max.apply(null, members.map(function (e) { return e.sessions || 0; })) + 1,
            queue: [], index: 0, wrong: [], right: 0, retry: false, completed: false,
            from: current === 'session' ? 'today' : current, keywords: keywordsOf(pool)
        };
        notice('');
        ReadAd.track('report_open', group, 'mock');
        show('session');
        runStep();
    }

    // ---------- 복습 화면: 그 회차의 자료를 순서대로 제공 ----------
    var S = null;

    function startSession(token) {
        var e = findEntry(token);
        if (!e) return;
        if (e.pending) return makeLater(token, true);
        var st = Course.stateOf(e.plan, e.exam_date, today);
        if (!st.current) return render();
        loadItems();      // 오늘 복습할 단원 수에 맞춰 문제 수를 정한다
        var headlines = Headlines.build(e);
        var plan = sessionPlan(e, st.items, st.current, Headlines.quiz(e));
        if (!plan.questions.length && !headlines.length && !Headlines.notes(e).length) {
            notice('이 단원에는 AI로 만든 자료가 없습니다. 지우고 AI 서버에서 다시 올려 주세요.');
            return render();
        }
        S = {
            token: token, item: st.current, subject: courseTitle(e), headlines: headlines, first: !e.sessions,
            notes: Headlines.notes(e), explains: Headlines.explains(e), material: e.material, missed: {},
            questions: plan.questions, steps: plan.steps, step: 0,
            sessionNo: (e.sessions || 0) + 1, queue: [], index: 0, wrong: [], right: 0, retry: false, completed: false,
            from: current === 'session' ? 'today' : current, keywords: keywordsOf(Headlines.quiz(e))
        };
        notice('');
        ReadAd.track(e.sample ? 'report_preview' : 'report_open', e.sample ? '' : token, 'app;round=' + (st.current.index + 1));
        show('session');
        // 처음 복습은 읽고 나서 문제를 풀고, 그다음부터는 문제를 먼저 푼 뒤 틀린 부분을 다시 읽는다
        if (S.first && S.steps[0] === 'quiz' && (S.notes.length || S.headlines.length)) { S.readFirst = true; screenRead(); }
        else runStep();
    }

    function startPreview(token) {
        var e = findEntry(token);
        if (!e) return;
        S = {
            token: token, preview: true, subject: courseTitle(e), headlines: Headlines.build(e),
            notes: Headlines.notes(e), explains: Headlines.explains(e), material: e.material,
            from: current === 'ready' ? 'today' : current, keywords: keywordsOf(Headlines.quiz(e))
        };
        show('session');
        screenRead();
    }

    // 나가면 들어온 화면으로 돌아간다
    function endSession(target) {
        courseMessage = '';
        var back = typeof target === 'string' ? target : ((S && S.from) || 'today');
        S = null;
        render();
        show(back);
    }

    var STEP_NAME = { read: '읽기', quiz: '문제', reread: '다시 보기', retry: '다시 풀기', result: '완료' };

    // 지금 몇 단계인지 위에 보여 준다
    function drawSteps(current) {
        var box = $('sSteps');
        box.innerHTML = '';
        box.hidden = !!S.preview;
        if (S.preview) return;
        var list = S.steps.slice();
        if (S.readFirst) list.unshift('read');       // 처음 복습은 읽기부터
        if (current === 'retry') list.push('retry');
        var at = current === 'result' ? list.length : list.indexOf(current);
        list.forEach(function (name, i) {
            box.appendChild(el('li', i < at ? 'past' : (i === at ? 'now' : ''), STEP_NAME[name]));
        });
    }

    function screen(label, title, step) {
        drawSteps(step);
        $('sLabel').textContent = S.subject + ' · ' + label;
        $('sTitle').textContent = title;
        $('sFoot').innerHTML = '';
        var body = $('sBody');
        body.innerHTML = '';
        window.scrollTo(0, 0);
        return body;
    }

    // 다음 단계 버튼은 화면 아래에 고정한다
    function foot(node) { $('sFoot').appendChild(node); }

    // 문장마다 빈칸 문제로 나오는 낱말
    function keywordsOf(quiz) {
        var map = Object.create(null);
        quiz.forEach(function (q) { if (!isEssay(q) && !isJudge(q) && !isCalc(q)) (map[q.sentence] = map[q.sentence] || []).push(q.answer); });
        return map;
    }

    // 글을 넣되 words에 있는 낱말은 <mark>로 감싼다
    function appendMarked(node, text, words) {
        var rest = window.Tex ? Tex.plain(text) : text;
        while (rest) {
            var at = -1, hit = '';
            (words || []).forEach(function (w) {
                var i = w ? rest.indexOf(w) : -1;
                if (i >= 0 && (at < 0 || i < at || (i === at && w.length > hit.length))) { at = i; hit = w; }
            });
            if (at < 0) break;
            node.appendChild(document.createTextNode(rest.slice(0, at)));
            node.appendChild(el('mark', '', hit));
            rest = rest.slice(at + hit.length);
        }
        node.appendChild(document.createTextNode(rest));
        return node;
    }

    function readingList(list) {
        var ul = el('ul', 'read-list');
        list.forEach(function (h) {
            var li = el('li');
            // 앞부분을 잘라 만든 읽을거리(규칙 방식)는 처음부터 문장 전체를 보여 준다
            var shortened = !h.headline || h.full.indexOf(h.headline.replace(/…$/, '')) === 0;
            var head = shortened ? h.full : h.headline;
            var words = S.keywords && S.keywords[h.full];
            var b = appendMarked(button('read-head'), head, words);
            li.appendChild(b);
            if (!shortened) {
                var src = quote(h.full, words, '');
                src.hidden = true;
                b.setAttribute('aria-expanded', 'false');
                b.appendChild(el('span', 'read-more', '원문 보기'));
                b.addEventListener('click', function () {
                    src.hidden = !src.hidden;
                    b.setAttribute('aria-expanded', String(!src.hidden));
                });
                if (h.extra && h.extra.length) {
                    src.appendChild(el('span', 'read-extra', '원문에 없는 낱말: ' + Array.from(new Set(h.extra)).join(', ')));
                }
                li.appendChild(src);
            }
            ul.appendChild(li);
        });
        return ul;
    }

    // 근거 원문. PDF 자료면 몇 쪽인지 함께 적는다
    function sourceLines(sources, material, words) {
        var box = el('div', 'src-lines');
        sources.forEach(function (s) {
            var page = Headlines.pageOf(material, s);
            box.appendChild(quote(s, words, page));
        });
        return box;
    }

    // 원문 인용: "원문 · 3쪽" 머리글 아래에 문장을 따로 보여 준다
    function quote(text, words, page) {
        var p = el('p', 'read-src');
        p.appendChild(el('span', 'src-head', '원문' + (page ? ' · ' + page + '쪽' : '')));
        appendMarked(p, text, words);
        return p;
    }

    function wordsFor(point) {
        return point.sources.reduce(function (all, s) { return all.concat((S && S.keywords && S.keywords[s]) || []); }, []);
    }

    /*
     복습 정리의 묶음 하나. 한 줄 결론, 틀(비교·흐름·단계·목록)에 맞춘 항목을 보여 주고, 항목을 누르면 근거 원문이 보인다.
     hits(다시 보기): 틀린 문제의 정리 항목을 표시하고 그 원문을 펼쳐 둔다.
    */
    var KIND_NAME = { compare: '비교', cause: '흐름', steps: '단계' };

    function foldable(head, src, open) {
        src.hidden = !open;
        head.setAttribute('aria-expanded', String(!!open));
        head.addEventListener('click', function () {
            src.hidden = !src.hidden;
            head.setAttribute('aria-expanded', String(!src.hidden));
        });
    }

    function noteCard(block, number, material, hits) {
        var kind = KIND_NAME[block.kind] ? block.kind : 'list';
        var card = el('section', 'note-block');
        var top = el('div', 'note-top');
        top.appendChild(el('h2', 'note-title', block.title || '정리 ' + number));
        if (kind !== 'list') top.appendChild(el('span', 'note-kind', KIND_NAME[kind]));
        card.appendChild(top);
        if (block.summary) {
            var lead = button('note-summary', block.summary.text);
            var leadSrc = sourceLines(block.summary.sources, material, wordsFor(block.summary));
            foldable(lead, leadSrc, false);
            card.appendChild(lead);
            card.appendChild(leadSrc);
        }
        var ul = el(kind === 'steps' ? 'ol' : 'ul', 'note-points kind-' + kind);
        block.points.forEach(function (point, i) {
            var wrong = hits && hits[i];
            var li = el('li', wrong ? 'hit' : '');
            if (wrong) li.appendChild(el('span', 'note-tag', '틀린 부분'));
            var head = button('note-point');
            if (point.label) head.appendChild(el('span', 'note-label', point.label));
            appendMarked(head, point.text, wordsFor(point));
            li.appendChild(head);
            var below = el('div', 'note-below');
            if (point.verbatim) below.appendChild(el('span', 'note-tag soft', '원문 그대로'));
            var src = sourceLines(wrong || point.sources, material, wordsFor(point));
            if (point.extra && point.extra.length) src.appendChild(el('span', 'read-extra', '원문에 없는 낱말: ' + Array.from(new Set(point.extra)).join(', ')));
            foldable(head, src, !!wrong);
            below.appendChild(src);
            li.appendChild(below);
            ul.appendChild(li);
        });
        card.appendChild(ul);
        return card;
    }

    // AI 보충 설명: 자료에 없는 "왜"를 풀어 쓴 것. 원문이 아니라 AI의 지식이라 따로 표시하고, 누르면 관련 원문을 보여 준다
    function explainCards(list, material) {
        var box = el('section', 'explain-box');
        box.appendChild(el('h2', 'read-sub', 'AI 보충 설명'));
        box.appendChild(el('p', 'explain-warn', '자료에 없는 이유와 원리를 AI가 풀어 쓴 설명입니다. 원문이 아니라서 틀릴 수 있으니 시험 전에 교재와 한 번 맞춰 보세요.'));
        list.forEach(function (x) {
            var card = el('div', 'explain-card');
            card.appendChild(el('h3', 'explain-title', x.title));
            card.appendChild(el('p', 'explain-text', x.text));
            if (x.sources && x.sources.length) {
                var head = button('explain-src-toggle', '관련 원문 보기');
                var src = sourceLines(x.sources, material, []);
                foldable(head, src, false);
                card.appendChild(head);
                card.appendChild(src);
            }
            box.appendChild(card);
        });
        return box;
    }

    function screenRead() {
        var hasNotes = S.notes.length > 0;
        var body = screen(S.preview ? (hasNotes ? '복습 정리' : '읽을거리') : Course.roundName(S.item), hasNotes ? '복습 정리' : '핵심 읽을거리', 'read');
        if (hasNotes) body.appendChild(el('p', 'read-hint', '항목을 누르면 근거 원문이 보입니다.' + (Object.keys(S.keywords).length ? ' 굵은 낱말은 빈칸 문제로 나옵니다.' : '')));
        else if (Object.keys(S.keywords).length) body.appendChild(el('p', 'read-hint', '굵게 표시한 낱말은 빈칸 문제로 나옵니다.'));
        S.notes.forEach(function (block, i) { body.appendChild(noteCard(block, i + 1, S.material)); });
        if (S.explains && S.explains.length) body.appendChild(explainCards(S.explains, S.material));
        if (S.headlines.length) {
            if (hasNotes) body.appendChild(el('h2', 'read-sub', '원문 문장'));
            body.appendChild(readingList(S.headlines));
        }
        if (S.preview) {
            body.appendChild(el('p', 'note', '읽기만 한 것은 복습 완료로 기록되지 않습니다.'));
            foot(button('btn block', '닫기', endSession));
            return;
        }
        if (S.steps[0] === 'read') {
            foot(button('btn block', '읽기 완료', function () { completeRound(); screenResult(); }));
            return;
        }
        // 문제에 나오는데 정리나 읽을거리에 없는 문장도 함께 보여 준다
        var covered = {};
        S.headlines.forEach(function (h) { covered[h.full] = true; });
        S.notes.forEach(function (b) { b.points.forEach(function (p) { p.sources.forEach(function (s) { covered[s] = true; }); }); });
        var extra = Course.reviewList(S.headlines, S.questions.filter(function (q) { return !isEssay(q) && !isCalc(q) && !covered[q.sentence]; }));
        if (extra.length) {
            body.appendChild(el('h2', 'read-sub', '문제에 함께 나오는 문장'));
            body.appendChild(readingList(extra));
        }
        foot(button('btn block', questionLabel(S.questions) + ' 풀기', startQuiz));
    }

    function questionNode(text) {
        var parts = (window.Tex ? Tex.plain(text) : text).split('____');
        var p = el('p', 'p-q');
        p.appendChild(document.createTextNode(parts[0]));
        if (parts.length === 1) return p;      // 슬라이드 카드처럼 빈칸 없이 묻는 문제
        p.appendChild(el('span', 'p-blank', '        '));
        p.appendChild(document.createTextNode(parts.slice(1).join('____')));
        return p;
    }

    /*
     "AI로 첨삭 받기": 내 답과 채점 항목을 서버의 AI로 보내 항목별로 확인받는다.
     AI 서버에 연결되어 있고 답을 충분히 적었을 때만 보인다. 보내는 때는 이 버튼을 누를 때뿐이고, 답은 저장하지 않는다.
    */
    var GRADE_MIN = 8;
    function aiGradeBar(input, getQuestion, onResult) {
        var bar = el('div', 'e-ai-bar');
        var status = el('p', 'e-ai-status');
        status.setAttribute('role', 'status');
        var go = button('btn ghost small', 'AI로 첨삭 받기');
        function show() {
            bar.hidden = !(serverState && serverState.backend === 'ai');
            go.disabled = input.value.trim().length < GRADE_MIN;
        }
        input.addEventListener('input', show);
        go.addEventListener('click', function () {
            var code = ($('aCode').value || '').trim();
            if (serverState && serverState.needsCode && !code) {
                status.textContent = '서버를 쓰려면 접근 코드가 필요합니다. 새 과목 화면의 접근 코드 칸에 입력해 주세요.';
                return;
            }
            var q = getQuestion();
            go.disabled = true;
            status.textContent = '첨삭하는 중입니다.';
            RecourseServer.grade({ code: code, question: q.text, items: q.items.map(function (i) { return i.text; }), answer: input.value })
                .then(function (res) {
                    if (res.data) { status.textContent = ''; onResult(res.data); }
                    else status.textContent = (res.stop || res.reason) + '. 직접 표시해서 채점할 수 있습니다.';
                    show();
                });
        });
        bar.appendChild(go);
        bar.appendChild(el('p', 'e-ai-note', '누르면 내 답이 AI 서비스로 전송됩니다. 저장하지 않습니다.'));
        bar.appendChild(status);
        show();
        return bar;
    }

    /*
     서술형 문제: 답을 적거나 말해 본 뒤 채점 기준을 열고, 내 답에 들어 있는 항목에 표시한다.
     적은 답은 저장하지 않는다.
    */
    function essayBox(q, material, onChange, onGrade) {
        var card = el('div', 'p-card e-card');
        var typeLine = el('p', 'e-type', ESSAY_NAME[q.type] || ESSAY_NAME.explain);
        if (q.supplement) typeLine.appendChild(el('span', 'e-supp', 'AI 보충 심화 · 원문 밖 지식 포함'));
        card.appendChild(typeLine);
        card.appendChild(el('p', 'e-q', q.text));
        var input = el('textarea', 'e-answer');
        input.rows = 4;
        input.placeholder = '답을 적거나, 소리 내어 말해 본 뒤 채점 기준을 봅니다';
        input.setAttribute('aria-label', '내 답');
        card.appendChild(input);
        card.appendChild(aiGradeBar(input, function () { return q; }, function (data) { applyGrade(data); }));
        var check = el('div', 'e-check');
        check.hidden = true;
        check.appendChild(el('p', 'e-guide', '내 답에 들어 있는 내용에만 표시합니다.'));
        var top = el('div', 'e-ai-top');
        top.hidden = true;
        check.appendChild(top);
        var ul = el('ul', 'check-list');
        var rows = [];
        var boxes = q.items.map(function (item) {
            var li = el('li');
            rows.push(li);
            var label = el('label');
            var box = el('input');
            box.type = 'checkbox';
            box.addEventListener('change', onChange);
            label.appendChild(box);
            label.appendChild(el('span', '', item.text));
            li.appendChild(label);
            var src = sourceLines(item.sources, material);
            src.hidden = true;
            var see = button('text-btn', '원문 보기', function () {
                src.hidden = !src.hidden;
                see.setAttribute('aria-expanded', String(!src.hidden));
            });
            see.setAttribute('aria-expanded', 'false');
            li.appendChild(see);
            li.appendChild(src);
            ul.appendChild(li);
            return box;
        });
        check.appendChild(ul);
        if (q.model && q.model.text) {
            var model = el('div', 'e-model');
            model.appendChild(el('p', 'e-model-h', q.model.composed ? '모범 답안 (채점 항목을 차례로 이은 것)' : '모범 답안'));
            model.appendChild(el('p', 'e-model-t', q.model.text));
            var modelSrc = sourceLines(q.model.sources || [], material);
            modelSrc.hidden = true;
            var modelSee = button('text-btn', '근거 원문 보기', function () {
                modelSrc.hidden = !modelSrc.hidden;
                modelSee.setAttribute('aria-expanded', String(!modelSrc.hidden));
            });
            modelSee.setAttribute('aria-expanded', 'false');
            model.appendChild(modelSee);
            model.appendChild(modelSrc);
            check.appendChild(model);
        }
        card.appendChild(check);

        // AI 첨삭 결과를 채점 기준 위에 올린다. 표시는 직접 바꿀 수 있다
        function applyGrade(data) {
            check.hidden = false;
            top.innerHTML = '';
            top.hidden = false;
            top.appendChild(el('p', 'e-guide', 'AI 첨삭: 인정한 항목은 내 답에서 그대로 따온 구절이 있는 것만 표시했습니다. 표시는 직접 바꿀 수 있습니다.'));
            if (data.tip) top.appendChild(el('p', 'e-tip', '고치면 좋은 점 · ' + data.tip));
            if (data.order && data.order.length === q.items.length) {
                top.appendChild(el('p', 'e-guide', '이 순서로 쓰면 따라가기 쉽습니다'));
                var ol = el('ol', 'e-order');
                data.order.forEach(function (n) { ol.appendChild(el('li', '', q.items[n - 1].text)); });
                top.appendChild(ol);
            }
            data.items.forEach(function (r, i) {
                if (!rows[i]) return;
                var old = rows[i].querySelector('.e-ai');
                if (old) old.remove();
                boxes[i].checked = r.status === 'covered';
                var quote = r.quote ? ' 내 답: “' + r.quote + '”' : '';
                var text = {
                    covered: '내 답에 있습니다.' + quote,
                    partial: '일부만 있습니다.' + quote,
                    contradict: '기준과 반대로 쓴 것 같습니다.' + quote,
                    unverified: 'AI가 인정했지만 인용한 구절을 내 답에서 찾지 못해 인정하지 않았습니다.',
                    missing: '내 답에서 찾지 못했습니다.'
                }[r.status] || '';
                var line = el('p', 'e-ai ' + (r.status === 'covered' ? 'ok' : 'no'), text + (r.note ? ' · ' + r.note : ''));
                rows[i].insertBefore(line, rows[i].querySelector('.text-btn'));
            });
            onChange();
            if (onGrade) onGrade();
        }
        return {
            node: card,
            reveal: function () { check.hidden = false; },
            total: q.items.length,
            checked: function () { return boxes.filter(function (b) { return b.checked; }).length; },
            missed: function () { return q.items.filter(function (item, i) { return !boxes[i].checked; }); }
        };
    }

    function screenEssay(q, body) {
        var done = button('btn block', '', function () {
            S.missed[Course.questionKey(q)] = box.missed();
            answerQuestion(box.checked() === box.total);
        });
        function label() { done.textContent = '채점 완료 · ' + box.checked() + ' / ' + box.total; }
        var box = essayBox(q, S.material, label, function () { reveal.hidden = true; done.hidden = false; label(); });
        body.appendChild(box.node);
        done.hidden = true;
        label();
        var reveal = button('btn block', '채점 기준 보기', function () { box.reveal(); done.hidden = false; reveal.hidden = true; });
        questionExtras(body);
        foot(reveal);
        foot(done);
    }

    /*
     O/X 판단 문제: 진술이 원문과 맞는지 고르면 바로 채점하고, 맞는 내용(원문 문장)을 보여 준다.
     onPick(맞혔는가)는 고른 뒤 한 번 불린다.
    */
    /*
     두 글을 낱말 단위로 비교해 다른 낱말에 표시한다(가장 긴 공통 부분열). 끝의 마침표와 쉼표는 같은 낱말로 본다.
     바뀐 낱말이 많으면(다른 말로 풀어 쓴 글이면) 표시하지 않는다. 돌려주는 값: { left, right } 또는 null
    */
    function diffWords(a, b) {
        function words(t) { return t.split(/\s+/).filter(Boolean); }
        function key(t) { return t.replace(/[.,]+$/, ''); }
        var x = words(a), y = words(b), m = x.length, n = y.length, dp = [], i, j;
        for (i = 0; i <= m; i++) dp.push(new Array(n + 1).fill(0));
        for (i = m - 1; i >= 0; i--) {
            for (j = n - 1; j >= 0; j--) dp[i][j] = key(x[i]) === key(y[j]) ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
        }
        var left = [], right = [];
        i = 0; j = 0;
        while (i < m && j < n) {
            if (key(x[i]) === key(y[j])) { left.push([x[i++], false]); right.push([y[j++], false]); }
            else if (dp[i + 1][j] >= dp[i][j + 1]) left.push([x[i++], true]);
            else right.push([y[j++], true]);
        }
        while (i < m) left.push([x[i++], true]);
        while (j < n) right.push([y[j++], true]);
        var changed = left.filter(function (p) { return p[1]; }).length;
        if (!changed || changed > Math.max(3, m * 0.4)) return null;
        return { left: left, right: right };
    }
    function diffRow(label, parts) {
        var row = el('p', 'diff-row');
        row.appendChild(el('span', 'diff-label', label));
        parts.forEach(function (p, k) {
            if (k) row.appendChild(document.createTextNode(' '));
            row.appendChild(p[1] ? el('mark', 'diff-mark', p[0]) : document.createTextNode(p[0]));
        });
        return row;
    }

    function judgeBox(q, material, onPick) {
        var card = el('div', 'p-card j-card');
        card.appendChild(el('p', 'e-type', 'O/X 판단'));
        card.appendChild(el('p', 'p-q', q.text));
        var choices = el('div', 'j-choices');
        var result = el('div', 'j-result');
        result.hidden = true;
        var buttons = [true, false].map(function (value) {
            var b = button('btn ghost j-btn', value ? '맞는 설명 (O)' : '틀린 설명 (X)', function () {
                buttons.forEach(function (x) { x.disabled = true; });
                var right = value === q.truth;
                b.classList.add(right ? 'j-right' : 'j-miss');
                result.appendChild(el('p', 'j-verdict ' + (right ? 'ok' : 'no'), (right ? '맞혔습니다. ' : '틀렸습니다. ') + '이 설명은 ' + (q.truth ? '원문과 맞습니다.' : '원문과 다릅니다.')));
                var diff = q.truth ? null : diffWords(q.text, q.sentence);
                if (diff) {
                    var cmp = el('div', 'j-diff');
                    cmp.appendChild(el('p', 'j-diff-h', '어디가 달랐나'));
                    cmp.appendChild(diffRow('이 설명', diff.left));
                    cmp.appendChild(diffRow('원문', diff.right));
                    result.appendChild(cmp);
                } else {
                    result.appendChild(sourceLines([q.sentence], material, []));
                }
                result.hidden = false;
                onPick(right);
            });
            choices.appendChild(b);
            return b;
        });
        card.appendChild(choices);
        card.appendChild(result);
        return card;
    }

    function screenJudge(q, body) {
        var right = false;
        body.appendChild(judgeBox(q, S.material, function (ok) { right = ok; foot(button('btn block', '다음', function () { answerQuestion(right); })); }));
        questionExtras(body);
    }

    /*
     계산 문제: 수식을 보고 문제의 값을 넣어 계산해 숫자를 쓴다. 서버가 코드로 계산해 둔 값(q.value)과 비교하고, 오차 1% 안이면 맞은 것으로 본다.
     풀이로는 수식과 계산식을 함께 보여 준다. 계산식은 코드가 계산해 확인했지만, 수식에 값을 맞게 넣었는지는 코드가 알 수 없어 사용자가 수식과 비교해 볼 수 있게 한다.
    */
    function parseNumber(text) {
        var t = String(text).replace(/\s/g, '').replace(/[\u2212\u2013]/g, '-');
        // \uc27c\ud45c\ub294 \ucc9c \ub2e8\uc704 \uad6c\ubd84(1,234)\uc77c \ub54c\ub9cc \ubc1b\ub294\ub2e4. "0,5"\ucc98\ub7fc \uc27c\ud45c\ub97c \uc18c\uc218\uc810\uc73c\ub85c \uc4f4 \uae00\uc740 \uac12\uc744 \uc798\ubabb \uc77d\uc744 \uc218 \uc788\uc5b4 \ubc1b\uc9c0 \uc54a\ub294\ub2e4
        if (t.indexOf(',') >= 0) {
            if (!/^[-+]?\d{1,3}(,\d{3})+(\.\d+)?$/.test(t)) return null;
            t = t.replace(/,/g, '');
        }
        if (!/^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i.test(t)) return null;
        var v = Number(t);
        return isFinite(v) ? v : null;
    }
    function showExpr(expr) {
        return String(expr).replace(/\*\*/g, '^').replace(/\*/g, ' \u00d7 ').replace(/\//g, ' \u00f7 ').replace(/\bsqrt\b/g, '\u221a').replace(/\bpi\b/g, '\u03c0');
    }
    function calcBox(q, onDone) {
        var card = el('div', 'p-card c-card');
        card.appendChild(el('p', 'e-type', '계산 문제'));
        var formula = el('div', 'c-formula');
        formula.appendChild(el('span', 'c-formula-h', (q.basis && q.basis.length) || /[가-힣]/.test(q.formula) ? '근거 원문' : '수식'));
        formula.appendChild(el('code', 'c-formula-t' + (/[가-힣]/.test(q.formula) ? ' c-prose' : ''), q.formula));      // 한글 문장은 고정폭 글꼴로 보이면 깨져 보인다
        card.appendChild(formula);
        card.appendChild(el('p', 'p-q', q.text));
        var row = el('div', 'c-row');
        var input = el('input', 'c-input');
        input.type = 'text';
        input.setAttribute('inputmode', 'decimal');
        input.setAttribute('autocomplete', 'off');
        input.setAttribute('aria-label', '답');
        input.placeholder = '숫자로 답하기';
        row.appendChild(input);
        if (q.unit) row.appendChild(el('span', 'c-unit', q.unit));
        card.appendChild(row);
        var hint = el('p', 'c-hint', '숫자로 적어 주세요. 예: 12 또는 0.25');
        hint.hidden = true;
        hint.setAttribute('role', 'alert');
        card.appendChild(hint);
        var result = el('div', 'j-result');
        result.hidden = true;
        var unit = q.unit ? ' ' + q.unit : '';
        function finish(right, given) {
            input.disabled = true;
            check.disabled = true;
            giveUp.disabled = true;
            hint.hidden = true;
            result.appendChild(el('p', 'j-verdict ' + (right ? 'ok' : 'no'),
                (right ? '맞혔습니다. ' : (given === null ? '정답을 확인합니다. ' : '틀렸습니다. ')) + '정답은 ' + q.answer + unit + '입니다.'));
            var work = el('div', 'c-work');
            work.appendChild(el('p', 'j-diff-h', '풀이'));
            (q.steps || []).forEach(function (step, n) {
                var row = el('p', 'diff-row');
                row.appendChild(el('span', 'diff-label', (n + 1) + '단계'));
                row.appendChild(el('code', '', step.label + ': ' + showExpr(step.expr) + ' = ' + step.value));
                work.appendChild(row);
            });
            var line2 = el('p', 'diff-row');
            line2.appendChild(el('span', 'diff-label', '계산'));
            line2.appendChild(el('code', '', showExpr(q.expr) + ' = ' + q.answer + unit));
            work.appendChild(line2);
            work.appendChild(el('p', 'note c-note', '계산식의 값은 직접 계산해 확인했습니다. 수식에 값을 맞게 넣었는지는 위 수식과 견주어 보세요. 오차 1% 안의 답은 맞은 것으로 봅니다.'));
            result.appendChild(work);
            result.hidden = false;
            onDone(right);
        }
        var check = button('btn', '확인', function () {
            var v = parseNumber(input.value);
            if (v === null) { hint.hidden = false; input.focus(); return; }
            finish(Math.abs(v - q.value) <= Math.max(Math.abs(q.value) * 0.01, 1e-9), v);
        });
        var giveUp = button('text-btn', '모르겠습니다', function () { finish(false, null); });
        input.addEventListener('keydown', function (ev) { if (ev.key === 'Enter') { ev.preventDefault(); check.click(); } });
        var actions = el('div', 'c-actions');
        actions.appendChild(check);
        actions.appendChild(giveUp);
        card.appendChild(actions);
        card.appendChild(result);
        return card;
    }

    function screenCalc(q, body) {
        var right = false;
        body.appendChild(calcBox(q, function (ok) { right = ok; foot(button('btn block', '다음', function () { answerQuestion(right); })); }));
        questionExtras(body);
    }

    // 다시 풀기는 그만둘 수 있고, 첫 회차의 첫 문제에서는 원하면 먼저 훑어볼 수 있다
    function questionExtras(body) {
        if (S.retry) body.appendChild(button('text-btn', '여기서 마치기', screenResult));
        else if (S.first && S.index === 0) body.appendChild(button('text-btn', '먼저 훑어보고 풀기', screenRead));
        body.appendChild(dismissBar());
    }

    /*
     "이 문제 빼기": 쓸모없는 문제(깨진 문장, 혼자서는 뜻을 알 수 없는 문제 등)를 만나면 이유를 골라 이 단원에서 뺀다.
     뺀 문제는 이 기기의 단원 기록(dismissed)에 이유와 함께 남고 다음 회차부터 나오지 않는다. 서버로 보내지 않는다.
    */
    var DISMISS_WHY = ['문장이 깨져 있음', '혼자서는 뜻을 알 수 없음', '이 과목과 맞지 않음', '너무 단순해서 쓸모없음'];
    function dismissBar() {
        var bar = el('div', 'dismiss');
        var open = button('text-btn', '이 문제 빼기', function () { open.hidden = true; list.hidden = false; });
        var list = el('div', 'dismiss-list');
        list.hidden = true;
        list.appendChild(el('p', 'note', '왜 뺄까요? 고르면 이 단원에서 빠지고 이유가 기록됩니다.'));
        DISMISS_WHY.forEach(function (why) { list.appendChild(button('btn ghost small', why, function () { dismissQuestion(why); })); });
        list.appendChild(button('text-btn', '취소', function () { list.hidden = true; open.hidden = false; }));
        bar.appendChild(open);
        bar.appendChild(list);
        return bar;
    }
    function dismissQuestion(why) {
        var q = S.queue[S.index];
        var e = findEntry(S.mock ? (q && q.token) : S.token);
        if (!q || !e) return;
        e.dismissed = (e.dismissed || []).concat([{ k: Course.questionKey(q), why: why }]).slice(-300);
        save(e);
        S.queue.splice(S.index, 1);
        afterQuestion();
    }
    // 한 문제를 마친 뒤(맞혔든, 틀렸든, 뺐든): 다음 문제, 다시 풀기, 결과 중 하나로 간다
    function afterQuestion() {
        if (S.index < S.queue.length) return screenQuestion();
        if (S.retry) return screenResult();
        completeRound();
        if (!S.wrong.length) return screenResult();
        if (S.steps.indexOf('reread') >= 0) return nextStep();
        startRetry();
    }

    function screenQuestion() {
        var q = S.queue[S.index];
        var body = screen(Course.roundName(S.item), S.retry ? '틀린 문제 다시 풀기' : '떠올려서 답하기', S.retry ? 'retry' : 'quiz');
        body.appendChild(el('p', 'p-count', S.retry ? '남은 문제 ' + (S.queue.length - S.index) + '개' : (S.index + 1) + ' / ' + S.queue.length));
        if (isEssay(q)) return screenEssay(q, body);
        if (isJudge(q)) return screenJudge(q, body);
        if (isCalc(q)) return screenCalc(q, body);
        var card = el('div', 'p-card');
        if (CARD_NAME[q.kind]) card.appendChild(el('p', 'e-type', CARD_NAME[q.kind] + (q.page ? ' · ' + q.page + '쪽' : '')));
        card.appendChild(questionNode(q.text));
        // 빈칸이 있는 문제는 답을 적는 칸을 둔다 (적어 보는 것이 떠올리기 연습이다)
        var typed = null;
        if (q.text.indexOf('____') >= 0) {
            typed = el('input', 'p-input');
            typed.type = 'text';
            typed.setAttribute('autocomplete', 'off');
            typed.setAttribute('autocapitalize', 'off');
            typed.setAttribute('spellcheck', 'false');
            typed.setAttribute('aria-label', '빈칸에 들어갈 말');
            typed.placeholder = '빈칸에 들어갈 말을 적어 보세요';
            card.appendChild(typed);
        }
        var answer = el('div', 'p-answer');
        answer.hidden = true;
        var verdict = el('p', 'j-verdict');
        verdict.hidden = true;
        answer.appendChild(verdict);
        var strong = el('p', 'p-a');
        strong.appendChild(el('strong', '', q.answer));
        answer.appendChild(strong);
        answer.appendChild(el('p', 'p-full', q.sentence));
        card.appendChild(answer);
        body.appendChild(card);

        var judge = el('div', 'p-judge');
        judge.hidden = true;
        judge.appendChild(button('btn ghost', '기억나지 않았습니다', function () { answerQuestion(false); }));
        judge.appendChild(button('btn', '기억났습니다', function () { answerQuestion(true); }));
        var reveal = button('btn block', typed ? '정답 확인' : '정답 보기', function () {
            answer.hidden = false; judge.hidden = false; reveal.hidden = true;
            if (typed) {
                typed.disabled = true;
                var given = typed.value.trim();
                if (given) {
                    var same = sameAnswer(given, q.answer);
                    verdict.className = 'j-verdict ' + (same ? 'ok' : 'no');
                    verdict.textContent = same ? '맞게 적었습니다.' : '내 답: ' + given + (given.length > 1 ? ' (정답과 다릅니다. 오타라면 아래에서 직접 고르세요)' : '');
                    verdict.hidden = false;
                }
            }
        });
        if (typed) typed.addEventListener('keydown', function (ev) { if (ev.key === 'Enter' && !reveal.hidden) { ev.preventDefault(); reveal.click(); } });
        questionExtras(body);
        foot(reveal);
        foot(judge);
    }

    // 적은 답과 정답이 같은가: 공백, 대소문자, 구두점, 괄호 설명은 무시한다
    function sameAnswer(given, answer) {
        function flat(s) { return String(s).toLowerCase().replace(/\([^)]*\)/g, '').replace(/[\s\-_.,·'"“”‘’]/g, ''); }
        var a = flat(given), b = flat(answer);
        return a.length > 0 && a === b;
    }

    function answerQuestion(right) {
        var q = S.queue[S.index];
        if (S.retry) {
            if (!right) S.queue.push(q);   // 기억날 때까지 뒤에 다시 넣는다
        } else {
            // 처음 푼 결과만 기록한다. 바로 다시 맞힌 것은 다음 회차에서도 먼저 나온다.
            var e = findEntry(S.mock ? q.token : S.token);
            remember(e, q, right, S.sessionNo);
            save(e);
            if (right) S.right++; else S.wrong.push(q);
        }
        S.index++;
        afterQuestion();
    }

    function startRetry() {
        S.retry = true;
        S.queue = S.wrong.slice();
        S.index = 0;
        screenQuestion();
    }

    function screenReread() {
        var body = screen(Course.roundName(S.item), '틀린 부분만 다시 보기', 'reread');
        // 서술형은 빠뜨린 항목과 그 원문만 보여 준다
        S.wrong.filter(isEssay).forEach(function (q) {
            var missed = S.missed[Course.questionKey(q)] || q.items;
            var card = el('section', 'note-block');
            card.appendChild(el('h2', 'note-title', q.text));
            card.appendChild(el('p', 'e-guide', '빠뜨린 내용 ' + missed.length + '개'));
            var ul = el('ul', 'note-points');
            missed.forEach(function (item) {
                var li = el('li', 'hit');
                li.appendChild(el('p', 'note-point', item.text));
                var below = el('div', 'note-below');
                below.appendChild(sourceLines(item.sources, S.material));
                li.appendChild(below);
                ul.appendChild(li);
            });
            card.appendChild(ul);
            body.appendChild(card);
        });
        // 빈칸은 틀린 낱말이 들어 있는 정리 묶음을 보여 주고, 정리에 없으면 원문 문장을 보여 준다
        var again = Course.reviewBlocks(S.notes, S.wrong);
        again.blocks.forEach(function (block, i) { body.appendChild(noteCard(block, i + 1, S.material, block.hits)); });
        if (again.loose.length) body.appendChild(readingList(Course.reviewList(S.headlines, again.loose)));
        foot(button('btn block', '틀린 ' + S.wrong.length + '문제 다시 풀기', startRetry));
    }

    // 모든 문제를 한 번씩 풀면 그 회차를 완료로 기록한다 (읽기만 있는 회차는 읽기 완료)
    function completeRound() {
        if (S.completed) return;
        S.completed = true;
        if (S.mock) {
            var all = loadMocks(), g = all[S.group] || (all[S.group] = {});
            g[S.item.date] = { doneOn: today, n: S.questions.length, right: S.right };
            saveMocks(all);
            loadEntries().filter(function (x) { return groupKey(x) === S.group; }).forEach(function (x) { x.sessions = Math.max(x.sessions || 0, S.sessionNo); save(x); });
            ReadAd.track('report_done', S.group, 'mock');
            return;
        }
        var e = findEntry(S.token);
        var n = S.steps.indexOf('quiz') >= 0 ? S.questions.length : 0;
        e.plan = Course.complete(e.plan, S.item.id, today, { n: n, right: S.right });
        e.sessions = S.sessionNo;
        save(e);
        ReadAd.track(e.sample ? 'report_preview' : 'report_done', e.sample ? '' : S.token, 'app;round=' + (S.item.index + 1));
    }

    function screenResult() {
        if (S.mock) return screenMockResult();
        var e = findEntry(S.token);
        var st = Course.stateOf(e.plan, e.exam_date, today);
        var n = S.steps.indexOf('quiz') >= 0 ? S.questions.length : 0;
        var body = screen(Course.roundName(S.item), '복습을 마쳤습니다', 'result');
        var card = el('div', 'card p-result');
        var mascot = el('img', 'result-mascot');
        mascot.src = 'icons/' + Mascot.get(window.RECOURSE_CHARACTER) + '.svg'; mascot.alt = ''; mascot.width = 64; mascot.height = 64;
        card.appendChild(mascot);
        card.appendChild(el('h2', 'card-title', n ? n + '문제 중 ' + S.right + '문제를 처음에 기억했습니다' : '읽을거리를 모두 읽었습니다'));
        card.appendChild(el('p', 'card-text', S.wrong.length ? '처음에 기억나지 않은 ' + S.wrong.length + '문제는 다음 회차에서 먼저 나옵니다.' : (n ? '모두 기억했습니다.' : '')));
        card.appendChild(el('p', 'card-text', st.next ? '다음 복습: ' + mdw(st.next.date) + ' · ' + Course.roundName(st.next) : '남은 복습 회차가 없습니다.'));
        body.appendChild(card);
        // 방금 끝낸 만큼 캐릭터가 앞으로 간 지도를 바로 보여 준다
        var map = el('div', 'card result-map');
        map.appendChild(courseMap({ e: e, st: st }));
        body.appendChild(map);
        // 오늘 할 복습이 더 있으면 이어서 할 수 있게 한다. 같은 과목의 단원을 먼저 권한다
        var mine = groupKey(e);
        var more = loadItems().filter(function (i) { return i.st.kind === 'due' && i.e.token !== e.token; })
            .sort(function (a, b) { return (groupKey(b.e) === mine) - (groupKey(a.e) === mine); });
        if (more.length) {
            var follow = more[0];
            body.appendChild(el('p', 'note', '오늘 남은 복습 ' + more.length + '개 · ' + totalSize(more) + '문제'));
            foot(button('btn block', '이어서: ' + courseTitle(follow.e) + ' (' + roundSize(follow) + '문제)', function () { startSession(follow.e.token); }));
        }
        foot(button(more.length ? 'btn ghost block' : 'btn block', '오늘 화면으로', function () { endSession('today'); }));
    }

    function screenMockResult() {
        var members = loadItems().filter(function (i) { return groupKey(i.e) === S.group; });
        var body = screen('전체 복습', '복습을 마쳤습니다', 'result');
        var card = el('div', 'card p-result');
        var mascot = el('img', 'result-mascot');
        mascot.src = 'icons/' + Mascot.get(window.RECOURSE_CHARACTER) + '.svg'; mascot.alt = ''; mascot.width = 64; mascot.height = 64;
        card.appendChild(mascot);
        card.appendChild(el('h2', 'card-title', S.questions.length + '문제 중 ' + S.right + '문제를 처음에 기억했습니다'));
        card.appendChild(el('p', 'card-text', S.wrong.length ? '처음에 기억나지 않은 ' + S.wrong.length + '문제는 다음 복습에서 먼저 나옵니다.' : '모두 기억했습니다.'));
        var upcoming = mocksOf(S.group, members.map(function (i) { return i.e; })).items.filter(function (m) { return m.state === 'upcoming'; })[0];
        card.appendChild(el('p', 'card-text', upcoming ? '다음 전체 복습: ' + mdw(upcoming.date) : '남은 전체 복습이 없습니다.'));
        body.appendChild(card);
        if (members.length) {
            var map = el('div', 'card result-map');
            map.style.setProperty('--mid', subjectColor(S.group));
            map.appendChild(subjectMap(members, members[0].e.exam_date, S.subject));
            body.appendChild(map);
        }
        foot(button('btn block', '오늘 화면으로', function () { endSession('today'); }));
    }

    var SCREENS = { read: screenRead, quiz: startQuiz, reread: screenReread };
    function startQuiz() { S.queue = S.questions.slice(); S.index = 0; screenQuestion(); }
    function runStep() { SCREENS[S.steps[S.step]](); }
    function nextStep() { S.step++; runStep(); }

    $('sExit').addEventListener('click', endSession);

    // ---------- 새 코스 ----------
    var examInput = $('aExam');
    function setExamRange() {
        examInput.min = Course.addDays(today, 3);
        examInput.max = Course.addDays(today, 45);
    }

    function drawPlan(box, plan, title) {
        box.innerHTML = '';
        box.appendChild(el('strong', '', title));
        var ol = el('ol');
        plan.forEach(function (r, i) {
            var li = el('li');
            li.appendChild(el('span', '', i === plan.length - 1 ? '최종' : (i + 1) + '차'));
            li.appendChild(el('b', '', mdw(r.date)));
            ol.appendChild(li);
        });
        box.appendChild(ol);
    }

    function previewSchedule() {
        var box = $('aPreview');
        var exam = examInput.value;
        box.hidden = !!validExam(exam);
        if (box.hidden) { box.innerHTML = ''; return; }
        var plan = Course.createPlan(today, exam, pendingLoad());
        drawPlan(box, plan, '단원을 오늘 넣으면 이렇게 복습합니다 · ' + plan.length + '번');
    }
    examInput.addEventListener('input', previewSchedule);
    examInput.addEventListener('change', previewSchedule);

    var addStep = 1;
    function setStep(n) {
        addStep = n;
        $('addStep1').hidden = n !== 1;
        $('addStep2').hidden = n !== 2;
        $('addNext').hidden = n !== 1;
        $('addSubmit').hidden = n !== 2;
        Array.prototype.forEach.call($('aSteps').children, function (li, i) {
            li.className = i + 1 < n ? 'past' : (i + 1 === n ? 'now' : '');
        });
        if (n === 2) {
            var plan = Course.createPlan(today, examInput.value, pendingLoad());
            $('aSummary').textContent = $('aSubject').value.trim() + ' · 목표일 ' + mdw(examInput.value) + ' · '
                + (unitTarget ? '이 단원 ' : '') + '복습 ' + plan.length + '번';
        }
        clearAddError();
        window.scrollTo(0, 0);
    }
    function firstStepError() {
        return !$('aSubject').value.trim() ? '과목명 입력이 필요합니다.' : validExam(examInput.value);
    }
    // 1단계는 과목 등록이다. 과목을 만들면 과목 화면으로 가서 그 안에 단원을 넣는다
    function goNext() {
        var message = firstStepError();
        if (message) return failAdd(message);
        var id = ReadAd.uid();
        if (!saveSubjectRecord({ id: id, name: $('aSubject').value.trim(), exam_date: examInput.value })) {
            return failAdd('이 브라우저에 저장하지 못했습니다. 저장 공간이 모자라거나 비공개 창일 수 있습니다.');
        }
        resetAddForm();
        render();
        subjectId = id;
        openAddUnitTo(id, 'subject', true);
    }
    $('addNext').addEventListener('click', goNext);
    $('aBack').addEventListener('click', function () { setStep(1); });

    // 쓰다 만 입력은 이 기기에 두었다가 다시 연다 (다른 앱에서 노트를 복사하는 동안 화면이 닫혀도 남게)
    var DRAFT_KEY = 'recourse_draft';
    function saveDraft() {
        var type = document.querySelector('input[name="aType"]:checked');
        if (unitTarget) return;     // 단원 추가 화면의 입력은 새 코스 초안과 섞지 않는다
        var draft = { subject: $('aSubject').value, exam: examInput.value, type: type ? type.value : '', unit: $('aUnit').value, material: $('aMaterial').value };
        try {
            if (draft.subject || draft.exam || draft.material) localStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
            else localStorage.removeItem(DRAFT_KEY);
        } catch (e) { /* 저장 공간이 모자라면 초안은 포기한다 */ }
    }
    function restoreDraft() {
        var draft = null;
        try { draft = JSON.parse(localStorage.getItem(DRAFT_KEY) || 'null'); } catch (e) { /* 무시 */ }
        if (!draft || !(draft.subject || draft.material)) return;
        $('aSubject').value = String(draft.subject || '').slice(0, 40);
        if (!validExam(draft.exam)) examInput.value = draft.exam;
        var type = document.querySelector('input[name="aType"][value="' + String(draft.type).replace(/[^a-z]/g, '') + '"]');
        if (type) type.checked = true;
        $('aUnit').value = String(draft.unit || '').slice(0, 30);
        $('aMaterial').value = String(draft.material || '').slice(0, MAX_TEXT);
        $('draftBar').hidden = false;
        updateCount();
        previewSchedule();
    }
    $('draftClear').addEventListener('click', function () { resetAddForm(); });

    // ---------- 단원 추가: 같은 화면을 과목명과 목표일을 고정해 2단계만 쓴다 ----------
    var unitTarget = null;      // 단원을 붙일 과목의 번호. 과목을 만드는 중이면 null
    var addFrom = '';           // 'subject'면 닫을 때 과목 화면으로 돌아간다

    function setUnitMode(on) {
        $('aSteps').hidden = true;
        $('aBack').hidden = true;
        $('addTitle').textContent = on ? '단원 추가' : '새 과목';
        if (!on) setAddCrumb(null);
    }
    // 위쪽 경로: 새 과목이면 폴더 하나, 단원 추가면 "과목 › 새 단원"
    function setAddCrumb(subjectName) {
        var holder = $('addCrumb');
        holder.innerHTML = '';
        if (subjectName) holder.appendChild(crumb(subjectName, '새 단원'));
        else {
            var box = el('div', 'crumb');
            box.appendChild(icon('folder'));
            box.appendChild(el('b', '', '새 과목'));
            box.appendChild(el('span', 'crumb-note', '단원은 이 과목 안에 넣습니다'));
            holder.appendChild(box);
        }
    }
    function making() { return $('addSubmit').disabled; }
    function openNewCourse() {
        if (!making() && unitTarget) { resetAddForm(true); restoreDraft(); }
        show('add');
    }
    function openAddUnit(token) {
        var e = findEntry(token);
        if (e) openAddUnitTo(groupKey(e), '');
        else if (making()) show('add');
    }
    function openAddUnitTo(id, from, justCreated) {
        if (making()) return show('add');
        var sub = subjectInfo(id);
        if (!sub) return;
        resetAddForm(true);
        // 과목을 만드는 화면과 헷갈리지 않게, 어느 과목에 넣는 단원인지 제목에 쓴다
        $('aTitle2').textContent = '\u2018' + sub.name + '\u2019 과목에 단원 넣기';
        $('aUnitHint').textContent = justCreated ? '과목을 만들었습니다. 이제 공부한 단원의 자료를 넣습니다. 단원은 나중에 더 넣을 수 있습니다.' : '이 과목에 공부한 단원 하나의 자료를 넣습니다.';
        $('aUnitHint').hidden = false;
        unitTarget = id;
        addFrom = from || '';
        $('aSubject').value = sub.name;
        examInput.value = sub.exam_date;
        var type = document.querySelector('input[name="aType"][value="' + sub.type + '"]');
        if (type) type.checked = true;
        setUnitMode(true);
        setAddCrumb(sub.name);
        setStep(2);
        show('add');
    }

    var textArea = $('aMaterial');
    function updateCount() {
        var text = textArea.value.trim();
        var over = text.length > MAX_TEXT;
        var label = text.length.toLocaleString() + ' / ' + MAX_TEXT.toLocaleString() + '자';
        // 긴 자료는 몇 묶음으로 나뉘고 문제가 몇 개까지 나오는지 만들기 전에 알려 준다
        var parts = text && !over ? Course.splitParts(text).length : 0;
        if (parts > 1) label += ' · ' + parts + '묶음으로 나눔 · 최대 ' + parts * Course.FINAL_LIMIT + '문제';
        $('aCount').textContent = label;
        $('aCount').parentNode.classList.toggle('over', over);
        $('aTrim').hidden = !over;
    }
    textArea.addEventListener('input', updateCount);
    $('aTrim').addEventListener('click', function () {
        var before = textArea.value.trim().length;
        textArea.value = PdfImport.trimTo(textArea.value.trim(), MAX_TEXT);
        updateCount();
        saveDraft();
        $('pdfStatus').textContent = '뒤쪽 ' + (before - textArea.value.length).toLocaleString() + '자를 뺐습니다.';
    });

    // PDF
    var PDF_HINT = $('pdfStatus').textContent;
    var PDF_ERROR = {
        too_big: '파일이 100MB를 넘습니다.',
        password: '암호가 걸린 PDF는 읽지 못합니다.',
        invalid: 'PDF 파일을 열 수 없습니다. 파일이 손상되었을 수 있습니다.',
        no_text: '글자를 찾지 못했습니다. 스캔본이나 사진으로 만든 PDF는 읽지 못합니다.',
        library: 'PDF 읽기 도구를 불러오지 못했습니다. 인터넷 연결을 확인한 뒤 다시 시도하시기 바랍니다.'
    };
    var pdf = null;
    var inserted = '';

    function applyRange() {
        if (!pdf) return;
        var n = pdf.pages.length;
        var from = Math.max(1, Math.min(n, parseInt($('pdfFrom').value, 10) || 1));
        var to = Math.max(from, Math.min(n, parseInt($('pdfTo').value, 10) || from));
        $('pdfFrom').value = from;
        $('pdfTo').value = to;
        var text = PdfImport.textOf(pdf.pages, from, to, pdf.vision);
        if (!text) { $('pdfStatus').textContent = '선택한 쪽에는 글자가 없습니다.'; return; }
        textArea.value = text;
        inserted = textArea.value;
        updateCount();
        saveDraft();
        var message = '전체 ' + pdf.total + '쪽 중 ' + (from === to ? from + '쪽' : from + '~' + to + '쪽') + '의 글을 넣었습니다. 아래에서 줄바꿈과 내용을 확인하고 고치기 바랍니다.';
        if (text.length > MAX_TEXT) message += ' ' + MAX_TEXT.toLocaleString() + '자를 넘으므로 줄여야 합니다.';
        if (pdf.total > PdfImport.MAX_PAGES) message += ' 앞의 ' + PdfImport.MAX_PAGES + '쪽까지만 읽었습니다.';
        $('pdfStatus').textContent = message;
        drawSee();
    }

    /*
     그림·수식 읽기. 서버에 Claude가 연결되어 있고, 이 범위에 글만으로는 부족해 보이는 쪽(수식 줄이 빠졌거나 글이 거의 없는 쪽)이 있을 때
     고를 수 있게 한다. 누를 때만 선택한 쪽의 그림을 보낸다. 옮긴 글은 "그림:", "수식:" 같은 머리말을 붙여 입력칸에 넣는다.
    */
    var seeBusy = false, seeStop = false;
    // 그림·수식을 AI로 읽는 선택 기능은 화면에서 뺐다(자료 읽기는 알아서 처리한다). 코드는 남겨 두었고 켜려면 SEE_PAGES를 true로 바꾼다
    var SEE_PAGES = false;
    function seeAvailable() { return SEE_PAGES && !!(serverState && serverState.backend === 'ai' && serverState.services.indexOf('Anthropic') >= 0); }
    function seeRange() {
        var n = pdf.pages.length;
        var from = Math.max(1, Math.min(n, parseInt($('pdfFrom').value, 10) || 1));
        return { from: from, to: Math.max(from, Math.min(n, parseInt($('pdfTo').value, 10) || from)) };
    }
    function seePicked() {
        var list = Array.prototype.slice.call($('pdfSeePages').querySelectorAll('input:checked')).map(function (b) { return +b.value; });
        var range = seeRange();
        PdfImport.parsePages($('pdfSeeExtra').value, pdf.pages.length).forEach(function (n) { if (n >= range.from && n <= range.to && list.indexOf(n) < 0) list.push(n); });
        return list.sort(function (a, b) { return a - b; });
    }
    function drawSeeCost() {
        var count = Math.min(seePicked().length, PdfImport.MAX_SEE);
        var est = PdfImport.seeEstimate(count);
        $('pdfSeeCost').textContent = count
            ? '선택한 ' + count + '쪽 · 예상 약 ' + est.tokens.toLocaleString() + '토큰 (요금 약 $' + (est.usd < 0.01 ? est.usd.toFixed(4) : est.usd.toFixed(3)) + '). 추정치이며, 실제로 쓴 토큰 수는 읽은 뒤에 알려 드립니다.'
            : '읽을 쪽을 고르면 예상 사용량이 나옵니다.';
        $('pdfSeeGo').disabled = !count || seeBusy;
    }
    function drawSee() {
        var box = $('pdfSee');
        if (!pdf || !pdf.doc || !seeAvailable()) { box.hidden = true; return; }
        var range = seeRange();
        var found = PdfImport.visualPages(pdf.pages, range.from, range.to);
        var list = $('pdfSeePages');
        list.innerHTML = '';
        var checked = 0;
        found.forEach(function (c) {
            var done = !!pdf.vision[c.n];
            var label = el('label', 'see-chip');
            var box1 = el('input');
            box1.type = 'checkbox';
            box1.value = c.n;
            box1.checked = !done && checked < PdfImport.MAX_SEE;
            if (box1.checked) checked++;
            box1.addEventListener('change', drawSeeCost);
            label.appendChild(box1);
            label.appendChild(el('span', '', c.n + '쪽 · ' + (done ? '읽음' : (c.why === 'formula' ? '수식' : '그림 위주'))));
            list.appendChild(label);
        });
        if (!found.length) list.appendChild(el('p', 'note', '이 범위에서 글만으로는 부족해 보이는 쪽을 찾지 못했습니다. 읽고 싶은 쪽이 있으면 아래에 직접 적을 수 있습니다.'));
        box.hidden = false;
        drawSeeCost();
    }
    $('pdfSeeExtra').addEventListener('input', drawSeeCost);
    $('pdfSeeStop').addEventListener('click', function () { seeStop = true; $('pdfSeeStatus').textContent = '지금 읽는 쪽까지만 마치고 멈춥니다.'; });
    $('pdfSeeGo').addEventListener('click', function () {
        if (seeBusy || !pdf) return;
        var code = ($('aCode').value || '').trim();
        if (serverState && serverState.needsCode && !code) {
            $('pdfSeeStatus').textContent = '서버를 쓰려면 접근 코드가 필요합니다. 아래 접근 코드 칸에 입력해 주세요.';
            return;
        }
        var all = seePicked();
        var pages = all.slice(0, PdfImport.MAX_SEE);
        if (!pages.length) return;
        var status = $('pdfSeeStatus');
        var used = { input: 0, output: 0 }, read = 0, empty = 0, failed = 0, stopped = '';
        seeBusy = true;
        seeStop = false;
        $('pdfSeeStop').hidden = false;
        drawSeeCost();
        function next(i) {
            if (i >= pages.length || seeStop || stopped) return Promise.resolve();
            var n = pages[i];
            status.textContent = n + '쪽을 읽는 중입니다 (' + (i + 1) + ' / ' + pages.length + ')';
            return PdfImport.renderPage(pdf, n).then(function (image) {
                return RecourseServer.see({ code: code, page: n, image: image });
            }).then(function (res) {
                if (res.data) {
                    var lines = PdfImport.seeLines(res.data.items);
                    if (lines.length) { pdf.vision[n] = lines; read++; } else empty++;
                    used.input += (res.data.tokens && res.data.tokens.input) || 0;
                    used.output += (res.data.tokens && res.data.tokens.output) || 0;
                } else if (res.stop) {
                    stopped = res.stop;
                } else {
                    failed++;
                }
                return next(i + 1);
            }, function () { failed++; return next(i + 1); });
        }
        next(0).then(function () {
            var parts = [];
            if (read) parts.push(read + '쪽에서 내용을 옮겼습니다');
            if (empty) parts.push(empty + '쪽은 옮길 그림이나 수식이 없었습니다');
            if (failed) parts.push(failed + '쪽은 읽지 못했습니다');
            var message = parts.join(' · ') || '읽은 쪽이 없습니다';
            message += '. 실제 사용: 입력 ' + used.input.toLocaleString() + ' · 출력 ' + used.output.toLocaleString() + '토큰.';
            if (all.length > pages.length) message += ' 한 번에 ' + PdfImport.MAX_SEE + '쪽까지 읽어, 나머지 ' + (all.length - pages.length) + '쪽은 한 번 더 누르면 읽습니다.';
            if (stopped) message = stopped + ' ' + message;
            if (read) {
                if (mayReplace()) {
                    applyRange();
                    message += ' 입력칸의 "그림:", "표:", "수식:" 줄이 AI가 옮긴 글입니다. 틀릴 수 있으니 원본과 비교해 고치시기 바랍니다.';
                } else {
                    message += ' 입력칸의 내용을 바꾸지 않았습니다. "이 범위 넣기"를 누르면 옮긴 글이 함께 들어갑니다.';
                }
            }
            status.textContent = message;
        }).catch(function () {
            status.textContent = '그림을 읽는 중 문제가 생겼습니다.';
        }).finally(function () {
            seeBusy = false;
            $('pdfSeeStop').hidden = true;
            if (pdf) drawSee();
        });
    });
    $('pdfApply').addEventListener('click', function () { if (mayReplace()) applyRange(); });

    function mayReplace() {
        return !textArea.value.trim() || textArea.value === inserted || confirm('입력칸의 내용을 PDF에서 뽑은 글로 바꿉니다. 진행하시겠습니까?');
    }

    $('aPdf').addEventListener('change', function () {
        var input = $('aPdf');
        var file = input.files && input.files[0];
        input.value = '';
        if (!file || !mayReplace()) return;
        PdfImport.close(pdf);
        pdf = null;
        $('pdfSee').hidden = true;
        $('pdfSeeStatus').textContent = '';
        $('pdfSeeExtra').value = '';
        $('pdfRange').hidden = true;
        $('pdfPick').classList.add('busy');
        $('pdfStatus').textContent = 'PDF를 여는 중입니다...';
        PdfImport.read(file, function (n, total) { $('pdfStatus').textContent = '글자를 읽는 중입니다 (' + n + ' / ' + total + '쪽)'; })
            .then(function (result) {
                pdf = result;
                $('pdfPickText').textContent = file.name + ' · 다른 파일 고르기';
                var range = PdfImport.defaultRange(result.pages, MAX_TEXT);
                $('pdfFrom').value = range.from;
                $('pdfTo').value = range.to;
                $('pdfFrom').max = $('pdfTo').max = result.pages.length;
                $('pdfRange').hidden = result.pages.length < 2;
                inserted = textArea.value;
                applyRange();
                if (!$('aSubject').value.trim()) {
                    $('aSubject').value = file.name.replace(/\.pdf$/i, '').slice(0, 40);
                    setStep(2);
                    saveDraft();
                }
            })
            .catch(function (error) {
                $('pdfPickText').textContent = 'PDF 파일 고르기';
                $('pdfStatus').textContent = PDF_ERROR[error && error.code] || 'PDF를 읽지 못했습니다.';
            })
            .finally(function () { $('pdfPick').classList.remove('busy'); });
    });

    function resetAddForm(keepDraft) {
        unitTarget = null;
        addFrom = '';
        setUnitMode(false);
        $('addForm').reset();
        $('aTitle2').textContent = '공부한 자료를 넣습니다';
        $('aUnitHint').hidden = true;
        PdfImport.close(pdf);
        pdf = null;
        $('pdfSee').hidden = true;
        $('pdfSeeStatus').textContent = '';
        inserted = '';
        $('pdfRange').hidden = true;
        $('pdfPickText').textContent = 'PDF 파일 고르기';
        $('pdfStatus').textContent = PDF_HINT;
        updateCount();
        previewSchedule();
        if (keepDraft !== true) { try { localStorage.removeItem(DRAFT_KEY); } catch (e) { /* 무시 */ } }
        $('draftBar').hidden = true;
        setStep(1);
        try { $('aCode').value = localStorage.getItem(CODE_KEY) || ''; } catch (e) { /* 무시 */ }
    }

    // 서버 연결
    var CODE_KEY = 'recourse_code';
    try { $('aCode').value = localStorage.getItem(CODE_KEY) || ''; } catch (e) { /* 무시 */ }

    // 코스를 만들 때 무엇이 어디로 가는지 알려 준다
    function aiNote(state) {
        if (state.backend !== 'ai') return '연결한 서버에 AI 모델이 없어 형태소 분석으로 만듭니다.';
        return '입력한 내용은 AI 서비스로 전송되어 복습 정리와 문제를 만드는 데 쓰입니다.';
    }
    var serverReady, serverState = null;

    function drawServer(state) {
        serverState = state;
        $('aiBox').hidden = !state;
        $('aCodeField').hidden = !(state && state.needsCode);
        $('aiNote').textContent = state ? aiNote(state) : '';
        // 설정의 개인정보 안내에는 실제로 연결된 AI 서비스 이름을 적는다
        if (state && state.services.length) {
            $('privacyText').textContent = '코스를 만들 때 입력한 내용이 AI 서비스(' + state.services.join(', ') + ')로 전송됩니다. PDF 파일 자체는 전송하지 않고, PDF에서 뽑은 글만 입력칸에 들어간 뒤 전송됩니다.';
        }
        $('aiOff').hidden = !!state;
        $('infoMode').textContent = !state ? '연결된 서버가 없습니다. 브라우저의 규칙 방식으로 만듭니다.'
            : (state.backend === 'ai' ? 'AI 서버에 연결되어 있습니다. 모델: ' + state.model : '서버에 연결되어 있습니다. AI 모델은 없고 형태소 분석으로 만듭니다.');
        return state;
    }

    function connect() {
        $('infoMode').textContent = '연결 상태를 확인하는 중입니다.';
        serverReady = RecourseServer.health().then(drawServer);
        return serverReady;
    }

    $('sUrl').value = RecourseServer.base();
    $('sSave').addEventListener('click', function () {
        if (!RecourseServer.setBase($('sUrl').value)) {
            $('infoMode').textContent = 'https:// 로 시작하는 주소를 입력해야 합니다.';
            return;
        }
        $('sUrl').value = RecourseServer.base();
        connect();
    });
    connect();

    var FALLBACK_REASON = {
        bad_output: 'AI 응답 형식이 올바르지 않았습니다',
        nothing_passed: 'AI 결과가 원문 확인을 통과하지 못했습니다',
        model_error: 'AI 모델 실행에 실패했습니다',
        quota: '오늘 AI 생성 한도를 넘었습니다'
    };

    // 입력을 고치면 앞의 오류 문구는 지우고 초안을 저장한다
    function clearAddError() { $('addError').hidden = true; }
    function onEdit() { clearAddError(); saveDraft(); }
    $('addForm').addEventListener('input', onEdit);
    $('addForm').addEventListener('change', onEdit);

    function failAdd(msg) {
        var err = $('addError');
        err.textContent = msg; err.hidden = false;
        // 화면을 닫은 뒤에 실패했으면 오늘 화면에도 알린다
        if (current !== 'add') notice('복습 코스를 만들지 못했습니다. ' + msg);
    }

    var RATE_WAIT = 61;     // 서버가 "1분 뒤에"라고 하면 이만큼 기다렸다가 한 번 더 보낸다(초)

    function pause(seconds, onTick) {
        return new Promise(function (resolve) {
            (function tick(left) {
                if (left <= 0) return resolve();
                onTick(left);
                setTimeout(function () { tick(left - 1); }, 1000);
            })(seconds);
        });
    }

    // 묶음을 차례로 서버에 보낸다. 첫 묶음에서 막히면(접근 코드 등) 멈추고, 중간에 막힌 묶음은 AI 없이 만든다
    function generateParts(state, code, subject, type, parts, say) {
        var results = [];
        function one(i, waited) {
            if (i >= parts.length) return Promise.resolve({ results: results });
            var which = parts.length > 1 ? '자료를 나눠 읽는 중 (' + (i + 1) + '/' + parts.length + ') · ' : '';
            if (!state) { results.push({ reason: '' }); return one(i + 1); }
            var doing = which + (state.backend === 'ai' ? 'AI가 복습 정리와 문제를 만들고 있습니다.' : '읽을거리와 문제를 만들고 있습니다.');
            say(doing);
            return RecourseServer.generate({ code: code, subject: subject, type: type, material: parts[i] }, function (job) {
                say(job.status === 'queued' ? which + '앞의 작업 ' + job.ahead + '개를 기다리고 있습니다. ' + job.seconds + '초' : doing + ' ' + job.seconds + '초');
            }).then(function (res) {
                if (res.stop && res.code === 'rate_limited' && !waited) {
                    return pause(RATE_WAIT, function (left) { say(which + '요청 한도 때문에 ' + left + '초 뒤에 이어서 만듭니다.'); })
                        .then(function () { return one(i, true); });
                }
                if (res.stop && i === 0) return { stop: res.stop };
                if (res.data) { try { localStorage.setItem(CODE_KEY, code); } catch (e) { /* 무시 */ } }
                results.push(res.stop ? { reason: res.stop } : res);
                return one(i + 1);
            });
        }
        return one(0);
    }

    /*
     영어 품사 판별기(오픈소스 compromise, MIT)를 한 번만 불러온다. 실패해도 앱은 예전 규칙으로 동작한다.
    */
    var taggerLoading = null;
    function loadTagger() {
        if (Slides.hasTagger()) return Promise.resolve();
        if (!taggerLoading) {
            taggerLoading = import('./vendor/compromise-two.mjs')
                .then(function (m) { Slides.useTagger(m.default); })
                .catch(function () { taggerLoading = null; });
        }
        return taggerLoading;
    }

    /*
     AI 없이 만든 영어 줄글 코스의 빈칸은 만들 때 한 번 정해서 저장한다.
     (품사 판별기가 불러와졌는지에 따라 보여 줄 때마다 문제가 바뀌면 기억 기록이 어긋난다.)
     슬라이드 자료는 Slides.cards가 항상 같은 결과를 내므로 저장하지 않는다.
    */
    function freezeEnglishQuiz(entry) {
        var g = entry.generated;
        if (g && ((g.quiz && g.quiz.length) || (g.essays && g.essays.length) || (g.judges && g.judges.length) || (g.maths && g.maths.length))) return;
        if (!Slides.isEnglish(entry.material) || Slides.isSlides(entry.material)) return;
        var quiz = Slides.englishQuiz(Headlines.sentences(entry.material), Slides.MAX_CARDS);
        if (!quiz.length) return;
        entry.generated = Object.assign({ headlines: [], notes: [], essays: [] }, g || {}, { quiz: quiz });
    }

    /*
     긴 자료는 서버가 한 번에 받는 글자 수 때문에 나눠서 만들지만, 사용자에게는 단원 하나다.
     나눠 만든 결과를 하나로 합쳐 단원 하나의 문제 은행으로 쓴다. 복습 회차마다 이 은행에서
     틀린 문제와 아직 안 푼 문제를 골라 모의고사처럼 낸다.
    */
    var LIST_KEYS = ['headlines', 'quiz', 'notes', 'essays', 'judges', 'maths', 'explains', 'extra_essays'];
    function mergeGenerated(list) {
        var out = {}, seen = Object.create(null);
        LIST_KEYS.forEach(function (k) {
            out[k] = [];
            list.forEach(function (g) {
                (g && g[k] || []).forEach(function (x) {
                    var key = k === 'quiz' ? 'q|' + Course.questionKey(x) : (k === 'headlines' ? 'h|' + (typeof x === 'string' ? x : JSON.stringify(x)) : '');
                    if (key) { if (seen[key]) return; seen[key] = true; }
                    out[k].push(x);
                });
            });
        });
        if (!out.maths.length) delete out.maths;
        if (!out.explains.length) delete out.explains;
        if (!out.extra_essays.length) delete out.extra_essays;
        return out;
    }
    // generateParts의 결과(부분마다 하나)를 applyResult가 받는 모양 하나로 합친다
    // 만들지 못해 일정만 잡아 둔 단원의 문제를 지금 만든다. 다 만들면 이어서 복습을 시작할 수 있다
    var makingLater = false;
    function makeLater(token, thenStart) {
        var e = findEntry(token);
        if (!e || makingLater) return;
        makingLater = true;
        var code = '';
        try { code = localStorage.getItem(CODE_KEY) || ''; } catch (x) { /* 무시 */ }
        var parts = Course.splitParts(e.material).filter(function (p) { return p.length >= 20 && Headlines.sentences(p).length; });
        function end(text) { makingLater = false; notice(text); render(); }
        notice('문제를 만들고 있습니다. 1분쯤 걸릴 수 있습니다.');
        render();
        serverReady.then(function (state) { return state || connect(); }).then(function (state) {
            if (state && state.needsCode && !code) return { stop: '서버를 쓰려면 접근 코드가 필요합니다. 새 단원을 넣을 때 코드를 한 번 입력해 주세요.' };
            return generateParts(state, code, e.subject, e.type, parts, function (label) { notice(label); });
        }).then(function (done) {
            var merged = done.stop ? { reason: done.stop } : mergeResults(done.results);
            var fresh = findEntry(token);
            if (!fresh) return end('');
            if (!merged.data) return end((merged.reason || '문제를 만들지 못했습니다') + '. 잠시 뒤 다시 눌러 주세요.');
            applyResult(fresh, merged);
            delete fresh.pending;
            freezeEnglishQuiz(fresh);
            save(fresh);
            makingLater = false;
            notice('문제를 만들었습니다.');
            render();
            if (thenStart) startSession(token);
        }).catch(function () { end('문제를 만드는 중에 문제가 생겼습니다. 잠시 뒤 다시 눌러 주세요.'); });
    }

    function mergeResults(results) {
        var ok = results.filter(function (r) { return r.data && r.data.mode === 'ai'; });
        if (!ok.length) return { reason: (results.filter(function (r) { return r.data && r.data.fallback; }).map(function (r) { return FALLBACK_REASON[r.data.fallback] || 'AI 생성에 실패했습니다'; })[0]) || (results[0] && results[0].reason) || '' };
        var rej = { headlines: [], quiz: [], notes: [], essays: [], judges: [], maths: [] };
        var data = mergeGenerated(ok.map(function (r) { return r.data; }));
        var filled = { headlines: 0, quiz: 0 };
        ok.forEach(function (r) {
            Object.keys(rej).forEach(function (k) { rej[k] = rej[k].concat((r.data.rejected || {})[k] || []); });
            filled.headlines += ((r.data.topped_up || {}).headlines) || 0;
            filled.quiz += ((r.data.topped_up || {}).quiz) || 0;
        });
        data.rejected = rej;
        data.topped_up = filled;
        data.mode = ok.some(function (r) { return r.data.mode === 'ai'; }) ? 'ai' : ok[0].data.mode;
        data.model = ok[0].data.model;
        data.ms = ok.reduce(function (s, r) { return s + (r.data.ms || 0); }, 0);
        data.fallback = ok.map(function (r) { return r.data.fallback; }).filter(Boolean)[0] || '';
        return { data: data };
    }

    /*
     예전 버전은 긴 자료를 "단원 1 1/6 … 6/6"처럼 여러 단원으로 나눠 저장했다.
     빠짐없이 모인 묶음은 열 때 한 번 단원 하나로 합친다. 푼 기록과 틀린 문제 기록은 그대로 옮긴다.
    */
    function mergeLegacyParts() {
        var all = ReadAd.listEntries();
        var by = {};
        all.forEach(function (e) {
            var p = partOf(e);
            if (p) (by[groupKey(e) + '\n' + p.base + '\n' + p.n] = by[groupKey(e) + '\n' + p.base + '\n' + p.n] || []).push({ e: e, i: p.i, n: p.n, base: p.base });
        });
        Object.keys(by).forEach(function (k) {
            var got = by[k].sort(function (a, b) { return a.i - b.i; });
            var n = got[0].n, seen = {};
            got.forEach(function (g) { seen[g.i] = true; });
            if (got.length !== n || Object.keys(seen).length !== n) return;
            var list = got.map(function (g) { return g.e; });
            // 가장 많이 진행한 일정을 남긴다
            var best = list.reduce(function (a, b) {
                var da = a.plan.filter(function (r) { return r.doneOn; }).length, db = b.plan.filter(function (r) { return r.doneOn; }).length;
                return db > da ? b : a;
            });
            var first = Object.assign({}, list[0]);
            first.unit = got[0].base.slice(0, 40);
            first.material = list.map(function (e) { return e.material; }).join('\n');
            first.plan = best.plan;
            first.sessions = list.reduce(function (s, e) { return s + (e.sessions || 0); }, 0);
            first.reruns = Math.max.apply(null, list.map(function (e) { return e.reruns || 0; }));
            first.memory = {};
            list.forEach(function (e) { Object.assign(first.memory, e.memory || {}); });
            first.mode = list.some(function (e) { return e.mode === 'ai'; }) ? 'ai' : list[0].mode;
            first.rejected = list.reduce(function (s, e) { return s + (e.rejected || 0); }, 0);
            first.dismissed = [].concat.apply([], list.map(function (e) { return e.dismissed || []; }));
            if (!first.dismissed.length) delete first.dismissed;
            var gens = list.map(function (e) { return e.generated; });
            if (gens.every(Boolean)) first.generated = mergeGenerated(gens);
            else if (gens.some(Boolean)) delete first.generated;   // 일부만 AI로 만들어졌으면 자료 전체를 규칙으로 다시 읽는다
            save(first);
            list.slice(1).forEach(function (e) { ReadAd.deleteLocalEntry(e.token); });
        });
    }

    // 서버(또는 규칙 방식)의 결과를 저장 항목에 옮긴다. AI 없이 만들었으면 이유를 돌려준다
    function applyResult(entry, res) {
        if (!res.data) return res.reason || '';
        var d = res.data;
        entry.mode = d.mode === 'ai' ? 'ai' : 'kiwi';
        entry.model = d.model;
        entry.ms = d.ms;
        var notes = d.notes || [], essays = (d.essays || []).concat(d.extra_essays || []);
        var judges = d.judges || [];
        entry.generated = { headlines: d.headlines, quiz: d.quiz, notes: notes, essays: essays, judges: judges };
        if (d.maths && d.maths.length) entry.generated.maths = d.maths;
        if (d.explains && d.explains.length) entry.generated.explains = d.explains;
        var rejected = [].concat(d.rejected.headlines || [], d.rejected.quiz || [], d.rejected.notes || [], d.rejected.essays || [], d.rejected.judges || [], d.rejected.maths || []);
        entry.rejected = rejected.length;
        entry.rejectedWhy = countReasons(rejected);
        var filled = d.topped_up || { headlines: 0, quiz: 0 };
        var added = [filled.headlines ? '원문 문장 ' + filled.headlines + '개' : '', filled.quiz ? '빈칸 ' + filled.quiz + '개' : ''].filter(Boolean);
        if (added.length) entry.note = '모자란 부분은 Kiwi로 보충 (' + added.join(', ') + ')';
        if (!d.headlines.length && !notes.length) entry.note = '읽을거리는 규칙 방식';
        if (!d.quiz.length && !essays.length && !judges.length) entry.note = '빈칸 퀴즈는 규칙 방식';
        return d.fallback ? (FALLBACK_REASON[d.fallback] || 'AI 생성에 실패했습니다') : '';
    }

    $('addForm').addEventListener('submit', function (ev) {
        ev.preventDefault();
        // 첫 단계에서 엔터를 누르면 과목을 만든다
        if (addStep === 1) return goNext();
        clearAddError();
        var target = unitTarget;
        var sub = target ? subjectInfo(target) : null;
        if (!sub) return failAdd('단원을 붙일 과목을 찾지 못했습니다.');
        var exam = sub.exam_date;
        if (Course.daysBetween(today, exam) < 2) return failAdd('시험까지 2일 이상 남아야 새 단원의 복습 날짜를 잡을 수 있습니다.');
        var subject = sub.name;
        var typeEl = document.querySelector('input[name="aType"]:checked');
        var text = textArea.value.trim();
        var unitName = $('aUnit').value.trim().slice(0, 30);
        if (!typeEl) return failAdd('자료 유형을 선택해야 합니다.');
        var type = typeEl.value;
        if (text.length < 20) return failAdd('복습할 내용은 20자 이상이어야 합니다.');
        if (text.length > MAX_TEXT) return failAdd('복습할 내용은 ' + MAX_TEXT.toLocaleString() + '자까지입니다. 쪽 범위를 줄이거나 내용을 줄여야 합니다.');
        var parts = Course.splitParts(text).filter(function (p) { return p.length >= 20 && Headlines.sentences(p).length; });
        if (!parts.length) return failAdd('8자 이상인 문장이 하나 이상 필요합니다.');

        var btn = $('addSubmit');
        // 만드는 동안에는 입력 화면 대신 진행 상황과 이미 정해진 복습 날짜를 보여 준다
        function busy(on, label) {
            btn.disabled = on;
            $('addBusy').hidden = !on;
            $('addForm').hidden = on;
            if (on) $('busyStatus').textContent = label;
            $('fabText').textContent = on ? '만드는 중' : '새 과목';
        }
        function say(label) { busy(true, label); }
        drawPlan($('busyPlan'), Course.createPlan(today, exam, pendingLoad()), '복습 날짜는 먼저 잡았습니다');
        say('서버를 확인하는 중입니다.');
        window.scrollTo(0, 0);

        // 영어 자료는 품사 판별기(compromise)를 미리 불러 둔다. 서버 응답을 기다리는 동안 끝난다
        if (Slides.isEnglish(text)) loadTagger();
        // 처음에 연결하지 못했으면 한 번 더 확인한다 (서버를 나중에 켠 경우)
        serverReady.then(function (state) { return state || connect(); }).then(function (state) {
            var code = $('aCode').value.trim();
            if (state && state.needsCode && !code) return { stop: '서버를 쓰려면 접근 코드가 필요합니다.' };
            return generateParts(state, code, subject, type, parts, say);
        }).then(function (done) {
            busy(false);
            if (done.stop) return failAdd(done.stop);

            // 단원은 모두 과목(group)에 붙는다
            var again = subjectInfo(target);
            if (!again) return failAdd('단원을 붙일 과목을 찾지 못했습니다.');
            var group = target;
            var baseName = unitName || '단원 ' + (again.members.length + 1);
            // 단원은 하나다. 나눠서 만든 결과는 하나로 합쳐 복습 회차마다 이 문제 은행에서 고른다
            var merged = mergeResults(done.results);
            // 문제를 만들지 못해도 복습 일정은 먼저 잡는다. 문제는 단원에서 눌러 다시 만든다
            var later = !merged.data;
            var failed = done.results.filter(function (r) { return !(r.data && r.data.mode === 'ai'); }).length;
            var entry = {
                token: ReadAd.uid(), subject: subject, type: type, material: text, exam_date: exam, created: today,
                plan: fit(Course.createPlan(today, exam, pendingLoad()), exam, again.members, pendingLoad()), memory: {}, sessions: 0, mode: 'rule', group: group,
                unit: baseName.slice(0, 40)
            };
            var reasons = [];
            if (later) {
                entry.pending = true;
                reasons.push('문제는 아직 만들지 못했지만 복습 일정은 먼저 잡았습니다. 단원에서 “문제 만들기”를 눌러 주세요');
            } else {
                var reason = applyResult(entry, merged);
                if (reason) reasons.push(reason);
                else if (failed) reasons.push('일부 구간은 AI로 만들지 못해 빠졌습니다');
                freezeEnglishQuiz(entry);
            }
            save(entry);
            var made = [entry];
            // 저장되지 않았으면 반쯤 만든 상태를 남기지 않는다
            if (!findEntry(entry.token)) {
                ReadAd.deleteLocalEntry(entry.token);
                return failAdd('이 브라우저에 저장하지 못했습니다. 저장 공간이 모자라거나 비공개 창일 수 있습니다.');
            }
            // 단원 묶음 이전에 만든 코스는 이번에 과목의 첫 단원이 된다
            again.members.forEach(function (old) {
                if (old.group) return;
                old.group = group;
                if (!old.unit) old.unit = '단원 1';
                save(old);
            });
            ReadAd.track('material_added', made[0].token, 'mode=' + made[0].mode + ';parts=' + made.length);
            removeSamples();
            var tokens = made.map(function (entry) { return entry.token; });
            var message = !reasons.length ? '' : reasons[0] + '. ';
            resetAddForm(true);
            // 다른 화면에서 복습 중이면 끌어오지 않고 오늘 화면에 알림만 남긴다
            if (later) {
                notice(message.trim());
                render();
                if (current === 'add') show('today');
            } else if (current === 'add') {
                notice('');
                render();
                showReady(tokens, message, true);
            } else {
                notice(message + '단원을 만들었습니다.');
                render();
            }
        }).catch(function () {
            busy(false);
            failAdd('코스를 만드는 중에 문제가 생겼습니다. 다시 시도하시기 바랍니다.');
        });
    });

    // ---------- 코스를 만든 직후 ----------
    function showReady(tokens, message, isUnit) {
        var all = loadItems();
        var made = tokens.map(function (t) { return all.filter(function (i) { return i.e.token === t; })[0]; }).filter(Boolean);
        if (!made.length) return show('today');
        var it = made[0], e = it.e, many = made.length > 1;
        var body = $('readyBody');
        body.innerHTML = '';

        var head = el('div', 'ready-head');
        var mascot = el('img', 'result-mascot');
        mascot.src = 'icons/' + Mascot.get(window.RECOURSE_CHARACTER) + '.svg'; mascot.alt = ''; mascot.width = 64; mascot.height = 64;
        head.appendChild(mascot);
        head.appendChild(el('h1', 'app-h1', isUnit ? '단원을 추가했습니다' : '복습 코스가 준비됐습니다'));
        head.appendChild(el('p', '', (many ? e.subject : courseTitle(e)) + ' · 목표일 ' + mdw(e.exam_date) + ' · D-' + it.st.examIn));
        body.appendChild(head);
        if (message) body.appendChild(el('p', 'notice', message.trim()));

        var map = el('div', 'card');
        map.appendChild(courseMap(it));
        body.appendChild(map);

        body.appendChild(el('h2', 'group-label', '복습 날짜'));
        body.appendChild(timelineCard(it));

        body.appendChild(el('h2', 'group-label', '만든 자료'));
        var card;
        if (many) {
            card = el('div', 'card');
            card.appendChild(el('p', 'card-title', '묶음 ' + made.length + '개 · ' + questionLabel(made.reduce(function (all, i) { return all.concat(i.quiz); }, []))));
            var ol = el('ul', 'part-list');
            made.forEach(function (one) {
                var li = el('li');
                li.appendChild(el('strong', '', partOf(one.e) ? '묶음 ' + partOf(one.e).i + '/' + partOf(one.e).n : one.e.unit));
                li.appendChild(el('span', '', questionLabel(one.quiz)));
                ol.appendChild(li);
            });
            card.appendChild(ol);
        } else card = madeCard(it);
        var peek = el('ul', 'peek');
        // 빈칸 2개와, 있으면 서술형 1개를 미리 보여 준다
        var essays = it.quiz.filter(isEssay);
        it.quiz.filter(function (q) { return !isEssay(q) && !isJudge(q) && !isCalc(q); }).slice(0, essays.length ? 2 : 3).concat(essays.slice(0, 1)).forEach(function (q) {
            var li = el('li');
            li.appendChild(isEssay(q) ? el('p', 'p-q', '[' + (ESSAY_NAME[q.type] || ESSAY_NAME.explain) + '] ' + q.text) : questionNode(q.text));
            peek.appendChild(li);
        });
        card.appendChild(peek);
        if (it.notes.length) card.appendChild(button('text-btn', many ? '첫 묶음의 복습 정리 보기' : '복습 정리 보기', function () { startPreview(e.token); }));
        body.appendChild(card);
        body.appendChild(el('p', 'note', '첫 복습은 ' + mdw(e.plan[0].date) + '입니다.'));

        var foot1 = $('readyFoot');
        foot1.innerHTML = '';
        foot1.appendChild(it.quiz.length
            ? button('btn block', many ? '지금 첫 묶음 풀어 보기' : '지금 한 번 풀어 보기', function () { startPractice(e.token); })
            : button('btn block', '읽을거리 보기', function () { startPreview(e.token); }));
        if (e.group) foot1.appendChild(button('btn ghost block', e.subject + ' 과목으로', function () { openSubject(groupKey(e)); }));
        foot1.appendChild(button('btn ghost block', '오늘 화면으로', function () { show('today'); }));
        show('ready');
    }

    // ---------- 설정 탭 ----------
    (function info() {
        var steps = $('installSteps');
        var note = $('installNote');
        var list = ReadAdPwa.isIos()
            ? ['Safari로 이 주소 열기', '아래 공유 버튼(네모에 화살표) 누르기', '"홈 화면에 추가" 선택']
            : ['Chrome으로 이 주소 열기', '오른쪽 위 메뉴(점 세 개) 누르기', '"앱 설치" 또는 "홈 화면에 추가" 선택'];
        list.forEach(function (t) { steps.appendChild(el('li', '', t)); });
        if (ReadAd.inApp()) note.textContent = '인스타·카카오톡 안에서는 설치할 수 없습니다. 오른쪽 위 메뉴에서 "다른 브라우저로 열기"를 선택한 뒤 위 방법으로 진행하시기 바랍니다.';
        else if (ReadAdPwa.isStandalone()) note.textContent = '앱으로 실행 중입니다.';
        else if (location.protocol === 'file:') note.textContent = '파일로 열면 설치할 수 없습니다. 배포된 주소(https)에서 열어야 합니다.';
        else if (location.protocol === 'http:' && location.hostname !== 'localhost') note.textContent = '설치하려면 https 주소가 필요합니다.';
    })();

    // 백업 저장과 불러오기
    $('bSave').addEventListener('click', function () {
        var list = loadEntries().filter(function (e) { return !e.sample; });
        if (!list.length) { $('bStatus').textContent = '저장할 자료가 없습니다.'; return; }
        var url = URL.createObjectURL(new Blob([Backup.make(list, new Date().toISOString())], { type: 'application/json' }));
        var link = el('a');
        link.href = url;
        link.download = 'recourse-backup-' + today + '.json';
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
        $('bStatus').textContent = '자료 ' + list.length + '개를 파일로 저장했습니다. 파일에는 복습 내용이 그대로 들어 있습니다.';
    });
    $('bFile').addEventListener('change', function () {
        var file = $('bFile').files && $('bFile').files[0];
        $('bFile').value = '';
        if (!file) return;
        if (file.size > Backup.MAX_FILE) { $('bStatus').textContent = '파일이 너무 큽니다.'; return; }
        file.text().then(function (text) {
            var data = Backup.parse(text);
            var have = {};
            loadEntries().forEach(function (e) { have[e.token] = true; });
            var added = data.entries.filter(function (e) { return !have[e.token]; });
            added.forEach(save);
            render();
            $('bStatus').textContent = '자료 ' + added.length + '개를 불러왔습니다.' +
                (data.entries.length - added.length ? ' 이미 있는 ' + (data.entries.length - added.length) + '개는 그대로 두었습니다.' : '') +
                (data.skipped ? ' 형식이 맞지 않는 ' + data.skipped + '개는 건너뛰었습니다.' : '');
        }).catch(function () {
            $('bStatus').textContent = '리코스 백업 파일이 아니거나 읽을 수 없습니다.';
        });
    });

    // ngrok 주소로 앱을 열었으면, 주소가 바뀔 때 자료가 안 보일 수 있음을 알린다
    $('originWarn').hidden = !/ngrok/.test(location.hostname);

    // 시험용 기기 표시: 이용 기록의 성과 수치에서 빼기 위한 것
    $('testerBox').checked = ReadAd.isTester();
    $('testerBox').addEventListener('change', function () { ReadAd.setTester($('testerBox').checked); });

    $('logMode').textContent = ReadAd.live
        ? '서비스 개선을 위해 이용 기록을 수집합니다. 앱 방문(유입 경로 포함), 자료 등록, 복습 시작과 완료 같은 동작, 무작위 번호, 기기 종류만 보냅니다. 과목명, 복습 내용, 이름, 이메일은 보내지 않습니다.'
        : '이용 기록은 이 기기에만 남고 밖으로 보내지 않습니다.';

    // ---------- 화면 전환 ----------
    var TABS = ['today', 'materials', 'practice', 'info'];
    var current = 'today', lastTab = 'today', pushed = false, skipPop = false, hasCourse = false;

    function drawFab() {
        // 새 과목은 아래 메뉴의 "과목 추가"로 한다
        $('fab').hidden = true;
        $('addSched').hidden = true;
    }

    function paint(name) {
        current = name;
        if (TABS.indexOf(name) >= 0) { lastTab = name; courseToken = ''; subjectId = ''; }
        document.querySelectorAll('.view').forEach(function (v) { v.classList.toggle('active', v.id === 'view-' + name); });
        document.querySelectorAll('.tab').forEach(function (t) {
            var on = t.dataset.view === lastTab;
            t.classList.toggle('active', on);
            if (on) t.setAttribute('aria-current', 'page'); else t.removeAttribute('aria-current');
        });
        document.body.setAttribute('data-view', name);
        document.body.classList.toggle('in-flow', name === 'session' || name === 'add' || name === 'ready');
        drawFab();
        window.scrollTo(0, 0);
    }

    // 겹치는 화면에 들어갈 때 방문 기록을 한 칸만 쌓고, 탭으로 나오면 그 칸을 되돌린다
    function show(name) {
        var over = TABS.indexOf(name) < 0;
        paint(name);
        if (over && !pushed) { history.pushState({ recourse: name }, ''); pushed = true; }
        else if (!over && pushed) { pushed = false; skipPop = true; history.back(); }
    }

    function goBack() {
        if (current === 'session') endSession();
        else if (current === 'ready') show('today');
        else if (current === 'course') show(courseFrom === 'subject' && subjectInfo(subjectId) ? 'subject' : lastTab);
        else if (current === 'add') show(addFrom === 'subject' && subjectInfo(subjectId) ? 'subject' : lastTab);
        else if (current === 'subject') show(lastTab);
    }

    window.addEventListener('popstate', function () {
        if (skipPop) { skipPop = false; return; }
        if (!pushed) return;
        pushed = false;
        goBack();
    });

    document.querySelectorAll('.tab[data-view], .app-gear').forEach(function (t) {
        t.addEventListener('click', function () { show(t.dataset.view); });
    });
    $('fab').addEventListener('click', function () { openNewCourse(); });
    $('bell').addEventListener('click', function (ev) { ev.stopPropagation(); openNotes(); });
    document.addEventListener('click', function (ev) {
        if (notesOpen && !$('notePanel').contains(ev.target)) closeNotes();
    });
    document.addEventListener('keydown', function (ev) { if (ev.key === 'Escape' && notesOpen) closeNotes(); });
    $('addClose').addEventListener('click', goBack);
    $('cBack').addEventListener('click', goBack);
    $('subBack').addEventListener('click', goBack);

    // ---------- 연습: 일정과 별도로 원하는 만큼 반복 ----------
    var P = { queue: [], wrong: [], idx: 0, right: 0, total: 0, scope: 'all', round: 1 };

    function loadPractice() {
        try { return JSON.parse(localStorage.getItem('readd_practice') || 'null') || { items: 0, right: 0, history: [] }; }
        catch (e) { return { items: 0, right: 0, history: [] }; }
    }
    function savePractice(total, right) {
        var d = loadPractice();
        d.items += total; d.right += right;
        d.history.push({ t: new Date().toISOString(), n: total, r: right });
        d.history = d.history.slice(-20);
        try { localStorage.setItem('readd_practice', JSON.stringify(d)); } catch (e) { /* 무시 */ }
    }
    function renderPracticeStats() {
        var box = $('pStats');
        var d = loadPractice();
        if (!d.items) { box.hidden = true; return; }
        box.hidden = false;
        box.innerHTML = '';
        box.appendChild(el('h2', 'card-title', '내 연습 기록'));
        box.appendChild(el('p', 'card-text', '누적 ' + d.items + '문제 · 기억난 문제 ' + Math.round(d.right / d.items * 100) + '%'));
        var bars = el('div', 'mini-bars');
        d.history.slice(-8).forEach(function (h) {
            var b = el('span');
            var pct = h.n ? Math.round(h.r / h.n * 100) : 0;
            b.style.height = Math.max(8, pct) + '%';
            b.title = pct + '%';
            bars.appendChild(b);
        });
        box.appendChild(bars);
    }

    function shuffle(a) {
        var arr = a.slice();
        for (var i = arr.length - 1; i > 0; i--) { var j = Math.floor(Math.random() * (i + 1)); var t = arr[i]; arr[i] = arr[j]; arr[j] = t; }
        return arr;
    }
    // 문제마다 자료 번호(token)와 "지난번에 틀렸는지"를 붙인다. 틀린 기록은 일정 복습과 같이 쓴다.
    // scope: 'all' | 과목 'g:<묶음 번호>' | 단원 'u:<묶음 번호>|<단원 이름>' | 자료 하나(token). kinds: 허용할 문제 유형(없으면 모두)
    var KIND_NAME = { cloze: '빈칸', card: '용어·개념', judge: 'O/X', calc: '계산', essay: '서술형' };
    var KIND_ORDER = ['cloze', 'card', 'judge', 'calc', 'essay'];
    function kindOf(q) { return q.kind === 'judge' || q.kind === 'calc' || q.kind === 'essay' ? q.kind : (CARD_NAME[q.kind] ? 'card' : 'cloze'); }
    function unitKeyOf(e) { var p = partOf(e); return p ? p.base : (e.unit || '단원 1'); }
    function inScope(e, scope) {
        if (scope === 'all' || e.token === scope || 'g:' + groupKey(e) === scope) return true;
        if (scope.indexOf('u:') !== 0) return false;
        var at = scope.indexOf('|');
        return groupKey(e) === scope.slice(2, at) && unitKeyOf(e) === scope.slice(at + 1);
    }
    function poolFor(scope, kinds) {
        var out = [];
        loadEntries().forEach(function (e) {
            if (!inScope(e, scope)) return;
            Headlines.quiz(e).forEach(function (q) {
                if (kinds && kinds.indexOf(kindOf(q)) < 0) return;
                var m = e.memory[Course.questionKey(q)];
                out.push(Object.assign({}, q, { token: e.token, flagged: !!(m && m.wrong) }));
            });
        });
        return out;
    }
    function areaValue() { var c = document.querySelector('input[name="pArea"]:checked'); return c ? c.value : 'all'; }
    // 과목을 고르고, 단원이 둘 이상이면 단원도 고른다
    function pScope() {
        var area = areaValue(), u = document.querySelector('input[name="pUnit"]:checked');
        return $('pUnitField').hidden || !u || u.value === 'all' || area.indexOf('g:') !== 0 ? area : 'u:' + area.slice(2) + '|' + u.value.slice(2);
    }
    // 고른 문제 유형. 유형이 하나뿐이어서 고를 것이 없으면 null(모두)
    function pKinds() {
        if ($('pKindField').hidden) return null;
        return [].map.call(document.querySelectorAll('input[name="pKind"]:checked'), function (c) { return c.value; });
    }
    var kindOff = {};
    function buildUnitRow() {
        var box = $('pUnit'), area = areaValue();
        var cur = document.querySelector('input[name="pUnit"]:checked');
        var keep = cur ? cur.value : 'all';
        box.innerHTML = '';
        $('pUnitField').hidden = true;
        if (area.indexOf('g:') !== 0) return;
        var names = [];
        loadEntries().forEach(function (e) {
            if ('g:' + groupKey(e) === area && names.indexOf(unitKeyOf(e)) < 0) names.push(unitKeyOf(e));
        });
        if (names.length < 2) return;
        var opts = [{ v: 'all', t: '과목 전체' }].concat(names.map(function (n) { return { v: 'k:' + n, t: n }; }));
        if (!opts.some(function (o) { return o.v === keep; })) keep = 'all';
        opts.forEach(function (o) {
            var lab = el('label'), inp = el('input');
            inp.type = 'radio'; inp.name = 'pUnit'; inp.value = o.v; inp.checked = o.v === keep;
            inp.addEventListener('change', function () { buildKindRow(); updatePoolNote(); });
            lab.appendChild(inp);
            lab.appendChild(el('span', '', o.t));
            box.appendChild(lab);
        });
        $('pUnitField').hidden = false;
    }
    function buildKindRow() {
        var box = $('pKind'), count = {};
        poolFor(pScope()).forEach(function (q) { count[kindOf(q)] = (count[kindOf(q)] || 0) + 1; });
        var kinds = KIND_ORDER.filter(function (k) { return count[k]; });
        box.innerHTML = '';
        $('pKindField').hidden = kinds.length < 2;
        kinds.forEach(function (k) {
            var lab = el('label'), inp = el('input');
            inp.type = 'checkbox'; inp.name = 'pKind'; inp.value = k; inp.checked = !kindOff[k];
            inp.addEventListener('change', function () { kindOff[k] = !inp.checked; updatePoolNote(); });
            lab.appendChild(inp);
            lab.appendChild(el('span', '', KIND_NAME[k] + ' ' + count[k]));
            box.appendChild(lab);
        });
    }
    var PRACTICE_SIZE = 10;   // 연습은 10문제로 고정. 지난번에 틀렸거나 오래된 문제를 먼저 끌어와 복습을 돕는다

    function updatePoolNote() {
        var kinds = pKinds();
        var pool = poolFor(pScope(), kinds);
        var flagged = pool.filter(function (q) { return q.flagged; }).length;
        $('pPoolNote').textContent = kinds && !kinds.length ? '문제 유형을 하나 이상 골라 주세요.' : pool.length
            ? '고른 범위에서 풀 수 있는 문제는 ' + pool.length + '개입니다.' + (flagged ? ' 지난번에 기억나지 않은 문제 ' + flagged + '개가 먼저 나옵니다.' : '')
            : '문제를 만들 자료가 없습니다. 과목을 만들고 단원 자료를 넣어야 합니다.';
        $('pStart').disabled = !pool.length;
    }

    function buildPracticeSetup() {
        var box = $('pArea');
        var keep = pScope();
        box.innerHTML = '';
        var opts = [{ v: 'all', t: '전체' }].concat(byGroup(loadEntries(), function (e) { return e; }).map(function (same) {
            return same.length > 1 ? { v: 'g:' + groupKey(same[0]), t: same[0].subject, dot: groupKey(same[0]) }
                : { v: same[0].token, t: courseTitle(same[0]), dot: groupKey(same[0]) };
        }));
        if (!opts.some(function (o) { return o.v === keep; })) keep = 'all';
        opts.forEach(function (o) {
            var lab = el('label');
            var inp = el('input');
            inp.type = 'radio'; inp.name = 'pArea'; inp.value = o.v; inp.checked = o.v === keep;
            inp.addEventListener('change', function () { buildUnitRow(); buildKindRow(); updatePoolNote(); });
            lab.appendChild(inp);
            var chip = el('span');
            if (o.dot) {
                var dot = el('i', 'p-dot');
                dot.style.background = subjectColor(o.dot);
                chip.appendChild(dot);
            }
            chip.appendChild(document.createTextNode(o.t));
            lab.appendChild(chip);
            box.appendChild(lab);
        });
        buildUnitRow();
        buildKindRow();
        updatePoolNote();
        renderPracticeStats();
        // 코스가 하나도 없으면 눌리지 않는 설정 대신 안내를 보여 준다
        var none = opts.length === 1;
        $('pEmpty').hidden = !none;
        if (none) { $('pSetup').hidden = true; $('pRun').hidden = true; $('pDone').hidden = true; }
        else if ($('pRun').hidden && $('pDone').hidden) $('pSetup').hidden = false;
    }

    function pShow(which) {
        $('pSetup').hidden = which !== 'setup';
        $('pRun').hidden = which !== 'run';
        $('pDone').hidden = which !== 'done';
        window.scrollTo(0, 0);
    }
    function startRound(list) {
        P.queue = list; P.wrong = []; P.idx = 0; P.right = 0; P.total = list.length;
        pShow('run');
        showQuestion();
    }
    function showQuestion() {
        var q = P.queue[P.idx];
        $('pBar').style.width = (P.idx / P.total * 100) + '%';
        $('pCount').textContent = (P.idx + 1) + ' / ' + P.total + (P.round > 1 ? ' · 다시 풀기' : '');
        var essay = isEssay(q), judged = isJudge(q) || isCalc(q);
        $('pCard').hidden = essay || judged;
        $('pEssay').innerHTML = '';
        $('pReveal').textContent = essay ? '채점 기준 보기' : '정답 보기';
        $('pWrong').hidden = essay || judged;
        $('pRight').textContent = '기억났습니다';
        P.essay = null;
        P.judged = null;
        if (judged) {
            var owner0 = findEntry(q.token);
            var picked = function (ok) {
                P.judged = ok;
                $('pRight').textContent = '다음';
                $('pReveal').hidden = true;
                $('pJudge').hidden = false;
            };
            $('pEssay').appendChild(isCalc(q) ? calcBox(q, picked) : judgeBox(q, owner0 ? owner0.material : '', picked));
        } else if (essay) {
            var owner = findEntry(q.token);
            P.essay = essayBox(q, owner ? owner.material : '', labelEssay, function () { $('pReveal').hidden = true; $('pJudge').hidden = false; labelEssay(); });
            $('pEssay').appendChild(P.essay.node);
            labelEssay();
        } else {
            var box = $('pQ');
            box.innerHTML = '';
            Array.prototype.slice.call(questionNode(q.text).childNodes).forEach(function (n) { box.appendChild(n); });
        }
        $('pAnswer').hidden = true;
        $('pReveal').hidden = judged;
        $('pJudge').hidden = true;
    }
    function labelEssay() {
        if (P.essay) $('pRight').textContent = '채점 완료 · ' + P.essay.checked() + ' / ' + P.essay.total;
    }
    function judge(right) {
        var q = P.queue[P.idx];
        if (right) P.right++; else P.wrong.push(q);
        var e = findEntry(q.token);
        if (e && P.round === 1) {
            remember(e, q, right, e.sessions || 0);
            save(e);
        }
        P.idx++;
        if (P.idx < P.total) return showQuestion();
        $('pBar').style.width = '100%';
        savePractice(P.total, P.right);
        $('pResultTitle').textContent = P.total + '문제 중 ' + P.right + '문제가 기억났습니다';
        $('pResultText').textContent = P.wrong.length
            ? '기억나지 않은 문제 ' + P.wrong.length + '개는 다음 연습과 다음 복습 회차에서 먼저 나옵니다. 지금 바로 다시 풀 수도 있습니다.'
            : '전부 기억났습니다.';
        $('pRetry').hidden = !P.wrong.length;
        pShow('done');
        ReadAd.track('practice_done', P.scope === 'all' ? '' : P.scope, 'items=' + P.total + ';right=' + P.right + ';round=' + P.round);
        render();
    }

    // 지난번에 틀린 문제를 앞에 두고 섞는다
    function practiceOrder(pool) {
        return shuffle(pool.filter(function (q) { return q.flagged; })).concat(shuffle(pool.filter(function (q) { return !q.flagged; })));
    }
    // 코스 화면의 "지금 한 번 풀어 보기": 그 코스 문제를 10개까지 바로 푼다 (복습 회차로 세지 않는다)
    function startPractice(token) {
        var pool = poolFor(token);
        if (!pool.length) return;
        show('practice');
        P.scope = token; P.round = 1;
        startRound(practiceOrder(pool).slice(0, 10));
    }

    $('pReveal').addEventListener('click', function () {
        var q = P.queue[P.idx];
        if (P.essay) P.essay.reveal();
        else {
            $('pA').textContent = q.answer;
            $('pFull').textContent = q.sentence;
            $('pAnswer').hidden = false;
        }
        $('pReveal').hidden = true;
        $('pJudge').hidden = false;
    });
    // 서술형은 항목을 모두 표시했을 때만 기억한 것으로 센다
    $('pRight').addEventListener('click', function () { judge(P.judged != null ? P.judged : P.essay ? P.essay.checked() === P.essay.total : true); });
    $('pWrong').addEventListener('click', function () { judge(false); });
    $('pStart').addEventListener('click', function () {
        P.scope = pScope(); P.round = 1;
        var list = practiceOrder(poolFor(P.scope, pKinds()));
        startRound(list.slice(0, Math.min(PRACTICE_SIZE, list.length)));
    });
    $('pRetry').addEventListener('click', function () { P.round++; startRound(shuffle(P.wrong)); });
    $('pAgain').addEventListener('click', function () { buildPracticeSetup(); pShow('setup'); });

    // ---------- 샘플 ----------
    var SAMPLE_TEXT = '한계효용 체감의 법칙은 같은 재화를 계속 소비할수록 추가 한 단위에서 얻는 만족이 줄어든다는 법칙이다. 총효용은 늘어나지만 증가 폭은 점점 작아진다. 이 법칙은 수요곡선이 우하향하는 이유를 설명하는 출발점이 된다. 물과 다이아몬드의 역설도 한계효용으로 설명할 수 있다.';

    $('sampleBtn').addEventListener('click', function () {
        if (loadEntries().some(function (e) { return e.sample; })) return;
        // "오늘 1차 복습"이 도착한 화면이 보이도록 하루 전에 등록한 자료로 만든다. 과목 3개, 단원 7개
        var created = Course.addDays(today, -1);
        var exams = { '미시경제학': Course.addDays(today, 14), '심리학개론': Course.addDays(today, 21) };
        var first = window.RecourseSample;
        var list = (first ? [first] : [{ subject: '미시경제학', unit: '', material: SAMPLE_TEXT }]).concat(window.RecourseSamples || []);
        var heads = {};
        list.forEach(function (made) {
            var exam = exams[made.subject] || Course.addDays(today, 14);
            var token = 'sample-' + ReadAd.uid().slice(0, 8);
            var e = {
                token: token, subject: made.subject, unit: made.unit || '',
                type: 'concept', material: made.material, generated: made.generated,
                mode: made.generated ? 'ai' : 'kiwi', exam_date: exam, created: created, plan: Course.createPlan(created, exam), memory: {}, sessions: 0, sample: true
            };
            if (heads[made.subject]) e.group = heads[made.subject]; else heads[made.subject] = token;
            save(e);
        });
        // 과목 안의 단원들이 번갈아 가는 일정에 맞게 날짜를 나눈다
        var all = loadEntries().filter(function (e) { return e.sample; });
        all.forEach(function (e) {
            var members = all.filter(function (x) { return groupKey(x) === groupKey(e); });
            var plan = fit(e.plan, e.exam_date, members, null);
            if (plan !== e.plan) { e.plan = plan; save(e); }
        });
        render();
    });
    $('startBtn').addEventListener('click', function () { openNewCourse(); });
    document.querySelectorAll('[data-add]').forEach(function (b) { b.addEventListener('click', function () { openNewCourse(); }); });

    function removeSamples() {
        loadEntries().filter(function (e) { return e.sample; }).forEach(function (e) { ReadAd.deleteLocalEntry(e.token); });
    }
    $('sampleRemove').addEventListener('click', function () {
        removeSamples();
        notice('');
        render();
    });

    // 카카오톡·인스타그램 안에서 열면 저장 공간이 따로라서, 코스를 만들기 전에 알린다
    (function () {
        var names = { instagram: '인스타그램', facebook: '페이스북', kakaotalk: '카카오톡', naver: '네이버 앱' };
        var inside = ReadAd.inApp();
        $('inAppBox').hidden = !inside;
        if (inside) $('inAppTitle').textContent = names[inside] + ' 안에서 열려 있습니다';
    })();

    // 앱을 켜 둔 채 날짜가 바뀌면 일정을 다시 계산한다
    document.addEventListener('visibilitychange', function () {
        if (document.visibilityState === 'visible' && ymd(new Date()) !== today) {
            setToday(); setExamRange(); notice('');
            cal.day = '';
            if (!S) render();
        }
    });

    // ts-fsrs를 다 불러오면 문제 순서와 안내를 다시 그린다
    if (window.Recall) Recall.ready.then(function (ok) {
        if (!S) render();
    });

    setToday();
    setExamRange();
    updateCount();
    restoreDraft();
    ReadAd.trackVisitOnce();
    mergeLegacyParts();
    trimLegacyFinals();
    render();
})();

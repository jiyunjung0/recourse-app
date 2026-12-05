/*
 백업: 복습 코스와 기록을 파일 하나로 저장하고 다시 불러온다.
 브라우저 저장 공간은 주소마다 따로라서, 데이터를 지우거나 기기·주소가 바뀌면 코스가 보이지 않는다.
 불러온 파일은 믿지 않는다: 정해 둔 항목만, 모양이 맞을 때만 옮긴다.
*/
(function () {
    var MAX_FILE = 10 * 1024 * 1024;     // 큰 강의 자료를 여러 과목 넣은 백업
    var MAX_ENTRIES = 600;              // 단원(묶음) 하나가 항목 하나
    var DATE = /^\d{4}-\d{2}-\d{2}$/;
    var TOKEN = /^[A-Za-z0-9\-]{6,64}$/;

    function make(entries, now) {
        return JSON.stringify({ app: 'recourse', version: 1, exported: now, entries: entries.filter(function (e) { return !e.sample; }) });
    }

    function isText(v, max) { return typeof v === 'string' && v.length <= max; }
    function isCount(v) { return Number.isInteger(v) && v >= 0 && v < 100000; }
    function isDate(v) { return isText(v, 10) && DATE.test(v) && !isNaN(Date.parse(v + 'T00:00:00Z')); }
    function isObject(v) { return !!v && typeof v === 'object' && !Array.isArray(v); }

    function plan(list) {
        if (!Array.isArray(list) || !list.length || list.length > 10) return null;
        var out = [];
        for (var i = 0; i < list.length; i++) {
            var r = list[i];
            if (!isObject(r) || !/^r\d{1,2}$/.test(r.id) || !isDate(r.date) || !(r.doneOn === null || isDate(r.doneOn))) return null;
            var result = null;
            if (isObject(r.result) && isCount(r.result.n) && isCount(r.result.right)) result = { n: r.result.n, right: r.result.right };
            out.push({ id: r.id, date: r.date, doneOn: r.doneOn, result: result });
        }
        return out;
    }

    // ts-fsrs 카드: 숫자와 날짜 글자만 옮긴다
    function card(value) {
        if (!isObject(value) || !isText(value.due, 40)) return undefined;
        var out = {};
        Object.keys(value).slice(0, 20).forEach(function (k) {
            var v = value[k];
            if (/^[a-z_]{1,30}$/.test(k) && ((typeof v === 'number' && isFinite(v)) || isText(v, 40))) out[k] = v;
        });
        return out;
    }

    function memory(value) {
        var out = {};
        if (!isObject(value)) return out;
        Object.keys(value).slice(0, 500).forEach(function (key) {
            var m = value[key];
            if (key === '__proto__' || key.length > 200 || !isObject(m) || !isCount(m.last) || !isCount(m.misses)) return;
            var item = { last: m.last, wrong: m.wrong ? 1 : 0, misses: m.misses };
            var kept = card(m.card);
            if (kept) item.card = kept;
            out[key] = item;
        });
        return out;
    }

    var NOTE_KINDS = ['list', 'compare', 'cause', 'steps'];

    function generated(value) {
        if (!isObject(value) || !Array.isArray(value.headlines) || !Array.isArray(value.quiz)) return undefined;
        var out = {
            headlines: value.headlines.slice(0, 50).filter(function (h) { return isObject(h) && isText(h.headline, 5000) && isText(h.full, 5000); })
                .map(function (h, i) {
                    var item = { id: i, headline: h.headline, full: h.full };
                    if (h.by === 'kiwi') item.by = 'kiwi';
                    if (Array.isArray(h.extra)) item.extra = h.extra.filter(function (w) { return isText(w, 60); }).slice(0, 20);
                    return item;
                }),
            quiz: value.quiz.slice(0, 200).filter(function (q) { return isObject(q) && isText(q.text, 5000) && isText(q.answer, 100) && isText(q.sentence, 5000); })
                .map(function (q) {
                    var item = { text: q.text, answer: q.answer, sentence: q.sentence };
                    if (q.by === 'kiwi') item.by = 'kiwi';
                    return item;
                })
        };
        var notes = (Array.isArray(value.notes) ? value.notes : []).slice(0, 20).filter(isObject).map(function (b) {
            var block = { title: isText(b.title, 200) ? b.title : '', kind: NOTE_KINDS.indexOf(b.kind) >= 0 ? b.kind : 'list', points: points(b.points) };
            var sum = isObject(b.summary) ? points([b.summary])[0] : null;
            if (sum) block.summary = sum;
            return block;
        }).filter(function (b) { return b.points.length; });
        var essays = (Array.isArray(value.essays) ? value.essays : []).slice(0, 20)
            .filter(function (e) { return isObject(e) && isText(e.question, 500) && e.question; })
            .map(function (e) {
                var type = ['explain', 'compare', 'argument', 'process'].indexOf(e.type) >= 0 ? e.type : 'explain';
                return { type: type, question: e.question, items: points(e.items) };
            }).filter(function (e) { return e.items.length; });
        var judges = (Array.isArray(value.judges) ? value.judges : []).slice(0, 30)
            .filter(function (j) { return isObject(j) && isText(j.text, 500) && j.text && typeof j.truth === 'boolean' && isText(j.sentence, 5000) && j.sentence; })
            .map(function (j) { return { text: j.text, truth: j.truth, sentence: j.sentence }; });
        if (judges.length) out.judges = judges;
        // 계산 문제: 수식, 계산식, 값이 모두 있는 것만 옮긴다
        var maths = (Array.isArray(value.maths) ? value.maths : []).slice(0, 10)
            .filter(function (m) {
                return isObject(m) && isText(m.question, 500) && m.question && isText(m.formula, 300) && m.formula && isText(m.expr, 300) && m.expr
                    && typeof m.value === 'number' && isFinite(m.value) && isText(m.answer, 40) && m.answer;
            })
            .map(function (m) { return { question: m.question, formula: m.formula, expr: m.expr, value: m.value, answer: m.answer, unit: isText(m.unit, 20) ? m.unit : '' }; });
        if (maths.length) out.maths = maths;
        if (notes.length) out.notes = notes;
        if (essays.length) out.essays = essays;
        return out;
    }

    // 정리 문장과 채점 항목: 글과 근거 원문
    function points(list) {
        return (Array.isArray(list) ? list : []).slice(0, 10)
            .filter(function (p) { return isObject(p) && isText(p.text, 5000) && Array.isArray(p.sources); })
            .map(function (p) {
                var item = { text: p.text, sources: p.sources.filter(function (s) { return isText(s, 5000); }).slice(0, 4) };
                if (Array.isArray(p.extra)) item.extra = p.extra.filter(function (w) { return isText(w, 60); }).slice(0, 20);
                if (p.verbatim) item.verbatim = true;
                if (isText(p.label, 60) && p.label) item.label = p.label;
                return item;
            }).filter(function (p) { return p.sources.length; });
    }

    function entry(e) {
        if (!isObject(e) || !isText(e.token, 64) || !TOKEN.test(e.token)) return null;
        if (!isText(e.subject, 40) || !e.subject || ['concept', 'argument', 'formula', 'fact'].indexOf(e.type) < 0) return null;
        if (!isText(e.material, 20000) || !isDate(e.exam_date) || !isDate(e.created)) return null;
        var reviews = plan(e.plan);
        if (!reviews) return null;
        var out = {
            token: e.token, subject: e.subject, type: e.type, material: e.material, exam_date: e.exam_date, created: e.created,
            plan: reviews, memory: memory(e.memory), sessions: isCount(e.sessions) ? e.sessions : 0,
            mode: ['ai', 'kiwi', 'rule'].indexOf(e.mode) >= 0 ? e.mode : 'rule'
        };
        if (isText(e.unit, 40) && e.unit) out.unit = e.unit;
        if (isText(e.group, 64) && TOKEN.test(e.group)) out.group = e.group;
        var made = generated(e.generated);
        if (made) out.generated = made;
        if (isCount(e.rejected)) out.rejected = e.rejected;
        if (isCount(e.reruns)) out.reruns = e.reruns;
        if (isText(e.note, 200)) out.note = e.note;
        if (isText(e.rejectedWhy, 500)) out.rejectedWhy = e.rejectedWhy;
        if (isText(e.model, 120)) out.model = e.model;
        if (isCount(e.ms) || (typeof e.ms === 'number' && e.ms >= 0 && e.ms < 1e8)) out.ms = e.ms;
        return out;
    }

    // 결과: { entries: [쓸 수 있는 것], skipped: 버린 수 }. 파일 자체가 아니면 오류를 던진다.
    function parse(text) {
        if (typeof text !== 'string' || text.length > MAX_FILE) throw new Error('too_big');
        var data;
        try { data = JSON.parse(text); } catch (e) { throw new Error('not_backup'); }
        if (!isObject(data) || data.app !== 'recourse' || data.version !== 1 || !Array.isArray(data.entries)) throw new Error('not_backup');
        var list = data.entries.slice(0, MAX_ENTRIES).map(entry);
        var good = list.filter(Boolean);
        return { entries: good, skipped: data.entries.length - good.length };
    }

    globalThis.Backup = { make: make, parse: parse, MAX_FILE: MAX_FILE };
})();

/*
 리코스 읽을거리·빈칸 퀴즈.
 entry.generated(AI 생성 후 서버에서 원문 검증을 통과한 결과)가 있으면 그것을 쓰고,
 없으면 아래의 규칙 방식(문장 자르기, 낱말 하나 가리기)으로 만든다.
*/
(function () {
    var TYPE_NAME = { concept: '개념·정의', argument: '논증·서술', formula: '공식·문제풀이', fact: '사실·암기' };

    function clean(s) {
        return s.replace(/^[\s\-•·*]+/, '').replace(/^\d{1,2}[.)]\s+/, '').replace(/\s+/g, ' ').trim();
    }

    // 문장 나누기: 줄바꿈, 마침표·물음표·느낌표 뒤 공백
    function sentences(text) {
        // 오래된 iOS에서도 동작하도록 lookbehind 정규식을 쓰지 않음
        var parts = String(text || '').replace(/([.!?。])\s+/g, '$1\n').split(/\n+/);
        var out = [];
        parts.forEach(function (p) {
            var c = clean(p);
            if (c.length >= 8) out.push(c);
        });
        return out;
    }

    // 헤드라인: 40자 안쪽, 쉼표에서 자르거나 말줄임
    function toHeadline(sentence) {
        var s = sentence.replace(/[.。]+$/, '');
        if (s.length <= 56) return s;
        var cut = s.slice(0, 56);
        var comma = Math.max(cut.lastIndexOf(','), cut.lastIndexOf('，'));
        if (comma >= 14) return cut.slice(0, comma);
        var space = cut.lastIndexOf(' ');
        return (space >= 14 ? cut.slice(0, space) : cut) + '…';
    }

    // 자료 길이(글자)별 읽을거리와 문제의 최대 개수. 서버(verify.py)와 같다
    // 자료 하나는 단원 하나이고, 문제는 최대 20개로 자료 전체에서 고른다
    var SIZES = [[4000, 8, 20], [8000, 10, 20], [Infinity, 12, 20]];
    function limits(list) {
        var length = list.reduce(function (sum, s) { return sum + s.length; }, 0);
        var row = SIZES.filter(function (r) { return length <= r[0]; })[0];
        return { headlines: row[1], quiz: row[2] };
    }

    /*
     긴 자료에서 앞부분만 고르지 않게, count 구간으로 나누고 구간마다 핵심 문장 하나를 고른다.
     핵심의 기준은 자료 전체에서 되풀이되는 낱말을 많이 담은 정도다. 원래 순서대로 돌려준다.
    */
    function spreadPick(list, count) {
        if (list.length <= count) return list.slice();
        var words = list.map(function (s) {
            var found = Object.create(null);
            s.split(/\s+/).forEach(function (tok) {
                var w = stemOf(tok);
                if (w.length >= 2 && STOP.indexOf(w) < 0) found[w] = true;
            });
            return Object.keys(found);
        });
        var seen = Object.create(null);
        words.forEach(function (ws) { ws.forEach(function (w) { seen[w] = (seen[w] || 0) + 1; }); });
        function score(i) {
            var repeated = words[i].reduce(function (sum, w) { return sum + seen[w] - 1; }, 0);
            return (repeated + words[i].length * 0.5) / Math.sqrt(words[i].length + 1);
        }
        var picked = [];
        for (var part = 0; part < count; part++) {
            var from = Math.floor(part * list.length / count), to = Math.floor((part + 1) * list.length / count);
            var best = from;
            for (var i = from + 1; i < to; i++) if (score(i) > score(best)) best = i;
            picked.push(list[best]);
        }
        return picked;
    }

    function build(entry) {
        var g = entry.generated;
        if (g && g.headlines && g.headlines.length) return g.headlines;
        // 복습 정리가 있으면 한 줄 읽을거리를 따로 만들지 않는다
        if (notes(entry).length) return [];
        // 슬라이드는 쪽마다 제목과 항목을 정리해 보여 준다
        if (slidesOf(entry.material)) return window.Slides.readings(entry.material).slice(0, 60);
        var list = sentences(entry.material);
        if (!list.length) list = [clean(entry.material || entry.subject || '')];
        var body = list.filter(function (s) { return !isHeading(s); });
        return spreadPick(body.length ? body : list, limits(list).headlines).map(function (s, i) {
            return { id: i, headline: toHeadline(s), full: s };
        });
    }

    // 구조 문제를 하나라도 만들 수 있는 슬라이드 자료인가
    function slidesOf(material) {
        return Boolean(window.Slides && window.Slides.isSlides(material) && window.Slides.allCards(material).length);
    }

    // ---------- 빈칸 퀴즈 ----------
    // 규칙 방식: 문장에서 가장 "내용어"처럼 보이는 낱말 하나를 빈칸으로 바꾼다.
    var STOP = ['그리고', '하지만', '그러나', '때문에', '대한', '통해', '위해', '있는', '없는', '같은', '매우', '모든', '또한', '따라서', '이러한', '그래서'];
    var VERBISH = /(수록|지만|는데|면서|으며|하며|하고|해서|니까|는다|하는|되는|있는|없는|같은|다는|라는)$/;
    var ADVERBISH = /(하게|롭게|스럽게|되게|있게|없게|히|하여|해)$/;   // 정확하게, 특히, 이용해 같은 꾸밈말
    var PARTICLE = /(으로|에서|에게|까지|부터|은|는|이|가|을|를|의|에|로|와|과|도|만)$/;

    function stemOf(token) {
        var t = token.replace(/^[("'\[]+|[)"'\].,!?;:]+$/g, '');
        var m = t.replace(PARTICLE, '');
        return m.length >= 2 ? m : t;
    }

    function cloze(sentence) {
        var toks = sentence.split(/\s+/);
        var best = -1, bestScore = 0;
        toks.forEach(function (tok, i) {
            var core = tok.replace(/[.!?。]+$/, '');
            if (/(다|요|까|죠)$/.test(core) || VERBISH.test(core) || ADVERBISH.test(core)) return;   // 서술어·연결어·꾸밈말은 제외
            var w = stemOf(tok);
            if (w.length < 2 || STOP.indexOf(w) >= 0) return;
            // 조사가 붙어 있던 낱말은 명사일 가능성이 높아 먼저 고른다
            var hadParticle = core.length > w.length && PARTICLE.test(core);
            var score = w.length + (/\d/.test(w) ? 3 : 0) + (hadParticle ? 2 : 0);
            if (score > bestScore) { bestScore = score; best = i; }
        });
        if (best < 0) return null;
        var answer = stemOf(toks[best]);
        var out = toks.slice();
        out[best] = toks[best].replace(answer, '____');
        return { text: out.join(' '), answer: answer, sentence: sentence };
    }

    // 짧고 문장으로 끝나지 않는 줄은 소제목으로 보고 문제를 내지 않는다
    function isHeading(s) { return s.length < 14 && !/([.!?。]|다)$/.test(s); }

    // AI가 만든 복습 정리 [{ title, points: [{ text, sources, verbatim }] }]
    function notes(entry) {
        var g = entry.generated;
        return (g && g.notes) || [];
    }

    // PDF에서 불러온 글에는 [3쪽] 표시가 있다. 문장이 몇 쪽에 있었는지 찾는다. 알 수 없으면 0
    function pageOf(material, sentence) {
        var flat = String(material || '').replace(/[ \t]+/g, ' ');
        var at = sentence ? flat.indexOf(sentence) : -1;
        if (at < 0) return 0;
        var marks = flat.slice(0, at).match(/\[\d{1,4}쪽\]/g);
        return marks ? parseInt(marks[marks.length - 1].slice(1), 10) : 0;
    }

    // 빈칸 문제 다음에 서술형 문제를 낸다
    function quiz(entry) {
        var g = entry.generated;
        // 화면에서 token을 덧붙이므로 복사해서 돌려준다
        if (g && ((g.quiz && g.quiz.length) || (g.essays && g.essays.length))) {
            return (g.quiz || []).map(function (q) {
                var copy = { text: q.text, answer: q.answer, sentence: q.sentence };
                if (q.kind) { copy.kind = q.kind; copy.title = q.title; copy.page = q.page; }
                return copy;
            }).concat((g.essays || []).map(function (e) {
                return { kind: 'essay', type: e.type, text: e.question, answer: '', sentence: '', items: e.items };
            }));
        }
        if (slidesOf(entry.material)) return window.Slides.cards(entry.material);
        var all = sentences(entry.material);
        // 영어 줄글은 한국어 규칙(조사, 어미) 대신 영어 규칙을 쓴다
        if (window.Slides && window.Slides.isEnglish(entry.material)) return window.Slides.englishQuiz(all, limits(all).quiz);
        var out = [];
        spreadPick(all.filter(function (s) { return !isHeading(s); }), limits(all).quiz).forEach(function (s) {
            var c = cloze(s);
            if (c) out.push(c);
        });
        return out;
    }

    window.Headlines = { TYPE_NAME: TYPE_NAME, build: build, sentences: sentences, quiz: quiz, notes: notes, pageOf: pageOf };
})();

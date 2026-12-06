/*
 리코스 읽을거리·빈칸 퀴즈.
 entry.generated(AI 생성 후 서버에서 원문 검증을 통과한 결과)가 있으면 그것을 쓰고,
 없으면 아래의 규칙 방식(문장 자르기, 낱말 하나 가리기)으로 만든다.
*/
(function () {
    var TYPE_NAME = { concept: '개념·정의', argument: '논증·서술', formula: '공식·문제풀이', fact: '사실·암기' };

    function clean(s) {
        return s.replace(/^[\s\-*•·▪▫■□●○◦◆◇▶▷►✓✔※➢➔➤➜‒–—−]+/, '').replace(/^\d{1,2}[.)]\s+/, '').replace(/\s+/g, ' ').trim();
    }

    // 문제로 내지 않을 줄: 수식과 깨진 기호, 머리말·꼬리말(교수 이름, 학교, 학기, 이메일, 강의 번호 등). 서버(verify.py의 is_noise)와 같은 규칙이다
    var MATH = /[\u2200-\u22ff\u2a00-\u2aff\u27c0-\u27ef\u2980-\u29ff\u2070-\u209f\u0300-\u036f\ue000-\uf8ff]|\ud835[\udc00-\udfff]/;
    var STRONG_META = /@|https?:\/\/|www\.|©|all rights reserved|저작권|무단\s*전재/i;
    var FRAGMENT_META = new RegExp([
        '^\\s*(prof(essor)?|dr|mr|ms|mrs|instructor|lecturer|ta|teaching\\s+assistant|presenter|speaker|presented\\s+by|author|by)\\b[\\s.:,]',
        '^\\s*(교수|강사|조교|담당|발표자|작성자|지도\\s*교수)(\\s|:|：|님)',
        '\\b(department|school|college|faculty|institute)\\s+of\\b', '\\buniversity\\b', '\\bcollege\\b', '대학교', '학과', '대학원',
        '^\\s*(lecture|chapter|week|session|unit|slide|page|part)\\s*\\d+\\s*[:.]?\\s*$',
        '^\\s*(spring|fall|winter|summer)\\s*,?\\s*20\\d\\d', '20\\d\\d\\s*(학년도|년)?\\s*[12]\\s*학기',
        '\\bthank\\s+you\\b', '^\\s*questions?\\s*\\??\\s*$',
        '^\\s*(agenda|outline|references?|contents|table\\s+of\\s+contents|summary)\\s*$', '^\\s*(목차|참고\\s*문헌|질문|감사합니다)\\s*$'
    ].join('|'), 'i');
    var SLIDE_WORD = /^\s*(questions?\s*\??|thank\s+you\s*[!.]?|agenda|outline|references?|contents|summary|목차|참고\s*문헌|질문|감사합니다)\s*$/i;
    var COURSE_CODE = /\b[A-Z]{2,5}[\s-]?\d{3,4}\b/;

    // 슬라이드 아래의 참고문헌 줄: "70 [1] Wettig et al., ... ICML 2024", "[1] Shazeer et al., ... arXiv:17.01". 서버 verify.py의 _REFERENCE와 같은 규칙이다
    var REFERENCE = /(?:^|\s)\d{1,3}\s+\[\d{1,2}\]\s+[A-Z][\w.'-]+(?:\s+et\s+al\.?|,|\s+and\s)|\[\d{1,2}\]\s+[A-Z][\w.'-]+\s+et\s+al\b|^\s*\[\d{1,2}\]\s+[A-Z][\w.'-]+,|\barXiv\s*:?\s*\d{2}\.\d{2}/;

    function isMetadata(line) {
        var s = String(line).trim();
        if (STRONG_META.test(s) || SLIDE_WORD.test(s) || REFERENCE.test(s)) return true;
        if (s.length > 60 || /[.!?。]$|다$|요$/.test(s)) return false;
        return FRAGMENT_META.test(s) || COURSE_CODE.test(s);
    }

    function looksLikeFormula(line) {
        var s = String(line).trim();
        if (MATH.test(s)) return true;
        var compact = s.replace(/\s/g, '');
        if (compact.length < 3) return false;
        var words = (s.match(/[가-힣]{2,}|[A-Za-z]{3,}/g) || []).length;
        var hangul = (s.match(/[가-힣]/g) || []).length;
        var symbols = (s.match(/[=+*\/^_<>|\\~∑]/g) || []).length;
        if (s.indexOf('=') >= 0 && s.length <= 90 && hangul <= 6 && words <= 4) return true;
        var tokens = s.split(/\s+/);
        if (tokens.length >= 4 && tokens.filter(function (t) { return t.length === 1; }).length / tokens.length >= 0.6) return true;
        if (words === 0 && compact.length >= 6) return true;
        return symbols / compact.length >= 0.2 && words <= 3;
    }

    function isNoise(line) { return isMetadata(line) || looksLikeFormula(line); }

    // 문장 나누기: 줄바꿈, 마침표·물음표·느낌표 뒤 공백. 수식과 머리말·꼬리말 줄은 뺀다
    // 문제로 낼 수 없는 문장 조각 (서버 verify.py의 is_broken과 같은 규칙): 수식 줄이 빠지면서 문장이 쪼개지거나 절반만 남는다
    var TERMINATED = /[.!?。]["'”’)\]]*$|(?:다|요)$/;
    var CONT_START = /^(?:for|and|or|where|which|whose|with|but|of|to|by|as|than|such|because)\b/;
    var DANGLING_END = /\b(?:and|or|the|of|to|a|an|with|for|by|in|that|which|is|are|as|than)$/i;
    var LEADS_TO_FORMULA = /다음과 같|아래와 같|다음\s*(?:의\s*)?식|as follows|the following|given by|defined as/i;
    // 정의 없이 쓰인 수식 기호(wi's, pi's, w_i, x₂): 앞뒤 식이나 그림을 봐야 뜻이 통해서 혼자 읽히는 문제가 되지 못한다
    var LOOSE_SYMBOL = /\b[A-Za-z]i[\u2019']s\b|\b[A-Za-z]_\{?[A-Za-z0-9]|[A-Za-z][\u2080-\u209c]/;
    function hasLooseSymbol(text) { return LOOSE_SYMBOL.test(String(text)); }
    // 글꼴이 없어 깨진 글자(□, �)를 지운다 (서버 verify.py의 _strip_broken)
    function stripBroken(text) { return text.replace(/�+/g, '').replace(/(\S)\s+□+(?=\s|$)/g, '$1'); }
    function plain(text) { return text.toLowerCase().replace(/[^0-9a-z가-힣]/g, ''); }
    // 앞에서 읽은 줄들을 다시 쓴 문장인가: "Idea: (위의 제목과 같은 말)" (서버 verify.py의 is_restated)
    function isRestated(part, previous) {
        var body = plain(part.replace(/^[^:：]{1,24}[:：]\s*/, ''));
        return body.length >= 12 && previous.slice(-6).map(plain).join('').indexOf(body) >= 0;
    }
    function isBroken(part, afterFormula, beforeFormula) {
        var english = /^[A-Za-z]/.test(part);
        var terminated = TERMINATED.test(part);
        if (english && part.charAt(0) !== part.charAt(0).toUpperCase() && (afterFormula || CONT_START.test(part))) return true;
        if (english && !terminated && DANGLING_END.test(part)) return true;
        if (beforeFormula && LEADS_TO_FORMULA.test(part)) return true;
        return beforeFormula && !terminated && (part.split(/\s+/).length >= 5 || (part.match(/[가-힣]/g) || []).length >= 12);
    }

    function sentences(text) {
        var out = [];
        var lines = String(text || '').split('\n').filter(function (l) { return l.trim() && !/^\[\d{1,4}쪽\]$/.test(l.trim()); });
        lines.forEach(function (line, k) {
            if (isNoise(line)) return;
            var after = k > 0 && isNoise(lines[k - 1]);
            // 다음 줄이 식이거나 앞 문장에 이어지는 말(for, and, where…)로 시작하면 이 줄은 뒤가 잘린 문장이다
            var before = k + 1 < lines.length && (isNoise(lines[k + 1]) || CONT_START.test(clean(lines[k + 1])));
            // 오래된 iOS에서도 동작하도록 lookbehind 정규식을 쓰지 않음
            var parts = line.replace(/([.!?。])\s+/g, '$1\n').split(/\n+/);
            parts.forEach(function (p, n) {
                var c = stripBroken(clean(p)).trim();
                if (c.length >= 8 && !isNoise(c) && !isBroken(c, after && n === 0, before && n === parts.length - 1) && !isRestated(c, out)) out.push(c);
            });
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

    // AI 없이 규칙으로 만든 자료는 품질이 낮아 쓰지 않는다 (앱은 Headlines.rules = false로 끈다. 테스트는 규칙을 그대로 검사한다)
    function noRules(entry) { return window.Headlines && window.Headlines.rules === false && entry.mode !== 'ai'; }

    function build(entry) {
        if (noRules(entry)) return [];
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
        if (noRules(entry)) return [];
        var g = entry.generated;
        return (g && g.notes) || [];
    }

    // AI 보충: 원문에 없는 이유와 원리를 풀어 쓴 설명 [{ title, text, sources }]. 원문 밖 지식이라 화면에서 따로 표시한다
    function explains(entry) {
        if (noRules(entry)) return [];
        var g = entry.generated;
        return (g && g.explains) || [];
    }

    // PDF에서 불러온 글에는 [3쪽] 표시가 있다. 문장이 몇 쪽에 있었는지 찾는다. 알 수 없으면 0
    function pageOf(material, sentence) {
        var flat = String(material || '').replace(/[ \t]+/g, ' ');
        var at = sentence ? flat.indexOf(sentence) : -1;
        if (at < 0) return 0;
        var marks = flat.slice(0, at).match(/\[\d{1,4}쪽\]/g);
        return marks ? parseInt(marks[marks.length - 1].slice(1), 10) : 0;
    }

    // 빈칸 문제, O/X 문제, 서술형 문제 순서로 낸다
    // 사용자가 "이 문제 빼기"로 뺀 문제는 나오지 않는다. 문제를 구분하는 키는 course.js의 questionKey와 같다
    function questionKey(q) {
        if (q.kind === 'essay') return 'essay|' + String(q.text).slice(0, 150);
        if (q.kind === 'judge') return 'judge|' + String(q.text).slice(0, 150);
        if (q.kind === 'calc') return 'calc|' + String(q.text).slice(0, 150);
        return q.answer + '|' + String(q.sentence).slice(0, 80);
    }
    function quiz(entry) {
        var list = allQuiz(entry);
        var gone = entry && entry.dismissed;
        if (!gone || !gone.length) return list;
        var set = Object.create(null);
        gone.forEach(function (d) { set[d.k] = true; });
        return list.filter(function (q) { return !set[questionKey(q)]; });
    }

    function allQuiz(entry) {
        if (noRules(entry)) return [];
        var g = entry.generated;
        // 화면에서 token을 덧붙이므로 복사해서 돌려준다
        if (g && ((g.quiz && g.quiz.length) || (g.essays && g.essays.length) || (g.judges && g.judges.length) || (g.maths && g.maths.length))) {
            return (g.quiz || []).map(function (q) {
                var copy = { text: q.text, answer: q.answer, sentence: q.sentence };
                if (q.kind) { copy.kind = q.kind; copy.title = q.title; copy.page = q.page; }
                return copy;
            }).concat((g.judges || []).map(function (j) {
                return { kind: 'judge', text: j.text, truth: j.truth, answer: j.truth ? 'O' : 'X', sentence: j.sentence };
            })).concat((g.maths || []).map(function (m) {
                // 계산 문제: 문장 근거가 없고 수식과 계산식이 근거다
                return { kind: 'calc', text: m.question, formula: m.formula, expr: m.expr, value: m.value, unit: m.unit || '', answer: m.answer, steps: m.steps || [], basis: m.basis || [], sentence: '' };
            })).concat((g.essays || []).map(function (e) {
                return { kind: 'essay', type: e.type, text: e.question, answer: '', sentence: '', items: e.items, model: e.answer || null, supplement: !!e.supplement };
            }));
        }
        if (slidesOf(entry.material)) return window.Slides.cards(entry.material);
        var all = sentences(entry.material);
        // 영어 줄글은 한국어 규칙(조사, 어미) 대신 영어 규칙을 쓴다
        if (window.Slides && window.Slides.isEnglish(entry.material)) return window.Slides.englishQuiz(all, limits(all).quiz);
        var out = [];
        spreadPick(all.filter(function (s) { return !isHeading(s) && !hasLooseSymbol(s); }), limits(all).quiz).forEach(function (s) {
            var c = cloze(s);
            if (c) out.push(c);
        });
        return out;
    }

    window.Headlines = { rules: true, TYPE_NAME: TYPE_NAME, build: build, sentences: sentences, quiz: quiz, notes: notes, explains: explains, pageOf: pageOf, isNoise: isNoise, isFormula: looksLikeFormula, hasLooseSymbol: hasLooseSymbol };
})();

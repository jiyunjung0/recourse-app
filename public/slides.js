/*
 강의 슬라이드(제목 + 글머리)와 영어 자료에서 AI 없이 문제를 만든다.
 슬라이드는 완성된 문장이 아니어서 문장의 낱말을 가리는 방식이 맞지 않는다. 대신 구조를 쓴다.
   뜻 → 용어   : "용어: 뜻" 항목
   설명 → 개념 : 개념 이름이 제목인 쪽
   목록 떠올리기: 제목 아래 짧은 항목들
 정답과 설명은 모두 자료에 있는 글을 그대로 쓴다.
*/
(function () {
    var MARK = /^\[(\d{1,4})쪽\]$/;      // PDF에서 불러온 글의 쪽 구분 (pdf-import.js)
    var BULLET = /^(?:[•·▪▫■□●○◦◆◇▶▷►✓✔※➢➔➤➜‒]|[-–—−*](?=\s)|\d{1,2}[.)](?=\s)|[①-⑳])\s*/;
    // 참고문헌 줄: "70 [1] Wettig et al., QuRating: ... ICML 2024", "Evaluation 82 [1] Grattafiori et al., ..."
    var REFERENCE = /(?:^|\s)\d{1,3}\s+\[\d{1,2}\]\s+[A-Z][\w.'-]+(?:\s+et\s+al\.?|,|\s+and\s)|\[\d{1,2}\]\s+[A-Z][\w.'-]+\s+et\s+al\b|^\s*\[\d{1,2}\]\s+[A-Z][\w.'-]+,|\barXiv\s*:?\s*\d{2}\.\d{2}/;
    var SOURCE_LINE = /^(?:source\b|figure\s*\d|table\s*\d|출처|자료\s*[:：])|https?:\/\/|\bwww\.\s*[a-z]/i;
    var PAGE_NUMBER = /^[-–—\s]*(?:p\.?\s*)?\d{1,4}(?:\s*[\/|]\s*\d{1,4})?[-–—\s]*$/i;
    var DEFINITION = /^([A-Za-z가-힣][A-Za-z가-힣0-9()\-\/’' ]{0,48}?)\s*(?:[:：]|\s[-–—]\s)\s*(.{8,})$/;
    // 정의처럼 생겼지만 용어가 아닌 머리말
    // "Idea: ...", "Goal: ..."처럼 슬라이드에서 내용을 이끄는 말은 용어가 아니다 (정답으로 내면 "Idea"가 정답인 문제가 된다)
    var NOT_TERM = new RegExp('^(?:e\\.?\\s?g\\.?|i\\.?\\s?e\\.?|for example|for instance|examples?|sources?|figure|notes?|benefits?|advantages?|disadvantages?|since|so|but|and|' +
        '(?:key |main |core |basic |big |one |our |the )?ideas?|motivations?|goals?|aims?|objectives?|purposes?|intuitions?|insights?|observations?|remarks?|hints?|tips?|' +
        'problems?|issues?|challenges?|solutions?|approach(?:es)?|methods?|results?|findings?|conclusions?|limitations?|drawbacks?|pros|cons|' +
        'summary|overview|background|definitions?|description|details?|steps?|answers?|questions?|reasons?|why|how|what|when|key points?|takeaways?|' +
        '예|예시|예를 들어|참고|출처|장점|단점|주의|아이디어|핵심 아이디어|동기|목표|목적|직관|관찰|문제|문제점|해결|해결책|방법|결과|결론|한계|요약|개요|배경|정의|설명|이유|질문|답|핵심|특징|내용)$', 'i');
    var ENDS_LIKE_SENTENCE = /(?:\b(?:is|are|was|were|be|include|includes|means)|다)$/i;
    // 시험 개념이 아니라 진행용인 제목
    var SKIP_TITLE = /\?$|^(?:why|how|what|which|when|where|who)\b|^(?:summary|contents|outline|agenda|references?|overview|q\s*&\s*a|thank|목차|정리|요약|참고\s*문헌|학습\s*목표|감사)/i;

    // 어느 개념의 이름이 아니라 진행용·반복용인 제목 (정답으로 내면 "Activity"가 정답인 문제가 된다)
    var GENERIC_TITLE = /^(?:activity|activities|exercise|exercises|discussion|pros and cons|advantages and disadvantages|research and design considerations|design implications|key points?|case study|examples?|dilemma|questions?|quiz|assignment|homework|demo|video)$/i;

    var MAX_CARDS = 20;

    function isEnglish(text) {
        var latin = (String(text).match(/[A-Za-z]/g) || []).length;
        var hangul = (String(text).match(/[가-힣]/g) || []).length;
        return latin >= 20 && latin > hangul * 3;
    }

    function linesOf(text) {
        return String(text || '').split('\n').map(function (l) { return l.replace(/\s+/g, ' ').trim(); });
    }

    // 글머리 항목이 많은 자료인가
    function isSlides(text) {
        var lines = linesOf(text).filter(function (l) { return l && !MARK.test(l) && !SOURCE_LINE.test(l); });
        var bullets = lines.filter(function (l) { return BULLET.test(l); }).length;
        return bullets >= 5 && bullets >= lines.length * 0.3;
    }

    // 쪽(없으면 빈 줄, 그것도 없으면 제목처럼 보이는 줄)을 기준으로 슬라이드를 나눈다
    function blocksOf(text) {
        var lines = linesOf(text);
        var marked = lines.some(function (l) { return MARK.test(l); });
        var blocks = [], current = null;
        function open(page) { current = { page: page, lines: [] }; blocks.push(current); }
        lines.forEach(function (line, i) {
            var mark = line.match(MARK);
            if (mark) return open(Number(mark[1]));
            if (!line) { if (!marked) current = null; return; }
            var next = lines[i + 1] || '';
            var looksTitle = !marked && !BULLET.test(line) && BULLET.test(next) && line.length <= 60 && !/[.。]$/.test(line);
            if (!current || (looksTitle && current.lines.some(function (l) { return BULLET.test(l); }))) open(null);
            current.lines.push(line);
        });
        return blocks;
    }

    // 결과: [{ page, title, items }]. 같은 제목이 이어지면 하나로 합친다
    function parse(text) {
        var slides = [];
        blocksOf(text).forEach(function (block) {
            var lines = block.lines.filter(function (l, i) {
                // 쪽 번호는 쪽의 끝(마지막 두 줄)에 있는 숫자만 지운다. 본문 속의 숫자 줄은 둔다
                if (PAGE_NUMBER.test(l) && i >= block.lines.length - 2) return false;
                // 슬라이드 번호가 제목 바로 아래처럼 쪽 가운데에 읽히기도 한다. 쪽 번호와 같은 숫자 줄은 항목이 아니다
                if (block.page && /^\d{1,4}$/.test(l) && Number(l) === block.page) return false;
                return !SOURCE_LINE.test(l) && !REFERENCE.test(l);
            });
            if (!lines.length) return;
            var title = !BULLET.test(lines[0]) && lines[0].length <= 90 ? lines[0] : '';
            var items = [];
            lines.slice(title ? 1 : 0).forEach(function (l) {
                if (BULLET.test(l)) items.push(l.replace(BULLET, ''));
                // 줄이 넘어간 항목. 영어는 소문자로 이어질 때만 같은 항목으로 본다 (대문자로 시작하는 글머리 없는 줄은 바닥글이나 그림 속 글자다)
                else if (items.length) { if (/^[a-z0-9(,;]|^[가-힣]/.test(l)) items[items.length - 1] += ' ' + l; }
                else items.push(l);
            });
            items = items.filter(Boolean);
            var last = slides[slides.length - 1];
            if (last && title && last.title.toLowerCase() === title.toLowerCase()) {
                items.forEach(function (item) { if (last.items.indexOf(item) < 0) last.items.push(item); });
            } else slides.push({ page: block.page, title: title, items: items });
        });
        return slides;
    }

    function bodyOf(slide) {
        var items = slide.items.join(' · ');
        return slide.title ? slide.title + (items ? ' — ' + items : '') : items;
    }

    function escapeRegex(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }

    // 설명 안에 정답이 그대로 보이면 가린다. 영어는 어미가 바뀐 형태(access-ible, access-ibility)도 가린다
    function mask(prompt, answer) {
        var out = prompt.replace(new RegExp(escapeRegex(answer), 'gi'), '○○');
        answer.split(/[\s\-\/()]+/).forEach(function (word) {
            if (/^[A-Za-z]{5,}$/.test(word)) {
                var stem = word.slice(0, word.length >= 8 ? Math.ceil(word.length * 0.6) : word.length - 1);
                out = out.replace(new RegExp('\\b' + stem + '[A-Za-z]*', 'gi'), '○○');
            } else if (/^[가-힣]{2,}$/.test(word)) out = out.split(word).join('○○');
        });
        return out;
    }

    // 품사 판별기가 있을 때만: 첫 낱말이 동사인 여러 낱말 구는 용어가 아니다
    function startsWithVerb(phrase) {
        if (!tagger || phrase.split(/\s+/).length < 2) return false;
        try {
            // "Provides", "Allows"처럼 -s로 끝나는 동사만 본다. "Drop down", "Pop-up"은 동사처럼 읽혀도 용어다
            if (!/^[A-Za-z]+[^s]s$/i.test(phrase.split(/\s+/)[0])) return false;
            var first = tagger(phrase).terms().first();
            return first.has('#Verb') && !first.has('#Noun') && !first.has('#Adjective');
        } catch (e) { return false; }
    }

    // 뜻으로 읽히는 글인가: 숫자·규격만 늘어놓은 값("37B active param. (total: 671B)")이나 뒤가 잘린 글은 뜻이 아니다
    function describes(meaning) {
        var compact = meaning.replace(/\s/g, '');
        var letters = (compact.match(/[A-Za-z가-힣]/g) || []).length;
        var words = meaning.match(/[A-Za-z]{3,}|[가-힣]{2,}/g) || [];
        if (meaning.length < 20 || words.length < 3 || letters / compact.length < 0.7) return false;
        // 뒤를 "…"로 줄인 예시 나열이거나, 짧은 낱말을 쉼표로 늘어놓기만 한 것은 뜻이 아니다 ("URL, document, line-level, …")
        if (/…|\.\.\./.test(meaning)) return false;
        var chunks = meaning.split(/\s*,\s*/);
        if (chunks.length >= 3 && chunks.every(function (c) { return c.split(/\s+/).length <= 2; })) return false;
        return !/(?:[,;:]|\b(?:but|and|or|the|of|to|with|as|than|that|which))\s*$/i.test(meaning.trim());
    }

    function termOf(item) {
        var m = item.match(DEFINITION);
        if (!m) return null;
        var term = m[1].trim(), meaning = m[2].trim();
        if (!describes(meaning)) return null;
        if (NOT_TERM.test(term) || ENDS_LIKE_SENTENCE.test(term) || term.split(/\s+/).length > 6) return null;
        if (startsWithVerb(term)) return null;       // "Provides different viewpoints: ..." 는 용어가 아니라 서술이다
        if (/^["“'‘]/.test(meaning) || /\?$/.test(meaning)) return null;   // 인용구와 질문은 뜻이 아니다
        return { term: term, meaning: meaning };
    }

    // 제목에서 개념 이름만 남긴다: "Affordances: to give a clue" -> "Affordances", "Definitions (2)" -> "Definitions"
    function conceptName(title) {
        return title.split(/[:：]/)[0].replace(/\s*\(\d+\)\s*$/, '').replace(/^the\s+/i, '').trim();
    }

    // 슬라이드에서 만들 수 있는 문제 전부 (자료 순서)
    function allCards(text) {
        var cards = [];
        var slidesAll = parse(text);
        // 같은 제목이 자료 안에서 되풀이되면(각 장의 "Research and design considerations" 등) 정답이 하나로 정해지지 않는다
        var titleCount = {};
        slidesAll.forEach(function (sl) { if (sl.title) { var k = conceptName(sl.title).toLowerCase(); titleCount[k] = (titleCount[k] || 0) + 1; } });
        // 같은 용어가 자료에서 되풀이되면("Use case", "Key idea") 이름표일 뿐이라 정답이 하나로 정해지지 않는다
        var termCount = {};
        slidesAll.forEach(function (sl) { sl.items.forEach(function (item) { var f = termOf(item); if (f) { var k = f.term.toLowerCase(); termCount[k] = (termCount[k] || 0) + 1; } }); });
        slidesAll.forEach(function (slide, order) {
            var sentence = bodyOf(slide);
            function add(kind, prompt, answer) {
                cards.push({ kind: kind, text: prompt, answer: answer, sentence: sentence, title: slide.title, page: slide.page, order: order });
            }
            var defined = 0;
            slide.items.forEach(function (item) {
                var found = termOf(item);
                // 되풀이되는 이름표는 문제로 내지 않되, 이 쪽을 개념 문제로 돌리지도 않는다
                if (found && termCount[found.term.toLowerCase()] > 1) defined++;
                else if (found) { add('term', mask(found.meaning, found.term), found.term); defined++; }
            });
            if (defined || !slide.title || SKIP_TITLE.test(slide.title)) return;
            var key = conceptName(slide.title).toLowerCase();
            if (GENERIC_TITLE.test(key) || titleCount[key] > 1) return;
            var items = slide.items.filter(function (i) { return !/\?$/.test(i); });
            var short = items.filter(function (i) { return i.length <= 60; });
            if (short.length >= 3 && short.length >= items.length * 0.7) {
                add('list', slide.title, short.join('\n'));
                return;
            }
            var name = conceptName(slide.title);
            if (name && name.split(/\s+/).length <= 4 && !SKIP_TITLE.test(name) && items.length >= 2 && items[0].length >= 30 && describes(items[0])) {
                add('concept', mask(items.slice(0, 2).join(' · '), name), name);
            }
        });
        return cards;
    }

    // 많으면 뜻→용어, 설명→개념, 목록 순으로 고르고, 보여 줄 때는 자료 순서로 둔다
    function cards(text, limit) {
        var rank = { term: 0, concept: 1, list: 2 };
        return allCards(text)
            .map(function (c, i) { return { c: c, i: i }; })
            .sort(function (a, b) { return rank[a.c.kind] - rank[b.c.kind] || a.i - b.i; })
            .slice(0, limit || MAX_CARDS)
            .sort(function (a, b) { return a.i - b.i; })
            .map(function (x) { var c = Object.assign({}, x.c); delete c.order; return c; });
    }

    // 정리해서 보여 줄 읽을거리: 슬라이드마다 제목과 항목
    function readings(text) {
        return parse(text).filter(function (s) { return s.items.length; }).map(function (s, i) {
            return { id: i, headline: s.title || s.items[0], full: bodyOf(s) };
        });
    }

    // ---------- 영어 줄글: 빈칸 ----------
    var ENGLISH_STOP = ('about above after again against also always among another because been before being below between both cannot could ' +
        'does doing down during each either enough even every first from further have having here however into itself just like ' +
        'made make makes many might more most much must need needs never only other others over same second several should since some ' +
        'something such than that their theirs them themselves then there these they thing things this those through thus under until ' +
        'upon used uses using very want well were what when where whether which while will with within without would your yours ' +
        'example following different important called known given based often usually people way ways').split(' ');
    var STOP_SET = {};
    ENGLISH_STOP.forEach(function (w) { STOP_SET[w] = true; });

    /*
     영어 품사 판별(오픈소스 compromise, MIT, public/vendor). 있으면 정답을 명사로만 고른다.
     없으면 낱말 끝(-ing, -ed, -ly)으로 동사·꾸밈말을 거르는 예전 방식을 쓴다.
    */
    var tagger = null;
    function useTagger(nlp) { tagger = typeof nlp === 'function' ? nlp : null; }
    function hasTagger() { return !!tagger; }

    // 문장에서 명사로 쓰인 낱말(소문자). 같은 낱말이 동사로도 판별되면 뺀다
    function nounsOf(sentence) {
        if (!tagger) return null;
        var found = {};
        try {
            var doc = tagger(sentence);
            doc.match('#Verb').terms().out('array').forEach(function (w) { found[w.toLowerCase().replace(/[^a-z\-]/g, '')] = 'verb'; });
            doc.match('#Noun').terms().out('array').forEach(function (w) {
                var k = w.toLowerCase().replace(/[^a-z\-]/g, '');
                if (found[k] !== 'verb') found[k] = 'noun';
            });
        } catch (e) { return null; }
        return found;
    }

    function englishQuiz(sentences, limit) {
        var seen = {};
        function wordsOf(s) { return s.match(/[A-Za-z][A-Za-z\-]{3,}/g) || []; }
        sentences.forEach(function (s) { wordsOf(s).forEach(function (w) { var k = w.toLowerCase(); seen[k] = (seen[k] || 0) + 1; }); });
        var loose = function (s) { return !!(window.Headlines && window.Headlines.hasLooseSymbol && window.Headlines.hasLooseSymbol(s)); };
        var usable = sentences.filter(function (s) { return s.split(/\s+/).length >= 6 && !SOURCE_LINE.test(s) && !/\?$/.test(s) && !loose(s); });
        var count = Math.min(limit || MAX_CARDS, usable.length);
        var out = [];
        for (var part = 0; part < usable.length && out.length < count; part++) {
            var sentence = usable[usable.length > count ? Math.floor(part * usable.length / count) : part];
            if (!sentence) break;
            var best = '', bestScore = 0;
            var nouns = nounsOf(sentence);
            wordsOf(sentence).forEach(function (word, i) {
                var key = word.toLowerCase();
                if (STOP_SET[key]) return;
                if (nouns ? nouns[key] !== 'noun' : /(?:ing|ed|ly)$/.test(key)) return;
                if (sentence.split(word).length !== 2) return;        // 두 번 나오면 정답이 보인다
                var score = word.length + Math.min(seen[key] - 1, 4) * 2 + (i > 0 && /^[A-Z]/.test(word) ? 3 : 0);
                if (score > bestScore) { bestScore = score; best = word; }
            });
            if (best && !out.some(function (q) { return q.sentence === sentence; })) {
                out.push({ text: sentence.replace(best, '____'), answer: best, sentence: sentence });
            }
            if (usable.length > count && out.length + 1 > count) break;
        }
        return out;
    }

    globalThis.Slides = {
        isEnglish: isEnglish, isSlides: isSlides, parse: parse, allCards: allCards, cards: cards,
        readings: readings, englishQuiz: englishQuiz, useTagger: useTagger, hasTagger: hasTagger, MARK: MARK, MAX_CARDS: MAX_CARDS
    };
})();

/*
 PDF에서 글자를 뽑는다 (오픈소스 pdf.js). 파일은 이 기기 안에서 읽으며 파일 자체는 어디에도 보내지 않는다.
 글자가 들어 있는 PDF만 읽을 수 있다. 스캔본·사진(글자 인식)은 지원하지 않는다.
 PDF는 화면의 줄 단위로 저장되어 있어, 줄을 다시 문장으로 잇는 단계가 필요하다.
*/
(function () {
    var BASE = 'https://cdn.jsdelivr.net/npm/pdfjs-dist@4.10.38/';
    var MAX_FILE = 100 * 1024 * 1024;    // 그림이 많은 강의 PPT를 PDF로 만든 파일
    var MAX_PAGES = 300;

    var BULLET = /^([•·▪▫■□●○◦◆◇▶▷►✓✔※➢➔➤➜‒]|[-–—−*]\s|\d{1,2}[.)]\s|[①-⑳]|\(\d{1,2}\)\s|[가-하][.)]\s)/;
    var SENTENCE_END = /[.!?。]["'”’)\]]*$/;
    var PAGE_NUMBER = /^[-–—\s]*(p\.?\s*)?\d{1,4}(\s*[\/|]\s*\d{1,4})?[-–—\s]*$/i;

    // 글꼴이 없어 깨진 글자(□, �)는 뜻이 없다. 줄 앞의 □는 글머리 기호일 수 있어 남긴다
    function stripBroken(text) {
        return String(text).replace(/�+/g, '').replace(/(\S)\s*□+\s*$/, '$1').replace(/(\S)\s+□+(?=\s)/g, '$1');
    }

    // pdf.js의 글자 조각들을 화면의 줄로 묶는다.
    // 같은 높이에 있어도 사이가 글자 크기의 3배 넘게 벌어졌으면 다른 덩어리(그림 속 글자, 바닥글, 쪽 번호)라서 다른 줄로 나눈다
    function toLines(items) {
        var lines = [];
        var cur = null;
        items.forEach(function (it) {
            if (typeof it.str !== 'string' || !it.str) return;
            var x = it.transform[4], y = it.transform[5];
            var size = Math.abs(it.transform[3]) || it.height || 10;
            if (!it.str.trim()) { if (cur) cur.space = true; return; }
            if (!cur || Math.abs(y - cur.y) > Math.max(size, cur.size) * 0.5 || x < cur.end - size * 2 || x - cur.end > Math.max(size, cur.size) * 3) {
                cur = { text: '', y: y, x: x, end: x, size: size, space: false };
                lines.push(cur);
            }
            var needSpace = cur.text && !/\s$/.test(cur.text) && !/^\s/.test(it.str) && (cur.space || x - cur.end > size * 0.2);
            cur.text += (needSpace ? ' ' : '') + it.str;
            cur.end = x + (it.width || 0);
            cur.size = Math.max(cur.size, size);
            cur.space = false;
        });
        lines.forEach(function (l) { l.text = stripBroken(l.text.replace(/\s+/g, ' ')).trim(); });
        return lines.filter(function (l) { return l.text && !/^[□\s]+$/.test(l.text); });
    }

    // 쪽 번호와, 여러 쪽에 되풀이되는 머리글·바닥글을 뺀다.
    // 쪽의 맨 위나 맨 아래 높이에 있는 줄만 머리글·바닥글 후보다 (바닥글이 본문 줄과 섞여 줄의 순서가 바뀌어도 높이로 알 수 있다).
    // 같은 글이 쪽의 중간에 되풀이되어도(그림 속 글자 등 바닥글이 아닌 자리) 쪽의 60% 넘게 나오면 되풀이 머리글로 본다
    function dropHeadersAndFooters(pages) {
        function key(t) { return t.replace(/\d+/g, '#'); }
        function edgeOf(lines) {
            var hi = -Infinity, lo = Infinity;
            lines.forEach(function (l) { hi = Math.max(hi, l.y); lo = Math.min(lo, l.y); });
            return function (l) { var tol = l.size * 0.6; return l.y >= hi - tol || l.y <= lo + tol; };
        }
        function repeatable(t) { return t.length >= 6 && t.length <= 80 && /[A-Za-z가-힣]/.test(t); }
        var edgeCount = {}, exactCount = {};
        var edges = pages.map(edgeOf);
        pages.forEach(function (lines, p) {
            var seenEdge = {}, seenExact = {};
            lines.forEach(function (l) {
                if (edges[p](l) && !seenEdge[key(l.text)]) { seenEdge[key(l.text)] = 1; edgeCount[key(l.text)] = (edgeCount[key(l.text)] || 0) + 1; }
                if (repeatable(l.text) && !seenExact[l.text]) { seenExact[l.text] = 1; exactCount[l.text] = (exactCount[l.text] || 0) + 1; }
            });
        });
        var need = Math.max(3, Math.ceil(pages.length * 0.6));
        return pages.map(function (lines, p) {
            return lines.filter(function (l) {
                var edge = edges[p](l);
                if (edge && (PAGE_NUMBER.test(l.text) || edgeCount[key(l.text)] >= need)) return false;
                return !(repeatable(l.text) && exactCount[l.text] >= need);
            });
        });
    }

    // 오른쪽 끝까지 찬 줄은 다음 줄과 이어 붙이고, 문장이 끝났거나 새 항목이 시작되면 줄을 바꾼다
    function joinLines(lines, glue) {
        if (!lines.length) return '';
        var rights = lines.map(function (l) { return l.end; }).sort(function (a, b) { return a - b; });
        var maxRight = rights[Math.floor((rights.length - 1) * 0.9)];
        var left = Math.min.apply(null, lines.map(function (l) { return l.x; }));
        var out = lines[0].text;
        for (var i = 1; i < lines.length; i++) {
            var prev = lines[i - 1], line = lines[i];
            var full = prev.end >= left + (maxRight - left) * 0.82;
            var sameSize = Math.abs(prev.size - line.size) <= Math.min(prev.size, line.size) * 0.15;
            var near = prev.y - line.y > 0 && prev.y - line.y <= prev.size * 2.2;
            var join = full && sameSize && near && !SENTENCE_END.test(prev.text) && !BULLET.test(line.text);
            // glue: 한글과 한글 사이에서 줄이 바뀌었으면 한 낱말이 잘린 것으로 보고 붙인다 (사용자가 고른다)
            var cutWord = glue && /[\uAC00-\uD7A3]$/.test(prev.text) && /^[\uAC00-\uD7A3]/.test(line.text);
            out += (join ? (cutWord ? '' : ' ') : '\n') + line.text;
        }
        return out;
    }

    // 쪽별 글자 조각 -> 쪽별 글
    function pagesToText(pageItems, glue) {
        return dropHeadersAndFooters(pageItems.map(toLines)).map(function (lines) { return joinLines(lines, glue); });
    }

    var library = null;
    function loadLibrary() {
        if (!library) {
            library = import(BASE + 'legacy/build/pdf.min.mjs').then(function (lib) {
                lib.GlobalWorkerOptions.workerSrc = BASE + 'legacy/build/pdf.worker.min.mjs';
                return lib;
            }).catch(function (e) { library = null; e.code = 'library'; throw e; });
        }
        return library;
    }

    function failure(code) { var e = new Error(code); e.code = code; return e; }

    // 결과: { pages: [쪽별 글], glued: [잘린 낱말을 붙인 쪽별 글], total: 전체 쪽 수 }
    function read(file, onProgress) {
        if (file.size > MAX_FILE) return Promise.reject(failure('too_big'));
        return Promise.all([loadLibrary(), file.arrayBuffer()]).then(function (r) {
            var task = r[0].getDocument({
                data: new Uint8Array(r[1]), cMapUrl: BASE + 'cmaps/', cMapPacked: true, isEvalSupported: false
            });
            return task.promise.then(function (doc) {
                // 문서는 열어 둔다. 그림·수식 읽기에서 쪽을 그림으로 그릴 때 쓰고, close()로 닫는다
                var limit = Math.min(doc.numPages, MAX_PAGES);
                var items = [];
                function next(n) {
                    if (n > limit) return Promise.resolve();
                    if (onProgress) onProgress(n, limit);
                    return doc.getPage(n)
                        .then(function (page) { return page.getTextContent(); })
                        .then(function (content) { items.push(content.items); return next(n + 1); });
                }
                return next(1).then(function () {
                    var pages = pagesToText(items);
                    var total = doc.numPages;
                    if (!pages.join('').replace(/\s/g, '')) { task.destroy(); throw failure('no_text'); }
                    return { pages: pages, glued: pagesToText(items, true), total: total, doc: doc, task: task, vision: {} };
                });
            });
        }).catch(function (e) {
            if (e && e.name === 'PasswordException') throw failure('password');
            if (e && e.name === 'InvalidPDFException') throw failure('invalid');
            throw e;
        });
    }

    // 1쪽부터 글자 수 한도 안에 들어가는 마지막 쪽. 첫 쪽만으로 넘으면 첫 쪽까지.
    function defaultRange(pages, limit) {
        var first = 0;
        while (first < pages.length - 1 && !pages[first]) first++;
        var length = pages[first].length, last = first;
        while (last + 1 < pages.length && length + pages[last + 1].length + 1 <= limit) { length += pages[last + 1].length + 1; last++; }
        return { from: first + 1, to: last + 1 };
    }

    // 출처와 주소 줄은 학습 내용이 아니라서 뺀다. 쪽 번호는 쪽의 끝 두 줄에 있는 숫자만 뺀다
    var SOURCE_LINE = /^(?:source\b|출처)|^(?:https?:\/\/|www\.)\S*$/i;
    // 수식과 머리말·꼬리말(교수 이름, 학교, 학기 등) 줄은 가져오지 않는다. 화면의 규칙(headlines.js)과 같은 기준
    function noise(line) { return !!(globalThis.Headlines && globalThis.Headlines.isNoise && globalThis.Headlines.isNoise(line)); }
    function cleanPage(text) {
        var lines = String(text || '').split('\n');
        return lines.filter(function (line, i) {
            var t = line.trim();
            return t && !SOURCE_LINE.test(t) && !(i >= lines.length - 2 && PAGE_NUMBER.test(t)) && !noise(t);
        }).join('\n');
    }

    // 여러 쪽이면 쪽마다 "[n쪽]" 줄을 넣는다. 슬라이드 구조를 읽고, 정답의 위치를 알려 주는 데 쓴다
    // extra: { 쪽 번호: [줄, ...] } 그림·수식 읽기로 얻은 줄. 그 쪽의 글 뒤에 붙인다
    function textOf(pages, from, to, extra) {
        var chosen = pages.slice(from - 1, to).map(function (text, i) {
            var n = from + i, more = extra && extra[n];
            var t = cleanPage(text);
            if (more && more.length) t = (t ? t + '\n' : '') + more.join('\n');
            return { n: n, text: t };
        }).filter(function (p) { return p.text; });
        if (chosen.length < 2) return chosen.map(function (p) { return p.text; }).join('\n').trim();
        return chosen.map(function (p) { return '[' + p.n + '쪽]\n' + p.text; }).join('\n').trim();
    }

    // 한도 안에서 마지막 줄이나 문장 끝에 맞춰 자른다
    function trimTo(text, limit) {
        if (text.length <= limit) return text;
        var cut = text.slice(0, limit);
        var at = Math.max(cut.lastIndexOf('\n'), cut.lastIndexOf('. ') + 1);
        return (at > limit * 0.5 ? cut.slice(0, at) : cut).trim();
    }

    /*
     그림·수식 읽기 (AI): 글자로 뽑히지 않는 그림·그래프·표·수식은 사용자가 고른 쪽만 그림으로 만들어 서버의 AI에게 보낸다.
     보내는 때는 사용자가 버튼을 누를 때뿐이다. 어느 쪽이 대상인지 찾는 것과 비용 추정은 이 기기 안에서 한다.
    */
    var MAX_SEE = 15;               // 한 번에 읽는 쪽 수
    var SEE_SPARSE = 40;            // 정리한 글이 이보다 적은 쪽은 그림 위주로 본다
    var SEE_LONG_SIDE = 1280;       // 그림의 긴 변(픽셀). 수식이 읽힐 만큼, 토큰은 쪽당 1,000~1,600개 정도
    var SEE_MAX_BASE64 = 440000;    // 서버가 받는 크기(450,000)보다 조금 작게
    // 쪽당 추정치: 입력 약 2,800토큰(그림 + 지시), 출력 약 250토큰. 요금은 100만 토큰당 달러(기본 설정의 작은 모델 기준, 2026-11 확인).
    // 2026-12-05 실제 호출 2번(1280x720 쪽): 입력 2,705 · 출력 41과 102. 입력은 그림 토큰이 예상보다 컸다.
    // 어디까지나 추정이다. 실제 토큰 수는 서버가 읽은 뒤에 알려 준다
    var SEE_COST = { input: 2800, output: 250, inputUsd: 0.10, outputUsd: 0.50 };
    var SEE_LABEL = { figure: ['그림', 'Figure'], chart: ['그래프', 'Chart'], table: ['표', 'Table'], formula: ['수식', 'Formula'] };

    function isFormulaLine(line) { return !!(globalThis.Headlines && globalThis.Headlines.isFormula && globalThis.Headlines.isFormula(line)); }

    // from~to쪽 중 글만으로는 부족해 보이는 쪽: 수식으로 보이는 줄이 있거나(수식 줄은 가져올 때 빠진다), 글이 거의 없다(그림 위주)
    function visualPages(pages, from, to) {
        var out = [];
        for (var n = Math.max(1, from); n <= Math.min(pages.length, to); n++) {
            var raw = String(pages[n - 1] || '');
            var formulas = raw.split('\n').filter(function (l) { return l.trim() && isFormulaLine(l.trim()); }).length;
            if (formulas) out.push({ n: n, why: 'formula' });
            else if (cleanPage(raw).replace(/\s/g, '').length < SEE_SPARSE) out.push({ n: n, why: 'sparse' });
        }
        return out;
    }

    // "5, 8-9" 같은 입력을 쪽 번호 목록으로 (1~total 안의 것만, 겹치지 않게, 작은 순서)
    function parsePages(text, total) {
        var seen = {};
        String(text || '').split(/[,\s]+/).forEach(function (part) {
            var m = /^(\d{1,4})(?:[-~](\d{1,4}))?$/.exec(part);
            if (!m) return;
            var a = parseInt(m[1], 10), b = m[2] ? parseInt(m[2], 10) : a;
            for (var n = Math.min(a, b); n <= Math.max(a, b) && n - Math.min(a, b) < 500; n++) if (n >= 1 && n <= total) seen[n] = 1;
        });
        return Object.keys(seen).map(Number).sort(function (x, y) { return x - y; });
    }

    function seeEstimate(count) {
        var input = count * SEE_COST.input, output = count * SEE_COST.output;
        return { input: input, output: output, tokens: input + output, usd: (input * SEE_COST.inputUsd + output * SEE_COST.outputUsd) / 1e6 };
    }

    // 쪽 하나를 JPEG 그림(base64)으로 만든다
    function renderPage(result, n) {
        if (!result || !result.doc) return Promise.reject(failure('closed'));
        return result.doc.getPage(n).then(function (page) {
            var base = page.getViewport({ scale: 1 });
            var viewport = page.getViewport({ scale: SEE_LONG_SIDE / Math.max(base.width, base.height) });
            var canvas = document.createElement('canvas');
            canvas.width = Math.ceil(viewport.width);
            canvas.height = Math.ceil(viewport.height);
            var ctx = canvas.getContext('2d');
            ctx.fillStyle = '#fff';
            ctx.fillRect(0, 0, canvas.width, canvas.height);
            return page.render({ canvasContext: ctx, viewport: viewport }).promise.then(function () {
                var data = '';
                [0.72, 0.5, 0.35].some(function (q) { data = (canvas.toDataURL('image/jpeg', q).split(',')[1]) || ''; return data.length <= SEE_MAX_BASE64; });
                canvas.width = canvas.height = 0;
                page.cleanup();
                if (!data || data.length > SEE_MAX_BASE64) throw failure('too_big_page');
                return data;
            });
        });
    }

    // AI가 옮긴 항목 -> 입력칸에 들어갈 줄. 앞에 종류를 붙여 AI가 옮긴 줄임을 알 수 있게 한다
    function seeLines(items) {
        return (items || []).map(function (it) {
            var label = (SEE_LABEL[it.kind] || SEE_LABEL.figure)[/[가-힣]/.test(it.text) ? 0 : 1];
            return label + ': ' + it.text;
        });
    }

    function close(result) {
        if (result && result.task) { try { result.task.destroy(); } catch (e) { /* 이미 닫힘 */ } result.task = result.doc = null; }
    }

    globalThis.PdfImport = {
        read: read, close: close, pagesToText: pagesToText, defaultRange: defaultRange, textOf: textOf, trimTo: trimTo, MAX_PAGES: MAX_PAGES,
        visualPages: visualPages, parsePages: parsePages, seeEstimate: seeEstimate, renderPage: renderPage, seeLines: seeLines, MAX_SEE: MAX_SEE
    };
})();

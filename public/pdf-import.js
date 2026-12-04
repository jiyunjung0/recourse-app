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

    // pdf.js의 글자 조각들을 화면의 줄로 묶는다
    function toLines(items) {
        var lines = [];
        var cur = null;
        items.forEach(function (it) {
            if (typeof it.str !== 'string' || !it.str) return;
            var x = it.transform[4], y = it.transform[5];
            var size = Math.abs(it.transform[3]) || it.height || 10;
            if (!it.str.trim()) { if (cur) cur.space = true; return; }
            if (!cur || Math.abs(y - cur.y) > Math.max(size, cur.size) * 0.5 || x < cur.end - size * 2) {
                cur = { text: '', y: y, x: x, end: x, size: size, space: false };
                lines.push(cur);
            }
            var needSpace = cur.text && !/\s$/.test(cur.text) && !/^\s/.test(it.str) && (cur.space || x - cur.end > size * 0.2);
            cur.text += (needSpace ? ' ' : '') + it.str;
            cur.end = x + (it.width || 0);
            cur.size = Math.max(cur.size, size);
            cur.space = false;
        });
        lines.forEach(function (l) { l.text = l.text.replace(/\s+/g, ' ').trim(); });
        return lines.filter(function (l) { return l.text; });
    }

    // 쪽 번호와, 여러 쪽에 되풀이되는 머리글·바닥글을 뺀다 (각 쪽의 첫 줄과 끝 줄만 본다)
    function dropHeadersAndFooters(pages) {
        function key(t) { return t.replace(/\d+/g, '#'); }
        function isEdge(lines, i) { return i === 0 || i === lines.length - 1; }
        var count = {};
        pages.forEach(function (lines) {
            var seen = {};
            lines.forEach(function (l, i) {
                if (isEdge(lines, i) && !seen[key(l.text)]) { seen[key(l.text)] = 1; count[key(l.text)] = (count[key(l.text)] || 0) + 1; }
            });
        });
        var need = Math.max(3, Math.ceil(pages.length * 0.6));
        return pages.map(function (lines) {
            return lines.filter(function (l, i) {
                if (!isEdge(lines, i)) return true;
                return !(PAGE_NUMBER.test(l.text) || count[key(l.text)] >= need);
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
                    task.destroy();
                    if (!pages.join('').replace(/\s/g, '')) throw failure('no_text');
                    return { pages: pages, glued: pagesToText(items, true), total: total };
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
    function textOf(pages, from, to) {
        var chosen = pages.slice(from - 1, to).map(function (text, i) { return { n: from + i, text: cleanPage(text) }; })
            .filter(function (p) { return p.text; });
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

    globalThis.PdfImport = {
        read: read, pagesToText: pagesToText, defaultRange: defaultRange, textOf: textOf, trimTo: trimTo, MAX_PAGES: MAX_PAGES
    };
})();

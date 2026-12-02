/*
 코스 지도에서 "내 위치"를 보여 주는 달리는 펫. 모습은 mascot.js(원본 클레이 펫) 그대로이고,
 원래 있는 지느러미·날개·다리·발을 움직이며 살짝 튄다.
 Runner.make(x, y, scale)  -> SVG <g>. (x, y)는 발이 닿는 지점.
 scale 1.05일 때 몸 너비가 약 22로, 코스의 체크포인트 원(지름 약 20)과 비슷하다.
 브라우저의 "동작 줄이기" 설정이 켜져 있으면 움직임 없이 그린다.
*/
(function () {
    var NS = 'http://www.w3.org/2000/svg';
    var REDUCE = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
    var SIZE = 0.35;      // 100 x 100 좌표를 지도 크기로 줄이는 비율
    var count = 0;

    function el(name, attrs, parent) {
        var n = document.createElementNS(NS, name);
        Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
        if (parent) parent.appendChild(n);
        return n;
    }

    function make(x, y, scale, which) {
        which = Mascot.get(which || window.RECOURSE_CHARACTER);
        var tint = Mascot.DEF[which].tint;
        var root = el('g', { transform: 'translate(' + x + ',' + y + ') scale(' + (scale || 1) + ')' });

        // 속도선 (몸 뒤쪽)
        var lines = el('g', { stroke: tint, 'stroke-width': 1.4, 'stroke-linecap': 'round' }, root);
        [[-19, -16, -14], [-20, -11, -15]].forEach(function (l, i) {
            var ln = el('line', { x1: l[0], y1: l[1], x2: l[2], y2: l[1] }, lines);
            if (!REDUCE) {
                el('animateTransform', { attributeName: 'transform', type: 'translate', values: '0 0;-4 0;0 0', dur: '0.46s', begin: (i * 0.15) + 's', repeatCount: 'indefinite' }, ln);
                el('animate', { attributeName: 'opacity', values: '1;0.2;1', dur: '0.46s', begin: (i * 0.15) + 's', repeatCount: 'indefinite' }, ln);
            }
        });

        var bob = el('g', {}, root);
        if (!REDUCE) el('animateTransform', { attributeName: 'transform', type: 'translate', values: '0 0;0 -2.2;0 0', dur: '0.46s', repeatCount: 'indefinite' }, bob);
        // 가운데(x = 50)와 발끝(y = 93)이 (0, 0)에 오게 놓는다
        var body = el('g', { transform: 'scale(' + SIZE + ') translate(-50,-93)' }, bob);
        var tilt = el('g', { transform: 'rotate(6 50 64)' }, body);
        count += 1;
        tilt.innerHTML = Mascot.markup(which, 'run-' + which + '-' + count, { running: !REDUCE, line: 3.2, eyeScale: 1.3 });
        return root;
    }

    window.Runner = { make: make, reduced: REDUCE };
})();

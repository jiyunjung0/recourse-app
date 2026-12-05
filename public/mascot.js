/*
 Parallel Me의 클레이 펫: 코스모(물범) · 루미(병아리) · 노바(햄스터)
 원본: Parallel_Me/frontend/src/components/PetCreature.jsx 의 평상시 모습. 좌표(100 x 100)와 색을 그대로 옮겼다.
 원본에서 바꾼 것: 밝은 화면에서 흰 몸이 묻히지 않도록 옅은 테두리를 더했고, 물범의 머리 위 고리를 뺐고,
 앱의 보라 테마에 맞춰 물범의 색을 옅은 보라로 바꿨다.
 로고·아이콘(icons/*.svg, *.png)과 코스 지도의 달리는 모습(runner.js)이 모두 이 파일 하나를 쓴다.
*/
(function () {
    var DEF = {
        cosmo: { edge: '#F0EEF7', tint: '#A59CC8', eye: '#37324A', blush: '#E3BCCD', animal: 'seal' },
        lumi: { edge: '#FFF6D8', tint: '#F3D26E', eye: '#6E521B', blush: '#F6AEA0', animal: 'chick', beak: '#F59A3C' },
        nova: { edge: '#FFE6EF', tint: '#F4A8C6', eye: '#4A2130', blush: '#F7A9C6', animal: 'hamster' }
    };

    function get(which) { return DEF[which] ? which : 'cosmo'; }

    function starPath(cx, cy, outer, inner) {
        var p = '';
        for (var k = 0; k < 10; k++) {
            var r = k % 2 ? inner : outer;
            var a = -Math.PI / 2 + k * (Math.PI / 5);
            p += (k ? 'L' : 'M') + (cx + r * Math.cos(a)).toFixed(1) + ',' + (cy + r * Math.sin(a)).toFixed(1);
        }
        return p + 'Z';
    }

    function ellipse(cx, cy, rx, ry, extra) {
        return '<ellipse cx="' + cx + '" cy="' + cy + '" rx="' + rx + '" ry="' + ry + '" ' + extra + '/>';
    }

    // 달릴 때: (px, py)를 중심으로 흔든다. values는 각도 목록
    function swing(inner, px, py, values, running) {
        if (!running) return inner;
        var list = values.split(';').map(function (v) { return v + ' ' + px + ' ' + py; }).join(';');
        return '<g>' + inner + '<animateTransform attributeName="transform" type="rotate" values="' + list + '" dur="0.46s" repeatCount="indefinite"/></g>';
    }

    /*
     gradientId는 한 문서 안에서 겹치지 않아야 한다.
     options.running: 지느러미·날개·다리를 움직인다. options.blink: 눈을 깜빡인다.
    */
    function markup(which, gradientId, options) {
        var d0 = DEF[get(which)], d = {};
        Object.keys(d0).forEach(function (k) { d[k] = d0[k]; });
        // options.body: 몸을 이 색으로 칠한다(로고의 검정, 과목 색). stroke는 테두리, eye·nose·blush는 얼굴 색
        if (options && options.eye) d.eye = options.eye;
        if (options && options.nose) d.tint = options.nose;
        if (options && options.blush) d.blush = options.blush;
        var bodyFill = options && options.body ? options.body : 'url(#' + gradientId + ')';
        var lineColor = options && options.stroke ? options.stroke : d0.tint;
        var run = !!(options && options.running);
        // 흰 몸의 칠과 테두리
        var clay = 'fill="' + bodyFill + '" stroke="' + lineColor + '" stroke-width="' + ((options && options.line) || 1.8) + '"';
        var out = '<defs><radialGradient id="' + gradientId + '" cx="42%" cy="28%" r="82%">' +
            '<stop offset="0%" stop-color="#FFFFFF"/><stop offset="55%" stop-color="#FCFDFF"/>' +
            '<stop offset="100%" stop-color="' + d.edge + '"/></radialGradient></defs>';
        var cheeks, eyes, face;
        var eyeScale = (options && options.eyeScale) || 1;      // 작게 그릴 때 점눈을 키운다

        function dots(lx, rx, y, base) {
            var r = +(base * eyeScale).toFixed(2);
            var inner = '<circle cx="' + lx + '" cy="' + y + '" r="' + r + '" fill="' + d.eye + '"/><circle cx="' + rx + '" cy="' + y + '" r="' + r + '" fill="' + d.eye + '"/>';
            return options && options.blink ? '<g class="pet-eyes" style="transform-origin:50px ' + y + 'px">' + inner + '</g>' : inner;
        }

        if (d.animal === 'hamster') {
            out += '<circle cx="35" cy="33" r="6" ' + clay + '/><circle cx="65" cy="33" r="6" ' + clay + '/>';
            out += swing(ellipse(24, 64, 6, 4.5, clay + ' transform="rotate(20 24 64)"'), 28, 62, '-22;22;-22', run);
            out += swing(ellipse(76, 64, 6, 4.5, clay + ' transform="rotate(-20 76 64)"'), 72, 62, '-22;22;-22', run);
            out += swing(ellipse(42, 85, 7, 4.6, clay), 46, 72, '24;-18;24', run);
            out += swing(ellipse(58, 85, 7, 4.6, clay), 54, 72, '-18;24;-18', run);
            out += ellipse(50, 58, 31, 28, clay);
            cheeks = ellipse(30, 59, 6.4, 4.2, 'fill="' + d.blush + '" opacity="0.5"') + ellipse(70, 59, 6.4, 4.2, 'fill="' + d.blush + '" opacity="0.5"');
            eyes = dots(40, 60, 54, 2);
            face = '<path d="M45.5,65 L54.5,65" fill="none" stroke="' + d.eye + '" stroke-width="1.7" stroke-linecap="round"/>';
        } else if (d.animal === 'seal') {
            out += swing(ellipse(25, 69, 8, 5, clay + ' transform="rotate(28 25 69)"'), 31, 66, '-24;20;-24', run);
            out += swing(ellipse(75, 69, 8, 5, clay + ' transform="rotate(-28 75 69)"'), 69, 66, '-20;24;-20', run);
            out += swing('<path d="M43,88 Q50,84 57,88 Q50,92 43,88 Z" ' + clay + '/>', 50, 85, '-14;14;-14', run);
            out += ellipse(50, 59, 30, 28, clay);
            cheeks = ellipse(31, 63, 6.6, 4.3, 'fill="' + d.blush + '" opacity="0.5"') + ellipse(69, 63, 6.6, 4.3, 'fill="' + d.blush + '" opacity="0.5"');
            eyes = dots(41, 59, 55, 2.4);
            // W 모양 입과 코
            face = ellipse(50, 62.6, 1.6, 1.1, 'fill="' + d.tint + '"') +
                '<path d="M50,63.6 L50,65.3" stroke="' + d.eye + '" stroke-width="1.3" stroke-linecap="round"/>' +
                '<path d="M44.5,66.8 Q47.5,68.4 50,64.8 Q52.5,68.4 55.5,66.8" fill="none" stroke="' + d.eye + '" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>';
        } else {
            out += '<path d="' + starPath(50, 19, 6.5, 2.7) + '" fill="' + d.tint + '"/>';
            out += swing(ellipse(23, 62, 7, 9, clay + ' transform="rotate(12 23 62)"'), 28, 57, '-24;22;-24', run);
            out += swing(ellipse(77, 62, 7, 9, clay + ' transform="rotate(-12 77 62)"'), 72, 57, '-22;24;-22', run);
            var leg = 'stroke="' + d.beak + '" stroke-width="1.8" stroke-linecap="round" fill="none"';
            out += swing('<path d="M44,84 v8 M42,93 h4 M44,92 l-3,2 M44,92 l3,2" ' + leg + '/>', 44, 82, '34;-30;34', run);
            out += swing('<path d="M56,84 v8 M54,93 h4 M56,92 l-3,2 M56,92 l3,2" ' + leg + '/>', 56, 82, '-30;34;-30', run);
            out += ellipse(50, 58, 29, 28, clay);
            cheeks = ellipse(32, 60, 6.2, 4, 'fill="' + d.blush + '" opacity="0.52"') + ellipse(68, 60, 6.2, 4, 'fill="' + d.blush + '" opacity="0.52"');
            eyes = dots(41, 59, 52, 2.4);
            face = '<path d="M46,60 L54,60 L50,65 Z" fill="' + d.beak + '"/>';
        }
        return out + cheeks + eyes + face;
    }

    globalThis.Mascot = { DEF: DEF, get: get, markup: markup };
})();

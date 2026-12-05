/*
 수식이 든 자료(LaTeX로 쓴 노트 등)를 화면에서 읽을 수 있게 바꾼다.
 "$\Pr(A \cup B) \le \Pr(A)+\Pr(B)$" → "Pr(A ∪ B) ≤ Pr(A)+Pr(B)"
 글자만 바꿔 보여 주고, 저장된 자료와 문제는 그대로 둔다 (원문 대조와 빈칸 위치가 어긋나지 않게).
 쓰는 곳: app.js의 el(), appendMarked(), questionNode()
*/
(function () {
    var SYMBOLS = {
        le: '≤', leq: '≤', ge: '≥', geq: '≥', ne: '≠', neq: '≠', approx: '≈', sim: '∼', simeq: '≃', equiv: '≡', propto: '∝',
        cup: '∪', cap: '∩', in: '∈', notin: '∉', ni: '∋', subset: '⊂', subseteq: '⊆', supset: '⊃', supseteq: '⊇', setminus: '∖', emptyset: '∅', varnothing: '∅',
        bigcup: '⋃', bigcap: '⋂', sum: 'Σ', prod: 'Π', int: '∫', oint: '∮', infty: '∞', partial: '∂', nabla: '∇',
        to: '→', rightarrow: '→', leftarrow: '←', Rightarrow: '⇒', Leftarrow: '⇐', Leftrightarrow: '⇔', leftrightarrow: '↔', mapsto: '↦', implies: '⇒', iff: '⇔',
        cdot: '·', times: '×', div: '÷', pm: '±', mp: '∓', ast: '∗', circ: '∘', star: '⋆', dots: '…', ldots: '…', cdots: '⋯', vdots: '⋮', ddots: '⋱',
        forall: '∀', exists: '∃', neg: '¬', lnot: '¬', land: '∧', lor: '∨', wedge: '∧', vee: '∨', top: '⊤', bot: '⊥', perp: '⊥', mid: '∣',
        blacksquare: '■', square: '□', qed: '■', ell: 'ℓ', hbar: 'ħ', angle: '∠', degree: '°', prime: '′', langle: '⟨', rangle: '⟩', lceil: '⌈', rceil: '⌉', lfloor: '⌊', rfloor: '⌋',
        alpha: 'α', beta: 'β', gamma: 'γ', delta: 'δ', epsilon: 'ε', varepsilon: 'ε', zeta: 'ζ', eta: 'η', theta: 'θ', vartheta: 'ϑ', iota: 'ι', kappa: 'κ', lambda: 'λ', mu: 'μ', nu: 'ν',
        xi: 'ξ', pi: 'π', rho: 'ρ', sigma: 'σ', tau: 'τ', upsilon: 'υ', phi: 'φ', varphi: 'φ', chi: 'χ', psi: 'ψ', omega: 'ω',
        Gamma: 'Γ', Delta: 'Δ', Theta: 'Θ', Lambda: 'Λ', Xi: 'Ξ', Pi: 'Π', Sigma: 'Σ', Phi: 'Φ', Psi: 'Ψ', Omega: 'Ω',
        Pr: 'Pr', log: 'log', ln: 'ln', exp: 'exp', max: 'max', min: 'min', sup: 'sup', inf: 'inf', lim: 'lim', arg: 'arg', det: 'det', gcd: 'gcd', sin: 'sin', cos: 'cos', tan: 'tan',
        Var: 'Var', Cov: 'Cov', mod: 'mod', bmod: 'mod'
    };
    var SIZING = /\\(?:Bigg|bigg|Big|big|left|right)(?![A-Za-z])/g;
    var SPACING = /\\[,;:!]|\\(?:quad|qquad)(?![A-Za-z])/g;
    var KEEP_ARG = /\\(?:text|textbf|textit|mathrm|mathbf|mathit|mathsf|mathbb|operatorname|boldsymbol|bm|rm|mbox)\s*\{/;
    var COMBINING = { hat: '̂', widehat: '̂', bar: '̄', overline: '̄', tilde: '̃', widetilde: '̃', vec: '⃗', dot: '̇', ddot: '̈' };
    var BLACKBOARD = { R: 'ℝ', N: 'ℕ', Z: 'ℤ', Q: 'ℚ', C: 'ℂ', E: 'E', P: 'P' };
    var SUP = { '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴', '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹', '+': '⁺', '-': '⁻', '−': '⁻', '=': '⁼', '(': '⁽', ')': '⁾', n: 'ⁿ', i: 'ⁱ', T: 'ᵀ', '*': '*' };
    var SUB = { '0': '₀', '1': '₁', '2': '₂', '3': '₃', '4': '₄', '5': '₅', '6': '₆', '7': '₇', '8': '₈', '9': '₉', '+': '₊', '-': '₋', '−': '₋', '=': '₌', '(': '₍', ')': '₎',
        a: 'ₐ', e: 'ₑ', h: 'ₕ', i: 'ᵢ', j: 'ⱼ', k: 'ₖ', l: 'ₗ', m: 'ₘ', n: 'ₙ', o: 'ₒ', p: 'ₚ', r: 'ᵣ', s: 'ₛ', t: 'ₜ', u: 'ᵤ', v: 'ᵥ', x: 'ₓ' };

    // 짝이 맞는 중괄호 안쪽을 꺼낸다. text[open]이 '{'일 때 [안쪽, 닫는 괄호 다음 위치]
    function group(text, open) {
        var depth = 0;
        for (var i = open; i < text.length; i++) {
            var c = text[i];
            if (c === '\\') { i++; continue; }
            if (c === '{') depth++;
            else if (c === '}') {
                depth--;
                if (depth === 0) return [text.slice(open + 1, i), i + 1];
            }
        }
        return [text.slice(open + 1), text.length];
    }

    // 명령 뒤의 인자 하나({...} 또는 글자 하나)를 읽는다
    function arg(text, at) {
        while (text[at] === ' ') at++;
        if (text[at] === '{') return group(text, at);
        if (text[at] === '\\') {
            var m = /^\\[A-Za-z]+/.exec(text.slice(at));
            if (m) return [m[0], at + m[0].length];
        }
        return [text[at] || '', at + 1];
    }

    function script(body, table, mark) {
        var inner = body.trim();
        var out = '';
        for (var i = 0; i < inner.length; i++) {
            var c = table[inner[i]];
            if (!c) return mark + (inner.length > 1 ? '(' + inner + ')' : inner);
            out += c;
        }
        return out;
    }

    function math(src) {
        var text = src.replace(SIZING, '').replace(SPACING, ' ');
        var out = '';
        var i = 0;
        while (i < text.length) {
            var c = text[i];
            if (c === '\\') {
                var m = /^\\([A-Za-z]+)/.exec(text.slice(i));
                if (!m) {
                    var next = text[i + 1] || '';
                    i += 2;
                    if (next === '{' || next === '}') out += next;
                    else if (next === '|') out += '‖';
                    else if (next === '\\') out += ' ';
                    else if (next === '%' || next === '_' || next === '$' || next === '&' || next === '#') out += next;
                    else out += ' ';
                    continue;
                }
                var name = m[1];
                i += m[0].length;
                if (name === 'frac' || name === 'dfrac' || name === 'tfrac') {
                    var a = arg(text, i); var b = arg(text, a[1]);
                    var top = math(a[0]), bottom = math(b[0]);
                    out += (/^[\w.]+$/.test(top) ? top : '(' + top + ')') + '/' + (/^[\w.]+$/.test(bottom) ? bottom : '(' + bottom + ')');
                    i = b[1];
                } else if (name === 'sqrt') {
                    var s = arg(text, i);
                    out += '√(' + math(s[0]) + ')';
                    i = s[1];
                } else if (name === 'overset' || name === 'stackrel') {
                    var note = arg(text, i); var rel = arg(text, note[1]);
                    out += math(rel[0]) + '(' + math(note[0]) + ')';
                    i = rel[1];
                } else if (name === 'underset') {
                    var under = arg(text, i); var base = arg(text, under[1]);
                    out += math(base[0]);
                    i = base[1];
                } else if (name === 'mathcal' || name === 'mathscr' || name === 'mathfrak') {
                    var cal = arg(text, i);
                    out += math(cal[0]);
                    i = cal[1];
                } else if (name === 'mathbb') {
                    var bb = arg(text, i);
                    out += BLACKBOARD[bb[0]] || math(bb[0]);
                    i = bb[1];
                } else if (COMBINING[name]) {
                    var ch = arg(text, i);
                    var base2 = math(ch[0]);
                    out += base2.length === 1 ? base2 + COMBINING[name] : base2;
                    i = ch[1];
                } else if (KEEP_ARG.test('\\' + name + '{') && /^(?:text|textbf|textit|mathrm|mathbf|mathit|mathsf|operatorname|boldsymbol|bm|mbox)$/.test(name)) {
                    var word = arg(text, i);
                    out += name.indexOf('text') === 0 || name === 'mbox' ? word[0] : math(word[0]);
                    i = word[1];
                } else if (name === 'rm') {
                    // \rm 뒤는 그대로 둔다
                } else if (Object.prototype.hasOwnProperty.call(SYMBOLS, name)) {
                    out += SYMBOLS[name];
                } else if (name === 'begin' || name === 'end') {
                    var env = arg(text, i);
                    i = env[1];
                    out += name === 'begin' ? '' : ' ';
                } else {
                    out += name;      // 모르는 명령은 이름만 남긴다
                }
            } else if (c === '^' || c === '_') {
                var up = c === '^';
                var piece = arg(text, i + 1);
                i = piece[1];
                var body = math(piece[0]);
                out += up ? script(body, SUP, '^') : script(body, SUB, '_');
            } else if (c === '{' || c === '}') {
                i++;
            } else if (c === '&') {
                out += ' ';
                i++;
            } else if (c === '~') {
                out += ' ';
                i++;
            } else {
                out += c;
                i++;
            }
        }
        return out.replace(/ {2,}/g, ' ').trim().normalize('NFC');
    }

    // $...$ 사이가 수식인가: 여는 $ 뒤와 닫는 $ 앞이 공백이 아니어야 한다 ("$5와 $6" 같은 금액을 수식으로 보지 않게)
    var DISPLAY = /\$\$([\s\S]+?)\$\$/g;
    var INLINE = /\$(?=\S)([^$\n]*?\S)\$/g;
    var PAREN = /\\\(([\s\S]+?)\\\)|\\\[([\s\S]+?)\\\]/g;

    function plain(text) {
        if (typeof text !== 'string' || (text.indexOf('$') < 0 && text.indexOf('\\') < 0)) return text;
        return text
            .replace(DISPLAY, function (_all, body) { return math(body); })
            .replace(PAREN, function (_all, a, b) { return math(a || b); })
            .replace(INLINE, function (all, body) { return /\d/.test(body[0]) && !/[\\^_{}]/.test(body) && / /.test(body) ? all : math(body); })
            .replace(/\\([A-Za-z]+)(?![A-Za-z])/g, function (all, name) { return Object.prototype.hasOwnProperty.call(SYMBOLS, name) ? SYMBOLS[name] : all; });
    }

    function has(text) { return typeof text === 'string' && plain(text) !== text; }

    globalThis.Tex = { plain: plain, has: has, math: math };
})();

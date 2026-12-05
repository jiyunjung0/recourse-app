import { test } from 'node:test';
import assert from 'node:assert/strict';
globalThis.window = globalThis;
await import('../public/tex.js');
const T = globalThis.Tex.plain;

test('덧셈 공식과 Union Bound', () => {
    assert.equal(T('덧셈 공식: $\\Pr(A \\cup B) = \\Pr(A) + \\Pr(B) - \\Pr(A \\cap B)$'), '덧셈 공식: Pr(A ∪ B) = Pr(A) + Pr(B) - Pr(A ∩ B)');
    assert.equal(T('$$\\Pr\\Big(\\bigcup_{j=1}^m A_j\\Big) \\le \\sum_{j=1}^m \\Pr(A_j)$$'), 'Pr(⋃ⱼ₌₁^m Aⱼ) ≤ Σⱼ₌₁^m Pr(Aⱼ)');
});

test('분수, 지수, 주석 붙은 부등호', () => {
    assert.equal(T('$e^{-2n(1/4)^2} = e^{-n/8}$'), 'e^(-2n(1/4)²) = e^(-n/8)');
    assert.equal(T('$\\frac{a+b}{2}$'), '(a+b)/2');
    assert.equal(T('$\\overset{\\text{union bound}}{\\le}$'), '≤(union bound)');
    assert.equal(T('$\\hat h$는 $\\mathcal{H}$ 안의 하나'), 'ĥ는 H 안의 하나');
    assert.equal(T('$\\mathbf{1}\\{A_j\\}$'), '1{Aⱼ}');
});

test('금액과 일반 글은 그대로', () => {
    assert.equal(T('사과는 $5 이고 배는 $6 입니다'), '사과는 $5 이고 배는 $6 입니다');
    assert.equal(T('평범한 문장입니다.'), '평범한 문장입니다.');
    assert.equal(T(undefined), undefined);
});

test('남은 명령은 기호로 바꾼다', () => {
    assert.equal(T('$\\epsilon \\ge 0$이면 $\\sqrt{n}$'), 'ε ≥ 0이면 √(n)');
});

// 수식 줄이 빠지며 쪼개진 문장 조각과 정의 없는 기호는 문제의 재료가 되지 못한다 (서버 verify.py의 BrokenSentenceTest와 같은 규칙)
import { test } from 'node:test';
import assert from 'node:assert/strict';
globalThis.window = globalThis;
await import('../public/headlines.js');
const H = globalThis.Headlines;

const SLIDE = [
    'Linear threshold functions',
    'A Boolean function f(x) is a linear threshold function',
    'for some weights wi’s and',
    'f(x) = 1 iff Σ w_i x_i ≥ t',
    'threshold t',
    'for some weights wi’s and threshold t.',
    'Perceptrons can only represent linearly separable functions.',
].join('\n');

test('식이 빠져 쪼개진 문장 조각은 문장으로 세지 않는다', () => {
    assert.deepEqual(H.sentences(SLIDE), ['Linear threshold functions', 'Perceptrons can only represent linearly separable functions.']);
});

test('식을 이끄는 "다음과 같이" 줄은 빼고, 완결된 문장은 남긴다', () => {
    const text = '손실 함수는 다음과 같이 정의한다\nL = Σ (y - ŷ)²\n기울기가 0이 되는 지점에서 손실은 최소가 된다.';
    assert.deepEqual(H.sentences(text), ['기울기가 0이 되는 지점에서 손실은 최소가 된다.']);
});

test('식이 없으면 짧은 항목과 일반 문장을 지우지 않는다', () => {
    assert.equal(H.sentences('Gradient descent\nIt moves the weights against the gradient of the loss.\nLearning rate controls the step size.').length, 3);
    assert.equal(H.sentences('hidden layer units compute features').length, 1);
});

test('정의 없이 쓰인 기호를 알아보고, 보통의 수학 낱말은 건드리지 않는다', () => {
    assert.ok(H.hasLooseSymbol("If all pi's are the same, the wi's are all negative."));
    assert.ok(H.hasLooseSymbol('The weight w_i is updated.'));
    assert.ok(!H.hasLooseSymbol('Perceptrons can only represent linearly separable functions.'));
    assert.ok(!H.hasLooseSymbol('The gradient of f(x) = x is one.'));
});

test('규칙 방식 빈칸은 정의 없는 기호가 있는 문장에서 만들지 않는다', () => {
    const material = [
        "If all pi's are the same and larger than 1/2, the wi's are all negative.",
        '경사 하강법은 손실 함수의 기울기 반대 방향으로 가중치를 갱신하는 방법이다.',
        '학습률은 한 번에 가중치를 얼마나 옮길지 정하는 값이다.',
    ].join('\n');
    const sentences = H.quiz({ material }).map((q) => q.sentence);
    assert.ok(sentences.every((s) => !/pi's/.test(s)), sentences.join(' | '));
});

test('"이 문제 빼기"로 뺀 문제는 단원의 문제 목록에서 사라진다', () => {
    const generated = {
        quiz: [{ text: '손실 ____ 를 줄인다', answer: '함수', sentence: '경사 하강법은 손실 함수를 줄인다.' },
               { text: '____ 는 보폭을 정한다', answer: '학습률', sentence: '학습률은 보폭을 정한다.' }],
        judges: [{ text: '학습률이 작으면 학습이 느리다.', truth: true, sentence: '학습률이 작으면 학습이 매우 느려진다.' }],
        essays: [{ type: 'explain', question: 'XOR을 퍼셉트론이 못 배우는 이유를 설명하라.', items: [{ text: '선형 분리 불가능', refs: [1] }] }],
    };
    const entry = { generated, material: '' };
    assert.equal(H.quiz(entry).length, 4);
    const keys = ['함수|경사 하강법은 손실 함수를 줄인다.', 'judge|학습률이 작으면 학습이 느리다.', 'essay|XOR을 퍼셉트론이 못 배우는 이유를 설명하라.'];
    entry.dismissed = keys.map((k) => ({ k, why: '너무 단순해서 쓸모없음' }));
    const left = H.quiz(entry);
    assert.equal(left.length, 1);
    assert.equal(left[0].answer, '학습률');
});

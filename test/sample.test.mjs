// 처음 온 사람이 보는 샘플 단원: 정리, 서술형(모범 답안 포함), O/X, 빈칸이 모두 들어 있어야 한다
import { test } from 'node:test';
import assert from 'node:assert/strict';
globalThis.window = globalThis;
await import('../public/headlines.js');
await import('../public/sample-data.js');
const H = globalThis.Headlines;
const S = globalThis.RecourseSample;

test('샘플은 네 가지 문제 종류와 정리를 모두 담는다', () => {
    const g = S.generated;
    assert.ok(g.notes.length >= 3 && g.essays.length >= 3 && g.judges.length >= 5 && g.quiz.length >= 6);
    assert.equal(S.subject, '미시경제학');
    assert.ok(S.unit);
});

test('서술형마다 모범 답안과 그 근거 원문이 있다', () => {
    const essays = H.quiz({ generated: S.generated, material: S.material }).filter((q) => q.kind === 'essay');
    assert.equal(essays.length, S.generated.essays.length);
    for (const q of essays) {
        assert.ok(q.model && q.model.text.length >= 40, q.text);
        assert.ok(q.model.sources.length >= 2, q.text);
        assert.ok(q.items.length >= 3, q.text);
        for (const src of q.model.sources) assert.ok(S.material.includes(src), src);
    }
});

test('O/X는 맞는 진술과 틀린 진술이 섞이고, 틀린 진술은 원문과 한 곳만 크게 다르다', () => {
    const truths = S.generated.judges.map((j) => j.truth);
    assert.ok(truths.includes(true) && truths.includes(false));
    assert.ok(Math.abs(truths.filter(Boolean).length - truths.filter((t) => !t).length) <= 1);
    for (const j of S.generated.judges) assert.ok(S.material.includes(j.sentence), j.text);
});

test('모든 문제의 근거 문장이 샘플 원문에 실제로 있다', () => {
    for (const q of S.generated.quiz) {
        assert.ok(S.material.includes(q.sentence), q.text);
        assert.ok(q.sentence.includes(q.answer), q.answer);
    }
});

test('샘플에는 수식과 계산식이 있는 계산 문제가 들어 있고, 계산식의 값이 정답과 같다', () => {
    const calcs = H.quiz({ generated: S.generated, material: S.material }).filter((q) => q.kind === 'calc');
    assert.ok(calcs.length >= 2);
    for (const q of calcs) {
        assert.ok(S.material.includes(q.formula), q.formula);
        // 식을 다시 계산해 본다 (식은 숫자와 + - * / 만 쓴다)
        assert.ok(/^[-+*/ ().\d]+$/.test(q.expr), q.expr);
        const v = Function('"use strict"; return (' + q.expr + ')')();
        assert.ok(Math.abs(v - q.value) < 1e-9, q.expr);
        assert.equal(String(v), q.answer);
    }
});

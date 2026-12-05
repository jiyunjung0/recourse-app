// 계산 문제: 서버가 코드로 확인한 항목이 문제로 나오고, 백업과 다시 보기에서도 모양이 유지된다
import { test } from 'node:test';
import assert from 'node:assert/strict';
globalThis.window = globalThis;
await import('../public/headlines.js');
await import('../public/course.js');
await import('../public/backup.js');
const H = globalThis.Headlines;
const C = globalThis.Course;
const B = globalThis.Backup;

const math = { question: '질량이 3 kg인 물체에 가속도 4 m/s²가 생겼다. 작용한 힘은 몇 N인가?', formula: 'F = m a', expr: '3 * 4', value: 12, answer: '12', unit: 'N' };
const entry = () => ({
    token: 'calc-123456', subject: '물리', type: 'formula', material: '힘은 질량과 가속도의 곱이다.', exam_date: '2026-12-13', created: '2026-11-29',
    plan: C.createPlan('2026-11-29', '2026-12-13'), memory: {}, sessions: 0, mode: 'ai',
    generated: { headlines: [], quiz: [{ text: '힘은 ____와 가속도의 곱이다.', answer: '질량', sentence: '힘은 질량과 가속도의 곱이다.' }], maths: [math] },
});

test('계산 문제는 수식과 계산식을 달고 빈칸 다음에 나온다', () => {
    const qs = H.quiz(entry());
    assert.equal(qs.length, 2);
    const calc = qs[1];
    assert.equal(calc.kind, 'calc');
    assert.equal(calc.text, math.question);
    assert.deepEqual([calc.formula, calc.expr, calc.value, calc.unit, calc.answer, calc.sentence], ['F = m a', '3 * 4', 12, 'N', '12', '']);
});

test('계산 문제만 있는 단원도 문제가 만들어진다', () => {
    const e = entry();
    e.generated.quiz = [];
    assert.equal(H.quiz(e).length, 1);
});

test('계산 문제는 문제마다 따로 기록하고 빼기도 된다', () => {
    const [, calc] = H.quiz(entry());
    assert.equal(C.questionKey(calc), 'calc|' + math.question);
    const e = entry();
    e.dismissed = [{ k: C.questionKey(calc), why: '쓸모없음' }];
    assert.equal(H.quiz(e).filter((q) => q.kind === 'calc').length, 0);
});

test('백업은 계산 문제를 옮기고, 모양이 틀린 것은 버린다', () => {
    const e = entry();
    e.generated.maths = [math, { question: '값이 없는 문제', formula: 'F = m a' }, 'x', { ...math, value: 'NaN' }];
    const { entries } = B.parse(B.make([e], 'now'));
    assert.deepEqual(entries[0].generated.maths, [math]);
});

test('틀린 계산 문제는 복습 정리 묶음 찾기에서 빠진다 (원문 문장이 없다)', () => {
    const [, calc] = H.quiz(entry());
    const notes = [{ title: '힘', points: [{ text: '힘은 질량과 가속도의 곱', sources: ['힘은 질량과 가속도의 곱이다.'] }] }];
    const found = C.reviewBlocks(notes, [calc]);
    assert.ok(!JSON.stringify(found).includes('F = m a'));      // 계산 문제는 묶음에도, 원문 문장 목록에도 들어가지 않는다
});

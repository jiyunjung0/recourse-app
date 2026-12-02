// 제출한 "코어 기술" 폼의 사용 시나리오를 문장 그대로 확인한다 (대학생 A, 시험 2주 전, 한국사)
import { test } from 'node:test';
import assert from 'node:assert/strict';
await import('../public/course.js');
const C = globalThis.Course;

const START = '2026-11-30';
const day = (n) => C.addDays(START, n);
const EXAM = day(14);
const quiz = Array.from({ length: 6 }, (_, i) => ({ text: `____ ${i}`, answer: `답${i}`, sentence: `문장 ${i}` }));

test('4) 1일, 3일, 6일, 13일 뒤에 복습한다', () => {
    const plan = C.createPlan(START, EXAM);
    assert.deepEqual(plan.map((r) => C.daysBetween(START, r.date)), [1, 3, 6, 13]);
});

// 2026-12-01에 "이미 공부한 내용의 복습"으로 좁히면서 첫 회차도 문제부터 시작한다.
// 폼의 "처음에는 읽고 나서"는 첫 회차의 "먼저 훑어보고 풀기" 버튼으로 남긴다 (화면에서 확인).
test('5) 문제를 먼저 푼 뒤 틀린 부분을 다시 읽는다', () => {
    const steps = C.sessionSteps(true);
    assert.deepEqual(steps, ['quiz', 'reread']);
    assert.ok(steps.indexOf('quiz') < steps.indexOf('reread'));
});

test('6) 틀린 문제는 다음 복습에서 먼저 나온다 (최종 복습 포함)', () => {
    let memory = {};
    quiz.forEach((q, i) => { memory = C.recordAnswer(memory, q, i !== 4, 1); });
    for (const isFinal of [false, true]) {
        assert.equal(C.pickQuestions(quiz, memory, isFinal, 2)[0].answer, '답4', `isFinal=${isFinal}`);
    }
});

test('6) 복습을 끝낼 때마다 지도에서 끝낸 지점이 앞으로 간다', () => {
    let plan = C.createPlan(START, EXAM);
    const lastDone = () => C.stateOf(plan, EXAM, day(13)).items.reduce((at, r, i) => (r.state === 'done' ? i : at), -1);
    assert.equal(lastDone(), -1);
    plan.slice().forEach((r, i) => {
        plan = C.complete(plan, r.id, r.date, null);
        assert.equal(lastDone(), i);
    });
});

test('7) 복습을 놓치면 남은 날짜에 맞게 다시 짠다', () => {
    let plan = C.createPlan(START, EXAM);
    plan = C.complete(plan, 'r1', day(1), null);
    const today = day(8);                                   // 3일째, 6일째를 놓침
    assert.equal(C.stateOf(plan, EXAM, today).canReplan, true);
    const next = C.replan(plan, EXAM, today);
    const left = next.filter((r) => !r.doneOn);
    assert.equal(next.filter((r) => r.doneOn).length, 1);    // 끝낸 기록은 그대로
    assert.ok(left.every((r) => r.date >= today && r.date < EXAM));
    assert.equal(left[left.length - 1].date, day(13));        // 마지막은 시험 전날
    assert.equal(C.stateOf(next, EXAM, today).canReplan, false);
});

test('일정 규칙: 7%·20%·43% 지점과 시험 전날, 마지막 간격이 10일을 넘으면 70% 지점 추가', () => {
    for (let D = 3; D <= 45; D++) {
        const third = Math.max(1, Math.round(D * 0.43));
        const want = [0.07, 0.2, 0.43].map((f) => Math.max(1, Math.round(D * f)));
        if (D - 1 - third > 10) want.push(Math.round(D * 0.7));
        want.push(D - 1);
        const expected = [...new Set(want.filter((d) => d >= 1 && d <= D - 1))].sort((a, b) => a - b);
        assert.deepEqual(C.offsets(D), expected, `D=${D}`);
    }
});

import { test } from 'node:test';
import assert from 'node:assert/strict';
await import('../public/course.js');
const C = globalThis.Course;

const START = '2026-11-27';
const plus = (n) => C.addDays(START, n);
const dates = (plan) => plan.map((r) => C.daysBetween(START, r.date));
const make = (D) => C.createPlan(START, plus(D));

// ---------- 일정 만들기 ----------
test('3~45일 모든 길이: 순서대로, 겹침 없이, 시작 다음 날부터, 마지막은 목표일 전날', () => {
    for (let D = 3; D <= 45; D++) {
        const o = C.offsets(D);
        assert.ok(o.length >= 2 && o.length <= 5, `D=${D} ${o}`);
        assert.ok(o[0] >= 1, `D=${D}`);
        assert.equal(o[o.length - 1], D - 1, `D=${D}`);
        o.forEach((d, i) => i && assert.ok(d > o[i - 1], `D=${D} ${o}`));
    }
});
test('복습 사이가 14일 넘게 비지 않는다', () => {
    for (let D = 3; D <= 45; D++) {
        const o = [0, ...C.offsets(D)];
        o.forEach((d, i) => i && assert.ok(d - o[i - 1] <= 14, `D=${D} ${o}`));
    }
});
test('예시 일정', () => {
    assert.deepEqual(C.offsets(3), [1, 2]);
    assert.deepEqual(C.offsets(14), [1, 3, 6, 13]);
    assert.deepEqual(C.offsets(30), [2, 6, 13, 21, 29]);
    assert.deepEqual(C.offsets(45), [3, 9, 19, 31, 44]);
});
test('달과 해를 넘겨도 날짜가 맞는다', () => {
    assert.deepEqual(C.createPlan('2026-12-25', '2027-01-08').map((r) => r.date), ['2026-12-26', '2026-12-28', '2026-12-31', '2027-01-07']);
});

// ---------- 상태 ----------
const EXAM = plus(14);               // 복습일: 1, 3, 6, 13일 뒤
const at = (plan, n) => C.stateOf(plan, EXAM, plus(n));

test('첫 복습 전에는 기다리는 상태', () => {
    const s = at(make(14), 0);
    assert.equal(s.kind, 'waiting');
    assert.equal(s.next.id, 'r1');
    assert.equal(s.current, null);
});
test('복습일에는 그 회차가 할 일이 된다', () => {
    const s = at(make(14), 1);
    assert.equal(s.kind, 'due');
    assert.equal(s.current.id, 'r1');
    assert.equal(s.missed, 0);
});
test('끝내면 오늘 완료가 되고 다음 날짜를 알려 준다', () => {
    const plan = C.complete(make(14), 'r1', plus(1), { n: 5, right: 4 });
    const s = at(plan, 1);
    assert.equal(s.kind, 'done_today');
    assert.equal(s.next.date, plus(3));
});
test('여러 번 놓치면 가장 최근 회차 하나만 할 일이 된다', () => {
    const s = at(make(14), 7);
    assert.equal(s.current.id, 'r3');
    assert.equal(s.missed, 3);
    assert.ok(s.canReplan);
});
test('밀린 회차를 끝내면 그 앞의 놓친 회차를 다시 요구하지 않는다', () => {
    const s = at(C.complete(make(14), 'r3', plus(7)), 7);
    assert.equal(s.current, null);
    assert.equal(s.kind, 'done_today');
});
test('같은 회차를 두 번 끝내도 처음 기록이 남는다', () => {
    const once = C.complete(make(14), 'r1', plus(1), { n: 5, right: 4 });
    assert.deepEqual(C.complete(once, 'r1', plus(2), { n: 5, right: 0 }), once);
});
test('목표일이 지나면 코스가 끝난다', () => {
    const s = at(make(14), 15);
    assert.equal(s.kind, 'finished');
    assert.equal(s.current, null);
    assert.ok(!s.canReplan);
});
test('모든 회차를 마치면 complete', () => {
    let plan = make(14);
    plan.forEach((r) => { plan = C.complete(plan, r.id, r.date); });
    assert.equal(at(plan, 14).kind, 'complete');
});

// ---------- 다시 짜기 ----------
test('다시 짜면 오늘 바로 할 일이 생기고 마지막은 목표일 전날', () => {
    const plan = C.replan(make(14), EXAM, plus(7));
    assert.deepEqual(dates(plan), [7, 8, 10, 13]);
    const s = at(plan, 7);
    assert.equal(s.kind, 'due');
    assert.equal(s.missed, 0);
});
test('끝낸 회차와 결과는 지우지 않고, 전체 회차 수는 늘지 않는다', () => {
    const done = C.complete(make(14), 'r1', plus(1), { n: 5, right: 3 });
    const plan = C.replan(done, EXAM, plus(8));
    assert.deepEqual(plan[0], done[0]);
    assert.equal(plan.length, 4);
    assert.equal(new Set(plan.map((r) => r.id)).size, plan.length);
    assert.equal(plan[plan.length - 1].date, plus(13));
});
test('오늘 이미 복습했으면 같은 날에 또 넣지 않는다', () => {
    const done = C.complete(make(14), 'r3', plus(7));
    const plan = C.replan(done, EXAM, plus(7));
    assert.ok(plan.filter((r) => !r.doneOn).every((r) => r.date > plus(7)));
});
test('어느 날에 다시 짜도 날짜가 겹치지 않고 목표일 안에 있다', () => {
    for (let D = 3; D <= 45; D++) {
        for (let today = 1; today <= D; today++) {
            const plan = C.replan(make(D), plus(D), plus(today));
            const o = dates(plan);
            assert.equal(new Set(o).size, o.length, `D=${D} day=${today} ${o}`);
            assert.ok(o.every((d) => d >= today && d <= D), `D=${D} day=${today} ${o}`);
            assert.equal(o[0], today, `D=${D} day=${today}`);
            assert.ok(o.length <= make(D).length);
        }
    }
});
test('목표일 당일에는 오늘 한 번만 남는다', () => assert.deepEqual(dates(C.replan(make(14), EXAM, EXAM)), [14]));

// ---------- 자료 제공 ----------
const QUIZ = Array.from({ length: 30 }, (_, i) => ({ text: `${i}번 ____`, answer: `답${i}`, sentence: `${i}번 답${i}` }));

test('오늘 복습할 단원이 많으면 단원당 문제 수를 줄이고, 적은 날은 줄이지 않는다', () => {
    assert.deepEqual([1, 4].map((n) => C.dailyCap(n)), [0, 0]);
    assert.deepEqual([5, 6, 8, 12, 40].map((n) => C.dailyCap(n)), [10, 8, 6, 6, 6]);
    const memory = C.recordAnswer({}, QUIZ[3], false, 1);
    const picked = C.pickQuestions(QUIZ, memory, true, undefined, undefined, 8);
    assert.equal(picked.length, 8);
    assert.equal(picked[0], QUIZ[3], '틀린 문제가 줄인 목록에서도 맨 앞이다');
    assert.equal(C.pickQuestions(QUIZ, {}, true, undefined, undefined, 0).length, 10);
    assert.equal(C.pickQuestions(QUIZ.slice(0, 5), {}, false, 3, undefined, 8).length, 5);
});
test('단원 복습은 한 회차에 10문제까지. 마지막 회차도 10문제까지', () => {
    assert.equal(C.pickQuestions(QUIZ.slice(0, 8), {}, false, 3).length, 8);
    assert.equal(C.pickQuestions(QUIZ, {}, false, 3).length, 10);
    assert.equal(C.pickQuestions(QUIZ, {}, true).length, 10);
    assert.equal(C.pickQuestions(QUIZ.slice(0, 5), {}, false, 3).length, 5);
});
test('틀린 문제가 먼저, 그다음 안 푼 문제', () => {
    let m = {};
    C.pickQuestions(QUIZ, m, false, 3).forEach((q, i) => { m = C.recordAnswer(m, q, i !== 4, 1); });
    const second = C.pickQuestions(QUIZ, m, false, 3).map((q) => q.answer);
    assert.equal(second[0], '답4');
    assert.deepEqual(second.slice(1, 4), ['답10', '답11', '답12']);
});
test('모두 한 번씩 푼 뒤에는 오래전에 푼 문제가 다시 나온다', () => {
    let m = {}, session = 0;
    for (let i = 0; i < 3; i++) {
        session++;
        C.pickQuestions(QUIZ, m, false, 3).forEach((q) => { m = C.recordAnswer(m, q, true, session); });
    }
    const next = C.pickQuestions(QUIZ, m, false, 3).map((q) => q.answer);
    assert.equal(next[0], '답0');
});
test('최종 복습은 틀렸던 적이 많은 문제를 앞에 둔다', () => {
    let m = {};
    QUIZ.forEach((q) => { m = C.recordAnswer(m, q, true, 1); });
    m = C.recordAnswer(m, QUIZ[25], false, 2);
    m = C.recordAnswer(m, QUIZ[25], true, 3);
    assert.equal(C.pickQuestions(QUIZ, m, true)[0].answer, '답25');
});
test('틀린 문제가 많아도 한 회차는 10문제를 넘지 않는다', () => {
    let m = {};
    QUIZ.slice(0, 10).forEach((q) => { m = C.recordAnswer(m, q, false, 1); });
    const picked = C.pickQuestions(QUIZ, m, false, 3);
    assert.equal(picked.length, 10);
    assert.equal(picked.filter((q) => !m[C.questionKey(q)]).length, 6, '새 문제 6개, 틀린 문제 4개');
});
test('빈칸, O/X, 서술형을 따로 묶지 않고 섞어서 10문제를 낸다', () => {
    const blanks = QUIZ.slice(0, 12);
    const judges = Array.from({ length: 4 }, (_, i) => ({ kind: 'judge', text: `판단${i}`, answer: 'O', sentence: '' }));
    const essays = Array.from({ length: 4 }, (_, i) => ({ kind: 'essay', text: `설명${i}`, answer: '', sentence: '' }));
    const picked = C.pickQuestions(blanks.concat(judges, essays), {}, false, 2);
    assert.equal(picked.length, 10);
    const kinds = picked.map((q) => q.kind || 'blank');
    assert.ok(kinds.includes('judge') && kinds.includes('essay'), kinds.join(','));
    assert.ok(kinds.slice(0, 5).some((k) => k !== 'blank'), '앞쪽에도 다른 유형이 끼어 있다: ' + kinds.join(','));
    assert.deepEqual(picked.filter((q) => !q.kind).map((q) => q.answer), ['답0', '답1', '답2', '답3', '답4', '답5'], '유형 안의 순서는 그대로');
});
test('진행 순서: 모든 회차는 문제부터 풀고 틀린 부분을 다시 본다. 문제가 없으면 읽기만 한다', () => {
    assert.deepEqual(C.sessionSteps(true), ['quiz', 'reread']);
    assert.deepEqual(C.sessionSteps(false), ['read']);
});

// 일정대로 모두 했을 때 문제가 어떻게 나뉘는지
function runCourse(total, D, wrongEvery) {
    let plan = make(D), memory = {};
    const quiz = Array.from({ length: total }, (_, i) => ({ text: '', answer: `a${i}`, sentence: `s${i}` }));
    const rounds = [];
    plan.map((r) => r.id).forEach((id, i) => {
        const final = i === plan.length - 1;
        const unmetBefore = C.unseenOf(quiz, memory).length;
        const picked = C.pickQuestions(quiz, memory, final, C.learnRoundsLeft(plan, i));
        assert.equal(new Set(picked.map((q) => q.answer)).size, picked.length, '한 회차에 같은 문제가 두 번');
        picked.forEach((q, n) => { memory = C.recordAnswer(memory, q, !wrongEvery || n % wrongEvery !== 0, i + 1); });
        rounds.push({ final, size: picked.length, unmetBefore, unmetAfter: C.unseenOf(quiz, memory).length });
        plan = C.complete(plan, id, plan[i].date);
    });
    return rounds;
}
test('문제가 적으면 매 회차 전부 낸다', () => assert.deepEqual(runCourse(5, 14).map((r) => r.size), [5, 5, 5, 5]));
test('일정대로 하면 22문제까지는(틀린 문제가 없으면 30문제까지) 최종 복습 전에 모두 한 번씩 만난다', () => {
    for (const total of [1, 12, 13, 20, 22, 25, 30]) {
        for (const D of [14, 30, 45]) {
            for (const wrongEvery of total > 22 ? [0] : [0, 3, 1]) {
                const rounds = runCourse(total, D, wrongEvery);
                assert.equal(rounds[rounds.length - 1].unmetBefore, 0, `total=${total} D=${D} wrong=${wrongEvery} ${JSON.stringify(rounds)}`);
                assert.ok(rounds.every((r) => r.size <= 10), JSON.stringify(rounds));
            }
        }
    }
});
test('회차가 적고 문제가 많으면 한 회차 분량을 넘기지 않고, 남는 것이 있다', () => {
    const rounds = runCourse(60, 3, 0);
    assert.equal(rounds[0].size, 10);
    assert.ok(rounds[rounds.length - 1].unmetAfter > 0);
});

test('틀린 문제의 근거 문장만 다시 보여 준다', () => {
    const list = C.reviewList([{ headline: '요약 1', full: '1번 답1' }], [QUIZ[1], QUIZ[2], QUIZ[1]]);
    assert.deepEqual(list, [{ headline: '요약 1', full: '1번 답1' }, { headline: '', full: '2번 답2' }]);
});

// ---------- ts-fsrs 값(여기서는 가짜 함수)으로 순서 정하기 ----------
test('기억 가능성이 낮은 것부터: 틀린 것 -> 새 것 -> 풀어 본 것 순서는 유지', () => {
    let m = {};
    QUIZ.slice(0, 6).forEach((q, i) => { m = C.recordAnswer(m, q, i >= 2, 1, { p: [0.6, 0.3, 0.9, 0.2, 0.8, 0.5][i] }); });
    const order = C.pickQuestions(QUIZ.slice(0, 8), m, false, 3, (r) => r.card.p).map((q) => q.answer);
    assert.deepEqual(order, ['답1', '답0', '답6', '답7', '답3', '답5', '답4', '답2']);
});
test('값을 알 수 없으면 원래 순서를 쓴다', () => {
    let m = {};
    QUIZ.slice(0, 4).forEach((q, i) => { m = C.recordAnswer(m, q, true, 4 - i); });
    const order = C.pickQuestions(QUIZ.slice(0, 4), m, false, 3, () => null).map((q) => q.answer);
    assert.deepEqual(order, ['답3', '답2', '답1', '답0']);
});
test('카드를 주지 않으면 이전 카드를 지키고, 입력은 바꾸지 않는다', () => {
    const first = C.recordAnswer({}, QUIZ[0], true, 1, { p: 1 });
    const second = C.recordAnswer(first, QUIZ[0], false, 2);
    assert.deepEqual(second[C.questionKey(QUIZ[0])].card, { p: 1 });
    assert.equal(first[C.questionKey(QUIZ[0])].wrong, 0);
});

test('달력: 일요일부터 시작해 마지막 일정이 있는 주까지, 적어도 4주를 보여 준다', () => {
    // 2026-11-29는 일요일
    assert.deepEqual(C.calendarRange([], '2026-11-29'), { start: '2026-11-29', length: 28 });
    const range = C.calendarRange(['2026-11-24', '2026-12-13', '2027-01-12'], '2026-11-29');
    assert.equal(range.start, '2026-11-22');
    const end = C.addDays(range.start, range.length - 1);
    assert.ok(end >= '2027-01-12', end);
});
test('달력: 아주 오래된 일정 때문에 앞으로의 칸이 밀려나지 않는다', () => {
    const range = C.calendarRange(['2026-01-02', '2026-12-10'], '2026-12-02');
    assert.equal(range.start, '2026-11-29');
    assert.ok(range.length <= 70);
});

// ---------- 목표일 바꾸기 ----------
test('목표일 바꾸기: 3~45일 모든 길이에서 남은 날짜는 오늘 다음부터, 마지막은 새 목표일 전날', () => {
    for (let D = 3; D <= 45; D++) {
        const out = C.reschedule(make(20), plus(D), START);
        assert.deepEqual(dates(out), C.offsets(D), `D=${D}`);
        assert.ok(out.every((r) => !r.doneOn));
    }
});
test('목표일 바꾸기: 끝낸 회차는 두고, 합쳐서 5번을 넘기지 않으며, 번호가 겹치지 않는다', () => {
    let plan = make(30);
    plan = C.complete(plan, 'r1', plus(2), { n: 5, right: 3 });
    plan = C.complete(plan, 'r2', plus(6), { n: 5, right: 4 });
    const out = C.reschedule(plan, plus(48), plus(8));
    assert.equal(out.filter((r) => r.doneOn).length, 2);
    assert.deepEqual(out[0].result, { n: 5, right: 3 });
    assert.ok(out.length <= 5);
    assert.equal(out[out.length - 1].date, plus(47));
    assert.equal(new Set(out.map((r) => r.id)).size, out.length);
    assert.ok(out.filter((r) => !r.doneOn).every((r) => r.date > plus(8)));
});
test('목표일 바꾸기: 모두 끝낸 지난 코스를 다시 써도 새 복습일이 생기고, 여러 번 써도 한도 안', () => {
    let plan = make(14);
    let day = 0;
    for (let cycle = 0; cycle < 4; cycle++) {
        for (const r of plan.filter((x) => !x.doneOn)) plan = C.complete(plan, r.id, r.date, null);
        day += 40;
        plan = C.reschedule(plan, plus(day + 20), plus(day));
        assert.ok(plan.length <= 6, `cycle=${cycle} ${plan.length}`);
        assert.equal(plan.filter((r) => !r.doneOn).slice(-1)[0].date, plus(day + 19));
        assert.equal(new Set(plan.map((r) => r.id)).size, plan.length);
        assert.ok(plan.every((r) => /^r\d{1,2}$/.test(r.id)));
    }
});
test('목표일 바꾸기는 원래 일정을 바꾸지 않는다', () => {
    const plan = make(14);
    const copy = JSON.stringify(plan);
    C.reschedule(plan, plus(30), plus(2));
    assert.equal(JSON.stringify(plan), copy);
});

// ---------- 큰 자료 나누기 ----------
const slides = (n, len = 300) => Array.from({ length: n }, (_, i) => `${i + 1}장 ` + '토큰화는 문장을 작은 단위로 나눈다. '.repeat(Math.ceil(len / 22)).slice(0, len)).join('\n');
const noSpace = (t) => t.replace(/\s/g, '');

test('작은 자료는 나누지 않는다', () => {
    assert.deepEqual(C.splitParts('짧은 자료이다.'), ['짧은 자료이다.']);
    assert.equal(C.splitParts(slides(10)).length, 1);
    assert.equal(C.splitParts(slides(15)).length, 1, '4,500자 안팎의 1.5배까지는 한 단원');
    assert.deepEqual(C.splitParts('  '), []);
});
test('강의 슬라이드 120장: 글자를 버리지 않고, 순서대로, 서버 한도 안의 묶음으로 나눈다', () => {
    const text = slides(120);
    const parts = C.splitParts(text);
    assert.ok(parts.length >= 7 && parts.length <= 9, String(parts.length));
    assert.ok(parts.every((p) => p.length <= C.PART_MAX));
    assert.ok(parts.slice(0, -1).every((p) => p.length > C.PART_TARGET * 0.8));
    const sizes = parts.map((p) => p.length);
    assert.ok(Math.max(...sizes) < Math.min(...sizes) * 1.5, '단원 크기가 고르다: ' + sizes);
    assert.equal(noSpace(parts.join('\n')), noSpace(text));
});
test('줄바꿈이 없는 긴 글과 끊을 곳이 없는 글도 한도 안에서 나눈다', () => {
    for (const text of ['토큰화는 문장을 나눈다. '.repeat(2000), '가'.repeat(30000)]) {
        const parts = C.splitParts(text);
        assert.ok(parts.length > 1 && parts.every((p) => p.length <= C.PART_MAX), String(parts.map((p) => p.length)));
        assert.equal(noSpace(parts.join('')), noSpace(text));
    }
});
test('끝에 남는 아주 짧은 조각은 앞 묶음에 붙인다', () => {
    const parts = C.splitParts('가'.repeat(4400) + '\n' + '나'.repeat(300));
    assert.equal(parts.length, 1);
});

// ---------- 복습 날짜 분산 ----------
const SPREAD_START = '2026-12-01';
const offsetsOf = (plan) => plan.map((r) => C.daysBetween(SPREAD_START, r.date));

test('분산: 붐비는 날이 없으면 기준 규칙과 같고, 짧은 기간(6일 미만)은 옮기지 않는다', () => {
    for (let D = 3; D <= 45; D++) {
        const exam = C.addDays(SPREAD_START, D);
        assert.deepEqual(offsetsOf(C.createPlan(SPREAD_START, exam, {})), C.offsets(D), `D=${D} 빈 load`);
        assert.deepEqual(offsetsOf(C.createPlan(SPREAD_START, exam, undefined)), C.offsets(D), `D=${D} load 없음`);
    }
    const crowded = {};
    for (let d = 1; d < 6; d++) crowded[C.addDays(SPREAD_START, d)] = 9;
    assert.deepEqual(offsetsOf(C.createPlan(SPREAD_START, C.addDays(SPREAD_START, 5), crowded)), C.offsets(5));
});

test('분산: 몰린 날을 피하되 첫 복습은 기준에서 2일 안, 순서는 유지, 가운데는 앞뒤 2일, 마지막은 시험 4일 전~전날', () => {
    let seed = 7;
    const random = () => { seed = (seed * 48271) % 2147483647; return seed / 2147483647; };
    for (let D = 6; D <= 45; D++) {
        const ideal = C.offsets(D);
        for (let trial = 0; trial < 12; trial++) {
            const load = {};
            for (let d = 1; d < D; d++) load[C.addDays(SPREAD_START, d)] = Math.floor(random() * 6);
            const got = offsetsOf(C.createPlan(SPREAD_START, C.addDays(SPREAD_START, D), load));
            const label = `D=${D} ${got} (기준 ${ideal})`;
            assert.equal(got.length, ideal.length, label);
            assert.ok(got[0] >= ideal[0] && got[0] <= ideal[0] + 2, label + ' 첫 복습');
            got.forEach((d, i) => {
                assert.ok(d >= 1 && d <= D - 1, label + ' 범위');
                if (i > 0) assert.ok(d > got[i - 1], label + ' 순서');
                if (i > 0 && i < got.length - 1) assert.ok(Math.abs(d - ideal[i]) <= 2, label + ' 가운데');
            });
            assert.ok(got[got.length - 1] >= D - 4, label + ' 마지막');
        }
    }
});

test('분산: 같은 날 몰리는 곳은 한가한 날로 옮긴다', () => {
    const exam = C.addDays(SPREAD_START, 14);
    const load = {};
    for (const d of [3, 6, 13]) load[C.addDays(SPREAD_START, d)] = 5;
    const moved = offsetsOf(C.createPlan(SPREAD_START, exam, load));
    assert.equal(moved[0], 1);
    assert.notEqual(moved[1], 3);
    assert.notEqual(moved[2], 6);
    assert.ok(moved[3] >= 10 && moved[3] < 13, String(moved));
});

test('분산: 하루 한 단원씩 8일 공부하면 하루 최대와 시험 전날의 복습 수가 줄고, 공부가 끝난 뒤 빈 날도 줄어든다', () => {
    const run = (horizon, balanced) => {
        const exam = C.addDays(SPREAD_START, horizon), load = {}, per = {};
        for (let d = 0; d < 8; d++) {
            const s = C.addDays(SPREAD_START, d);
            const plan = balanced ? C.createPlan(s, exam, load) : C.createPlan(s, exam);
            if (balanced) C.addLoad(load, plan);
            plan.forEach((r) => { const k = C.daysBetween(SPREAD_START, r.date); per[k] = (per[k] || 0) + 1; });
        }
        const days = Array.from({ length: horizon - 1 }, (_, i) => per[i + 1] || 0);
        return { max: Math.max(...days), eve: days[days.length - 1], empty: days.slice(8).filter((x) => x === 0).length };
    };
    for (const [horizon, maxAfter, eveAfter] of [[14, 4, 3], [21, 3, 2]]) {
        const before = run(horizon, false), after = run(horizon, true);
        assert.deepEqual([before.max, before.eve], [8, 8], `D=${horizon} 분산 전`);
        assert.ok(after.max <= maxAfter && after.eve <= eveAfter, `D=${horizon} 분산 후 ${JSON.stringify(after)}`);
        assert.ok(after.empty < before.empty || before.empty === 0, `D=${horizon} 빈 날 ${before.empty} -> ${after.empty}`);
    }
});

test('분산: 다시 짜기와 목표일 바꾸기도 붐비는 날을 피하고 규칙(순서, 시험 전날까지)을 지킨다', () => {
    const exam = C.addDays(SPREAD_START, 20), today = C.addDays(SPREAD_START, 6);
    const plan = C.createPlan(SPREAD_START, exam).map((r) => ({ ...r }));
    const load = {};
    for (let d = 7; d < 20; d++) load[C.addDays(SPREAD_START, d)] = d % 3 === 0 ? 6 : 1;
    for (const fn of [() => C.replan(plan, exam, today, load), () => C.reschedule(plan, exam, today, load)]) {
        const next = fn().filter((r) => !r.doneOn);
        assert.ok(next.length >= 2);
        next.forEach((r, i) => {
            assert.ok(r.date >= today && r.date < exam, r.date);
            if (i > 0) assert.ok(r.date > next[i - 1].date);
        });
    }
});

test('분산: 같은 날 단원을 여럿 등록해도 복습이 모두 같은 날로 잡히지 않는다 (첫 복습도 나뉜다)', () => {
    for (const [units, horizon, most] of [[5, 14, 3], [8, 14, 4], [8, 21, 3], [8, 30, 3]]) {
        const exam = C.addDays(SPREAD_START, horizon), load = {}, per = {}, first = new Set();
        for (let u = 0; u < units; u++) {
            const plan = C.createPlan(SPREAD_START, exam, load);
            C.addLoad(load, plan);
            first.add(plan[0].date);
            plan.forEach((r) => { const k = C.daysBetween(SPREAD_START, r.date); per[k] = (per[k] || 0) + 1; });
        }
        assert.ok(Math.max(...Object.values(per)) <= most, `단원 ${units}개 D=${horizon} 하루 최대 ${Math.max(...Object.values(per))}`);
        assert.ok(first.size >= 2, `첫 복습 날짜 ${first.size}종류`);
    }
});

test('재복습: 남은 기간을 더 촘촘하게 나누고, 끝낸 회차와 마지막(시험 전날)은 지킨다', () => {
    const exam = C.addDays(SPREAD_START, 21), today = C.addDays(SPREAD_START, 3);
    const plan = C.createPlan(SPREAD_START, exam).map((r) => ({ ...r }));
    const first = { ...plan[0], doneOn: C.addDays(SPREAD_START, 1), result: { n: 10, right: 4 } };
    const before = [first, ...plan.slice(1)];
    const next = C.intensify(before, exam, today);
    assert.equal(next.filter((r) => r.doneOn).length, 1);
    assert.equal(next.find((r) => r.doneOn).result.right, 4);
    const left = next.filter((r) => !r.doneOn);
    assert.ok(left.length > before.filter((r) => !r.doneOn).length, '남은 회차가 늘어난다');
    assert.equal(left[left.length - 1].date, C.addDays(exam, -1));
    assert.equal(left[0].date, C.addDays(today, 1));
    left.forEach((r, i) => { if (i) assert.ok(r.date > left[i - 1].date); });
    assert.ok(next.length <= 10);
    assert.equal(new Set(next.map((r) => r.id)).size, next.length, '회차 번호가 겹치지 않는다');
});

test('재복습: 목표일이 3일보다 가까우면 그대로 둔다', () => {
    const exam = C.addDays(SPREAD_START, 10), today = C.addDays(SPREAD_START, 8);
    const plan = C.createPlan(SPREAD_START, exam);
    assert.deepEqual(C.intensify(plan, exam, today), plan);
});

test('큰 자료는 단원 크기가 고르다: 36쪽을 앞 32쪽 + 뒤 4쪽처럼 나누지 않는다', () => {
    const deck = Array.from({ length: 36 }, (_, i) => `[${i + 1}쪽]\n` + 'Heading\n' + ('• one short line about the topic\n').repeat(Math.round(8 + (i % 3) * 3))).join('\n');
    const parts = C.splitParts(deck);
    const sizes = parts.map((p) => p.length);
    assert.ok(parts.length >= 2);
    assert.ok(Math.max(...sizes) < Math.min(...sizes) * 1.4, String(sizes));
    assert.ok(parts.every((p) => /^\[\d+쪽\]\n/.test(p)));
    assert.equal(noSpace(parts.join('\n')), noSpace(deck));
});

// ---------- 과목 전체 복습(모의고사) 날짜 ----------
test('전체 복습: 5일 미만이면 없고, 보통은 중간 한 번과 목표일 전날', () => {
    assert.deepEqual(C.mockDates('2026-12-01', '2026-12-05'), []);
    assert.deepEqual(C.mockDates('2026-12-05', '2026-12-18'), ['2026-12-12', '2026-12-17']);
    assert.deepEqual(C.mockDates('2026-12-01', '2026-12-07'), ['2026-12-04', '2026-12-06']);
});
test('전체 복습: 20일 이상이면 중간에 두 번, 날짜는 오름차순이고 목표일 전에 끝난다', () => {
    const d = C.mockDates('2026-12-01', '2027-01-10');
    assert.equal(d.length, 3);
    assert.deepEqual(d, [...d].sort());
    assert.equal(d[2], '2027-01-09');
    assert.ok(d[0] > '2026-12-03' && d[1] < d[2]);
});
test('전체 복습: 시작일과 목표일로만 정해져서 같은 입력은 늘 같다', () => {
    assert.deepEqual(C.mockDates('2026-12-05', '2026-12-18'), C.mockDates('2026-12-05', '2026-12-18'));
    assert.equal(C.roundName({ mock: true, index: 0 }), '전체 복습');
    assert.equal(C.roundName({ index: 1 }), '2차 복습');
});

test('과목 일정: 작은 복습과 전체 복습이 번갈아 가고 마지막은 전체 복습이다', () => {
    const at = (d) => C.addDays('2026-12-05', d);
    const l = C.layout('2026-12-05', at(13));
    assert.deepEqual(l.small, [1, 3, 5, 10].map(at));
    assert.deepEqual(l.big, [7, 12].map(at));
    // 전체 복습 사이에도 작은 복습이 있다
    assert.ok(l.small.some((d) => d > l.big[0] && d < l.big[1]));
    assert.ok(l.small.every((d) => !l.big.includes(d)));
});
test('과목 일정: 기간이 길수록 단원 복습과 전체 복습이 늘어난다', () => {
    const count = (D) => { const l = C.layout('2026-12-05', C.addDays('2026-12-05', D)); return [l.small.length, l.big.length]; };
    const a = count(14), b = count(30);
    assert.ok(b[0] > a[0] && b[1] > a[1]);
    assert.deepEqual(count(3)[1], 0);
});
test('fitPlan: 끝낸 회차는 두고 남은 회차를 과목 일정에 맞춘다', () => {
    const start = '2026-12-05', exam = '2026-12-18';
    const plan = C.createPlan(start, exam, null);
    const fit = C.fitPlan(plan, exam, start, start, null);
    assert.deepEqual(fit.map((r) => r.date), C.layout(start, exam).small);
    const done = C.complete(fit, fit[0].id, '2026-12-06', null);
    const again = C.fitPlan(done, exam, start, '2026-12-07', null);
    assert.equal(again[0].doneOn, '2026-12-06');
    assert.ok(again.slice(1).every((r) => r.date >= '2026-12-07'));
});

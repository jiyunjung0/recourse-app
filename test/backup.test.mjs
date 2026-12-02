import { test } from 'node:test';
import assert from 'node:assert/strict';
await import('../public/backup.js');
await import('../public/course.js');
const B = globalThis.Backup;
const C = globalThis.Course;

const sample = () => {
    let plan = C.createPlan('2026-11-29', '2026-12-13');
    plan = C.complete(plan, 'r1', '2026-11-30', { n: 3, right: 2 });
    return {
        token: 'abc-123456', subject: '한국사', type: 'fact', material: '측우기는 강우량을 재는 기구이다.', exam_date: '2026-12-13',
        created: '2026-11-29', plan, sessions: 1, mode: 'ai', rejected: 1,
        memory: C.recordAnswer({}, { answer: '측우기', sentence: 's' }, false, 1, { due: '2026-12-01T03:00:00.000Z', stability: 0.2, state: 1 }),
        note: 'Kiwi 보충', rejectedWhy: '중복 항목 1', model: 'org/model', ms: 123456,
        generated: { headlines: [{ id: 0, headline: '측우기', full: '측우기는 강우량을 재는 기구이다.', extra: ['측정'] }, { id: 1, headline: '보충', full: '보충', by: 'kiwi' }], quiz: [{ text: '____는', answer: '측우기', sentence: '측우기는' }, { text: '____', answer: '보충', sentence: '보충', by: 'kiwi' }] }
    };
};

test('저장한 뒤 불러오면 일정, 완료 기록, 문제 기록이 그대로다', () => {
    const original = sample();
    const { entries, skipped } = B.parse(B.make([original], 'now'));
    assert.equal(skipped, 0);
    assert.deepEqual(entries[0], original);
});
test('샘플은 백업에 넣지 않는다', () => {
    assert.equal(B.parse(B.make([{ ...sample(), sample: true }], 'now')).entries.length, 0);
});
test('백업이 아닌 파일은 거절한다', () => {
    for (const text of ['', 'abc', '[]', '{"app":"other","version":1,"entries":[]}', '{"app":"recourse","version":2,"entries":[]}']) {
        assert.throws(() => B.parse(text), /not_backup/, text);
    }
    assert.throws(() => B.parse('a'.repeat(B.MAX_FILE + 1)), /too_big/);
});
test('모양이 틀린 항목은 버리고 나머지는 살린다', () => {
    const good = sample();
    const bad = [{ ...good, token: '../x' }, { ...good, subject: '' }, { ...good, type: 'x' }, { ...good, exam_date: '2026-13-99' },
        { ...good, plan: [] }, { ...good, plan: [{ id: 'x', date: 'y' }] }, null, 5];
    const out = B.parse(JSON.stringify({ app: 'recourse', version: 1, entries: [good, ...bad] }));
    assert.equal(out.entries.length, 1);
    assert.equal(out.skipped, bad.length);
});
test('정해 두지 않은 항목과 위험한 키는 옮기지 않는다', () => {
    const text = JSON.stringify({ app: 'recourse', version: 1, entries: [{ ...sample(), onclick: 'x', sample: true }] })
        .replace('"memory":{', '"memory":{"__proto__":{"last":1,"misses":1,"wrong":1},');
    const [entry] = B.parse(text).entries;
    assert.equal(entry.onclick, undefined);
    assert.equal(entry.sample, undefined);
    assert.equal({}.last, undefined);
    assert.ok(!Object.keys(entry.memory).includes('__proto__'));
});

test('단원 이름과 과목 묶음은 백업에 남고, 모양이 틀리면 버린다', () => {
    const entry = { ...sample(), unit: 'BPE와 인코딩 1/3', group: 'group-123456' };
    const [kept] = B.parse(B.make([entry], '2026-12-02T00:00:00Z')).entries;
    assert.deepEqual([kept.unit, kept.group], ['BPE와 인코딩 1/3', 'group-123456']);
    const [dropped] = B.parse(B.make([{ ...sample(), unit: '긴'.repeat(41), group: '<script>' }], '2026-12-02T00:00:00Z')).entries;
    assert.deepEqual([dropped.unit, dropped.group], [undefined, undefined]);
});

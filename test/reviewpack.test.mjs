import { test } from 'node:test';
import assert from 'node:assert/strict';
globalThis.window = globalThis;
await import('../public/headlines.js');
await import('../public/course.js');
await import('../public/backup.js');
const H = globalThis.Headlines;
const C = globalThis.Course;

const S1 = '세종은 훈민정음을 창제하고 1446년에 반포하였다.';
const S2 = '측우기는 강우량을 같은 기준으로 재기 위해 만든 기구이다.';
const S3 = '앙부일구는 그림자로 시간과 절기를 알 수 있게 만든 해시계이다.';
const cloze = (answer, sentence) => ({ text: sentence.replace(answer, '____'), answer, sentence });
const notes = [
    { title: '문자', points: [{ text: '세종은 훈민정음을 반포하였다.', sources: [S1] }] },
    { title: '과학 기구', points: [{ text: '측우기는 강우량을 재는 기구이다.', sources: [S2] }, { text: S3, sources: [S3], verbatim: true }] },
];
const essay = { type: 'compare', question: '측우기와 앙부일구가 재는 것을 비교하시오.', items: [{ text: '측우기는 강우량을 잰다.', sources: [S2] }, { text: '앙부일구는 시간과 절기를 알린다.', sources: [S3] }] };
const entry = (generated) => ({ material: [S1, S2, S3].join('\n'), generated });

test('복습 팩: 문제는 빈칸 다음에 서술형이고, 복습 정리가 있으면 한 줄 읽을거리를 새로 만들지 않는다', () => {
    const e = entry({ headlines: [], quiz: [cloze('측우기', S2)], notes, essays: [essay] });
    const quiz = H.quiz(e);
    assert.deepEqual(quiz.map((q) => q.kind || 'cloze'), ['cloze', 'essay']);
    assert.equal(quiz[1].text, essay.question);
    assert.deepEqual(quiz[1].items, essay.items);
    assert.deepEqual(H.build(e), []);
    assert.deepEqual(H.notes(e), notes);
});
test('복습 팩: 서술형만 있어도 규칙 방식 빈칸으로 바꾸지 않는다', () => {
    const quiz = H.quiz(entry({ headlines: [], quiz: [], notes, essays: [essay] }));
    assert.deepEqual(quiz.map((q) => q.kind), ['essay']);
});
test('복습 팩: 서술형 기록은 질문마다 따로 남고, 못 푼 서술형이 다음에 먼저 나온다', () => {
    const quiz = H.quiz(entry({ headlines: [], quiz: [cloze('측우기', S2)], essays: [essay, { ...essay, question: '훈민정음에 대해 설명하시오.' }] }));
    const keys = quiz.map((q) => C.questionKey(q));
    assert.equal(new Set(keys).size, 3);
    const memory = C.recordAnswer(C.recordAnswer({}, quiz[0], true, 1), quiz[2], false, 1);
    assert.equal(C.pickQuestions(quiz, memory, false, 2)[0], quiz[2]);
});
test('틀린 빈칸은 그 낱말의 정리 묶음을 보여 주고, 정리에 없으면 원문으로 남긴다', () => {
    const other = '집현전은 학문 연구와 정책 자문을 맡은 기관이었다.';
    const wrong = [cloze('앙부일구', S3), cloze('해시계', S3), cloze('측우기', S2), cloze('1446년', S1), cloze('집현전', other), { kind: 'essay', text: essay.question, answer: '', sentence: '', items: essay.items }];
    const out = C.reviewBlocks(notes, wrong);
    assert.deepEqual(out.blocks.map((b) => b.title), ['문자', '과학 기구']);          // 정리의 순서대로
    assert.deepEqual(out.blocks[1].hits, { 0: [S2], 1: [S3] });                       // 같은 원문은 한 번만
    assert.deepEqual(out.loose.map((q) => q.answer), ['집현전']);
    assert.deepEqual(C.reviewBlocks([], wrong).loose.length, 5);
});
test('PDF 자료는 근거 원문의 쪽 번호를 알려 주고, 표시가 없으면 0이다', () => {
    const material = '[3쪽]\n• ' + S1 + '\n' + S2 + '\n[12쪽]\n' + S3.replace(' ', '   ');
    assert.deepEqual([S1, S2, S3].map((s) => H.pageOf(material, s)), [3, 3, 12]);
    assert.equal(H.pageOf(S1, S1), 0);
    assert.equal(H.pageOf(material, '자료에 없는 문장이다.'), 0);
});
test('백업은 복습 정리와 서술형을 옮기고, 모양이 틀린 항목은 버린다', () => {
    const saved = {
        token: 'abcdef123456', subject: '한국사', type: 'fact', material: S1, exam_date: '2026-12-20', created: '2026-12-02',
        plan: [{ id: 'r1', date: '2026-12-03', doneOn: null, result: null }], memory: {}, sessions: 0, mode: 'ai',
        generated: {
            headlines: [], quiz: [],
            notes: notes.concat([{ title: '근거 없음', points: [{ text: '가', sources: [] }] }, 'x']),
            essays: [essay, { type: '모름', question: '이상한 유형의 질문', items: essay.items }, { question: '항목 없음', items: [] }, null],
        },
    };
    const back = globalThis.Backup.parse(globalThis.Backup.make([saved], '2026-12-02T00:00:00Z')).entries[0].generated;
    assert.deepEqual(back.notes, notes.map((b) => ({ ...b, kind: 'list' })));     // 틀이 없던 옛 정리는 목록
    assert.deepEqual(back.essays.map((e) => e.type), ['compare', 'explain']);
    assert.deepEqual(back.essays[0], essay);
});

const structured = {
    title: '시간을 재는 기구', kind: 'compare', summary: { text: '두 기구는 재는 것이 다르다', sources: [S2, S3] },
    points: [{ label: '측우기', text: '강우량 측정', sources: [S2] }, { label: '앙부일구', text: '시간과 절기', sources: [S3] }],
};
test('구조 정리: 틀, 한 줄 결론, 이름표가 백업과 다시 보기까지 이어진다', () => {
    const saved = {
        token: 'abcdef123456', subject: '한국사', type: 'fact', material: S1, exam_date: '2026-12-20', created: '2026-12-02',
        plan: [{ id: 'r1', date: '2026-12-03', doneOn: null, result: null }], memory: {}, sessions: 0, mode: 'ai',
        generated: { headlines: [], quiz: [], notes: [structured, { ...structured, kind: '모름', summary: { text: '근거 없음', sources: [] } }] },
    };
    const back = globalThis.Backup.parse(globalThis.Backup.make([saved], '2026-12-02T00:00:00Z')).entries[0].generated.notes;
    assert.deepEqual(back[0], structured);
    assert.equal(back[1].kind, 'list');
    assert.equal(back[1].summary, undefined);              // 근거 없는 결론은 버린다
    assert.equal(back[1].points[0].label, '측우기');
    const block = C.reviewBlocks(back, [cloze('측우기', S2)]).blocks[0];
    assert.deepEqual([block.kind, block.summary.text], ['compare', '두 기구는 재는 것이 다르다']);
});

const judges = [{ text: '세종은 1443년에 훈민정음을 반포하였다.', truth: false, sentence: S1 }, { text: '측우기는 강우량을 재는 기구이다.', truth: true, sentence: S2 }];
test('O/X 문제: 빈칸 다음, 서술형 앞에 나오고 질문마다 따로 기록된다', () => {
    const e = entry({ headlines: [], quiz: [cloze('측우기', S2)], judges, essays: [essay] });
    const quiz = H.quiz(e);
    assert.deepEqual(quiz.map((q) => q.kind || 'cloze'), ['cloze', 'judge', 'judge', 'essay']);
    assert.deepEqual([quiz[1].truth, quiz[1].answer, quiz[1].sentence], [false, 'X', S1]);
    assert.equal(new Set(quiz.map((q) => C.questionKey(q))).size, 4);
    assert.equal(H.quiz(entry({ headlines: [], quiz: [], judges, essays: [] })).length, 2);     // O/X만 있어도 규칙 방식으로 바뀌지 않는다
});
test('O/X 문제: 백업은 모양이 맞는 것만 옮기고, 틀린 O/X는 근거 원문의 정리 묶음으로 다시 보인다', () => {
    const saved = {
        token: 'abcdef123456', subject: '한국사', type: 'fact', material: S1, exam_date: '2026-12-20', created: '2026-12-02',
        plan: [{ id: 'r1', date: '2026-12-03', doneOn: null, result: null }], memory: {}, sessions: 0, mode: 'ai',
        generated: { headlines: [], quiz: [], notes, judges: judges.concat([{ text: '정답 표시 없음', sentence: S1 }, { text: '근거 없음', truth: true, sentence: '' }, 'x']) },
    };
    const back = globalThis.Backup.parse(globalThis.Backup.make([saved], '2026-12-02T00:00:00Z')).entries[0].generated;
    assert.deepEqual(back.judges, judges);
    const wrong = H.quiz({ material: S1, generated: { headlines: [], quiz: [], judges } }).filter((q) => q.kind === 'judge');
    const out = C.reviewBlocks(notes, wrong);
    assert.deepEqual(out.blocks.map((b) => b.title), ['문자', '과학 기구']);
});

// 수식과 머리말·꼬리말 줄은 문제로 내지 않는다 (서버 verify.py의 is_noise와 같은 규칙)
import { test } from 'node:test';
import assert from 'node:assert/strict';
globalThis.window = globalThis;
await import('../public/headlines.js');
await import('../public/pdf-import.js');
const H = globalThis.Headlines;

const NOISE = [
    'y = wx + b', 'L(θ) = −Σ y log ŷ', '∑ᵢ xᵢwᵢ', '2019 2020 2021 5.3 4.1', 'x i w j y k', '∂L/∂w = (ŷ − y) x', 'x = np.array([1, 2])',
    'Prof. Jihoon Kim, PhD', 'Professor Donald Smith', 'Department of Design, Yonsei University', 'IXD 201 Interaction Design', 'Spring 2026',
    'professor@univ.example.kr', 'Lecture 3', 'Thank you!', '© 2026 All rights reserved', '교수 김지훈', '2026학년도 1학기', '연세대학교 디자인학과', 'Questions?', 'Agenda',
];
const KEEP = [
    '표본 크기를 4배로 늘리면 표준오차는 절반으로 줄어든다.', 'Prototypes can be low-fidelity, such as paper sketches.', '1) 정의 2) 성질',
    'Professor Norman proposed the concept of affordance.', 'The experiment at Stanford University showed a clear effect.', '이 대학교는 1948년에 세워졌다.',
    'Interaction design is about designing interactive products.', '한계효용 = 추가로 얻는 만족의 크기', '과학 기술의 발전', 'Summary of the main findings shows a clear trend.',
    '95퍼센트 신뢰구간은 표본평균에서 표준오차의 약 1.96배를 더하고 빼서 구한다.',
];

test('수식, 깨진 기호, 교수 이름, 학교, 학기, 이메일, 강의 번호 줄은 문제 재료에서 뺀다', () => {
    for (const line of NOISE) assert.equal(H.isNoise(line), true, line);
});
test('내용이 있는 문장은 그대로 둔다 (교수 이름이나 학교가 들어 있어도 문장이면 둔다)', () => {
    for (const line of KEEP) assert.equal(H.isNoise(line), false, line);
});
test('문장 나누기는 머리말과 수식 줄을 빼고 나머지를 문장으로 센다', () => {
    const text = ['Interaction Design Basics', 'Prof. Jihoon Kim, PhD', 'professor@univ.example.kr', 'IXD 201', 'y = wx + b', 'L(θ) = −Σ y log ŷ',
        'Affordance refers to an attribute of an object that allows people to know how to use it.', 'Thank you'].join('\n');
    assert.deepEqual(H.sentences(text), ['Interaction Design Basics', 'Affordance refers to an attribute of an object that allows people to know how to use it.']);
    const ko = H.quiz({ material: '교수 김지훈\n2026학년도 1학기\n표준오차는 표본평균이 표본마다 얼마나 달라지는지를 나타내는 값이다.\nσ = s / √n' });
    assert.ok(ko.length >= 1 && ko.every((q) => !/김지훈|학기|√/.test(q.sentence)), JSON.stringify(ko));
});
test('PDF에서 글자를 가져올 때도 수식과 머리말 줄을 넣지 않는다', () => {
    const pages = ['Interaction Design\nProf. Jihoon Kim, PhD\nAffordance refers to an attribute of an object.\ny = wx + b\nSource: www.example.org',
        'Prototyping\nIXD 201\nPrototypes can be low-fidelity, such as paper sketches.\nThank you'];
    const text = globalThis.PdfImport.textOf(pages, 1, 2);
    assert.equal(text, '[1쪽]\nInteraction Design\nAffordance refers to an attribute of an object.\n[2쪽]\nPrototyping\nPrototypes can be low-fidelity, such as paper sketches.');
});

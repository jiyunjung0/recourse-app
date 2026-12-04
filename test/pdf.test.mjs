import { test } from 'node:test';
import assert from 'node:assert/strict';
await import('../public/pdf-import.js');
const P = globalThis.PdfImport;

// pdf.js의 글자 조각 모양: transform = [_, _, _, 글자 크기, x, y]
const item = (str, x, y, width, size = 11) => ({ str, width, transform: [size, 0, 0, size, x, y] });
const body = (y, str, width = 490) => item(str, 50, y, width);

test('오른쪽 끝까지 찬 줄은 이어 붙이고, 문장이 끝나면 줄을 바꾼다', () => {
    const [text] = P.pagesToText([[body(700, '세종은 새로운 글자를 만들어'), body(680, '1446년에 반포하였다.', 200), body(660, '집현전은 연구 기관이었다.', 220)]]);
    assert.equal(text, '세종은 새로운 글자를 만들어 1446년에 반포하였다.\n집현전은 연구 기관이었다.');
});
test('붙이기를 켜면 한글 사이에서 잘린 낱말을 붙인다', () => {
    const page = [body(700, '현실을 안타깝'), body(680, '게 여겼다.', 120)];
    assert.equal(P.pagesToText([page])[0], '현실을 안타깝 게 여겼다.');
    assert.equal(P.pagesToText([page], true)[0], '현실을 안타깝게 여겼다.');
});
test('글머리 기호와 짧은 줄은 따로 둔다', () => {
    const [text] = P.pagesToText([[body(700, '핵심 정리', 60), body(680, '첫째 줄은 끝까지 차 있는 긴 줄'), body(660, '• 둘째 항목', 80)]]);
    assert.equal(text, '핵심 정리\n첫째 줄은 끝까지 차 있는 긴 줄\n• 둘째 항목');
});
test('여러 쪽에 되풀이되는 머리글과 쪽 번호를 뺀다', () => {
    const pages = [1, 2, 3].map((n) => [body(780, '한국사 강의 노트', 90), body(700, `${n}번째 내용이다.`, 150), item(`- ${n} -`, 280, 40, 20)]);
    assert.deepEqual(P.pagesToText(pages), ['1번째 내용이다.', '2번째 내용이다.', '3번째 내용이다.']);
});
test('쪽 중간의 숫자만 있는 줄은 지우지 않는다', () => {
    const [text] = P.pagesToText([[body(700, '인구 수', 50), body(680, '1950', 30), body(660, '명이다.', 50)]]);
    assert.ok(text.includes('1950'));
});
test('처음 넣는 범위는 4,000자 안에 들어가는 마지막 쪽까지', () => {
    assert.deepEqual(P.defaultRange(['가'.repeat(1500), '나'.repeat(1500), '다'.repeat(1500)], 4000), { from: 1, to: 2 });
    assert.deepEqual(P.defaultRange(['', '가'.repeat(5000), '나'], 4000), { from: 2, to: 2 });
});
test('한도에 맞춰 줄일 때 줄 끝에서 자른다', () => {
    const out = P.trimTo(('가나다라마바사.\n').repeat(600), 4000);
    assert.ok(out.length <= 4000 && out.endsWith('.'));
});

test('슬라이드의 ➢ ‒ 같은 글머리표로 시작하는 줄은 앞 줄에 이어 붙이지 않는다', () => {
    for (const glyph of ['➢', '‒', '▪']) {
        const [text] = P.pagesToText([[body(700, 'Interfaces we use every day include'), body(680, `${glyph} Command line and menus`, 200)]]);
        assert.equal(text, `Interfaces we use every day include\n${glyph} Command line and menus`, glyph);
    }
});

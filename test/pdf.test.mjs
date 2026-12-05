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

// ---- 그림·수식 읽기 (AI): 대상 쪽 찾기, 쪽 입력, 비용 추정, 입력칸에 넣을 줄
globalThis.window = globalThis;
await import('../public/headlines.js');

test('수식 줄이 있거나 글이 거의 없는 쪽을 그림·수식 읽기 후보로 찾는다', () => {
    const pages = [
        '엔트로피는 불확실성의 정도를 나타내는 양이다. 정보량이 클수록 값이 커지고, 확률이 고를수록 값이 가장 커진다. 이 값은 평균 정보량과 같다.',      // 글만 있는 쪽
        '정보량\nH(X) = - Σ p(x) log p(x)\n불확실성을 숫자로 나타낸다는 뜻이다.',            // 수식 줄이 있는 쪽
        '그림 3',                                                                           // 글이 거의 없는 쪽
        '',
    ];
    const found = P.visualPages(pages, 1, 4);
    assert.deepEqual(found.map((f) => f.n), [2, 3, 4]);
    assert.equal(found[0].why, 'formula');
    assert.equal(found[1].why, 'sparse');
    // 범위 밖의 쪽은 보지 않는다
    assert.deepEqual(P.visualPages(pages, 3, 3).map((f) => f.n), [3]);
});

test('직접 적은 쪽 번호는 범위 안의 것만, 겹치지 않게 받는다', () => {
    assert.deepEqual(P.parsePages('5, 8-9 8', 20), [5, 8, 9]);
    assert.deepEqual(P.parsePages('9-7, 0, 99, 가', 20), [7, 8, 9]);
    assert.deepEqual(P.parsePages('', 20), []);
    assert.deepEqual(P.parsePages('1-9999', 20).length, 20);
});

test('예상 토큰과 요금은 쪽 수에 비례하고 한 번에 읽는 쪽 수에는 한도가 있다', () => {
    const one = P.seeEstimate(1), fifteen = P.seeEstimate(P.MAX_SEE);
    assert.equal(fifteen.tokens, one.tokens * P.MAX_SEE);
    assert.ok(one.usd > 0 && fifteen.usd < 0.05, String(fifteen.usd));      // 15쪽을 읽어도 몇 센트 이하라는 추정
    assert.equal(P.seeEstimate(0).tokens, 0);
    assert.equal(P.MAX_SEE, 15);
});

test('AI가 옮긴 줄에는 종류 머리말을 붙이고 영어 자료에는 영어 머리말을 쓴다', () => {
    assert.deepEqual(P.seeLines([{ kind: 'formula', text: 'E = mc²' }, { kind: 'chart', text: '시간이 지날수록 낮아진다.' }, { kind: 'table', text: 'Name and age' }]),
        ['Formula: E = mc²', '그래프: 시간이 지날수록 낮아진다.', 'Table: Name and age']);
    assert.deepEqual(P.seeLines(null), []);
});

test('옮긴 줄은 그 쪽의 글 뒤에 붙고, 글이 없던 쪽도 들어간다', () => {
    const pages = ['정보량은 불확실성을 줄이는 정도이다.', '', '표지'];
    const text = P.textOf(pages, 1, 3, { 1: ['수식: H = log n'], 2: ['그림: 뉴런의 구조'] });
    assert.equal(text, '[1쪽]\n정보량은 불확실성을 줄이는 정도이다.\n수식: H = log n\n[2쪽]\n그림: 뉴런의 구조\n[3쪽]\n표지');
    // 옮긴 줄이 없으면 이전과 같다
    assert.equal(P.textOf(['가나다라마바사 아자차카타파하.'], 1, 1), '가나다라마바사 아자차카타파하.');
    assert.equal(P.textOf(['가나다라마바사 아자차카타파하.'], 1, 1, {}), '가나다라마바사 아자차카타파하.');
});

test('PDF를 닫으면 문서 핸들을 놓고, 닫힌 뒤에는 쪽을 그리지 않는다', async () => {
    let destroyed = 0;
    const result = { task: { destroy: () => { destroyed++; } }, doc: {} };
    P.close(result);
    P.close(result);
    P.close(null);
    assert.equal(destroyed, 1);
    await assert.rejects(P.renderPage(result, 1), (e) => e.code === 'closed');
});

// ---- 바닥글이 그림 속 글자와 같은 높이에 있을 때 (한 줄로 합쳐져 글자가 뒤섞여 보이던 문제)
test('같은 높이의 바닥글과 쪽 번호는 본문 줄에서 떨어져 나가 지워진다', () => {
    const topics = ['어텐션', '위치 정보', '정규화'];
    const pages = [23, 24, 25].map((n, k) => [
        body(700, `${topics[k]}의 핵심 내용을 설명하는 문장이다.`, 300),
        item('one forward pass for all tokens’ training', 50, 40, 200),
        item(String(n), 300, 40, 12),
        item('Training/Inference of Transformer', 330, 40, 170),
        item('min □', 510, 40, 30),
    ]);
    const out = P.pagesToText(pages);
    for (const text of out) {
        assert.ok(!/Training\/Inference/.test(text), text);
        assert.ok(!/□/.test(text), text);
        assert.ok(!/\b2[345]\b.*Transformer/.test(text), text);
    }
    assert.ok(out[0].includes('어텐션의 핵심 내용을 설명하는 문장이다.'), out[0]);
});
test('글꼴이 없어 깨진 글자(�)는 지우고 줄 앞의 □는 글머리로 남긴다', () => {
    const [text] = P.pagesToText([[body(700, '□ 첫 항목은 �깨진 글자가 섞여 있다', 300)]]);
    assert.ok(text.startsWith('□ 첫 항목'), text);
    assert.ok(!text.includes('\uFFFD'), text);
});

test('한글 문서 PDF의 숫자가 제어 문자로 읽혀도 숫자로 되돌린다', () => {
    const [text] = P.pagesToText([[body(700, '전제 () 의식적 사건은 결과를 갖는다. () 모든 결과는 원인이 있다.', 300)]]);
    assert.ok(text.includes('(1) 의식적') && text.includes('(2) 모든'));
    assert.ok(!/[ --]/.test(text));
});

test('숫자가 밀린 쪽에서는 괄호 속 밀린 영어도 되돌리고, 다른 쪽의 (BPE) 같은 약어는 그대로 둔다', () => {
    const [shifted] = P.pagesToText([[body(700, '유물론(NBUFSJBMJTN)은 전제 () 에서 나온다.', 300)]]);
    assert.ok(shifted.includes('(materialism)') && shifted.includes('(1)'));
    const [plain] = P.pagesToText([[body(700, '바이트 쌍 인코딩(BPE)은 어휘를 만든다.', 300)]]);
    assert.ok(plain.includes('(BPE)'));
});

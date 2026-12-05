import { test } from 'node:test';
import assert from 'node:assert/strict';
globalThis.window = globalThis;
await import('../public/headlines.js');
const H = globalThis.Headlines;
const answers = (material) => H.quiz({ material }).map((q) => q.answer);

test('규칙 방식: 꾸밈말 대신 조사가 붙은 낱말을 가린다', () => {
    const [a] = answers('측우기는 강우량을 정확하게 재기 위해 만든 기구이다.');
    assert.ok(['측우기', '강우량'].includes(a), a);
    const [b] = answers('식물은 빛에너지를 효과적으로 흡수해 특히 천천히 저장한다.');
    assert.ok(!['특히', '천천히', '흡수해'].includes(b), b);
});
test('규칙 방식: 정답은 원문에 있고, 빈칸을 채우면 원문이 된다', () => {
    const material = '자격루는 물의 흐름을 이용해 시간을 자동으로 알려 주는 물시계이다.\n혼천의는 천체의 위치와 움직임을 관측하는 기구이다.';
    for (const q of H.quiz({ material })) {
        assert.ok(q.sentence.includes(q.answer), q.answer);
        assert.equal(q.text.replace('____', q.answer), q.sentence);
    }
});
test('서버 결과가 있으면 그것을 쓰고, 소제목에는 문제를 내지 않는다', () => {
    const generated = { headlines: [], quiz: [{ text: '____는', answer: '측우기', sentence: '측우기는' }] };
    assert.deepEqual(H.quiz({ material: '아무 문장이나 여기에 넣는다.', generated }), generated.quiz);
    assert.deepEqual(answers('조선의 과학 기구'), []);
});
test('긴 자료: 앞부분만이 아니라 전체에서 읽을거리와 문제를 고르고, 개수를 넘기지 않는다', () => {
    const topics = ['측우기', '자격루', '혼천의', '앙부일구', '훈민정음', '집현전', '농사직설', '칠정산'];
    const lines = Array.from({ length: 220 }, (_, i) => `${topics[i % topics.length]}에 관한 ${i}번째 설명은 조선 전기의 과학 기술과 제도를 정리한 문장이다.`);
    const material = lines.join('\n');
    const heads = H.build({ material });
    const quiz = H.quiz({ material });
    assert.ok(material.length > 8000);
    assert.equal(heads.length, 12);
    assert.equal(quiz.length, 20);
    assert.ok(lines.indexOf(quiz.at(-1).sentence) > 200, '문제도 자료 끝까지 고른다');
    const positions = heads.map((h) => lines.indexOf(h.full));
    assert.ok(positions.at(-1) > 200, String(positions));
    assert.deepEqual(positions, [...positions].sort((a, b) => a - b));
});

test('문장 자르기: 슬라이드 글머리표(‒ ▪ ➢)는 문장에 남기지 않는다', async () => {
    const { default: assert } = await import('node:assert/strict');
    const out = globalThis.Headlines.sentences(['‒ Lists of options that can be scrolled through', '▪ A mouse controls the cursor on the screen', '➢ Menus and icons are shown on screen'].join('\n'));
    assert.deepEqual(out, ['Lists of options that can be scrolled through', 'A mouse controls the cursor on the screen', 'Menus and icons are shown on screen']);
});

test('제목을 "Idea:" 머리말만 붙여 되풀이한 줄은 문제 문장이 되지 못한다', () => {
    const text = 'Add temporal information to word embedding\nPositional Encoding\nIdea\nIdea: Add temporal information to word embedding Positional Encoding\nSinusoidal encodings give every position a unique vector.';
    assert.deepEqual(H.sentences(text), ['Add temporal information to word embedding', 'Positional Encoding'.length >= 8 ? 'Positional Encoding' : '', 'Sinusoidal encodings give every position a unique vector.'].filter(Boolean));
});
test('깨진 글자(�, 줄 끝의 □)는 문장에서 지운다', () => {
    assert.deepEqual(H.sentences('Training uses one forward pass for the tokens □'), ['Training uses one forward pass for the tokens']);
});

test('참고문헌 줄은 문장에서 빠진다', () => {
    const text = 'Rotary embeddings rotate the query and key vectors with a rotation matrix.\n70 [1] Wettig et al., QuRating: Selecting High-Quality Data, ICML 2024\n[1] Shazeer et al., Outrageously Large Neural Networks, arXiv:17.01\nLLaMA-3: Architecture [1] Su et al., RoFormer: Enhanced Transformer, ACM Neurocomputing 2023';
    assert.deepEqual(H.sentences(text), ['Rotary embeddings rotate the query and key vectors with a rotation matrix.']);
});

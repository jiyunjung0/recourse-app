// 시험용 슬라이드는 직접 쓴 짧은 글이다 (실제 강의 자료를 넣지 않는다)
import { test } from 'node:test';
import assert from 'node:assert/strict';
globalThis.window = globalThis;
await import('../public/slides.js');
await import('../public/course.js');
await import('../public/headlines.js');
const S = globalThis.Slides;

const page = (n, ...lines) => `[${n}쪽]\n${lines.join('\n')}`;
const DECK = [
    page(1, 'Introduction to Plant Biology'),
    page(2, 'Basic Terms', '• stomata: small pores that control gas exchange on a leaf', '• xylem: tissue that carries water from the roots upward',
        '• for example: a cactus opens them at night', '2', 'Source: www.example.org/botany'),
    page(3, 'Photosynthesis goals', '• Capture light', '• Fix carbon', '• Release oxygen', '3'),
    page(4, 'Transpiration', '• Water leaves the plant through open pores and pulls more water up the stem', '• Transpiration rises on hot, dry and windy days'),
    page(5, 'Why do leaves fall?', '• Think about it', '• Discuss with a partner', '• Share your answer'),
    page(6, 'Summary', '• Terms', '• Goals', '• Water movement'),
    page(7, 'Light reactions', '• Happen in the thylakoid membrane of the chloroplast'),
    page(8, 'Light reactions', '• Produce ATP and NADPH for the next stage of the process', '• Need a steady supply of water'),
].join('\n');

const byAnswer = (cards, answer) => cards.find((c) => c.answer === answer);

test('영어와 한글을 구별하고, 슬라이드와 줄글을 구별한다', () => {
    assert.ok(S.isEnglish(DECK));
    assert.ok(!S.isEnglish('세종은 훈민정음을 창제하고 반포하였다. DNA는 유전 정보를 담는다.'));
    assert.ok(S.isSlides(DECK));
    assert.ok(!S.isSlides('Plants make sugar from light.\nThe process releases oxygen into the air.\nIt happens in chloroplasts.'));
});
test('"용어: 뜻"은 뜻을 보고 용어를 맞히는 문제가 되고, 근거와 쪽 번호가 붙는다', () => {
    const cards = S.cards(DECK);
    const xylem = byAnswer(cards, 'xylem');
    assert.deepEqual([xylem.kind, xylem.page, xylem.title], ['term', 2, 'Basic Terms']);
    assert.equal(xylem.text, 'tissue that carries water from the roots upward');
    assert.ok(xylem.sentence.includes('xylem: tissue'));
    assert.ok(byAnswer(cards, 'stomata'));
    assert.ok(!cards.some((c) => /for example|Source/i.test(c.answer)), '머리말과 출처는 용어가 아니다');
});
test('출처, 주소, 쪽 끝의 번호는 문제와 읽을거리에 들어가지 않는다', () => {
    const everything = JSON.stringify([S.cards(DECK), S.readings(DECK)]);
    assert.ok(!/www|Source/.test(everything));
    assert.ok(!S.parse(DECK).some((s) => s.items.some((i) => /^\d+$/.test(i))));
});
test('본문 가운데의 숫자 줄은 지우지 않는다', () => {
    const [slide] = S.parse(page(1, 'Census', '• Population', '1950', '• Growth rate', '• Median age'));
    assert.ok(slide.items.join(' ').includes('1950'));
});
test('짧은 항목들은 목록 떠올리기, 개념이 제목인 쪽은 설명 → 개념이 된다', () => {
    const cards = S.cards(DECK);
    const list = cards.find((c) => c.kind === 'list' && c.title === 'Photosynthesis goals');
    assert.deepEqual(list.answer.split('\n'), ['Capture light', 'Fix carbon', 'Release oxygen']);
    const concept = byAnswer(cards, 'Transpiration');
    assert.equal(concept.kind, 'concept');
    assert.ok(!/transpir/i.test(concept.text), concept.text);
});
test('질문 제목과 요약 쪽은 문제로 내지 않고, 같은 제목의 이어진 쪽은 합친다', () => {
    const cards = S.cards(DECK);
    assert.ok(!cards.some((c) => /Why do leaves|Summary/.test(c.title)));
    const light = S.parse(DECK).filter((s) => s.title === 'Light reactions');
    assert.equal(light.length, 1);
    assert.equal(light[0].items.length, 3);
});
test('설명에 정답의 다른 꼴이 있어도 가린다', () => {
    const [card] = S.cards(page(1, 'Terms', '• Accessibility: how accessible a product is to many people', '• Safety: avoiding harm to the people using it',
        '• Utility: having the right functions', '• Memory: remembering how to use it', '• Speed: how fast a task is done'));
    assert.equal(card.answer, 'Accessibility');
    assert.ok(!/access/i.test(card.text), card.text);
});
test('문제가 많으면 20개까지, 뜻→용어를 먼저 고르고 자료 순서로 보여 준다', () => {
    const many = Array.from({ length: 30 }, (_, i) => page(i + 1, `Topic group ${i}`, '• alpha item', '• beta item', '• gamma item')).join('\n')
        + '\n' + page(31, 'Keywords', '• osmosis: water moving across a membrane', '• turgor: pressure that keeps a cell firm', '• one more', '• two more', '• three more');
    const cards = S.cards(many);
    assert.equal(cards.length, 20);
    assert.deepEqual(cards.slice(-2).map((c) => c.answer), ['osmosis', 'turgor']);
    assert.deepEqual(cards.map((c) => c.page), [...cards.map((c) => c.page)].sort((a, b) => a - b));
});
test('쪽 구분이 없는 붙여넣기도 제목 줄을 기준으로 나눈다', () => {
    const text = 'Cell parts\n• nucleus: holds the genetic material\n• ribosome: builds proteins from amino acids\nCell goals\n• Grow\n• Divide\n• Repair';
    assert.deepEqual(S.parse(text).map((s) => s.title), ['Cell parts', 'Cell goals']);
    assert.equal(S.cards(text).length, 3);
});
test('영어 줄글: 흔한 말과 의문문은 빼고, 빈칸을 채우면 원문이 된다', () => {
    const sentences = ['Chlorophyll absorbs mostly red and blue light in the leaf.', 'Which of these would you choose for your own garden?',
        'The mitochondria release energy that the whole cell can use.', 'This is something that people often want.'];
    const quiz = S.englishQuiz(sentences, 20);
    assert.ok(quiz.length >= 2);
    for (const q of quiz) {
        assert.equal(q.text.replace('____', q.answer), q.sentence);
        assert.ok(!/^(which|this|that|would|something|people|often|want)$/i.test(q.answer), q.answer);
        assert.ok(!q.sentence.endsWith('?'));
    }
});
test('큰 슬라이드 자료는 쪽을 자르지 않고 묶음으로 나눈다', () => {
    const deck = Array.from({ length: 120 }, (_, i) => page(i + 1, `Heading ${i}`, ...Array.from({ length: 5 }, (_, k) => `• item ${i}-${k} describes one part of the topic in a short line`))).join('\n');
    const parts = globalThis.Course.splitParts(deck);
    assert.ok(parts.length >= 3);
    assert.ok(parts.every((p) => /^\[\d+쪽\]\n/.test(p)), '묶음은 쪽의 처음에서 시작한다');
    assert.equal(parts.join('\n').replace(/\s/g, ''), deck.replace(/\s/g, ''));
});
test('앱의 문제 만들기: 슬라이드면 구조 문제, 읽을거리는 쪽별 정리', () => {
    const quiz = globalThis.Headlines.quiz({ material: DECK });
    assert.ok(quiz.some((q) => q.kind === 'term' && q.answer === 'stomata'));
    const reads = globalThis.Headlines.build({ material: DECK });
    assert.ok(reads.some((h) => h.headline === 'Basic Terms' && h.full.includes('stomata')));
    assert.ok(quiz.every((q) => reads.some((h) => h.full === q.sentence)), '문제의 근거는 읽을거리에 있다');
});

test('영어 줄글 빈칸: 품사 판별기(compromise)가 있으면 정답은 명사이고 동사·꾸밈말은 고르지 않는다', async () => {
    const nlp = (await import('../public/vendor/compromise-two.mjs')).default;
    const lines = [
        'Users can scroll through lists of options on the screen quickly.',
        'The mouse controls the cursor as a point of entry to the display.',
        'Designers evaluate prototypes with real users during development.',
        'Working memory holds a few items at a time for processing.',
        'Affordance describes an attribute of an object that suggests its use.',
        'Feedback returns information about what action has been completed.',
    ];
    const plain = S.englishQuiz(lines, 6);
    S.useTagger(nlp);
    try {
        assert.equal(S.hasTagger(), true);
        const tagged = S.englishQuiz(lines, 6);
        assert.ok(tagged.length >= 4, `문제 수 ${tagged.length}`);
        const verbs = ['scroll', 'controls', 'evaluate', 'holds', 'describes', 'suggests', 'returns', 'completed', 'quickly'];
        assert.ok(tagged.every((q) => !verbs.includes(q.answer.toLowerCase())), tagged.map((q) => q.answer).join(', '));
        assert.ok(tagged.every((q) => q.text.includes('____') && q.text.replace('____', q.answer) === q.sentence));
        assert.ok(plain.length >= 1);
    } finally { S.useTagger(null); }
    assert.equal(S.hasTagger(), false);
});

test('쪽 가운데에 읽힌 슬라이드 번호는 목록 항목이 아니다', () => {
    const text = [page(4, '22 interface types covered', '4', '1. Command', '2. Graphical', '3. Multimedia'), page(5, 'Other things', '• one', '• two', '• three')].join('\n');
    const card = S.allCards(text).find((c) => c.kind === 'list');
    assert.ok(card);
    assert.ok(!card.answer.split('\n').includes('4'), card.answer);
    assert.ok(card.answer.split('\n').includes('Command'));
});

test('품사 판별기가 있으면 동사로 시작하는 서술은 용어 문제로 만들지 않는다', async () => {
    const nlp = (await import('../public/vendor/compromise-two.mjs')).default;
    S.useTagger(nlp);
    try {
        const text = page(1, 'Virtual reality', '• Provides different viewpoints: first and third person', '• Pop-up: shows a small menu when the button is pressed');
        const terms = S.allCards(text).filter((c) => c.kind === 'term').map((c) => c.answer);
        assert.ok(!terms.includes('Provides different viewpoints'), String(terms));
        assert.ok(terms.includes('Pop-up'), String(terms));
    } finally { S.useTagger(null); }
});

test('되풀이되는 제목이나 진행용 제목은 정답이 하나로 정해지지 않으므로 문제로 만들지 않는다', () => {
    const text = [
        page(1, 'Research and design considerations', '• Form, name types and structure are key', '• Consider the user group', '• Think about context of use'),
        page(2, 'Research and design considerations', '• Can be combined with speech and touch input', '• Needs a lot of training data', '• Works poorly in noise'),
        page(3, 'Activity', '• Sketch icons for a digital camera', '• Compare them with a partner', '• Discuss the differences'),
        page(4, 'Affordances', '• Refers to an attribute of an object that allows people to know how to use it', '• For example a mouse button invites pushing')
    ].join('\n');
    const cards = S.allCards(text);
    assert.ok(!cards.some((c) => /research and design|activity/i.test(c.answer) || /research and design|activity/i.test(c.text)), JSON.stringify(cards));
    assert.ok(cards.some((c) => c.answer === 'Affordances'));
});

test('"Idea: ..." 같은 머리말은 용어가 아니라서 정답이 되는 문제를 만들지 않는다', () => {
    const text = [
        page(1, 'Positional Encoding', '• Idea: Add temporal information to word embedding', '• Goal: Keep the order of the words', '• Problem: Attention ignores the order of tokens',
            '• Self-attention: every token looks at every other token in one step'),
        page(2, 'Other slide', '• first item of the other slide', '• second item of the other slide', '• third item of the other slide', '• fourth item of the other slide'),
    ].join('\n');
    const answers = S.allCards(text).filter((c) => c.kind === 'term').map((c) => c.answer);
    assert.deepEqual(answers, ['Self-attention']);
});

test('참고문헌 줄과 되풀이되는 이름표("Recap", "Use case")는 문제로 나오지 않는다', () => {
    const ref = '[1] Su et al., RoFormer: Enhanced Transformer with Rotary Position Embedding, ACM Neurocomputing 2023';
    const text = [
        page(1, 'Architecture', '• Recap: positional encoding with sine and cosine functions in the original Transformer, to capture distance', '• Rotary Position Embedding imposes positional information better', 'LLaMA-3: Architecture ' + ref),
        page(2, 'Training', '• Recap: the same objective as the previous model, but trained on much more data', '• Use case: generation tasks such as writing a summary of the input document', '• Use case: discriminative tasks such as classification of the input document',
            '• Warm-up: increase the learning rate linearly during the first steps of training'),
        page(3, 'Evaluation 82 [1] Grattafiori et al., The Llama 3 Herd of Models., arXiv:24.07', '• item one of the slide', '• item two of the slide', '• item three of the slide', '• item four of the slide'),
    ].join('\n');
    const cards = S.allCards(text);
    const answers = cards.filter((c) => c.kind === 'term').map((c) => c.answer);
    assert.deepEqual(answers, ['Warm-up']);
    assert.ok(!cards.some((c) => /et al|arXiv/.test(c.text + c.sentence)), JSON.stringify(cards));
});
test('규격만 늘어놓은 값은 뜻이 아니라서 "용어: 값" 문제가 되지 못한다', () => {
    const text = page(1, 'DeepSeek', '• Transformers with Mixture-of-Experts – 37B active param. (total: 671B)', '• Context: 128K tokens', '• Pre-trained on a large multilingual corpus of text and code', '• Kernel: a small function that runs on the accelerator and processes many elements at once');
    assert.deepEqual(S.allCards(text).filter((c) => c.kind === 'term').map((c) => c.answer), ['Kernel']);
});
test('뒤를 줄인 예시 나열("URL, document, line-level, …")은 뜻이 아니라서 문제가 되지 못한다', () => {
    const text = page(1, 'Data pipeline', '• De-duplication: URL, document, line-level, …', '• PII removal: URL, name, phone, email address', '• Filtering: remove pages whose quality score is below a threshold chosen by the team', '• Tokenizer: converts raw text into a sequence of integer identifiers for the model');
    assert.deepEqual(S.allCards(text).filter((c) => c.kind === 'term').map((c) => c.answer), ['Filtering', 'Tokenizer']);
});

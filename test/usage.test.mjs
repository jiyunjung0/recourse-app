// usage_log/Code.gs 를 가짜 SpreadsheetApp 위에서 실행해 본다 (실제 구글 시트에서는 확인하지 않는다)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

function load({ noUsage = false, empty = false, broken = false } = {}) {
    const rows = [], created = [], opened = [];
    const sheet = { appendRow: (r) => rows.push(r), getLastRow: () => (empty ? rows.length : 1) };
    const book = { getSheetByName: () => (noUsage ? null : sheet), insertSheet: (name) => { created.push(name); return sheet; } };
    const ctx = {
        LockService: { getScriptLock: () => ({ waitLock() {}, releaseLock() {} }) },
        SpreadsheetApp: {
            getActive: () => { if (broken) throw new Error('no spreadsheet'); return book; },
            openById: (id) => { opened.push(id); return book; }
        },
        ContentService: { MimeType: { JSON: 'json' }, createTextOutput: (t) => ({ setMimeType: () => JSON.parse(t) }) }
    };
    vm.createContext(ctx);
    vm.runInContext(readFileSync(new URL('../usage_log/Code.gs', import.meta.url), 'utf8'), ctx);
    return { ctx, rows, created, opened };
}
const send = (ctx, body) => ctx.doPost({ postData: { contents: typeof body === 'string' ? body : JSON.stringify(body) } });
const GOOD = { action: 'event', uid: 'u-12345678', session: 's1', event: 'report_done', token: 'c1', detail: 'app;round=1', device: 'mobile' };

async function track(hostname) {
    const sent = [];
    const listeners = [];
    const store = new Map();
    const context = {
        window: {}, location: { hostname, search: '' }, document: { referrer: '' }, navigator: { userAgent: 'Mozilla/5.0 (iPhone) Mobile' },
        addEventListener: (type, fn) => listeners.push([type, fn]), removeEventListener: (type, fn) => { const i = listeners.findIndex((l) => l[1] === fn); if (i >= 0) listeners.splice(i, 1); },
        localStorage: { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) },
        sessionStorage: { getItem: () => null, setItem() {} },
        crypto: { randomUUID: () => 'uuid-1234-abcd' },
        fetch: (url, options) => { sent.push({ url, options }); return Promise.resolve({}); },
        URLSearchParams, Promise, JSON, Object, Date, Math
    };
    context.window = context;
    context.window.READD_CONFIG = { APPS_SCRIPT_URL: 'https://script.google.com/macros/s/x/exec' };
    vm.createContext(context);
    vm.runInContext(readFileSync(new URL('../public/api.js', import.meta.url), 'utf8'), context);
    await context.ReadAd.track('report_done', 'c1', 'app;round=1');
    return { sent, listeners, ReadAd: context.ReadAd, store };
}

test('앱은 배포 주소에서는 기록을 시트로 보내고, localhost에서는 보내지 않는다', async () => {
    const live = await track('re-course.example.app');
    assert.equal(live.ReadAd.live, true);
    assert.equal(live.sent.length, 1);
    const body = JSON.parse(live.sent[0].options.body);
    assert.deepEqual([body.action, body.event, body.token, body.detail, body.device], ['event', 'report_done', 'c1', 'app;round=1', 'mobile']);
    assert.equal(live.sent[0].options.mode, 'no-cors');
    for (const name of ['subject', 'material', 'email', 'name']) assert.ok(!(name in body), name);
    for (const host of ['localhost', '127.0.0.1', '']) {
        const local = await track(host);
        assert.equal(local.ReadAd.live, false, host);
        assert.equal(local.sent.length, 0, host);
    }
});
test('방문은 화면을 누르거나 스크롤하는 등의 조작이 있을 때만 한 번 기록한다 (자동 미리보기는 세지 않는다)', async () => {
    const page = await track('re-course.example.app');
    page.sent.length = 0;
    page.ReadAd.trackVisitOnce();
    assert.equal(page.sent.length, 0, '열기만 한 방문은 기록하지 않는다');
    assert.ok(page.listeners.length >= 4);
    const fire = page.listeners[0][1];
    fire();
    fire();
    await Promise.resolve();
    assert.equal(page.sent.length, 1);
    assert.equal(JSON.parse(page.sent[0].options.body).event, 'visit');
    assert.equal(page.listeners.length, 0, '기록한 뒤에는 조작을 더 기다리지 않는다');
});
test('정상 기록은 7칸으로 저장된다', () => {
    const { ctx, rows } = load();
    assert.deepEqual(send(ctx, GOOD), { ok: true });
    assert.equal(rows[0].length, 7);
    assert.deepEqual(JSON.parse(JSON.stringify(rows[0].slice(1))), ['u-12345678', 's1', 'report_done', 'c1', 'app;round=1', 'mobile']);
});
test('모르는 동작, 잘못된 번호, 다른 요청, 깨진 글, 너무 긴 글은 버린다', () => {
    const { ctx, rows } = load();
    for (const body of [{ ...GOOD, event: 'x' }, { ...GOOD, uid: '' }, { ...GOOD, uid: '=1+1111111' }, { ...GOOD, action: 'signup' }, 'not json', 'a'.repeat(3000)]) {
        assert.equal(send(ctx, body).ok, false);      // 깨진 글은 이유가 함께 오기도 한다
    }
    assert.equal(rows.length, 0);
});
test('수식으로 실행될 수 있는 값은 글자로 저장한다', () => {
    const { ctx, rows } = load();
    send(ctx, { ...GOOD, detail: '=IMPORTXML("http://x")', session: '+1' });
    assert.ok(rows[0][5].startsWith("'="));
    assert.equal(rows[0][2], "'+1");
});
test('usage 탭이 없으면 만들고 머리글을 먼저 넣는다 (setup을 안 해도 기록이 쌓인다)', () => {
    const { ctx, rows, created } = load({ noUsage: true, empty: true });
    assert.deepEqual(send(ctx, GOOD), { ok: true });
    assert.deepEqual(created, ['usage']);
    assert.deepEqual(JSON.parse(JSON.stringify(rows[0])), JSON.parse(JSON.stringify(ctx.HEADER)));
    assert.equal(rows[1][1], 'u-12345678');
});
test('SHEET_ID가 있으면 그 시트를 열고, 없으면 붙어 있는 시트를 쓴다', () => {
    const withId = load();
    withId.ctx.SHEET_ID = 'sheet-id-abc';
    assert.deepEqual(send(withId.ctx, GOOD), { ok: true });
    assert.deepEqual(withId.opened, ['sheet-id-abc']);
    const without = load();
    assert.deepEqual(send(without.ctx, GOOD), { ok: true });
    assert.deepEqual(without.opened, []);
});
test('시트를 열지 못하면 이유를 짧게 돌려준다', () => {
    const { ctx } = load({ broken: true });
    const answer = send(ctx, GOOD);
    assert.equal(answer.ok, false);
    assert.match(answer.error, /no spreadsheet/);
    assert.ok(answer.error.length <= 120);
});
test('사람 수 수식은 결과가 없을 때 0이 되는 모양이다', () => {
    const { ctx } = load();
    const formula = ctx.usersWith_('report_done');
    assert.ok(formula.startsWith('=IFERROR(ROWS(UNIQUE(FILTER(') && formula.endsWith('0)'));
    assert.ok(!formula.includes('COUNTUNIQUE'));
});

test('사용법을 닫은 기록(guide_close)과 다시 연 기록(guide_open)도 받는다', () => {
    const { ctx, rows } = load();
    assert.equal(send(ctx, { ...GOOD, event: 'guide_close', token: '', detail: 'how=skip;at=2' }).ok, true);
    assert.equal(send(ctx, { ...GOOD, event: 'guide_open', token: '', detail: 'button' }).ok, true);
    assert.deepEqual(rows.map((r) => [r[3], r[5]]), [['guide_close', 'how=skip;at=2'], ['guide_open', 'button']]);
});

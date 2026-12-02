// usage_log/Code.gs 를 가짜 SpreadsheetApp 위에서 실행해 본다 (실제 구글 시트에서는 확인하지 않는다)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

function load() {
    const rows = [];
    const ctx = {
        LockService: { getScriptLock: () => ({ waitLock() {}, releaseLock() {} }) },
        SpreadsheetApp: { getActive: () => ({ getSheetByName: () => ({ appendRow: (r) => rows.push(r) }) }) },
        ContentService: { MimeType: { JSON: 'json' }, createTextOutput: (t) => ({ setMimeType: () => JSON.parse(t) }) }
    };
    vm.createContext(ctx);
    vm.runInContext(readFileSync(new URL('../usage_log/Code.gs', import.meta.url), 'utf8'), ctx);
    return { ctx, rows };
}
const send = (ctx, body) => ctx.doPost({ postData: { contents: typeof body === 'string' ? body : JSON.stringify(body) } });
const GOOD = { action: 'event', uid: 'u-12345678', session: 's1', event: 'report_done', token: 'c1', detail: 'app;round=1', device: 'mobile' };

test('정상 기록은 7칸으로 저장된다', () => {
    const { ctx, rows } = load();
    assert.deepEqual(send(ctx, GOOD), { ok: true });
    assert.equal(rows[0].length, 7);
    assert.deepEqual(JSON.parse(JSON.stringify(rows[0].slice(1))), ['u-12345678', 's1', 'report_done', 'c1', 'app;round=1', 'mobile']);
});
test('모르는 동작, 잘못된 번호, 다른 요청, 깨진 글, 너무 긴 글은 버린다', () => {
    const { ctx, rows } = load();
    for (const body of [{ ...GOOD, event: 'x' }, { ...GOOD, uid: '' }, { ...GOOD, uid: '=1+1111111' }, { ...GOOD, action: 'signup' }, 'not json', 'a'.repeat(3000)]) {
        assert.deepEqual(send(ctx, body), { ok: false });
    }
    assert.equal(rows.length, 0);
});
test('수식으로 실행될 수 있는 값은 글자로 저장한다', () => {
    const { ctx, rows } = load();
    send(ctx, { ...GOOD, detail: '=IMPORTXML("http://x")', session: '+1' });
    assert.ok(rows[0][5].startsWith("'="));
    assert.equal(rows[0][2], "'+1");
});
test('사람 수 수식은 결과가 없을 때 0이 되는 모양이다', () => {
    const { ctx } = load();
    const formula = ctx.usersWith_('report_done');
    assert.ok(formula.startsWith('=IFERROR(ROWS(UNIQUE(FILTER(') && formula.endsWith('0)'));
    assert.ok(!formula.includes('COUNTUNIQUE'));
});

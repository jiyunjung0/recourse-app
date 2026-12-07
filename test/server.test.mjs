// public/server.js 의 생성 요청: 서버에 닿기 전에 끊기면 한 번 더 보내고, 시간 초과나 서버 응답은 다시 보내지 않는다
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

function load(answers) {
    const calls = [];
    const context = {
        window: {}, location: { origin: 'https://recourse.example' },
        localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
        AbortController, URL, Promise, JSON, Object, Date, Math, Array,
        setTimeout: (fn) => { fn(); return 0; }, clearTimeout() {}, setInterval: () => 0, clearInterval() {},
        fetch: (url, options) => { calls.push(url); const next = answers.shift(); return typeof next === 'function' ? next() : Promise.resolve(next); }
    };
    context.window = context;
    context.window.READD_CONFIG = { SERVER_URL: '' };
    vm.createContext(context);
    vm.runInContext(readFileSync(new URL('../public/server.js', import.meta.url), 'utf8'), context);
    return { server: context.RecourseServer, calls };
}
const ok = { status: 200, ok: true, json: () => Promise.resolve({ ok: true, headlines: [], quiz: [] }) };
const dropped = () => Promise.reject(new TypeError('Load failed'));
const timedOut = () => { const e = new Error('aborted'); e.name = 'AbortError'; return Promise.reject(e); };

test('요청이 서버에 닿기 전에 끊기면 한 번 더 보내 결과를 받는다', async () => {
    const { server, calls } = load([dropped, ok]);
    const res = await server.generate({ material: 'x' });
    assert.ok(res.data);
    assert.equal(calls.length, 2);
});

test('두 번 다 끊기면 그만두고 이유를 돌려준다', async () => {
    const { server, calls } = load([dropped, dropped, ok]);
    const res = await server.generate({ material: 'x' });
    assert.equal(res.reason, '서버의 응답을 받지 못했습니다');
    assert.equal(calls.length, 2);
});

test('시간 초과와 서버의 오류 응답은 다시 보내지 않는다', async () => {
    const a = load([timedOut, ok]);
    assert.ok((await a.server.generate({ material: 'x' })).reason);
    assert.equal(a.calls.length, 1);
    const b = load([{ status: 500, ok: false, json: () => Promise.resolve({ ok: false, error: 'server_error' }) }, ok]);
    assert.ok((await b.server.generate({ material: 'x' })).reason);
    assert.equal(b.calls.length, 1);
});

import assert from 'node:assert/strict';
import { test } from 'node:test';
import { DISPATCH_URL, RETRY_DELAYS_MS, runTick } from '../src/dispatch.js';

const TOKEN = 'test-anahtari-gizli';
const MORNING = Date.parse('2026-12-29T05:30:00Z');
const OPENING_AND_NEWS = Date.parse('2026-12-29T07:20:00Z');

/** Ağsız ortam: `replies` sırayla döner (Error ise fırlatılır). */
function setup(replies = []) {
  const calls = [];
  const waits = [];
  const logs = [];
  const add = (level) => (entry) => logs.push({ level, ...entry });
  return {
    calls,
    waits,
    logs,
    deps: {
      fetch: async (url, init) => {
        calls.push({ url, init, body: JSON.parse(init.body) });
        const reply = replies.shift();
        if (!reply) throw new Error('beklenmeyen istek');
        if (reply instanceof Error) throw reply;
        return reply;
      },
      sleep: async (ms) => void waits.push(ms),
      now: () => MORNING + 1_500,
      log: { info: add('info'), warn: add('warn'), error: add('error') },
    },
  };
}
const live = { DRY_RUN: '0', GITHUB_TOKEN: `${TOKEN}\n` };
const accepted = () => new Response('{"workflow_run_id": 42}', { status: 200 });
const status = (code, headers) => new Response('{"message":"hata"}', { status: code, headers });

test('kuru çalışma: yalnız kayıt, istek yok; varsayılan da budur', async () => {
  for (const DRY_RUN of ['1', undefined, '', 'false']) {
    const t = setup();
    await runTick(MORNING, { DRY_RUN, GITHUB_TOKEN: TOKEN }, t.deps);
    assert.equal(t.calls.length, 0);
    assert.deepEqual(t.logs, [
      {
        level: 'info', event: 'dry-run', slot: '30 5 * * 1-5', command: 'morning-report',
        scheduledAt: '2026-12-29T05:30:00.000Z', lagMs: 1_500,
      },
    ]);
  }
});

test('gerçek mod: doğru adres, dal ve girdiler; koşu numarası kayda geçer', async () => {
  const t = setup([accepted()]);
  await runTick(MORNING, live, t.deps);
  assert.equal(t.calls[0].url, DISPATCH_URL);
  assert.equal(t.calls[0].init.method, 'POST');
  assert.equal(t.calls[0].init.headers.Authorization, `Bearer ${TOKEN}`);
  assert.deepEqual(t.calls[0].body, {
    ref: 'master',
    inputs: { command: 'morning-report', slot: '30 5 * * 1-5', scheduled_at: '2026-12-29T05:30:00.000Z' },
  });
  assert.equal(t.logs[0].runId, '42');
});

test('dilim olmayan dakikada hiçbir şey yapılmaz', async () => {
  const t = setup();
  await runTick(Date.parse('2026-12-29T05:35:00Z'), live, t.deps);
  assert.deepEqual([t.calls.length, t.logs.length], [0, 0]);
});

test('5xx ve ağ hatasında üstel beklemeyle yeniden dener', async () => {
  const t = setup([status(502), new Error('zaman aşımı'), accepted()]);
  await runTick(MORNING, live, t.deps);
  assert.equal(t.calls.length, 3);
  assert.deepEqual(t.waits, RETRY_DELAYS_MS.slice(0, 2));
});

test('deneme sayısı sınırlı; sonunda hata görünür', async () => {
  const t = setup([status(503), status(503), status(503), status(503)]);
  await assert.rejects(runTick(MORNING, live, t.deps), /30 5 \* \* 1-5/);
  assert.equal(t.calls.length, 4);
  assert.equal(t.logs.at(-1).event, 'failed');
});

test('401/403/404/422 yeniden denenmez', async () => {
  for (const code of [401, 403, 404, 422]) {
    const t = setup([status(code)]);
    await assert.rejects(runTick(MORNING, live, t.deps));
    assert.equal(t.calls.length, 1);
    assert.match(t.logs[0].reason, new RegExp(`HTTP ${code}`));
  }
});

test('hız sınırı: retry-after kadar, başlık yoksa en az 1 dk beklenir; çok uzunsa vazgeçilir', async () => {
  const t = setup([status(403, { 'retry-after': '30' }), status(429), accepted()]);
  await runTick(MORNING, live, t.deps);
  assert.deepEqual(t.waits, [30_000, 60_000]);
  const long = setup([status(429, { 'retry-after': '3600' })]);
  await assert.rejects(runTick(MORNING, live, long.deps));
  assert.deepEqual(long.waits, []);
});

test('bir dilimin hatası ötekini durdurmaz', async () => {
  const t = setup([status(422), accepted()]);
  await assert.rejects(runTick(OPENING_AND_NEWS, live, t.deps));
  assert.deepEqual(t.calls.map((c) => c.body.inputs.command), ['opening', 'news-stream']);
  assert.deepEqual(t.logs.map((l) => l.event), ['failed', 'dispatched']);
});

test('anahtar yoksa istek atılmaz, hata görünür', async () => {
  const t = setup();
  await assert.rejects(runTick(MORNING, { DRY_RUN: '0' }, t.deps));
  assert.equal(t.calls.length, 0);
  assert.match(t.logs[0].reason, /GITHUB_TOKEN/);
});

test('anahtar hiçbir kayda ya da hataya girmez', async () => {
  const echo = () => new Response(`Bearer ${TOKEN}`, { status: 500 });
  const t = setup([echo(), new Error(`başlık: ${TOKEN}`), echo(), echo()]);
  const err = await runTick(MORNING, live, t.deps).catch((e) => e);
  assert.ok(err instanceof Error);
  assert.ok(!`${err.stack}${JSON.stringify(t.logs)}`.includes(TOKEN));
  assert.ok(JSON.stringify(t.logs).includes('***'));
});

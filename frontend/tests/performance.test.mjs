import { test } from 'node:test';
import assert from 'node:assert/strict';
import { build } from 'esbuild';

const bundle = await build({ entryPoints: ['src/services/performance.ts'], bundle: true, write: false, format: 'esm', platform: 'node' });
const { loadPerformance, loadTradeCsv, virtualTradesCsv } = await import('data:text/javascript;base64,' + Buffer.from(bundle.outputFiles[0].text).toString('base64'));
const metrics = (count = 164) => ({ total_metrics: { total_trades: count, total_profit: -13269.02, win_rate: 35.37, risk_reward_ratio: .86, profit_factor: .47, max_consecutive_losses: 22, mdd: .14, cagr: -.46, initial_capital: 10000000 }, strategy_metrics: {} });

test('virtual and real summaries use separate endpoints and preserve totals', async t => {
  const urls = [];
  t.mock.method(globalThis, 'fetch', async url => { urls.push(url); return Response.json(metrics(url.includes('/virtual/') ? 164 : 11)); });
  assert.equal((await loadPerformance('https://example.test', 'virtual', null)).total_metrics.total_trades, 164);
  assert.equal((await loadPerformance('https://example.test', 'real', 50000)).total_metrics.total_trades, 11);
  assert.deepEqual(urls, ['https://example.test/api/virtual/performance', 'https://example.test/api/performance?initial_capital=50000']);
});

test('HTTP errors are visible and a retry can recover', async t => {
  let fail = true;
  t.mock.method(globalThis, 'fetch', async () => fail ? new Response('', { status: 503 }) : Response.json(metrics()));
  await assert.rejects(loadPerformance('', 'virtual', null), /HTTP 503/);
  fail = false;
  assert.equal((await loadPerformance('', 'virtual', null)).total_metrics.total_trades, 164);
});

test('network errors do not become an empty portfolio', async t => {
  t.mock.method(globalThis, 'fetch', async () => { throw new TypeError('fetch failed'); });
  await assert.rejects(loadPerformance('', 'virtual', null), /연결하지 못했습니다/);
});

test('malformed metric responses are rejected before rendering', async t => {
  for (const data of [{}, { ...metrics(), total_metrics: { ...metrics().total_metrics, total_profit: null } }, { ...metrics(), strategy_metrics: { bad: {} } }]) {
    const mock = t.mock.method(globalThis, 'fetch', async () => Response.json(data));
    await assert.rejects(loadPerformance('', 'virtual', null), /응답 형식/);
    mock.mock.restore();
  }
});

test('valid empty summaries remain distinguishable from failures', async t => {
  t.mock.method(globalThis, 'fetch', async () => Response.json(metrics(0)));
  assert.equal((await loadPerformance('', 'virtual', null)).total_metrics.total_trades, 0);
});

test('invalid initial capital is rejected without a network request', async t => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => { throw Error('unexpected fetch'); });
  for (const capital of [0, -1, NaN, Infinity]) await assert.rejects(loadPerformance('', 'virtual', capital), /초기 투자금/);
  assert.equal(fetch.mock.callCount(), 0);
});

test('virtual CSV contains virtual history, preserves losses and escapes text', async t => {
  const urls = [];
  t.mock.method(globalThis, 'fetch', async url => { urls.push(url); return Response.json([{ ticker: 'AAPL', profit_loss: -12.5, setup: '=SUM(1,2)', note: 'a,"b"' }]); });
  const csv = await loadTradeCsv('https://example.test', 'virtual');
  assert.deepEqual(urls, ['https://example.test/api/virtual/history']);
  assert.ok(csv.startsWith('\uFEFF'));
  assert.ok(csv.includes('"-12.5"'));
  assert.ok(csv.includes('"\'=SUM(1,2)"'));
  assert.ok(csv.includes('"a,""b"""'));
  assert.ok(virtualTradesCsv([{ ticker: 'A' }, { ticker: 'B', extra: 3 }]).includes('"extra"'));
});

test('real CSV retains the existing export endpoint', async t => {
  t.mock.method(globalThis, 'fetch', async url => {
    assert.equal(url, 'https://example.test/api/trades/export');
    return new Response('ticker,profit_loss\nREAL,2');
  });
  assert.equal(await loadTradeCsv('https://example.test', 'real'), 'ticker,profit_loss\nREAL,2');
});

test('cancelled requests reject instead of hanging', async t => {
  t.mock.method(globalThis, 'fetch', async (_url, { signal }) => {
    signal.throwIfAborted();
    return new Promise((_resolve, reject) => signal.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')), { once: true }));
  });
  const controller = new AbortController();
  const pending = loadPerformance('', 'virtual', null, controller.signal);
  controller.abort();
  await assert.rejects(pending, /취소/);
});

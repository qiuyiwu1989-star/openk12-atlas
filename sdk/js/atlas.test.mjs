import test from 'node:test';
import assert from 'node:assert/strict';
import {Atlas, AtlasHTTPError} from './atlas.mjs';

const base = 'https://example.test/base/v1';
const index = {
  fields:['id', 'statement', 'subject', 'from', 'to', 'deprecated', 'terms'],
  rows:[['ca_old', '加法', '数学', 1, 2, true, '合起来'],
        ['ca_now', '加法', '数学', 1, 2, false, '合起来']]
};

test('所有目录、单项与下载均从配置的 API 根路径读', async t => {
  t.mock.method(globalThis, 'fetch', async url => {
    const route = new URL(url).pathname;
    return /\.(zip|csv|xlsx)$/.test(route) ? new Response(Uint8Array.of(0, 255)) : Response.json({route});
  });
  const atlas = new Atlas(base);
  for (const [call, path] of [
    [atlas.index(), 'index'], [atlas.capability('ca_now'), 'capabilities/ca_now'],
    [atlas.subject('info-tech'), 'subjects/info-tech'], [atlas.grade(12), 'grades/12'],
    [atlas.volume('book-1'), 'lessons/book-1'], [atlas.manifest(), 'download/manifest'],
    [atlas.tables(), 'download/tables/index'], [atlas.path('ca_now'), 'paths/ca_now'], [atlas.monitoring(), 'monitoring'], [atlas.lessons(), 'lessons/index']
  ]) assert.equal((await call).route, '/base/v1/' + path + '.json');
  assert.deepEqual(await atlas.table('math', 'xlsx'), Uint8Array.of(0, 255));
  assert.throws(() => atlas.table('math', 'html'), TypeError);
  assert.deepEqual(await atlas.download('lessons.zip'), Uint8Array.of(0, 255));
});

test('按常用说法搜索并排除弃用项；同时发起的查询共用索引，失败可重试', async t => {
  let calls = 0;
  t.mock.method(globalThis, 'fetch', async () => {
    if (++calls === 1) return new Response(null, {status:503});
    return Response.json(index);
  });
  const atlas = new Atlas(base);
  assert.deepEqual(await atlas.search('  '), []);
  await assert.rejects(atlas.search('合起来'), e => e instanceof AtlasHTTPError && e.status === 503);
  const [terms, byId] = await Promise.all([atlas.search('合起来'), atlas.search('ca_NOW')]);
  assert.deepEqual(terms.map(x => x.id), ['ca_now']);
  assert.deepEqual(byId, terms);
  assert.equal(calls, 2);
});

test('无效参数、HTTP 错误和坏 JSON 对调用方可见', async t => {
  const atlas = new Atlas(base);
  assert.throws(() => atlas.grade(0), RangeError);
  assert.throws(() => atlas.capability(''), TypeError);
  assert.throws(() => atlas.volume('other/book'), TypeError);
  assert.throws(() => atlas.download('/another-file.txt'), TypeError);
  await assert.rejects(atlas.search('数学', 0), TypeError);
  t.mock.method(globalThis, 'fetch', async url => url.endsWith('index.json') ?
    new Response('not json') : new Response(null, {status:404}));
  await assert.rejects(atlas.index(), SyntaxError);
  await assert.rejects(atlas.volume('unknown'), e => e.status === 404);
});

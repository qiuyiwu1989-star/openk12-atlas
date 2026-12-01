// node tests/companion/check-examples.cjs <生成的 api/v1 目录>
const assert = require('node:assert/strict');
const { readFile } = require('node:fs/promises');
const { join } = require('node:path');
const { createWalk } = require('../../apps/companion/route.js');
const cases = require('./examples.json');

async function check() {
  const api = process.argv[2];
  if (!api) throw Error('请提供包含 capabilities/ 的 API 目录。');
  const load = async id => JSON.parse(await readFile(join(api, 'capabilities', id + '.json'), 'utf8'));
  for (const item of cases) {
    const walk = createWalk(load);
    const q = await walk.start({ id: item.id });
    assert.equal(q.type, 'question', item.id);
    const p = await walk.answer({ id: q.id, option: item.wrong });
    assert.equal(p.id, item.target, item.id);
    const route = await walk.answer({ id: p.id, option: item.answer });
    assert.equal(route.reason, 'correct', item.id);
    assert.deepEqual(route.steps.map(x => x.id), [p.id, q.id]);
    assert.ok(route.steps.every(x => x.probes.length && x.ifStuck));
    console.log(item.subject, q.id, item.wrong, '→', p.id, item.answer, '→', route.reason);
  }
}
check().catch(error => { console.error(error); process.exitCode = 1; });

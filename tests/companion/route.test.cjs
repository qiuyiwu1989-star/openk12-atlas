const assert = require('node:assert/strict');
const test = require('node:test');
const { createWalk } = require('../../apps/companion/route.js');

const ready = 'AI 共创版·已交叉审定';
function cap(id, target) {
  return {
    id, statement: id, prerequisites: [], assess: { prompt: '你是怎么想的？' },
    diagnostics: { status: ready, items: [{ type: 'choice', stem: '选一个', options: { A: '甲', B: '乙', C: '丙' },
      answer: 'A', distractors: { B: { why: '换个角度想一想', prereq: target }, C: { why: '可以再试试', prereq: null } } }] }
  };
}
function graph(...caps) {
  return createWalk(async id => caps.find(c => c.id === id));
}
test('根据所选错误选项前往不同的能力点，逆序给出练习路线', async () => {
  const root = cap('ca_root', 'ca_a');
  root.diagnostics.items[0].distractors.C.prereq = 'ca_b';
  for (const [option, target] of [['B', 'ca_a'], ['C', 'ca_b']]) {
    const run = graph(root, cap(target));
    const q = await run.start({ id: root.id });
    assert.equal(q.type, 'question');
    assert.equal(q.answer, undefined);
    const next = await run.answer({ id: root.id, option });
    assert.equal(next.id, target);
    const route = await run.answer({ id: target, option: 'A' });
    assert.equal(route.reason, 'correct');
    assert.deepEqual(route.steps.map(n => n.id), [target, root.id]);
    assert.ok(route.steps.every(n => n.probes.length && n.ifStuck));
  }
});
test('跳过没有已审定选择题的节点；第二套可补第一套', async () => {
  const a = cap('ca_a', 'ca_b'), b = cap('ca_b'), c = cap('ca_c');
  b.diagnostics.status = 'Codex 草稿·待审';
  b.companion = { status: 'AI 共创版·待审', probes: ['待审'], ifStuck: '待审' };
  b.prerequisites = [{ id: 'ca_c', statement: '第三步', strength: 'hard' }];
  c.diagnostics2 = c.diagnostics;
  c.diagnostics = null;
  const run = graph(a, b, c);
  await run.start({ id: a.id });
  const next = await run.answer({ id: a.id, option: 'B' });
  assert.equal(next.step, 3);
  assert.equal(next.id, c.id);
  const result = await run.answer({ id: c.id, option: 'C' });
  assert.equal(result.reason, 'noMapping');
  assert.deepEqual(result.steps.map(n => n.result), ['practice', 'skipped', 'practice']);
  assert.ok(!JSON.stringify(result).includes('待审'));
});
test('重复节点、缺失文件和六步上限都能结束', async () => {
  const a = cap('ca_a', 'ca_a');
  const cycle = graph(a);
  await cycle.start({ id: a.id });
  assert.equal((await cycle.answer({ id: a.id, option: 'B' })).reason, 'cycle');
  assert.equal((await cycle.start({ id: 'ca_missing' })).reason, 'missing');
  const caps = Array.from({ length: 7 }, (_, i) => cap('ca_' + i, 'ca_' + (i + 1)));
  const run = graph(...caps);
  await run.start({ id: 'ca_0' });
  let res;
  for (let i = 0; i < 6; i++) res = await run.answer({ id: 'ca_' + i, option: 'B' });
  assert.equal(res.reason, 'limit');
  assert.equal(res.steps.length, 6);
});
test('网络中断可用相同选项重试，拒绝过期或无效的作答', async () => {
  let fail = true;
  const run = createWalk(async id => {
    if (id === 'ca_b' && fail) throw Error('offline');
    return cap(id, 'ca_b');
  });
  await run.start({ id: 'ca_a' });
  const input = { id: 'ca_a', option: 'B' };
  await assert.rejects(run.answer(input), /offline/);
  fail = false;
  assert.equal((await run.answer(input)).id, 'ca_b');
  await assert.rejects(run.answer(input), /当前题目/);
  await assert.rejects(run.answer({ id: 'ca_b', option: 'Z' }), /当前题目/);
});

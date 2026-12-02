const assert = require('node:assert/strict');
const test = require('node:test');
const { createWalk } = require('../../apps/companion/route.js');

const ready = 'AI 共创版·已交叉审定';
function cap(id, prerequisites = []) {
  return { id, statement: id, prerequisites: prerequisites.map(id => ({id, statement:id})),
    diagnostics: {status:ready,items:[{type:'choice',stem:id,options:{A:'甲',B:'乙'},answer:'A',
      distractors:{B:{why:'可能看错条件',prereq:prerequisites[1]}}}]} };
}

test('并列原因优先包含原标注，各用自己的题确认，答对排除',async()=>{
  const ids=['ca_first','ca_second','ca_third'];
  const source=[cap('ca_root',ids),...ids.map(id=>cap(id))];
  const walk=createWalk(async id=>source.find(c=>c.id===id));
  const start=await walk.start({id:'ca_root'});
  assert.equal(start.answer,undefined);
  const second=await walk.answer({id:'ca_root',option:'B'});
  assert.equal(second.stem,'ca_second');
  assert.deepEqual(second.candidates.map(x=>x.id),['ca_second','ca_first',undefined]);
  const first=await walk.answer({id:second.id,option:'A'});
  assert.equal(first.stem,'ca_first');
  const final=await walk.answer({id:first.id,option:'B'});
  assert.equal(final.reason,'practice');
  assert.deepEqual(final.steps.map(s=>s.id),['ca_first']);
  assert.equal(final.trail.length,3);
});
test('确认题答对、档案缺失、两套无可用题时均不加入路线',async()=>{
  const root=cap('ca_root',['ca_one']);
  for(const reason of ['unconfirmed','missing','noQuestion']){
    const one=cap('ca_one');
    if(reason==='noQuestion')one.diagnostics.status='Codex 草稿·待审';
    const walk=createWalk(async id=>id===root.id?root:reason==='missing'?null:one);
    await walk.start({id:root.id});
    let end=await walk.answer({id:root.id,option:'B'});
    if(end.type==='question')end=await walk.answer({id:end.id,option:'A'});
    assert.equal(end.reason,reason);
    assert.deepEqual(end.steps,[]);
  }
});
test('加载失败可重试，第二套可确认，自环不入选',async()=>{
  let fail=true;
  const root=cap('ca_root',['ca_root','ca_one']);
  const one=cap('ca_one');
  one.diagnostics2=one.diagnostics; one.diagnostics=null;
  const walk=createWalk(async id=>{
    if(id===one.id && fail)throw Error('offline');
    return id===one.id?one:root;
  });
  await walk.start({id:root.id});
  const input={id:root.id,option:'B'};
  await assert.rejects(walk.answer(input),/offline/);
  fail=false;
  const next=await walk.answer(input);
  assert.equal(next.id,one.id);
  await assert.rejects(walk.answer(input),/当前题目/);
  assert.equal((await walk.answer({id:one.id,option:'B'})).steps.length,1);
  await walk.start({id:root.id});
  assert.deepEqual((await walk.answer({id:root.id,option:'A'})).steps,[]);
});

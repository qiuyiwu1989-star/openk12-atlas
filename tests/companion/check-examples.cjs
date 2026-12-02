// node tests/companion/check-examples.cjs <生成的 api/v1 目录>
const assert = require('node:assert/strict');
const { readFile } = require('node:fs/promises');
const { join } = require('node:path');
const { createWalk } = require('../../apps/companion/route.js');
const cases = require('./examples.json');
async function check(){
  const load=async id=>JSON.parse(await readFile(join(process.argv[2],'capabilities',id+'.json'),'utf8'));
  for(const demo of cases){
    for(const confirmWrong of [true,false]){
      const walk=createWalk(load);
      let q=await walk.start({id:demo.id});
      q=await walk.answer({id:q.id,option:demo.wrong});
      assert.equal(q.id,demo.target,demo.id);
      assert.ok(q.candidates.length<=3 && q.candidates.some(c=>c.kind==='other'));
      const expected=[];
      while(q.type==='question'){
        const c=await load(q.id);
        const item=[...(c.diagnostics?.items||[]),...(c.diagnostics2?.items||[])].find(i=>i.stem===q.stem);
        assert.ok(item);
        const wrong=confirmWrong && q.id===demo.target;
        const option=wrong?Object.keys(item.options).find(k=>k!==item.answer):item.answer;
        if(wrong)expected.push(q.id);
        q=await walk.answer({id:q.id,option});
      }
      assert.deepEqual(q.steps.map(s=>s.id),expected,demo.id);
    }
    console.log(demo.subject,demo.id,'已核验排除与加入');
  }
}
check().catch(error=>{console.error(error);process.exitCode=1;});

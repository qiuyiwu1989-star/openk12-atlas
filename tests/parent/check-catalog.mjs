// Node 22.12+。参数为 A1 构建的 api/v1 目录。
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { catalog, targets, goal, conversation } from '../../apps/parent/content.js';
const v1=process.argv[2];
if(!v1) throw Error('请提供 api/v1 目录。');
const read = async path=>JSON.parse(await readFile(join(v1,path+'.json'),'utf8'));
const books = catalog(await read('lessons/index'));
const terms=new Set(), cache=new Map(), stats={books:0,units:0,empty:0,questions:0};
async function cap(id) {
  if(!cache.has(id)) cache.set(id,read('capabilities/'+id));
  return cache.get(id);
}
for(const b of books) {
  const d=await read('lessons/'+b.id);
  assert.equal(d.grade,b.grade); assert.equal(d.term,b.term); assert.equal(d.id,b.id);
  const pe=b.publisher.startsWith('人教版');
  if(pe){stats.books++;terms.add(b.grade+'/'+b.semester);}
  for(const u of d.units){
    if(pe)stats.units++;
    const refs=targets(u);
    assert.equal(refs.length,new Set(u.lessons.flatMap(l=>l.caps.map(c=>c.id))).size);
    if(!refs.length){if(pe)stats.empty++; continue;}
    const items=await Promise.all(refs.map(async target=>({target,cap:await cap(target.id)})));
    for(const x of items) assert.ok(goal(x.cap),x.cap.id+' 缺少可用的家庭说明');
    const talk=conversation(items);
    assert.equal(talk.questions.length,3,b.name+u.name);
    assert.ok(talk.tip,b.name+u.name+' 缺少提示');
    for(const q of talk.questions) {
      const source=items.find(x=>x.cap.id===q.id).cap.companion;
      assert.ok(['AI 共创版·已交叉审定','AI 共创版·已按审定修订'].includes(source.status));
      assert.ok(source.probes.includes(q.text),q.id);
    }
    if(pe)stats.questions+=3;
  }
}
for(let g=1;g<=9;g++) for(const sem of ['上学期','下学期']) assert.ok(terms.has(g+'/'+sem));
console.log('义务段',books.length,'册。人教各版本',JSON.stringify(stats),'覆盖九个年级十八个学期。');

import { entry, importCSV, match, group } from './report-model.js';

const { $, esc, gradeName, atlasUrl, cap } = OK;
const ready = ['AI 共创版·已交叉审定','AI 共创版·已按审定修订'];
const examples = {reading:entry('语文阅读',5,'作出评价'),math:entry('数学',8,'一次函数')};
let index, rows = [], seq = 0, sorted = [], queue = Promise.resolve();
const say = s => { $('#report-status').textContent = s; };
const capLink = (id, label) => '<a href="' + atlasUrl(id) + '">' + esc(label) + '</a>';
const subject = row => row.area === '阅读' || row.area === '语文阅读' ? '语文' : row.area;
const list = arr => '<ul>' + arr.map(x=>'<li>'+esc(x)+'</li>').join('') + '</ul>';
function lessonText(l) {
  // 书名里的「（根据…修订）义务教育教科书」对备课没有用，只留学科和册次
  const book = (l.volume || '').replace(/^（[^）]*）/, '').replace(/^(义务教育|普通高中)教科书\s*·?\s*/, '');
  return [l.publisher, book, l.unit, l.title].filter(Boolean).join(' · ');
}
function materials(c, gr) {
  const rubric = ready.includes(c.assess?.levelsStatus) ? OK.rubric(c) : null;
  const diagnosis = [c.diagnostics,c.diagnostics2].filter(d=>ready.includes(d?.status)).flatMap(d=>d.items)[0];
  const lessons = (c.lessons || []).slice().sort((a,b) => Number(b.volume.includes(gradeName(gr))) - Number(a.volume.includes(gradeName(gr))));
  return {rubric, diagnosis, lessons, pitfalls:rubric ? OK.pitfalls(c) : []};
}
function diagnostic(q) {
  if (!q) return '<p>暂未收录已审定诊断题。</p>';
  const parts = q.type === 'choice' ?
    list(Object.entries(q.options).map(([k,v])=>k+'．'+v)) + '<p>参考选项：'+esc(q.answer)+'</p>' :
    list(q.lookFor || []);
  return '<p>' + esc(q.stem) + '</p>' + parts;
}
function teaching(c, gr) {
  const {rubric,diagnosis,lessons,pitfalls} = materials(c, gr);
  return '<article class="rep-cap"><h5>'+capLink(c.id,c.statement)+'</h5><div class="rep-grid"><div><b>教材课时</b>'+
    (lessons.length ? '<p>'+esc(lessonText(lessons[0]))+'</p>' + (lessons.length>1?'<details><summary>其余 '+(lessons.length-1)+' 课</summary>'+list(lessons.slice(1).map(lessonText))+'</details>':'') : '<p>暂无已审核心课时标注。</p>')+
    '<b>三级量规</b>'+(rubric ? list(rubric.levels.map(l=>l.label+' · '+l.text)):'<p>暂无已审定量规。</p>')+'</div>'+
    '<div><b>常见卡点</b>'+(pitfalls.length?list(pitfalls):'<p>暂无已审定卡点。</p>')+
    '<b>课堂诊断题</b>'+diagnostic(diagnosis)+'</div></div></article>';
}
function panel(row) {
  const {ids,basis,detail} = row;
  return '<article class="rep-panel"><header><h4>'+esc(row.indicator)+'</h4><button class="oka-btn oka-btn--sm" data-remove="'+row.key+'">移除</button></header>'+
    '<p class="oka-small oka-muted">'+esc(basis)+'</p>'+
    (ids.length ? '<p>匹配 '+ids.length+' 个能力点。以下展示与指标表述相近或已配备教学材料的能力点。</p>'+
      detail.map(c=>teaching(c,row.grade)).join('')+
      '<details><summary>查看全部 '+ids.length+' 个能力点</summary><ul>'+ids.map(id=>'<li>'+capLink(id,index.caps[id][0])+'</li>').join('')+'</ul></details>' :
      '<p>目前没有可据此推荐的能力点。可核对领域与年级，或用课程中的具体词语再查一次。</p>')+'</article>';
}
const short = (s,n) => Array.from(s || '').length > n ? Array.from(s).slice(0,n).join('')+'…' : s || '';
function sheet(row) {
  const c = row.detail[0];
  let detail = '<p>目前没有对应的能力点。请先核对领域、年级和指标表述。</p>';
  if (c) {
    const m = materials(c,row.grade), level = m.rubric?.levels.find(l=>l.level===2);
    const q = m.diagnosis;
    const choices = q?.type === 'choice' ? '<p>' + Object.entries(q.options).map(([key, value]) =>
      esc(key + '．' + short(value,55))).join('<br>') + '</p><p>参考选项：' + esc(q.answer) + '</p>' :
      q?.lookFor?.length ? '<p>观察要点：' + esc(short(q.lookFor[0],85)) + '</p>' : '';
    const reference = !m.lessons.length && row.detail.find(other => other.id !== c.id && other.lessons?.length);
    const adjacent = reference ? '<p>同指标下，另一个能力点 '+capLink(reference.id,short(reference.statement,60))+
      ' 有教材标注：'+esc(short(lessonText(materials(reference,row.grade).lessons[0]),100))+'。</p>' : '';
    detail = '<h3>教研组可先讨论这项能力</h3><p>'+capLink(c.id,short(c.statement,120))+'</p>'+
      '<h3>备哪一课</h3><p>'+esc(m.lessons.length ? short(lessonText(m.lessons[0]),140) : '暂无已审核心课时标注。')+'</p>'+adjacent+
      '<h3>用什么证据判断</h3><p>'+esc(level ? short(level.text,160) : '暂无已审定量规。')+'</p>'+
      '<h3>课上先诊断，再对照卡点</h3><p>'+esc(m.diagnosis ? short(m.diagnosis.stem,160) : '暂无已审定诊断题。')+'</p>'+choices+
      '<p>'+esc(m.pitfalls[0] ? '留意：'+short(m.pitfalls[0],100) : '暂无已审定卡点。')+'</p>'+
      '<footer>完整量规、题目和材料 · '+capLink(c.id,c.id)+'</footer>';
  }
  return '<section class="rep-sheet"><h1>教研改进建议</h1><h2>'+esc(gradeName(row.grade)+' · '+short(subject(row),40))+'</h2><p><b>'+esc(short(row.indicator,100))+'</b></p>'+
    '<p>'+esc(short(row.basis,150))+'</p>'+detail+'</section>';
}
function preparePrint() {
  const start = 3*(Number($('#batch').value)||0);
  $('#print-report').innerHTML = sorted.slice(start,start+3).map(sheet).join('');
}
function render() {
  const groups = group(rows.flatMap(row => row.sections));
  sorted = groups.flat();
  $('#report').innerHTML = groups.map(set=>'<section class="rep-section"><h3>'+esc(gradeName(set[0].grade)+' · '+set[0].area)+'</h3>'+set.map(panel).join('')+'</section>').join('') ||
    '<p class="oka-muted">加入一个指标，或点击上面的示例查看建议。</p>';
  const batches = Math.ceil(sorted.length/3);
  $('#batch').replaceChildren(...Array.from({length:batches},(_,i)=>new Option('建议 '+(i*3+1)+'–'+Math.min(i*3+3,sorted.length),i)));
  $('#batches').hidden = batches<=1;
  $('#print').disabled = !rows.length;
  preparePrint();
}
async function append(entries) {
  const fresh = [];
  for (const value of entries) {
    const duplicate = r => r.grade===value.grade && r.area===value.area && r.indicator===value.indicator;
    if (rows.some(duplicate) || fresh.some(duplicate)) continue;
    const result = match(index,value);
    const bySubject = new Map();
    for (const id of result.ids) {
      const name = index.caps[id][1];
      if (!bySubject.has(name)) bySubject.set(name, []);
      bySubject.get(name).push(id);
    }
    if (!bySubject.size) bySubject.set(subject(value), []);
    const key = ++seq, sections = [];
    for (const [area, ids] of bySubject) {
      const detail = await Promise.all(ids.slice(0,2).map(cap));
      sections.push({...value, area, ids, detail, basis:result.basis, key});
    }
    fresh.push({...value, sections, key});
  }
  rows.push(...fresh); render();
  say(fresh.length ? '已加入 '+fresh.length+' 个指标。' : '本次指标均已在报告中。');
}
function submit(entries) {
  queue = queue.then(() => append(entries)).catch(()=>say('能力档案读取失败，本次指标尚未加入。请稍后重试。'));
  return queue;
}
$('#input-grade').replaceChildren(...Array.from({length:9},(_,i)=>new Option(gradeName(i+1),i+1)));
$('#input-grade').value='5';
$('#input-form').onsubmit = e => {
  e.preventDefault();
  try { submit([entry($('#area').value,$('#input-grade').value,$('#indicator').value)]); }
  catch(err) {say(err.message);}
};
$('#cases').onclick=e=>{
  const example=examples[e.target.closest('button')?.dataset.case];
  if (!example || !index) return;
  $('#area').value=example.area; $('#input-grade').value=example.grade; $('#indicator').value=example.indicator;
  submit([example]);
};
$('#csv').onchange=async e=>{
  const f=e.target.files[0]; if (!f) return;
  try { await submit(importCSV(await f.text())); } catch(err) { say(err.message); }
  e.target.value='';
};
$('#template').onclick=()=>OK.download('监测指标示例.csv','\ufeff监测领域,年级,薄弱指标\r\n语文阅读,5,作出评价\r\n数学,8,一次函数\r\n','text/csv;charset=utf-8');
$('#report').onclick=e=>{
  const b=e.target.closest('[data-remove]'); if(!b)return;
  rows=rows.filter(r=>r.key!==Number(b.dataset.remove)); render(); say('已移除这个指标。');
};
$('#batch').onchange=preparePrint;
$('#print').onclick=()=>{preparePrint(); window.print();};
async function init() {
  try {
    index = await OK.api('monitoring.json');
    const domains=index.frameworks.flatMap(f=>f.items).filter(it=>it.id.startsWith('MON.D.'));
    $('#area').replaceChildren(...['语文阅读',...domains.map(d=>d.name)].map(d=>new Option(d,d)));
    $('#csv').disabled=$('#add').disabled=false;
    render();
    const q=new URLSearchParams(location.search), it=index.frameworks.flatMap(f=>f.items).find(i=>i.id===q.get('d'));
    if(it) await submit([entry(it.id.startsWith('READ.')?'语文阅读':it.name,q.get('g')||5,it.name)]);
  } catch {say('监测映射读取失败，请刷新页面重试。');}
}
init();

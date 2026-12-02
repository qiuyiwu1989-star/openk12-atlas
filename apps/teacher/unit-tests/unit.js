import {makeQuestion,createAssessment,validate,counts,encodeCsv,decodeCsv} from './model.js';

const $ = id => document.getElementById(id);
const esc = window.OK.esc;
const KEY = 'ok12.teacher.unit.v1';
const picked = new Map();
let chosenUnit = null, book = null, searchRows, db = null, phase = 'pre', loading = false, editing = false, changingVolume = 0;
const say = text => { $('notice').textContent = text; };
const option = (value,text) => new Option(text,value);
const phaseLabel = p => p === 'pre' ? '前测' : '后测';

function commit(next) {
  if (next) localStorage.setItem(KEY,JSON.stringify(next));
  else localStorage.removeItem(KEY);
  db = next;
}
const protect = fn => async (...args) => {
  try { await fn(...args); } catch (error) { say('操作未完成。' + error.message); }
};

async function loadCatalog() {
  const data = await OK.api('lessons/index.json');
  for (const s of data.stages) for (const d of s.subjects) for (const p of d.publishers) {
    for (const v of p.volumes) {
      $('volume').append(option(v.id,[s.name,d.name,p.name,v.name].join(' · ')));
    }
  }
}
$('volume').onchange = protect(async () => {
  const token = ++changingVolume, value = $('volume').value;
  book = null;
  $('unit').disabled = $('add-unit').disabled = true;
  $('unit').replaceChildren(option('','选择单元'));
  if (!value) return;
  const data = await OK.api('lessons/' + encodeURIComponent(value) + '.json');
  if (token !== changingVolume) return;
  book = data;
  data.units.forEach((u,i) => $('unit').append(option(i,u.name)));
  $('unit').disabled = false;
});
$('unit').onchange = () => { $('add-unit').disabled = !book || $('unit').value === ''; };
$('add-unit').onclick = protect(async () => {
  const unit = book?.units[$('unit').value];
  if (!unit) return;
  const ids = new Set(unit.lessons.flatMap(l => l.caps.map(c => c.id)));
  const rows = await searchIndex();
  for (const row of rows) if (ids.has(row[0]) && !row[5]) picked.set(row[0],row[1]);
  chosenUnit = unit;
  renderPicked();
  say('已从「' + unit.name + '」选入 ' + ids.size + ' 个能力点。');
});
function searchIndex() {
  if (!searchRows) searchRows = OK.api('search.json').then(x => x.rows).catch(e => { searchRows = null; throw e; });
  return searchRows;
}
$('search').oninput = protect(async () => {
  const term = $('search').value.trim();
  $('matches').replaceChildren();
  if (!term) return;
  const rows = await searchIndex();
  if (term !== $('search').value.trim()) return;
  const result = rows.filter(r => !r[5] && [r[0],r[1],r[6] || ''].some(x => String(x).includes(term))).slice(0,20);
  for (const [id,statement,subject] of result) {
    const button = document.createElement('button');
    button.textContent = subject + ' · ' + statement;
    button.onclick = () => { chosenUnit = null; picked.set(id,statement); renderPicked(); };
    $('matches').append(button);
  }
  if (!result.length) $('matches').textContent = '没有找到匹配的能力点。';
});
function renderPicked() {
  $('picked').replaceChildren();
  for (const [id,title] of picked) {
    const li = document.createElement('li'), remove = document.createElement('button');
    remove.textContent = '移除'; remove.setAttribute('aria-label','移除' + title);
    remove.onclick = () => { chosenUnit = null; picked.delete(id); renderPicked(); };
    li.append(title,remove); $('picked').append(li);
  }
}

async function start(demo) {
  if (loading) return;
  const ids = demo ? ['ca_9utLFQYK','ca_aZFBQdz2','ca_8j4wQEUf'] : [...picked.keys()];
  const size = demo ? 30 : +$('size').value;
  if (!ids.length) { say('请先选择单元或加入能力点。'); return; }
  if (!Number.isInteger(size) || size < 1 || size > 200) { say('班级人数可填 1 至 200。'); return; }
  loading = true; $('demo').disabled = $('create').disabled = true;
  try {
    say('正在读取诊断题…');
    const questions = [];
    for (let i=0;i<ids.length;i+=10) {
      questions.push(...(await Promise.all(ids.slice(i,i+10).map(OK.cap))).map(makeQuestion));
    }
    if (!questions.some(q => q.pre || q.post)) { say('这些能力点还没有已审定的诊断题，请换一组试试。'); return; }
    const unit = chosenUnit;
    const next = createAssessment(demo ? '百分数 · 虚构班级示例' : unit ? unit.name : '自选能力点',size,questions);
    if (demo) for (const p of ['pre','post']) for (const [i,q] of questions.entries()) {
      if (q[p]?.type !== 'choice') continue;
      const answers = next.responses[p][q.id] = {};
      for (let n=1;n<=size;n++) answers[n] = n % (p === 'pre' ? 2 : 3) ? q[p].answer : ['A','B','C','D'][(n+i)%4];
    }
    if (db && !window.confirm('用新测评替换现有记录？可先取消并导出 CSV。')) { say('已保留现有测评。'); return; }
    commit(next); editing = false; phase = 'pre'; render();
    say(demo ? '已载入 30 个虚构学号的前后测记录。' : '已生成前后测。');
  } finally { loading = false; $('demo').disabled = $('create').disabled = false; }
}
$('create').onclick = protect(() => start(false));
$('demo').onclick = protect(() => start(true));

function render() {
  $('setup').hidden = !!db && !editing;
  $('new').hidden = !db || editing;
  $('assessment').hidden = $('save').hidden = $('clear').hidden = !db;
  if (!db) return;
  $('assessment-title').textContent = db.title + ' · ' + phaseLabel(phase);
  for (const p of ['pre','post']) $(p).setAttribute('aria-pressed',String(phase === p));
  const n = +$('student').value || 1;
  $('student').replaceChildren(...Array.from({length:db.size},(_,i) => option(i+1,(i+1)+' 号')));
  $('student').value = String(Math.min(n,db.size));
  $('paper').innerHTML = '<ol>' + db.questions.map(q => {
    const it = q[phase];
    const source = phase === 'post' && q.postSource === '第一套备用题' ? '<small>第一套备用题</small> ' : '';
    if (!it) return '<li>' + esc(q.statement) + ' · ' + (phase === 'pre' ? '暂无前测题' : '暂无第二套') + '</li>';
    return '<li>'+source+esc(it.stem)+(it.type === 'choice' ? '<ul>'+Object.entries(it.options).map(([k,v]) => '<li>'+esc(k)+'. '+esc(v)+'</li>').join('')+'</ul>' : ' <small>观察任务</small>')+'</li>';
  }).join('')+'</ol>';
  renderEntry(); renderSummary();
}
function renderEntry() {
  const student = $('student').value;
  $('entry').replaceChildren();
  for (const [i,q] of db.questions.entries()) {
    const question = q[phase], row = document.createElement('label');
    row.textContent = '第 '+(i+1)+' 题';
    if (question?.type !== 'choice') { row.append(question ? ' · 观察任务，无需录入选项' : ' · 暂无试题'); }
    else {
      const select = document.createElement('select');
      select.append(option('','未录入'),...Object.keys(question.options).sort().map(k => option(k,k)));
      select.value = db.responses[phase][q.id]?.[student] || '';
      select.onchange = protect(() => {
        const next = structuredClone(db), answers = next.responses[phase][q.id] ||= {};
        if (select.value) answers[student] = select.value; else delete answers[student];
        if (!Object.keys(answers).length) delete next.responses[phase][q.id];
        try { commit(next); } catch(e) { renderEntry(); throw e; }
        renderSummary(); say(student+' 号的记录已保存在本机。');
      });
      row.prepend(select);
    }
    $('entry').append(row);
  }
}
function accuracy(q,p) {
  if (q[p]?.type !== 'choice') return '—';
  const answers = Object.values(db.responses[p][q.id] || {});
  if (!answers.length) return '尚无作答';
  const correct = answers.filter(v => v === q[p].answer).length;
  const pct = Math.round(100*correct/answers.length);
  return '<progress max="100" value="'+pct+'" aria-label="'+phaseLabel(p)+'正确率"></progress>'+pct+'%（'+correct+'/'+answers.length+'）';
}
function renderSummary() {
  const targets = new Map();
  const results = db.questions.map((q,i) => {
    const item = q[phase];
    if (item?.type !== 'choice') return '';
    const totals = counts(db,phase,q.id);
    const lines = Object.entries(item.options).map(([k]) => {
      const d = item.distractors?.[k];
      if (k === item.answer) return '<li>'+esc(k)+' · '+totals[k]+' 人 · 正确选项</li>';
      const ids = [...new Set([d?.prereq, d?.prereqs].flat().filter(id => typeof id === 'string' && Object.hasOwn(q.prerequisites,id)))];
      const candidates = ids.map(id => {
        if (totals[k]) {
          const target = targets.get(id) || {name:q.prerequisites[id],count:0};
          target.count += totals[k];
          targets.set(id,target);
        }
        return '<a href="'+OK.atlasUrl(id)+'">'+esc(q.prerequisites[id])+'</a>';
      });
      const why = d?.why ? '可能的原因：'+esc(d.why) : '可请学生说说作答思路';
      return '<li>'+esc(k)+' · '+totals[k]+' 人 · '+why+(candidates.length ? '。可以回看：'+candidates.join('、') : '')+'</li>';
    }).join('');
    return '<h3>第 '+(i+1)+' 题</h3><ul>'+lines+'</ul>';
  }).join('');
  const links = [...targets].sort((a,b) => b[1].count-a[1].count)
    .map(([id,t]) => '<li><a href="'+OK.atlasUrl(id)+'">'+esc(t.name)+'</a> · '+t.count+' 次错选</li>').join('');
  const comparison = db.questions.map((q,i) => '<tr><th scope="row">第 '+(i+1)+' 题</th><td>'+accuracy(q,'pre')+'</td><td>'+accuracy(q,'post')+'</td></tr>').join('');
  $('summary').innerHTML = '<h2>班级汇总</h2><p>正确率按已录入的选择题作答计算。同一个错项可能有多种原因，请结合学生的解题思路核实。</p><table><thead><tr><th>题号</th><th>前测正确率</th><th>后测正确率</th></tr></thead><tbody>'+comparison+'</tbody></table><h3>可以回看的能力点</h3>'+(links ? '<ol>'+links+'</ol>' : '<p>当前测次还没有指向前置能力点的错选记录。</p>')+'<h3>'+phaseLabel(phase)+'选项分布与可能的原因</h3>'+ (results || '<p>当前测次没有选择题。</p>');
}
$('student').onchange = renderEntry;
for (const p of ['pre','post']) $(p).onclick = () => { phase = p; render(); say(''); };
$('print').onclick = () => window.print();
function present(on) { document.body.classList.toggle('present',on); $('present').textContent = on ? '退出屏幕展示' : '屏幕展示'; }
$('present').onclick = () => present(!document.body.classList.contains('present'));
document.addEventListener('keydown',e => { if (e.key === 'Escape') present(false); });
$('save').onclick = protect(() => {
  const blob = new Blob([encodeCsv(db)],{type:'text/csv;charset=utf-8'});
  const url = URL.createObjectURL(blob), a = document.createElement('a');
  a.href = url; a.download = '单元前后测.csv'; a.click(); setTimeout(() => URL.revokeObjectURL(url),1000);
});
$('restore').onchange = protect(async () => {
  const file = $('restore').files[0]; $('restore').value = '';
  if (!file) return;
  const next = decodeCsv(await file.text());
  if (db && !confirm('用导入的测评替换当前班级记录？')) return;
  commit(next); editing = false; phase='pre'; render(); say('测评和作答记录已恢复。');
});
$('clear').onclick = protect(() => {
  if (!confirm('要清空本次测评和全班作答吗？') || !confirm('确认从本机删除这些记录？可先取消并导出 CSV。')) return;
  commit(null); present(false); render(); say('已清空本次测评。');
});
$('new').onclick = () => {
  editing = true; render(); $('setup').scrollIntoView(); $('search').focus();
  say('生成新测评前，当前记录仍可导出。');
};
const params = new URLSearchParams(location.search);
let embedded = false;
try { embedded = parent !== window && parent.location.origin === location.origin && params.get('workbench') === '1'; }
catch { /* 跨站页面使用独立视图。 */ }
async function selectFromWorkbench() {
  if (!embedded) return;
  document.body.classList.add('embedded');
  const ids = new Set((params.get('ids') || '').split(',').filter(OK.isId));
  if (!ids.size) return;
  const rows = await searchIndex();
  for (const row of rows) if (ids.has(row[0]) && !row[5]) picked.set(row[0],row[1]);
  if (!picked.size) return;
  editing = true; renderPicked(); render();
  say('已选入本课的 ' + picked.size + ' 个能力点。');
}
window.addEventListener('storage', event => {
  if (event.key !== KEY && event.key !== null) return;
  try {
    const raw = localStorage.getItem(KEY);
    db = raw ? validate(JSON.parse(raw)) : null;
    render(); say('已同步本机另一标签页的记录。');
  } catch { say('本机记录读取失败。'); }
});
try { const raw = localStorage.getItem(KEY); if (raw) db = validate(JSON.parse(raw)); }
catch { say('本机记录读取失败。可导入以前的 CSV 恢复。'); }
render();
loadCatalog().catch(() => { $('volume').disabled = true; $('volume').replaceChildren(option('','教材目录暂不可用，可手选能力点')); });

protect(selectFromWorkbench)();

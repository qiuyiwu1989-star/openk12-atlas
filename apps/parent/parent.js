import {catalog, targets, goal, conversation} from './content.js';
const { $, esc, gradeName, atlasUrl } = OK;
const params = new URLSearchParams(location.search);
const fields = ['grade','publisher','semester','book'];
const labels = ['年级','教材版本','学期','教材'];
$('#selectors').innerHTML = fields.map((key,i) => '<label class="oka-field"><span class="oka-field__label">'+labels[i]+
  '</span><select class="oka-select" id="'+key+'" disabled></select></label>').join('');
let books=[], volume=null, run=0, current=null, active=-1;
const getField = key => document.getElementById(key);
function fill(key, rows, preferred) {
  const el=getField(key);
  el.replaceChildren(...rows.map(([value,label])=>new Option(label,value)));
  el.disabled=!rows.length;
  if (rows.some(([value])=>String(value)===String(preferred))) el.value=preferred;
}
const unique = values=>[...new Set(values)];
const pretty = s=>s.replace(/^（[^）]*修订）/,'').replace(/^义务教育教科书[·•\s]*/,'').trim();
function alertRetry(message, retry) {
  $('#status').replaceChildren(document.createTextNode(message+' '));
  const button=document.createElement('button');
  button.className='oka-btn oka-btn--sm';button.textContent='重新读取';button.onclick=retry;
  $('#status').append(button);
}
function populate(initial) {
  const preferred=initial && books.find(b=>b.id===params.get('book'));
  fill('grade',unique(books.map(b=>b.grade)).sort((a,b)=>a-b).map(g=>[g,gradeName(g)]),preferred?.grade || getField('grade').value || 1);
  const gradeBooks=books.filter(b=>String(b.grade)===getField('grade').value);
  fill('publisher',unique(gradeBooks.map(b=>b.publisher)).map(v=>[v,v]),preferred?.publisher || getField('publisher').value || '人教版');
  const versions=gradeBooks.filter(b=>b.publisher===getField('publisher').value);
  const order=['上学期','下学期','全一册'];
  fill('semester',unique(versions.map(b=>b.semester)).sort((a,b)=>order.indexOf(a)-order.indexOf(b)).map(v=>[v,v==='全一册'?'全年用书':v]),preferred?.semester || getField('semester').value || '上学期');
  const termBooks=versions.filter(b=>b.semester===getField('semester').value);
  fill('book',termBooks.map(b=>[b.id,pretty(b.name)]),preferred?.id || getField('book').value);
  $('#term-note').textContent=getField('semester').value==='全一册'?'这本书全年使用，下面按原书的单元顺序阅读。':'';
  return termBooks.find(b=>b.id===getField('book').value);
}
function lessonList(unit) {
  return '<details><summary>这个单元有哪些课</summary><ul>'+unit.lessons.map(l=>'<li>'+esc(l.title)+'</li>').join('')+'</ul></details>';
}
function render(unit, items) {
  const {questions,tip}=conversation(items);
  function goalRow({cap,target}) {
    const text=goal(cap);
    return '<li>'+(text?esc(text):'这一项的家庭示例还在整理中。')+' <a class="pg-source" href="'+atlasUrl(cap.id)+
      '" aria-label="查看'+esc(target.lessons[0])+'对应的学习内容">看出处</a></li>';
  }
  const core=items.filter(x=>x.target.core);
  const also=items.filter(x=>!x.target.core);
  const primary=(core.length?core:also).slice(0,3);
  const rest=(core.length?core:also).slice(3);
  const partialNote=core.length && also.length ? '<details><summary>这单元还会用到的 '+also.length+
    ' 项内容</summary><ul class="pg-goals">'+also.map(goalRow).join('')+'</ul></details>' : '';
  const related=items.find(x=>x.cap.id===tip?.id) || items[0];
  const back=related && OK.sortPre(related.cap.prerequisites).find(p=>p.kind!=='convention' && p.statement && !/落后|排名|评分|差生/.test(p.statement));
  const content='<div class="oka-panel pg-content"><h2>'+esc(unit.name || '目录未分单元')+'</h2>'+
    (items.length ? '<h3>'+(core.length?'这一单元能做什么':'这一单元会接触什么')+'</h3><ul class="pg-goals">'+primary.map(goalRow).join('')+'</ul>'+
      (rest.length?'<details><summary>还有 '+rest.length+' 项学习内容</summary><ul class="pg-goals">'+rest.map(goalRow).join('')+'</ul></details>':'')+partialNote+
      '<h3>在家聊一聊</h3>'+(questions.length?'<ol class="pg-probes">'+questions.map(q=>'<li>'+esc(q.text)+'</li>').join('')+'</ol>':'')+
      (questions.length<3?'<p class="oka-muted">这个单元暂有 '+questions.length+' 个已整理好的家庭问题。</p>':'')+
      '<h3>卡住时，先回到哪一步</h3><div class="pg-stuck">'+(tip?esc(tip.tip).replace(/前置点[：:]/g,'前面这一步：')+' <a class="pg-source" href="'+atlasUrl(tip.id)+'">看出处</a>':
        back?'先一起回顾「'+esc(back.statement)+'」。 <a class="pg-source" href="'+atlasUrl(back.id)+'">看出处</a>':'这一步的提示还在整理中，可以先和老师核对。')+'</div>':
      '<p>这个单元的学习目标和家庭问题还在整理中。先按书里的课名一起看看。</p>')+lessonList(unit)+'</div>';
  $('#unit-content').innerHTML=content;
}
async function showUnit(n) {
  const token=++run;active=n;
  const unit=volume.units[n];
  $('#status').textContent='';
  for(const b of $('#units').children) {
    if(Number(b.dataset.unit)===n)b.setAttribute('aria-current','true');else b.removeAttribute('aria-current');
  }
  history.replaceState(null,'','?'+new URLSearchParams({book:current.id,unit:n}));
  $('#unit-content').setAttribute('aria-busy','true');$('#unit-content').innerHTML=OK.loading('正在读这个单元…');
  try {
    const refs=targets(unit), items=[];
    for (let i=0;i<refs.length;i+=8) {
      if(token!==run)return;
      items.push(...await Promise.all(refs.slice(i,i+8).map(async target=>({target,cap:await OK.cap(target.id)}))));
    }
    if(token===run)render(unit,items);
  } catch {
    if(token===run){$('#unit-content').replaceChildren();alertRetry('这个单元读取失败。',()=>showUnit(n));}
  } finally {if(token===run)$('#unit-content').setAttribute('aria-busy','false');}
}
async function showBook(initial=false) {
  const token=++run;current=populate(initial);
  $('#status').textContent='';$('#guide').hidden=true;volume=null;active=-1;
  if(!current){$('#status').textContent='暂未收录此版本的教材。';return;}
  $('#status').textContent='正在读取教材单元…';
  try {
    const book=await OK.api('lessons/'+encodeURIComponent(current.id)+'.json');
    if(token!==run)return;
    volume=book;
    if(!book.units.length){$('#status').textContent='这册教材的单元还在整理中。';return;}
    $('#book-title').textContent=pretty(book.name);
    $('#units').innerHTML=book.units.map((u,n)=>'<button type="button" data-unit="'+n+'">'+esc(u.name || '目录未分单元')+'</button>').join('');
    $('#guide').hidden=false;
    const index=initial && current.id===params.get('book') ? Number(params.get('unit')) : 0;
    await showUnit(Number.isInteger(index)&&index>=0&&index<book.units.length?index:0);
  }catch{if(token===run)alertRetry('教材目录暂时无法读取。',()=>showBook(initial));}
}
$('#units').onclick=e=>{const b=e.target.closest('button[data-unit]');if(b&&Number(b.dataset.unit)!==active)showUnit(Number(b.dataset.unit));};
$('#selectors').onchange=()=>showBook();
async function init(){$('#status').textContent='正在查找教材…';try{books=catalog(await OK.api('lessons/index.json'));await showBook(true);}catch{alertRetry('教材目录暂时无法读取。',init);}}
init();

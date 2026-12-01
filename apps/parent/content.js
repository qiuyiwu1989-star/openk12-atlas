// 把公开接口里的教材、已审表现描述和学伴追问整理成家庭阅读顺序。
const READY = new Set(['AI 共创版·已交叉审定','AI 共创版·已按审定修订']);
const jargon = /核心素养|学业质量标准|课程标准|评价量规|学段目标/;
const unsuitable = /落后|差生|能力低|排名|打分|评分|得分|扣分|优等生/;
function usable(s) { return typeof s === 'string' && s.trim() && !unsuitable.test(s) && !jargon.test(s); }

export function catalog(index) {
  const books = [];
  for (const stage of index.stages) {
    if (stage.name !== '小学' && stage.name !== '初中') continue;
    for (const subject of stage.subjects) for (const pub of subject.publishers) for (const b of pub.volumes) {
      // 全一册保留在全年视图；影视、戏剧和舞蹈册按原书名保留各自册次。
      const semester = b.term.endsWith('上册') ? '上学期' : b.term.endsWith('下册') ? '下学期' : b.term;
      if (b.grade >= 1 && b.grade <= 9) books.push({
        id:b.id, grade:b.grade, publisher:pub.name, subject:subject.name, name:b.name, term:b.term, semester
      });
    }
  }
  return books;
}

export function targets(unit) {
  const byId = new Map();
  for (const lesson of unit.lessons) for (const link of lesson.caps) {
    let target = byId.get(link.id);
    if (!target) {
      target = {id:link.id, core:false, lessons:[]};
      byId.set(link.id,target);
    }
    if (link.fit === 'main') target.core = true;
    if (!target.lessons.includes(lesson.title)) target.lessons.push(lesson.title);
  }
  return [...byId.values()].sort((a,b)=>Number(b.core)-Number(a.core));
}

export function goal(cap) {
  const assess = cap.assess || {};
  const level = READY.has(assess.levelsStatus) && assess.levels?.find(l=>l.level===2);
  if (usable(level?.text)) return level.text;
  if (READY.has(cap.samples?.status) && usable(cap.samples.task)) return '试着做一做：' + cap.samples.task;
  return null;
}

export function conversation(items) {
  const safe = items.map(({cap}) => {
    const data = cap.companion;
    return {id:cap.id, probes:READY.has(data?.status) ? (data.probes || []).filter(usable) : [],
      tip:READY.has(data?.status) && usable(data.ifStuck) ? data.ifStuck : ''};
  });
  // 同一组追问由浅入深。若没有完整组，才从该单元不同能力点取可用的问题。
  const coherent = safe.find(x => new Set(x.probes).size >= 3);
  const pool = coherent ? [coherent] : safe;
  const seen = new Set(), questions = [];
  for (const item of pool) for (const q of item.probes) {
    if (!seen.has(q) && questions.length < 3) { seen.add(q); questions.push({id:item.id, text:q}); }
  }
  const tip = (coherent?.tip && coherent) || safe.find(x=>x.tip);
  return {questions, tip};
}

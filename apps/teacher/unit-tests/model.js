const phases = ['pre', 'post'];
const phaseName = {pre:'前测', post:'后测'};
const idPattern = /^ca_[A-Za-z0-9]{6,}$/;
const isText = x => typeof x === 'string' && x.length > 0;
const validId = x => typeof x === 'string' && idPattern.test(x);
const keys = value => Object.keys(value || {});

function validItem(q) {
  if (!q || !isText(q.stem)) return false;
  if (q.type === 'task') return true;
  return q.type === 'choice' && /^[A-D]$/.test(q.answer) &&
    keys(q.options).length === 4 && ['A','B','C','D'].every(k => isText(q.options[k]));
}

export function makeQuestion(cap) {
  const first = (cap.diagnostics?.items || []).filter(validItem);
  const pre = first.find(q => q.type === 'choice') || first[0] || null;
  const second = (cap.diagnostics2?.items || []).filter(validItem);
  const alternate = first.filter(q => q.stem !== pre?.stem);
  const pool = second.length ? second : alternate;
  const post = pool.find(q => q.type === 'choice') || pool[0] || null;
  return {
    id:cap.id, statement:cap.statement, pre, post,
    postSource:second.length ? '第二套' : post ? '第一套备用题' : '暂无第二套',
    prerequisites:Object.fromEntries((cap.prerequisites || []).map(p => [p.id, p.statement]))
  };
}

export function createAssessment(title, size, questions) {
  return validate({version:1, title, size, questions, responses:{pre:{}, post:{}}});
}

export function validate(db) {
  const invalid = () => { throw Error('文件中的测评数据不完整，原记录已保留。'); };
  if (db?.version !== 1 || !isText(db.title) || !Number.isInteger(db.size) ||
      db.size < 1 || db.size > 200 || !Array.isArray(db.questions) || !db.questions.length) invalid();
  const byId = new Map();
  for (const q of db.questions) {
    if (!validId(q?.id) || byId.has(q.id) || !isText(q.statement) ||
        !['第二套','第一套备用题','暂无第二套'].includes(q.postSource) ||
        !q.prerequisites || Array.isArray(q.prerequisites) || typeof q.prerequisites !== 'object' ||
        !Object.entries(q.prerequisites).every(([id, name]) => validId(id) && isText(name)) ||
        !phases.every(p => q[p] === null || validItem(q[p]))) invalid();
    byId.set(q.id,q);
  }
  for (const phase of phases) {
    const answers = db.responses?.[phase];
    if (!answers || typeof answers !== 'object' || Array.isArray(answers)) invalid();
    for (const [id, choices] of Object.entries(answers)) {
      const item = byId.get(id)?.[phase];
      if (item?.type !== 'choice' || !choices || typeof choices !== 'object' || Array.isArray(choices)) invalid();
      for (const [n, letter] of Object.entries(choices)) {
        if (!/^[1-9]\d*$/.test(n) || +n > db.size || !['A','B','C','D'].includes(letter)) invalid();
      }
    }
  }
  return db;
}

export function counts(db, phase, id) {
  const totals = {A:0,B:0,C:0,D:0};
  for (const letter of Object.values(db.responses[phase][id] || {})) totals[letter]++;
  return totals;
}

// 每条作答占一行。教材和题目快照也写入文件，便于题库更新后还原当时的课堂记录。
const header = '记录类型,学号,测次,能力点,选项,数据';
const cell = x => '"' + String(x).replaceAll('"', '""') + '"';
export function encodeCsv(db) {
  const rows = [['测评','','','','',JSON.stringify({version:db.version,title:db.title,size:db.size})]];
  for (const q of db.questions) {
    rows.push(['题目','','',q.id,'',JSON.stringify(q)]);
    for (const phase of phases) {
      for (const [n, letter] of Object.entries(db.responses[phase][q.id] || {})) {
        rows.push(['作答',n,phaseName[phase],q.id,letter,'']);
      }
    }
  }
  return '\uFEFF' + header + '\r\n' + rows.map(row => row.map(cell).join(',')).join('\r\n') + '\r\n';
}

function csvRows(csv) {
  const rows = [];
  let row = [], value = '', quoted = false, closed = false;
  csv = csv.replace(/^\uFEFF/, '');
  for (let i = 0; i < csv.length; i++) {
    const ch = csv[i];
    if (quoted) {
      if (ch !== '"') { value += ch; continue; }
      if (csv[i+1] === '"') { value += '"'; i++; }
      else { quoted = false; closed = true; }
    } else if (ch === ',' || ch === '\n' || ch === '\r') {
      row.push(value); value = ''; closed = false;
      if (ch !== ',') {
        rows.push(row); row = [];
        if (ch === '\r' && csv[i+1] === '\n') i++;
      }
    } else if (ch === '"' && !value && !closed) quoted = true;
    else if (ch === '"' || closed) throw Error('CSV 引号格式有误。');
    else value += ch;
  }
  if (quoted) throw Error('CSV 末尾缺少引号。');
  if (row.length || value || closed) rows.push([...row,value]);
  return rows;
}

export function decodeCsv(csv) {
  const [columns, meta, ...rows] = csvRows(csv);
  const bad = () => { throw Error('请选择由单元前后测导出的完整 CSV 文件。'); };
  if (columns?.join(',') !== header || meta?.length !== 6 || meta[0] !== '测评') bad();
  const {version,title,size} = JSON.parse(meta[5]);
  const db = {version,title,size,questions:[],responses:{pre:{},post:{}}};
  for (const row of rows) {
    if (row.length !== 6 || !validId(row[3])) bad();
    const [kind,n,session,id,letter,data] = row;
    if (kind === '题目') {
      const q = JSON.parse(data);
      if (q.id !== id) bad();
      db.questions.push(q);
    } else if (kind === '作答') {
      const phase = phases.find(p => phaseName[p] === session);
      if (!phase || !/^[1-9]\d*$/.test(n)) bad();
      const answers = db.responses[phase][id] ||= {};
      if (Object.hasOwn(answers,n)) bad();
      answers[n] = letter;
    } else bad();
  }
  return validate(db);
}

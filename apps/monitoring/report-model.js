const names = ['', '一','二','三','四','五','六','七','八','九'];
export const headers = ['监测领域','年级','薄弱指标'];

export function entry(area, year, indicator) {
  area = area.trim();
  indicator = indicator.trim();
  const g = String(year).trim().replace(/年级$/, '');
  const grade = /^[1-9]$/.test(g) ? Number(g) : names.indexOf(g);
  if (!area || !indicator || grade < 1) throw Error('请填写监测领域、1 至 9 年级和薄弱指标。');
  return {area,grade,indicator};
}

export function importCSV(text) {
  const rows = [], cells = [];
  let value = '', quoted = false, closed = false;
  function endCell() { cells.push(value.trim()); value = ''; closed = false; }
  function endRow() { endCell(); if (cells.some(Boolean)) rows.push(cells.slice()); cells.length = 0; }
  const source = text.replace(/^\uFEFF/, '');
  for (let i = 0; i < source.length; i++) {
    const ch = source[i];
    if (quoted) {
      if (ch !== '"') value += ch;
      else if (source[i + 1] === '"') { value += '"'; i++; }
      else { quoted = false; closed = true; }
    } else if (ch === ',') endCell();
    else if (ch === '\r' || ch === '\n') {
      if (ch === '\r' && source[i + 1] === '\n') i++;
      endRow();
    } else if (ch === '"' && !value && !closed) quoted = true;
    else if (ch === '"' || closed) throw Error('CSV 引号格式有误。');
    else value += ch;
  }
  if (quoted) throw Error('CSV 最后一个引号没有闭合。');
  endRow();
  const head = rows.shift() || [];
  const columns = headers.map(key => head.indexOf(key));
  if (columns.includes(-1) || new Set(head).size !== head.length) throw Error('表头需含「监测领域、年级、薄弱指标」，每列只出现一次。');
  if (!rows.length) throw Error('CSV 只有表头，请至少填写一个指标。');
  return rows.map((cells, i) => {
    if (cells.length !== head.length) throw Error('第 ' + (i + 1) + ' 条记录列数与表头不符。');
    try { return entry(...columns.map(c => cells[c])); }
    catch (error) { throw Error('第 ' + (i + 1) + ' 条记录：' + error.message); }
  });
}

export function match(index, row) {
  const reading = ['语文阅读', '阅读'].includes(row.area);
  const area = reading ? '语文' : row.area;
  const items = index.frameworks.flatMap(f => f.items);
  const domain = items.find(i => i.id.startsWith('MON.D.') && (i.name === area || i.id === area));
  if (!domain) return {ids:[], basis:'当前图谱尚未收录该监测领域。'};
  const dimension = area === '语文' ? items.find(i => i.id.startsWith('READ.') &&
    (i.name === row.indicator || i.id === row.indicator)) : null;
  const scope = dimension || domain;
  const general = row.indicator === domain.name || row.indicator === domain.id;
  let ids = scope.caps.filter(id => {
    const [statement, , from, to] = index.caps[id];
    return from <= row.grade && row.grade <= to &&
      (dimension || general || statement.includes(row.indicator));
  });
  // 优先选有课时、诊断和量规支持的示例；这是材料可用性排序。
  const score = id => {
    const cov = index.coverage[id];
    return (cov.lessons ? 4 : 0) + (cov.diagnostics ? 2 : 0) + (cov.rubric ? 1 : 0);
  };
  ids = ids.slice().sort((a,b) => score(b)-score(a) || a.localeCompare(b));
  if (dimension && ids.length > 1) {
    const words = Array.from(row.indicator).slice(1).map((_,i) => row.indicator.slice(i,i+2));
    const alignment = id => words.filter(w => index.caps[id][0].includes(w)).length;
    const closest = ids.reduce((a,b) => alignment(b) > alignment(a) ? b : a);
    ids = [closest, ...ids.filter(id => id !== closest)];
  }
  const basis = dimension ? dimension.desc || ('阅读维度映射 · ' + dimension.name) : general ?
    '按监测学科领域及能力点年级范围匹配。' : '在该监测领域和年级的能力陈述中查找完整词语「' + row.indicator + '」。这些是供教研组选取的候选能力点。';
  return {ids, basis};
}

export function group(rows) {
  const groups = new Map();
  const sorted = rows.slice().sort((a,b) => a.grade-b.grade || a.area.localeCompare(b.area, 'zh-CN'));
  for (const row of sorted) {
    const key = row.grade + '/' + row.area;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(row);
  }
  return [...groups.values()];
}

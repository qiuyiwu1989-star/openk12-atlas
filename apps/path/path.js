(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const esc = OK.esc;
  const order = {'印证': '教材顺序相符', '倒序': '教材顺序相反', '同单元': '教材同单元'};
  const ready = new Set(['AI 共创版·已交叉审定', 'AI 共创版·已按审定修订']);
  const first = 'ca_3uHyEjN5';
  let graphRun = 0, infoRun = 0, searchRun = 0;
  let statements;

  function draw(graph) {
    statements = new Map(graph.nodes.map(n => [n.id, n.statement]));
    const prior = new Map(graph.nodes.map(n => [n.id, []]));
    for (const edge of graph.edges) prior.get(edge.to).push(edge);
    // Give every shared prerequisite a single expandable branch on a shortest route.
    // Other incoming routes keep their own edge annotations and a clickable node.
    const parent = new Map([[graph.target, null]]);
    const queue = [graph.target];
    for (const current of queue) {
      for (const edge of prior.get(current)) {
        if (!parent.has(edge.from)) { parent.set(edge.from, current); queue.push(edge.from); }
      }
    }
    function node(id, shared) {
      const edges = shared ? [] : prior.get(id);
      const name = esc(statements.get(id)), key = esc(id);
      const label = shared ? ' <span class="path-meta">共用前置</span>' : '';
      const toggle = edges.length ? `<button class="fold" type="button" data-fold="${key}" aria-expanded="true" aria-controls="pre-${key}">收起前置</button>` : '';
      const branch = edges.map(e => {
        const strength = e.strength === 'hard' ? '必须先会' : '建议先会';
        return `<li><p class="edge"><b>${strength}</b> · ${order[e.textbookOrder] || '教材顺序未知'}</p>${node(e.from, parent.get(e.from) !== id)}</li>`;
      }).join('');
      return `<div class="node"><button type="button" data-node="${key}" aria-pressed="false">${name}${label}</button>${toggle}</div>` +
        (branch ? `<ul class="branch" id="pre-${key}">${branch}</ul>` : '');
    }
    $('tree').innerHTML = node(graph.target, false);
    $('count').textContent = graph.truncated
      ? `共 ${graph.total} 个能力点，已显示目标及最近三层，共 ${graph.nodes.length} 个。`
      : graph.total === 1 ? '这个目标目前没有记录前置能力点。' : `含目标共 ${graph.total} 个能力点 · ${graph.edges.length} 条前置关系`;
  }

  function diagnostic(set, title) {
    if (!ready.has(set?.status) || !set.items?.length) return '';
    const items = set.items.map((item, i) => {
      const stem = `<h3>第 ${i+1} 题</h3><p>${esc(item.stem)}</p>`;
      if (item.type === 'choice') {
        const options = Object.entries(item.options).map(([k,v]) => `<li>${esc(k)}. ${esc(v)}</li>`).join('');
        return stem + `<ul>${options}</ul><details><summary>看参考答案</summary><p>${esc(item.answer)}</p></details>`;
      }
      return stem + `<details><summary>看观察要点</summary><ul>${(item.lookFor || []).map(v => '<li>' + esc(v) + '</li>').join('')}</ul></details>`;
    });
    return `<details open><summary>${title} · ${items.length} 题</summary>${items.join('')}</details>`;
  }

  async function inspect(id, focus) {
    const run = ++infoRun;
    for (const b of $('tree').querySelectorAll('[data-node]')) b.setAttribute('aria-pressed', String(b.dataset.node === id));
    $('info').innerHTML = `<p class="path-meta">能力点诊断</p><h2 tabindex="-1">${esc(statements.get(id))}</h2>
      <a href="${OK.atlasUrl(id)}">查看完整能力档案</a><div id="questions" aria-live="polite"><p>正在读题…</p></div>`;
    if (focus && matchMedia('(max-width: 780px)').matches) $('info').querySelector('h2').focus();
    try {
      const cap = await OK.cap(id);
      if (run !== infoRun) return;
      $('questions').innerHTML = (diagnostic(cap.diagnostics, '第一套小诊断') + diagnostic(cap.diagnostics2, '第二套小诊断')) ||
        '<p>这个能力点暂时没有已审定的诊断题。</p>';
    } catch {
      if (run !== infoRun) return;
      $('questions').innerHTML = '<p>诊断题读取失败。</p><button class="oka-btn" type="button">重新读题</button>';
      $('questions').querySelector('button').onclick = () => inspect(id, false);
    }
  }

  async function load(id) {
    const run = ++graphRun;
    ++infoRun;
    $('status').textContent = '正在读取前置路线…';
    $('layout').hidden = true;
    try {
      const graph = await OK.api('paths/' + encodeURIComponent(id) + '.json');
      if (run !== graphRun) return;
      draw(graph);
      $('layout').hidden = false;
      $('status').textContent = '';
      inspect(graph.target, false);
    } catch {
      if (run !== graphRun) return;
      $('status').innerHTML = '未能读取这条路线。请检查目标编号，或重新选择目标。 <button class="oka-btn" type="button">重试</button>';
      $('status').querySelector('button').onclick = () => load(id);
    }
  }

  function navigate(id) {
    const url = new URL(location.href);
    if (url.searchParams.get('id') !== id) {
      url.searchParams.set('id', id);
      history.pushState(null, '', url);
    }
    ++searchRun;
    $('hits').hidden = true;
    $('query').value = '';
    load(id);
  }

  function linkedTarget() {
    const id = new URLSearchParams(location.search).get('id');
    return OK.isId(id) ? id : first;
  }

  document.querySelector('.path-picker').onclick = e => {
    const b = e.target.closest('button[data-target]');
    if (b) navigate(b.dataset.target);
  };
  $('query').oninput = async () => {
    const term = $('query').value.trim(), run = ++searchRun;
    $('hits').hidden = !term;
    if (!term) return;
    $('hits').textContent = '正在查找…';
    try {
      const {hits} = await OK.search(term, null, 16);
      if (run !== searchRun) return;
      $('hits').innerHTML = hits.map(c => `<button type="button" data-target="${esc(c.id)}">${esc(c.subject)} · ${esc(c.statement)}</button>`).join('') || '没有找到，请换个说法。';
    } catch { if (run === searchRun) $('hits').textContent = '暂时无法搜索。可用下方示例，或重新输入。'; }
  };
  $('query').onkeydown = e => { if (e.key === 'Escape') { ++searchRun; $('hits').hidden = true; } };
  $('tree').onclick = e => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.dataset.node) { inspect(b.dataset.node, true); return; }
    const branch = $('pre-' + b.dataset.fold);
    branch.hidden = !branch.hidden;
    b.setAttribute('aria-expanded', String(!branch.hidden));
    b.textContent = branch.hidden ? '展开前置' : '收起前置';
  };
  $('print-map').onclick = () => window.print();
  window.addEventListener('popstate', () => load(linkedTarget()));
  load(linkedTarget());
})();

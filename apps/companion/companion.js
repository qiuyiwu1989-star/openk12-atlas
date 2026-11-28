/* 学伴接入说明 · 演示：你扮演孩子，学伴沿「必须先会」往回找，每一步用能力点自带的提问；
 * 有追问草稿（/apps/data/probes/）的能力点可以再追问一句，标「草稿·待审」；没有就退回 assess.prompt。
 * 只读公开数据，不保存任何输入。 */
(function () {
  'use strict';
  var $ = OK.$, $$ = OK.$$, esc = OK.esc;
  var MAX_DEPTH = 3;
  var rootId = 'ca_juXGkySv', path = [], visited = {}, done = false, busy = false, run = 0;
  var chat = $('#chat'), reply = $('#reply'), side = $('#side');

  function name() { return $('#name').value.trim() || '你'; }

  // ---------- 文档部分：标签页、复制代码、目录高亮 ----------
  var tabs = $$('[role="tab"]');
  function selectTab(t) {
    tabs.forEach(function (x) {
      var on = x === t;
      x.setAttribute('aria-selected', String(on)); x.tabIndex = on ? 0 : -1;
      document.getElementById(x.getAttribute('aria-controls')).hidden = !on;
    });
  }
  tabs.forEach(function (t, i) {
    t.addEventListener('click', function () { selectTab(t); });
    t.addEventListener('keydown', function (e) {
      if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
      var n = tabs[(i + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length]; selectTab(n); n.focus();
    });
  });
  document.addEventListener('click', function (e) {
    var b = e.target.closest('[data-copy-pre]'); if (!b) return;
    var code = b.parentNode.querySelector('pre').innerText;
    OK.toast && window.OKA && OKA.copy(code).then(function () { b.textContent = '已复制'; OK.toast('已复制代码'); setTimeout(function () { b.textContent = '复制'; }, 1500); });
  });
  if ('IntersectionObserver' in window) {
    var links = $$('#toc a'), secs = links.map(function (a) { return document.querySelector(a.getAttribute('href')); });
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (en) { if (en.isIntersecting) links.forEach(function (a, i) { a.classList.toggle('is-on', secs[i] === en.target); }); });
    }, { rootMargin: '-20% 0px -70% 0px' });
    secs.forEach(function (s) { if (s) io.observe(s); });
  }
  OK.data('probes').then(function (ix) {
    $('#probe-count').textContent = ix && ix.count ? '现有 ' + ix.count + ' 条，持续增加中' : '还在生成中';
    if (ix && ix.ids && ix.ids.indexOf('ca_5ZxWWVJ8') < 0) {
      var c = $('#examples [data-id="ca_5ZxWWVJ8"]');
      if (c && ix.ids.length) { c.dataset.id = ix.ids[0]; c.textContent = '有追问草稿的例子'; } else if (c) c.remove();
    }
    if (!ix) { var c2 = $('#examples [data-id="ca_5ZxWWVJ8"]'); if (c2) c2.remove(); }
  });

  // ---------- 演示 ----------
  function msg(kind, html, who) {
    chat.insertAdjacentHTML('beforeend', '<div class="oka-chat__msg oka-chat__msg--' + kind + '">' + (who ? '<span class="oka-chat__who">' + esc(who) + '</span>' : '') + html + '</div>');
    chat.scrollTop = chat.scrollHeight;
  }
  function askText(c) {
    var p = OK.prompt(c, name());
    return p || ('（这一条还没有现成的提问，学伴改用课标的话来问）' + name() + '能做到这件事吗：' + c.statement + '？');
  }
  function buttons() {
    if (done) {
      reply.innerHTML = '<button class="oka-btn" type="button" data-act="restart">再来一次</button>';
      return;
    }
    var cur = path[path.length - 1], hasProbe = cur && cur.probes && cur.pi < cur.probes.probes.length;
    reply.innerHTML = (hasProbe ? '<button class="oka-btn oka-btn--ghost" type="button" data-act="probe">再追问一句</button>' : '') +
      '<button class="oka-btn" type="button" data-act="no">答不上</button><button class="oka-btn oka-btn--primary" type="button" data-act="yes">答得上</button>';
  }
  function renderSide() {
    var cur = path[path.length - 1];
    if (!cur) { side.innerHTML = OK.loading(); return; }
    var c = cur.cap, ev = OK.evidence(c), pr = cur.probes;
    var labels = path.map(function (n, i) { return i === 0 ? '卡住的' : '往回 ' + i + ' 层'; });
    side.innerHTML = '<h3 class="oka-panel__title">往回找的路径</h3><ol class="cp-path">' + path.map(function (n, i) {
      var st = n.state === 'ok' ? 'is-ok' : n.state === 'no' ? 'is-no' : 'is-now';
      return '<li class="' + st + '"><b>' + labels[i] + '</b><span>' + esc(n.cap.statement) + '</span><em>' + (n.state === 'ok' ? '答得上' : n.state === 'no' ? '答不上' : '正在问') + '</em></li>';
    }).join('') + '</ol>' +
      '<h4 class="oka-sub">正在问的这一条</h4><p style="margin:0 0 4px"><a href="' + OK.atlasUrl(c.id) + '" target="_blank" rel="noopener">' + esc(c.statement) + '</a></p>' +
      '<p class="oka-small oka-muted" style="margin:0;display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center">' + OK.capMeta(c) + (cur.link ? OK.strengthTag(cur.link) : '') + '</p>' +
      '<h4 class="oka-sub">答成这样就算会 <small>assess.evidence</small></h4>' + OK.renderList(ev, 'ok', '还在建设中，可以请老师判断。') +
      '<h4 class="oka-sub">追问库 ' + (pr ? '<span class="oka-tag oka-tag--ai">' + esc(pr.status || '草稿·待审') + '</span>' : '') + '</h4>' +
      (pr ? '<ol class="cp-probe">' + pr.probes.map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('') + '</ol>' +
        (pr.ifStuck ? '<div class="cp-stuck"><b>卡住时：</b>' + esc(pr.ifStuck) + '</div>' : '')
        : '<p class="oka-small oka-muted" style="margin:0">这一条还没有追问草稿（还在持续生成）。学伴先用 <code>assess.prompt</code> 和上面「答成这样就算会」来问。</p>');
  }
  function push(id, link) {
    var my = run;
    busy = true; reply.innerHTML = '<span class="oka-loading" style="padding:4px"><span class="oka-spinner"></span>学伴在查图谱…</span>';
    return Promise.all([OK.cap(id), OK.probes(id)]).then(function (r) {
      if (my !== run) return;
      var c = r[0], node = { cap: c, link: link, state: 'now', probes: r[1], pi: 0 };
      visited[id] = 1; path.push(node);
      var lead = '';
      if (link) lead = '<span class="oka-small" style="display:block;margin-bottom:6px;color:var(--oka-text-2)">没关系，我们先看看前面一步。' + (link.reason ? esc(link.reason.replace(/[。；;，,.\s]+$/, '')) + '。' : '') + '</span>';
      msg('bot', lead + esc(askText(c)) + '<span class="oka-chat__sub">对应：' + esc(c.statement) + '</span>', '学伴');
      busy = false; renderSide(); buttons();
    }, function () {
      if (my !== run) return;
      busy = false; msg('sys', '读取失败，请稍后再试'); done = true; buttons();
    });
  }
  function finish(html) { done = true; msg('bot', html, '学伴 → 老师'); renderSide(); buttons(); }
  function onAct(act) {
    if (busy) return;
    var cur = path[path.length - 1];
    if (act === 'restart') { start(rootId); return; }
    if (!cur || done) return;
    if (act === 'probe') {
      var p = cur.probes.probes[cur.pi++];
      msg('bot', esc(p) + '<span class="oka-chat__sub"><span class="oka-tag oka-tag--ai">追问 · 草稿待审</span></span>', '学伴');
      buttons(); return;
    }
    if (act === 'yes') {
      msg('kid', '答得上', name());
      cur.state = 'ok';
      if (path.length === 1) {
        finish('答得不错，回到原来的题继续做。<span class="oka-chat__sub">记录：在「' + esc(cur.cap.statement) + '」上没有卡住，不需要往回补。</span>');
      } else {
        var up = path[path.length - 2];
        finish('找到分界了：会「' + esc(cur.cap.statement) + '」，还没做到「' + esc(up.cap.statement) + '」。我们就从这一步开始练，练会了再回到原来的题。' +
          '<span class="oka-chat__sub">交给老师的记录：卡在往回第 ' + (path.length - 2) + ' 层，建议从「' + esc(up.cap.statement) + '」练起。是否补、怎么补，由老师决定。</span>');
      }
      return;
    }
    if (act === 'no') {
      msg('kid', '答不上', name());
      cur.state = 'no';
      var pre = OK.sortPre(cur.cap.prerequisites).filter(function (x) { return !visited[x.id]; });
      if (path.length > MAX_DEPTH || !pre.length) {
        finish((pre.length ? '已经往回找了 ' + MAX_DEPTH + ' 层，' : '图谱里没有再往回的前置了，') + '学伴先停在这里，请老师来判断从哪里补。' +
          '<span class="oka-chat__sub">交给老师的记录：从「' + esc(path[0].cap.statement) + '」往回 ' + (path.length - 1) + ' 层都还答不上。</span>');
        return;
      }
      renderSide();
      push(pre[0].id, pre[0]);
    }
  }
  reply.addEventListener('click', function (e) { var b = e.target.closest('[data-act]'); if (b) onAct(b.dataset.act); });

  function start(id) {
    rootId = id; run++; path = []; visited = {}; done = false; busy = false;
    chat.innerHTML = ''; renderSide();
    msg('sys', '演示开始 · 你扮演孩子');
    push(id, null);
  }

  // 选能力点
  var timer = null, hits = $('#hits');
  function search() {
    var text = $('#q').value.trim();
    if (!text) { hits.classList.add('oka-hidden'); hits.innerHTML = ''; return; }
    OK.search(text, null, 30).then(function (r) {
      hits.classList.remove('oka-hidden');
      hits.innerHTML = r.hits.map(function (x) {
        return '<li><button class="oka-pick__item" type="button" data-id="' + esc(x.id) + '">' + esc(x.statement) + '<span class="oka-pick__meta">' + OK.capMeta(x) + '</span></button></li>';
      }).join('') || '<li><p class="oka-muted" style="padding:14px 16px;margin:0">没有找到，换个关键词。</p></li>';
    });
  }
  $('#q').addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(search, 150); });
  function pick(id) {
    hits.classList.add('oka-hidden'); $('#q').value = '';
    $$('#examples [data-id]').forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.id === id)); });
    start(id);
    if (window.innerWidth < 900) $('.cp-demo').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
  hits.addEventListener('click', function (e) { var b = e.target.closest('[data-id]'); if (b) pick(b.dataset.id); });
  $('#examples').addEventListener('click', function (e) { var b = e.target.closest('[data-id]'); if (b) pick(b.dataset.id); });
  $('#name').addEventListener('change', function () { start(rootId); });

  var h = decodeURIComponent(location.hash.slice(1)), qs = new URLSearchParams(location.search).get('id');
  start(OK.isId(qs) ? qs : OK.isId(h) ? h : rootId);
  $$('#examples [data-id]').forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.id === rootId)); });
})();

/* atlas.js —— /atlas/ 页面组的交互（原生 JS，无依赖）。通用的搜索、复制、手机菜单在 /assets/oka/oka.js。
   1. 列表折叠      ul[data-clip="N"]：超过 N 条先收起，「再看 M 条」展开
   2. 列表筛选      [data-oka-filter]：按学科 / 年级段 / 模块单选，按「有量规」「能对上教材」叠加；数字跟着变，地址栏记住
   3. 学科卡片      [data-subj-stage]：图谱首页按学段切换每个学科的数量
   4. 搜索结果      /atlas/?q=关键词：完整结果列表（数据和 oka.js 共用一份）
   5. 能力档案页    课标原文过长时折叠、本页目录高亮、「这一条有问题」表单
   没有脚本时：列表全部展开、表单照常提交。 */
(function () {
  'use strict';
  var d = document;
  function all(s, r) { return Array.prototype.slice.call((r || d).querySelectorAll(s)); }
  function fmt(n) { return Number(n).toLocaleString('zh-CN'); }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function kids(ul) { return Array.prototype.filter.call(ul.children, function (x) { return x.tagName === 'LI'; }); }

  /* ---------- 1. 列表折叠 ---------- */
  function clip(ul, force) {
    var lim = +ul.getAttribute('data-clip') || 8;
    var vis = kids(ul).filter(function (li) { var out = li.hasAttribute('data-f-out'); li.hidden = out; return !out; });
    var long = vis.length > lim + 2, open = !!(ul._open || force);
    if (long && !open) vis.forEach(function (li, i) { if (i >= lim) li.hidden = true; });
    var b = ul._more;
    if (long && !force) {
      if (!b) {
        b = ul._more = d.createElement('button');
        b.type = 'button';
        b.className = 'oka-more';
        ul.parentNode.insertBefore(b, ul.nextSibling);
        b.addEventListener('click', function () {
          ul._open = !ul._open;
          clip(ul);
          if (!ul._open) { var r = ul.getBoundingClientRect(); if (r.top < 0) ul.scrollIntoView({ block: 'start' }); }
        });
      }
      b.hidden = false;
      b.setAttribute('aria-expanded', open ? 'true' : 'false');
      b.textContent = open ? '收起' : '再看 ' + fmt(vis.length - lim) + ' 条';
    } else if (b) b.hidden = true;
  }

  /* ---------- 2. 列表筛选 ---------- */
  all('[data-oka-filter]').forEach(function (root) {
    var groups = all('[data-f-group]', root), flagBtns = all('[data-f-flag]', root);
    var items = all('li[data-sub]', root), secs = all('[data-f-sec]', root), subs = all('[data-f-sub]', root), uls = all('ul[data-clip]', root);
    var countEl = root.querySelector('[data-f-count]'), none = root.querySelector('.oka-browse__none');
    var state = {}, flags = {}, total = items.length;
    function ok(li, skip, skipFlag) {
      for (var k in state) if (k !== skip && state[k] && li.getAttribute('data-' + k) !== state[k]) return false;
      for (var f in flags) if (f !== skipFlag && flags[f] && li.getAttribute('data-' + f) !== '1') return false;
      return true;
    }
    function press(btns, on) { btns.forEach(function (b) { b.setAttribute('aria-pressed', on(b) ? 'true' : 'false'); }); }
    function apply(user) {
      var n = 0;
      items.forEach(function (li) { if (ok(li)) { li.removeAttribute('data-f-out'); n++; } else li.setAttribute('data-f-out', ''); });
      var shown = 0;
      secs.forEach(function (s) {
        var k = s.querySelectorAll('li[data-sub]:not([data-f-out])').length;
        s.hidden = !k; if (k) shown++;
        var ne = s.querySelector('.oka-capgroup__n'); if (ne) ne.textContent = fmt(k);
      });
      subs.forEach(function (s) {
        var k = s.querySelectorAll('li[data-sub]:not([data-f-out])').length;
        s.hidden = !k;
        var ne = s.querySelector('h3 [data-f-n]'); if (ne) ne.textContent = fmt(k);
      });
      uls.forEach(function (ul) { clip(ul, shown === 1); });
      groups.forEach(function (g) {
        var key = g.getAttribute('data-f-group');
        all('[data-f-val]', g).forEach(function (b) {
          var v = b.getAttribute('data-f-val'), c = 0;
          items.forEach(function (li) { if (ok(li, key) && (!v || li.getAttribute('data-' + key) === v)) c++; });
          b.querySelector('.oka-chip__n').textContent = fmt(c);
          b.classList.toggle('is-empty', !c && b.getAttribute('aria-pressed') !== 'true');
        });
      });
      flagBtns.forEach(function (b) {
        var f = b.getAttribute('data-f-flag'), c = 0;
        items.forEach(function (li) { if (ok(li, null, f) && li.getAttribute('data-' + f) === '1') c++; });
        b.querySelector('.oka-chip__n').textContent = fmt(c);
      });
      if (countEl) countEl.textContent = n === total ? '共 ' + fmt(total) + ' 条' : '筛出 ' + fmt(n) + ' 条（共 ' + fmt(total) + ' 条）';
      if (none) none.hidden = n > 0;
      if (user && window.history && history.replaceState) {
        var p = new URLSearchParams(location.search);
        groups.forEach(function (g) { var k = g.getAttribute('data-f-group'); var v = state[k]; if (v) p.set(k, v); else p.delete(k); });
        flagBtns.forEach(function (b) { var f = b.getAttribute('data-f-flag'); if (flags[f]) p.set(f, '1'); else p.delete(f); });
        var qs = p.toString();
        history.replaceState(null, '', location.pathname + (qs ? '?' + qs : '') + location.hash);
      }
    }
    groups.forEach(function (g) {
      var key = g.getAttribute('data-f-group'), btns = all('[data-f-val]', g);
      g.addEventListener('click', function (e) {
        var b = e.target.closest('[data-f-val]'); if (!b) return;
        state[key] = b.getAttribute('data-f-val');
        press(btns, function (x) { return x === b; });
        uls.forEach(function (ul) { ul._open = false; });
        apply(true);
      });
    });
    flagBtns.forEach(function (b) {
      b.addEventListener('click', function () {
        var f = b.getAttribute('data-f-flag');
        flags[f] = !flags[f];
        b.setAttribute('aria-pressed', flags[f] ? 'true' : 'false');
        apply(true);
      });
    });
    // 地址里带着筛选条件就先选上（例如 /atlas/grades/high/?c=必修）
    var p = new URLSearchParams(location.search);
    groups.forEach(function (g) {
      var key = g.getAttribute('data-f-group'), v = p.get(key);
      if (!v) return;
      var btns = all('[data-f-val]', g), hit = btns.filter(function (b) { return b.getAttribute('data-f-val') === v; })[0];
      if (hit) { state[key] = v; press(btns, function (x) { return x === hit; }); }
    });
    flagBtns.forEach(function (b) { var f = b.getAttribute('data-f-flag'); if (p.get(f) === '1') { flags[f] = true; b.setAttribute('aria-pressed', 'true'); } });
    apply();
  });
  // 筛选区以外的长列表（能力档案页的前置、后续）
  all('ul[data-clip]').forEach(function (ul) { if (!ul.closest('[data-oka-filter]')) clip(ul); });

  /* ---------- 3. 图谱首页：学科卡片按学段切换 ---------- */
  var sw = d.querySelector('[data-subj-stage]');
  if (sw) {
    var tiles = all(".oka-subjtile"), btns = all('[data-f-val]', sw);
    tiles.forEach(function (t) { t._href = t.getAttribute('href'); });
    sw.addEventListener('click', function (e) {
      var b = e.target.closest('[data-f-val]'); if (!b) return;
      var key = b.getAttribute('data-f-val');
      btns.forEach(function (x) { x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); });
      tiles.forEach(function (t) {
        var n = +(key ? t.getAttribute('data-' + key) : t.getAttribute('data-n'));
        t.hidden = !n;
        t.querySelector('[data-subj-n]').textContent = fmt(n);
        t.setAttribute('href', t._href + (key ? '#st-' + key : ''));
      });
    });
  }

  /* ---------- 4. 搜索结果：/atlas/?q= ---------- */
  var res = d.getElementById('atlas-results');
  var mq = location.search.match(/[?&]q=([^&]*)/);
  if (res && mq && window.OKA) {
    var q = '';
    try { q = decodeURIComponent(mq[1].replace(/\+/g, ' ')).trim(); } catch (_) {}
    if (q) {
      var inp = d.getElementById('q'); if (inp) inp.value = q;
      res.hidden = false;
      res.innerHTML = '<div class="oka-loading"><span class="oka-spinner"></span>正在载入能力点…</div>';
      OKA.search.load().then(function () {
        var r = OKA.search.query(q, 200), terms = q.toLowerCase().split(/\s+/);
        var head = '<div class="oka-results__head"><p>「' + esc(q) + '」找到 <b>' + fmt(r.total) + '</b> 条' +
          (r.total > r.hits.length ? '，先列前 ' + r.hits.length + ' 条，换个更具体的词能更快找到' : '') +
          '</p><a class="oka-btn oka-btn--ghost oka-btn--sm" href="/atlas/">清除</a></div>';
        if (!r.hits.length) {
          res.innerHTML = head + '<div class="oka-empty"><p class="oka-empty__title">没有找到含「' + esc(q) + '」的能力点</p><p>换个说法试试，比如更短的词；或者在下面按年级、学科浏览。</p></div>';
          return;
        }
        res.innerHTML = head + '<ul class="oka-list oka-caps" data-clip="20">' + r.hits.map(function (x) {
          var s = esc(x.s);
          terms.forEach(function (t) { if (t) s = s.split(esc(t)).join('<mark>' + esc(t) + '</mark>'); });
          return '<li><a class="oka-list__item" href="/atlas/' + encodeURIComponent(x.id) + '/"><span class="oka-list__main"><span class="oka-list__title">' + s +
            '</span><span class="oka-list__meta">' + (x.dep ? '<span class="oka-tag oka-tag--danger">已弃用</span>' : '') + '<span>' + esc(x.sub) + '</span><span>' +
            ((x.from === 10 && x.to === 12) ? '高中' : OKA.gradeRange(x.from, x.to)) + '</span><span class="oka-id-text">' + esc(x.id) + '</span></span></span></a></li>';
        }).join('') + '</ul>';
        clip(res.querySelector('ul'));
      }, function () {
        res.innerHTML = '<div class="oka-alert oka-alert--danger"><p><b class="oka-alert__title">没有载入成功</b>请检查网络后刷新。</p></div>';
      });
    }
  }

  /* ---------- 5. 能力档案页 ---------- */
  all('blockquote[data-clamp]').forEach(function (q) {
    var t = q.querySelector('.oka-quote__text');
    q.classList.add('is-clamped');
    if (t.scrollHeight <= t.clientHeight + 4) { q.classList.remove('is-clamped'); return; }
    var b = d.createElement('button');
    b.type = 'button'; b.className = 'oka-btn oka-btn--ghost oka-btn--sm oka-quote__more'; b.textContent = '展开全文';
    b.setAttribute('aria-expanded', 'false');
    q.insertBefore(b, t.nextSibling);
    b.addEventListener('click', function () {
      var c = q.classList.toggle('is-clamped');
      b.textContent = c ? '展开全文' : '收起';
      b.setAttribute('aria-expanded', c ? 'false' : 'true');
    });
  });

  // 本页目录：当前读到哪一节
  var toc = all('.oka-toc a');
  if (toc.length && 'IntersectionObserver' in window) {
    var map = {};
    toc.forEach(function (a) { map[a.getAttribute('href').slice(1)] = a; });
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (en) {
        if (!en.isIntersecting) return;
        toc.forEach(function (a) { a.removeAttribute('aria-current'); });
        var a = map[en.target.id]; if (a) a.setAttribute('aria-current', 'true');
      });
    }, { rootMargin: '-20% 0px -70% 0px' });
    Object.keys(map).forEach(function (id) { var el = d.getElementById(id); if (el) io.observe(el); });
  }

  // 「这一条有问题」
  var fb = d.getElementById('feedback');
  if (fb && fb.tagName === 'DETAILS') {
    var tog = fb.querySelector('.oka-fb__toggle');
    var openFb = function (focus) {
      fb.open = true;
      setTimeout(function () {
        fb.scrollIntoView({ block: 'start', behavior: 'smooth' });
        if (focus) { var r = fb.querySelector('input[type=radio]'); if (r) r.focus({ preventScroll: true }); }
      }, 30);
    };
    fb.addEventListener('toggle', function () { if (tog) tog.textContent = fb.open ? '收起' : '告诉我们'; });
    all('[data-fb-open], .oka-toc a[href="#feedback"]').forEach(function (a) {
      a.addEventListener('click', function (e) { e.preventDefault(); openFb(true); if (history.replaceState) history.replaceState(null, '', '#feedback'); });
    });
    if (location.hash === '#feedback') openFb(false);
  }
  all('form.oka-fb__form').forEach(function (form) {
    form.addEventListener('submit', function (ev) {
      if (!window.fetch) return;
      ev.preventDefault();
      var msg = form.querySelector('.oka-fb__msg'), btn = form.querySelector('button[type=submit]');
      var fd = new FormData(form), data = {};
      fd.forEach(function (v, k) { data[k] = v; });
      msg.className = 'oka-fb__msg'; msg.innerHTML = '<span class="oka-spinner"></span>正在提交…'; btn.disabled = true;
      fetch(form.getAttribute('action'), { method: 'POST', headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' }, body: JSON.stringify(data) })
        .then(function (r) { return r.json().catch(function () { return { ok: false }; }).then(function (j) { return { s: r.status, j: j }; }); })
        .then(function (x) {
          if (x.j && x.j.ok) {
            msg.className = 'oka-fb__msg is-ok'; msg.textContent = '收到了，谢谢！我们会在复盘时逐条看。';
            form.reset();
          } else {
            msg.className = 'oka-fb__msg is-err';
            msg.textContent = x.s === 429 ? '提交得太频繁了，请过一分钟再试。' : ((x.j && x.j.error) || '没有提交成功，请稍后再试，或用下面的 GitHub 链接。');
          }
        }, function () { msg.className = 'oka-fb__msg is-err'; msg.textContent = '网络不通，没有提交成功，请稍后再试。'; })
        .then(function () { btn.disabled = false; });
    });
  });
})();

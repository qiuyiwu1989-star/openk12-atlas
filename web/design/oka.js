/* ==========================================================================
   oka.js —— OpenK12 Atlas 设计系统 v1 的通用交互（原生 JS，无依赖，约 8 KB）
   发布路径：/assets/oka/oka.js（源文件 web/design/oka.js）。放在 </body> 前：
     <script src="/assets/oka/oka.js" defer></script>

   自动接管页面上的：
   1. 手机菜单    .oka-header 里的 [data-oka-menu]
   2. 复制编号    任何 [data-oka-copy="要复制的文字"]
   3. 全站搜索    任何 [data-oka-search]（结构见 /design/#search）
                  数据复用 /api/v1/search.json，第一次聚焦时才下载，之后全页共用一份。
                  键盘：↑ ↓ 选择，回车打开，Esc 收起；页面任意处按 / 聚焦第一个搜索框。
   对外：window.OKA = { search, copy, toast, gradeLabel, gradeRange, fmt }
   ========================================================================== */
(function () {
  'use strict';
  var d = document;
  var SEARCH_URL = '/api/v1/search.json';
  var ATLAS = function (id) { return '/atlas/' + encodeURIComponent(id) + '/'; };

  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function fmt(n) { return typeof n === 'number' ? n.toLocaleString('zh-CN') : n; }
  var CN = ['', '一', '二', '三', '四', '五', '六', '七', '八', '九'];
  function gradeLabel(n) { n = +n; return n >= 1 && n <= 9 ? CN[n] + '年级' : ({ 10: '高一', 11: '高二', 12: '高三' }[n] || ''); }
  function gradeRange(a, b) {
    if (!a) return '年级未定';
    b = b || a;
    if (a === b) return gradeLabel(a);
    if (a >= 10) return gradeLabel(a) + '–' + gradeLabel(b);
    if (b >= 10) return a + ' 年级–' + gradeLabel(b);
    return a + '–' + b + ' 年级';
  }

  /* ---------- 轻提示 ---------- */
  var toastEl, toastT;
  function toast(msg) {
    if (!toastEl) { toastEl = d.createElement('div'); toastEl.className = 'oka-toast'; toastEl.setAttribute('role', 'status'); d.body.appendChild(toastEl); }
    toastEl.textContent = msg;
    toastEl.classList.add('is-on');
    clearTimeout(toastT);
    toastT = setTimeout(function () { toastEl.classList.remove('is-on'); }, 1600);
  }

  /* ---------- 1. 手机菜单 ---------- */
  function initMenu(header) {
    var btn = header.querySelector('[data-oka-menu]');
    if (!btn || btn._oka) return;
    btn._oka = 1;
    function set(open) {
      header.classList.toggle('is-open', open);
      btn.setAttribute('aria-expanded', open ? 'true' : 'false');
      btn.setAttribute('aria-label', open ? '关闭菜单' : '打开菜单');
    }
    btn.addEventListener('click', function () { set(!header.classList.contains('is-open')); });
    header.addEventListener('click', function (e) { if (e.target.closest && e.target.closest('.oka-nav a')) set(false); });
    d.addEventListener('keydown', function (e) { if (e.key === 'Escape' && header.classList.contains('is-open')) { set(false); btn.focus(); } });
    d.addEventListener('click', function (e) { if (header.classList.contains('is-open') && !header.contains(e.target)) set(false); });
    window.addEventListener('resize', function () { if (window.innerWidth > 860) set(false); });
  }

  /* ---------- 2. 复制 ---------- */
  function copy(text) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
    return new Promise(function (ok, no) {
      var t = d.createElement('textarea');
      t.value = text; t.setAttribute('readonly', ''); t.style.position = 'fixed'; t.style.opacity = '0';
      d.body.appendChild(t); t.select();
      try { d.execCommand('copy') ? ok() : no(); } catch (e) { no(e); }
      d.body.removeChild(t);
    });
  }
  d.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('[data-oka-copy]');
    if (!b) return;
    e.preventDefault();
    var text = b.getAttribute('data-oka-copy');
    copy(text).then(function () {
      b.classList.add('is-done');
      var lab = b.querySelector('[data-oka-copy-label]');
      var old = lab && lab.textContent;
      if (lab) lab.textContent = '已复制';
      toast('已复制 ' + text);
      setTimeout(function () { b.classList.remove('is-done'); if (lab) lab.textContent = old; }, 1600);
    }, function () { toast('复制失败，请手动选择'); });
  });

  /* ---------- 3. 搜索 ---------- */
  var data = null, loading = null;
  function load() {
    if (data) return Promise.resolve(data);
    if (!loading) {
      loading = fetch(SEARCH_URL).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); }).then(function (j) {
        var f = j.fields, ix = {}; f.forEach(function (k, i) { ix[k] = i; });
        data = j.rows.map(function (r) {
          return { id: r[ix.id], s: r[ix.statement] || '', sub: r[ix.subject] || '', from: r[ix.from], to: r[ix.to], dep: !!r[ix.deprecated], tm: ix.terms != null ? r[ix.terms] || '' : '' };
        });
        // 搜索说法（老师、家长常用的叫法）放在最后：说法里直接命中的排在前面
        data.forEach(function (x) { x.hay = (x.s + '\u0001' + x.sub + '\u0001' + x.id + '\u0001' + x.tm).toLowerCase(); });
        return data;
      });
      loading.catch(function () { loading = null; });
    }
    return loading;
  }
  // 返回 { total, hits }：所有词都要出现；在用的排在弃用前，词出现得越靠前、句子越短越靠前
  function query(q, limit) {
    q = (q || '').trim().toLowerCase();
    if (!q || !data) return { total: 0, hits: [] };
    var terms = q.split(/\s+/).filter(Boolean), out = [];
    for (var i = 0; i < data.length; i++) {
      var x = data[i], ok = true, pos = 0;
      for (var t = 0; t < terms.length; t++) { var p = x.hay.indexOf(terms[t]); if (p < 0) { ok = false; break; } pos += p; }
      if (!ok) continue;
      var exact = x.id.toLowerCase() === q ? -1e6 : 0;
      out.push({ x: x, score: exact + (x.dep ? 1e5 : 0) + pos * 2 + x.s.length * 0.3 + (x.sub === terms[0] ? -50 : 0) });
    }
    out.sort(function (a, b) { return a.score - b.score; });
    var live = out.filter(function (o) { return !o.x.dep; }).length;
    return { total: out.length, live: live, hits: out.slice(0, limit || 8).map(function (o) { return o.x; }) };
  }
  function mark(s, terms) {
    var h = esc(s);
    terms.forEach(function (t) {
      if (!t) return;
      var et = esc(t).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      h = h.replace(new RegExp('(' + et + ')(?![^<]*>)', 'gi'), '<mark>$1</mark>');
    });
    return h;
  }

  var uid = 0;
  function initSearch(box) {
    if (box._oka) return;
    box._oka = 1;
    var input = box.querySelector('input');
    if (!input) return;
    var limit = +box.getAttribute('data-oka-search-limit') || 8;
    var id = 'oka-s' + (++uid);
    var panel = box.querySelector('.oka-search__panel');
    if (!panel) { panel = d.createElement('div'); panel.className = 'oka-search__panel'; box.appendChild(panel); }
    input.setAttribute('role', 'combobox');
    input.setAttribute('aria-autocomplete', 'list');
    input.setAttribute('aria-expanded', 'false');
    input.setAttribute('aria-controls', id + '-list');
    input.setAttribute('autocomplete', 'off');
    input.setAttribute('spellcheck', 'false');
    var hits = [], sel = -1, timer = 0;

    function open(v) { box.classList.toggle('is-open', v); input.setAttribute('aria-expanded', v ? 'true' : 'false'); }
    function go(url) { window.location.href = url; }
    function allUrl() { return '/atlas/?q=' + encodeURIComponent(input.value.trim()); }
    function select(i) {
      sel = i;
      var items = panel.querySelectorAll('.oka-search__item');
      for (var k = 0; k < items.length; k++) items[k].setAttribute('aria-selected', k === i ? 'true' : 'false');
      if (items[i]) { input.setAttribute('aria-activedescendant', items[i].id); items[i].scrollIntoView({ block: 'nearest' }); }
      else input.removeAttribute('aria-activedescendant');
    }
    function render() {
      var q = input.value.trim();
      box.classList.toggle('is-active', !!q);
      if (!q) { open(false); hits = []; return; }
      if (!data) {
        panel.innerHTML = '<div class="oka-search__status"><span class="oka-spinner"></span>正在载入能力点…</div>';
        open(true);
        load().then(render, function () {
          panel.innerHTML = '<div class="oka-search__status">载入失败，请检查网络后再试。<a href="' + allUrl() + '">到图谱里搜</a></div>';
        });
        return;
      }
      var r = query(q, limit), terms = q.toLowerCase().split(/\s+/);
      hits = r.hits;
      if (!hits.length) {
        panel.innerHTML = '<div class="oka-search__status">没有找到含「' + esc(q) + '」的能力点。换个说法试试，比如更短的词。</div>';
        open(true); sel = -1; return;
      }
      panel.innerHTML = '<ul class="oka-search__list" role="listbox" id="' + id + '-list">' + hits.map(function (x, i) {
        return '<li class="oka-search__item" role="option" id="' + id + '-' + i + '" data-i="' + i + '" aria-selected="false">' +
          '<span>' + mark(x.s, terms) + '</span><span class="oka-search__meta"><span>' + esc(x.sub) + '</span><span>' + gradeRange(x.from, x.to) + '</span>' +
          (x.dep ? '<span>已弃用</span>' : '') + '<span class="oka-id-text">' + esc(x.id) + '</span></span></li>';
      }).join('') + '</ul><div class="oka-search__foot"><span>共 ' + fmt(r.total) + ' 条' +
        '<span class="oka-search__hint">　<kbd>↑</kbd> <kbd>↓</kbd> 选择　<kbd>回车</kbd> 打开</span></span><a href="' + allUrl() + '">在图谱中看全部 →</a></div>';
      open(true);
      select(0);
    }
    input.addEventListener('focus', function () { load().catch(function () {}); if (input.value.trim()) render(); });
    input.addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(render, data ? 40 : 0); });
    input.addEventListener('keydown', function (e) {
      if (e.isComposing || e.keyCode === 229) return;  // 中文输入法候选中，不抢键
      var n = hits.length;
      if (e.key === 'ArrowDown') { e.preventDefault(); if (!box.classList.contains('is-open')) render(); else if (n) select((sel + 1) % n); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); if (n) select((sel - 1 + n) % n); }
      else if (e.key === 'Enter') {
        e.preventDefault();
        if (!input.value.trim()) return;
        if (hits[sel]) go(ATLAS(hits[sel].id));
        else if (!data) load().then(function () { var r = query(input.value, 1); go(r.hits[0] ? ATLAS(r.hits[0].id) : allUrl()); }, function () { go(allUrl()); });
        else go(allUrl());
      } else if (e.key === 'Escape') { if (box.classList.contains('is-open')) { e.stopPropagation(); open(false); } else input.blur(); }
    });
    panel.addEventListener('mousedown', function (e) { if (e.target.closest('.oka-search__item')) e.preventDefault(); });
    panel.addEventListener('mousemove', function (e) { var it = e.target.closest('.oka-search__item'); if (it && +it.getAttribute('data-i') !== sel) select(+it.getAttribute('data-i')); });
    panel.addEventListener('click', function (e) { var it = e.target.closest('.oka-search__item'); if (it) go(ATLAS(hits[+it.getAttribute('data-i')].id)); });
    d.addEventListener('click', function (e) { if (!box.contains(e.target)) open(false); });
    var form = box.closest('form');
    if (form) form.addEventListener('submit', function (e) { e.preventDefault(); });
  }
  // 页面任意处按 / 聚焦第一个搜索框
  d.addEventListener('keydown', function (e) {
    if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey) return;
    var t = e.target, tag = t && t.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || (t && t.isContentEditable)) return;
    var inp = d.querySelector('[data-oka-search] input');
    if (inp && inp.offsetParent !== null) { e.preventDefault(); inp.focus(); inp.select(); }
  });

  function init(root) {
    root = root || d;
    [].forEach.call(root.querySelectorAll('.oka-header'), initMenu);
    [].forEach.call(root.querySelectorAll('[data-oka-search]'), initSearch);
  }
  if (d.readyState === 'loading') d.addEventListener('DOMContentLoaded', function () { init(); }); else init();

  window.OKA = { init: init, search: { load: load, query: query }, copy: copy, toast: toast, gradeLabel: gradeLabel, gradeRange: gradeRange, fmt: fmt, esc: esc };
})();

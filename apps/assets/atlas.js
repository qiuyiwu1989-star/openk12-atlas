/* OpenK12 Atlas · 应用共用脚本：读接口、读打包数据、前置链、量规，以及输出 oka- 组件的小函数。
 * 只用 GET 读取本站 /api/v1/ 与 /apps/data/，不向任何地方发送数据。
 * 搜索复用设计系统 oka.js 的全站搜索数据（window.OKA.search）。页面里按 oka.js → atlas.js → 页面脚本的顺序 defer 引入。 */
(function () {
  'use strict';
  var cache = {};
  function getJSON(url) {
    if (!cache[url]) {
      cache[url] = fetch(url, { credentials: 'omit' }).then(function (r) {
        if (!r.ok) throw new Error(r.status + ' ' + url);
        return r.json();
      });
      cache[url].catch(function () { delete cache[url]; });
    }
    return cache[url];
  }
  var API = '/api/v1/';
  // 打包数据跟着页面版本号走（atlas.js?v=xxx），重新发布后不会读到浏览器里的旧缓存
  var V = (document.currentScript && /[?&]v=([\w]+)/.exec(document.currentScript.src) || [])[1] || '';
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  var CN = ['', '一', '二', '三', '四', '五', '六', '七', '八', '九'];
  // 学科名 → 学科代号（设计系统的学科色用 data-subject="<代号>"）
  var SLUG = { '艺术': 'arts', '生物学': 'biology', '化学': 'chemistry', '语文': 'chinese', '英语': 'english', '美术': 'fine-arts', '法语': 'french',
    '通用技术': 'general-tech', '地理': 'geography', '德语': 'german', '历史': 'history', '信息科技': 'info-tech', '信息技术': 'info-tech-hs',
    '日语': 'japanese', '劳动': 'labor', '数学': 'math', '心理健康': 'mental-health', '道德与法治': 'morality-law', '音乐': 'music',
    '体育与健康': 'pe-health', '物理': 'physics', '思想政治': 'politics', '俄语': 'russian', '科学': 'science', '西班牙语': 'spanish' };
  var OK = {
    slug: function (name) { return SLUG[name] || ''; },
    // 给容器加学科色：<div ... data-subject="math">，样式里用 var(--subj)
    subjAttr: function (name) { var s = SLUG[name]; return s ? ' data-subject="' + s + '"' : ''; },
    subj: function (name) { return '<span class="oka-subj"' + OK.subjAttr(name) + '>' + esc(name) + '</span>'; },
    api: function (path) { return getJSON(API + path); },
    cap: function (id) { return getJSON(API + 'capabilities/' + encodeURIComponent(id) + '.json'); },
    // 打包进来的数据：缺了不报错，返回 null，由页面显示「建设中」
    data: function (name) { return getJSON('/apps/data/' + name + '.json' + (V ? '?v=' + V : '')).catch(function () { return null; }); },
    // 学伴追问库草稿：先看索引里有没有这一条，没有就不去取，返回 null
    probes: function (id) {
      return OK.data('probes').then(function (ix) {
        if (!ix || !ix.ids || ix.ids.indexOf(id) < 0) return null;
        return getJSON('/apps/data/probes/' + encodeURIComponent(id) + '.json' + (V ? '?v=' + V : '')).then(function (p) {
          return p && p.probes && p.probes.length ? p : null;
        }, function () { return null; });
      });
    },
    esc: esc,
    isId: function (s) { return /^ca_[A-Za-z0-9]{6,}$/.test(s || ''); },
    gradeName: function (n) {
      n = +n;
      if (n >= 1 && n <= 9) return CN[n] + '年级';
      return { 10: '高一', 11: '高二', 12: '高三' }[n] || '';
    },
    gradeRange: function (g) {
      if (!g || !g.from) return '年级未定';
      if (window.OKA && OKA.gradeRange) return OKA.gradeRange(g.from, g.to);
      var a = g.from, b = g.to || g.from;
      return a === b ? OK.gradeName(a) : (a + '–' + b + ' 年级');
    },
    inGrade: function (g, n) { return g && g.from && g.from <= n && n <= (g.to || g.from); },
    atlasUrl: function (id) { return '/atlas/' + encodeURIComponent(id) + '/'; },
    LABELS: { 1: '正在形成', 2: '基本达到', 3: '熟练运用' },
    // 量规：先看打包的三级量规，再看能力点自带的 assess.levels；都没有就返回 null
    rubric: function (cap, rubrics) {
      var r = rubrics && rubrics.items && rubrics.items[cap.id];
      if (r && r.levels && r.levels.length) return { levels: r.levels, basis: r.basis, status: r.status, from: 'rubrics' };
      var lv = cap.assess && cap.assess.levels;
      if (lv && lv.length) {
        return {
          levels: lv.map(function (x, i) {
            return typeof x === 'string' ? { level: i + 1, label: OK.LABELS[i + 1] || '', text: x }
              : { level: x.level || i + 1, label: x.label || OK.LABELS[i + 1] || '', text: x.text || x.description || '' };
          }), status: cap.assess.levelsStatus || '', from: 'capability'
        };
      }
      return null;
    },
    levelLabels: function (rb) {
      var L = { 1: OK.LABELS[1], 2: OK.LABELS[2], 3: OK.LABELS[3] };
      if (rb) rb.levels.forEach(function (l) { if (l.label) L[l.level] = l.label; });
      return L;
    },
    pitfalls: function (cap, rubrics) {
      var r = rubrics && rubrics.items && rubrics.items[cap.id];
      if (r && r.pitfalls && r.pitfalls.length) return r.pitfalls;
      return (cap.assess && cap.assess.pitfalls) || [];
    },
    evidence: function (cap) { return (cap.assess && cap.assess.evidence) || []; },
    prompt: function (cap, name) {
      var p = cap.assess && cap.assess.prompt;
      if (!p) return '';
      name = name || '你';
      // 「{{name}}，你能……」在称呼就是「你」时会变成「你，你能」，去掉重复
      if (name === '你') p = p.replace(/\{\{\s*name\s*\}\}\s*[，,]\s*(?=你)/g, '');
      return p.replace(/\{\{\s*name\s*\}\}/g, name);
    },
    // 前置排序：必须先会在前，教材惯例（不是真依赖）在最后
    sortPre: function (list) {
      function w(p) { return (p.strength === 'hard' ? 0 : 2) + (p.kind === 'convention' ? 4 : 0); }
      return (list || []).slice().sort(function (a, b) { return w(a) - w(b); });
    },
    // 往回找 depth 层前置。每层最多 per 条，防止一次拉太多文件。
    // leaves=true 时最后一层也取完整档案（学伴演示要用它的提问）
    walk: function (id, depth, per, leaves) {
      depth = depth || 2; per = per || 6;
      function go(cid, d, seen) {
        return OK.cap(cid).then(function (c) {
          var pre = OK.sortPre(c.prerequisites).filter(function (p) { return !seen[p.id]; }).slice(0, per);
          if (d <= 1 || !pre.length) {
            if (!leaves || !pre.length) return { cap: c, pre: pre.map(function (p) { return { link: p, children: [] }; }) };
            return Promise.all(pre.map(function (p) {
              return OK.cap(p.id).then(function (x) { return { link: p, cap: x, children: [] }; }, function () { return { link: p, children: [] }; });
            })).then(function (kids) { return { cap: c, pre: kids }; });
          }
          var s2 = Object.assign({}, seen); s2[cid] = 1;
          return Promise.all(pre.map(function (p) {
            return go(p.id, d - 1, s2).then(function (sub) { return { link: p, cap: sub.cap, children: sub.pre }; },
              function () { return { link: p, children: [] }; });
          })).then(function (kids) { return { cap: c, pre: kids }; });
        });
      }
      var seen = {}; seen[id] = 1;
      return go(id, depth, seen);
    },
    // 搜索：复用 oka.js 的全站搜索数据和排序；filter(x) 可再按学科、年级筛
    search: function (text, filter, limit) {
      if (!window.OKA) return Promise.resolve({ total: 0, hits: [] });
      return OKA.search.load().then(function () {
        var r = OKA.search.query(text, 5000);
        var hits = r.hits.filter(function (x) { return !x.dep && (!filter || filter(x)); });
        return { total: hits.length, hits: hits.slice(0, limit || 50).map(function (x) {
          return { id: x.id, statement: x.s, subject: x.sub, grades: { from: x.from, to: x.to } };
        }) };
      });
    },

    // ---------- 输出 oka- 组件 ----------
    strengthTag: function (p) {
      if (p.kind === 'convention') return '<span class="oka-tag">教材惯例</span>';
      return p.strength === 'hard' ? '<span class="oka-tag oka-tag--req">必须先会</span>' : '<span class="oka-tag oka-tag--rec">最好先会</span>';
    },
    meter: function (v, size) {
      return '<span class="oka-meter' + (size ? ' oka-meter--' + size : '') + '" data-v="' + (v || 0) + '" aria-hidden="true"><i></i><i></i><i></i></span>';
    },
    // opts.target：高亮哪一级（默认 2）；opts.flag：高亮那一级下面的小字
    renderRubric: function (rb, opts) {
      opts = opts || {};
      var target = opts.target === undefined ? 2 : opts.target;
      if (!rb) return '<div class="oka-alert oka-alert--warn"><p>这一条的三级量规还在建设中，可以先用「学会了的样子」判断。</p></div>';
      var h = '<ol class="oka-levels">' + rb.levels.map(function (l) {
        var on = l.level === target;
        return '<li class="oka-level' + (on ? ' is-target' : '') + '"><div class="oka-level__head">' + OK.meter(l.level) +
          '<b>' + esc(l.label || OK.LABELS[l.level]) + '</b><small>第 ' + l.level + ' 级</small></div><p>' + esc(l.text) + '</p>' +
          (on && opts.flag !== false ? '<span class="oka-level__flag">' + esc(opts.flag || '做到这一级就算会了') + '</span>' : '') + '</li>';
      }).join('') + '</ol>';
      if (opts.source !== false && (rb.basis || rb.status)) {
        h += '<p class="oka-small oka-muted" style="margin:8px 0 0">' + (rb.basis ? '依据：' + esc(rb.basis) : '') +
          (rb.basis && rb.status ? ' · ' : '') + (rb.status ? '<span class="oka-tag oka-tag--ai">' + esc(rb.status) + '</span>' : '') + '</p>';
      }
      return h;
    },
    renderList: function (list, kind, empty) {
      if (!list || !list.length) return '<p class="oka-muted oka-small" style="margin:0">' + (empty || '建设中。') + '</p>';
      return '<ul class="oka-bullets' + (kind ? ' oka-bullets--' + kind : '') + '">' + list.map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('') + '</ul>';
    },
    renderQuote: function (cap) {
      var st = cap.standard || {};
      if (!st.text) return '<p class="oka-muted oka-small" style="margin:0">课标原文建设中。</p>';
      return '<blockquote class="oka-quote">' + esc(st.text) + '<cite>' + esc(st.doc || '') + (st.page ? ' 第 ' + st.page + ' 页' : '') +
        (st.literacy && st.literacy.length ? ' · 核心素养：' + esc(st.literacy.join('、')) : '') + '</cite></blockquote>';
    },
    capMeta: function (c, extra) {
      return OK.subj(c.subject) + '<span>' + OK.gradeRange(c.grades) + '</span>' + (extra || '');
    },
    idChip: function (id) {
      return '<span class="oka-id">' + esc(id) + '<button class="oka-id__copy" type="button" data-oka-copy="' + esc(id) + '" aria-label="复制编号">' +
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/></svg><span data-oka-copy-label>复制</span></button></span>';
    },
    loading: function (msg) { return '<div class="oka-loading"><span class="oka-spinner"></span>' + esc(msg || '正在读取…') + '</div>'; },
    toast: function (m) { if (window.OKA) OKA.toast(m); },

    store: {
      get: function (k, d) { try { var v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch (e) { return d; } },
      set: function (k, v) { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch (e) { return false; } },
      del: function (k) { try { localStorage.removeItem(k); } catch (e) { } }
    },
    download: function (name, text, type) {
      var b = new Blob([text], { type: type || 'application/json;charset=utf-8' });
      var a = document.createElement('a');
      a.href = URL.createObjectURL(b); a.download = name;
      document.body.appendChild(a); a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 500);
    },
    today: function () {
      var d = new Date(), p = function (n) { return (n < 10 ? '0' : '') + n; };
      return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
    },
    $: function (s, el) { return (el || document).querySelector(s); },
    $$: function (s, el) { return Array.prototype.slice.call((el || document).querySelectorAll(s)); }
  };
  window.OK = OK;
})();

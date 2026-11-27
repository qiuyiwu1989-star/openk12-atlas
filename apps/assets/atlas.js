/* OpenK12 Atlas · 应用共用脚本：读接口、读打包数据、前置链、量规。
 * 只读取本站 /api/v1/ 与 /apps/data/，不向任何地方发送数据。 */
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
  var OK = {
    api: function (path) { return getJSON(API + path); },
    cap: function (id) { return getJSON(API + 'capabilities/' + encodeURIComponent(id) + '.json'); },
    // 打包进来的数据：缺了不报错，返回 null，由页面显示「建设中」
    data: function (name) { return getJSON('/apps/data/' + name + '.json' + (V ? '?v=' + V : '')).catch(function () { return null; }); },
    esc: function (s) {
      return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
        return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
      });
    },
    gradeName: function (n) {
      n = +n;
      var cn = ['', '一', '二', '三', '四', '五', '六', '七', '八', '九'];
      if (n >= 1 && n <= 9) return cn[n] + '年级';
      return { 10: '高一', 11: '高二', 12: '高三' }[n] || '';
    },
    gradeRange: function (g) {
      if (!g || !g.from) return '年级未定';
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
          }), from: 'capability'
        };
      }
      return null;
    },
    pitfalls: function (cap, rubrics) {
      var r = rubrics && rubrics.items && rubrics.items[cap.id];
      if (r && r.pitfalls && r.pitfalls.length) return r.pitfalls;
      return (cap.assess && cap.assess.pitfalls) || [];
    },
    prompt: function (cap, name) {
      var p = cap.assess && cap.assess.prompt;
      if (!p) return '';
      name = name || '你';
      // 「{{name}}，你能……」在称呼就是「你」时会变成「你，你能」，去掉重复
      if (name === '你') p = p.replace(/\{\{\s*name\s*\}\}\s*[，,]\s*(?=你)/g, '');
      return p.replace(/\{\{\s*name\s*\}\}/g, name);
    },
    // 前置排序：hard 在前，convention（教材惯例，不是真依赖）在最后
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
    strengthTag: function (p) {
      if (p.kind === 'convention') return '<span class="tag">教材惯例</span>';
      return p.strength === 'hard' ? '<span class="tag hard">必须先会</span>' : '<span class="tag soft">最好先会</span>';
    },
    renderRubric: function (rb) {
      if (!rb) return '<p class="wip">三级量规建设中。可以先用「学会了的样子」作为判断依据。</p>';
      var h = '<div class="rubric">' + rb.levels.map(function (l) {
        return '<div class="lv l' + l.level + '"><b>第 ' + l.level + ' 级<span>' + OK.esc(l.label) + '</span></b><p>' + OK.esc(l.text) + '</p></div>';
      }).join('') + '</div>';
      if (rb.basis) h += '<p class="src">依据：' + OK.esc(rb.basis) + (rb.status ? ' · ' + OK.esc(rb.status) : '') + '</p>';
      return h;
    },
    renderPitfalls: function (list) {
      if (!list || !list.length) return '<p class="wip">常见卡点建设中。</p>';
      return '<ul class="plain">' + list.map(function (x) { return '<li>' + OK.esc(x) + '</li>'; }).join('') + '</ul>';
    },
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
    $: function (s, el) { return (el || document).querySelector(s); }
  };
  window.OK = OK;
})();

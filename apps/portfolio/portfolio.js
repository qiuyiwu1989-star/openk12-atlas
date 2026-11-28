/* 成长档案示例。示例数据是虚构的；「用导出文件生成」只在浏览器里用 FileReader 读文件，不上传。 */
(function () {
  'use strict';
  var $ = OK.$, esc = OK.esc;
  var example = null, loaded = null;
  var C = 2 * Math.PI * 34;

  function ring(n, total, kind) {
    var f = total ? n / total : 0;
    return '<span class="oka-ring' + (kind ? ' oka-ring--' + kind : '') + '" aria-hidden="true"><svg viewBox="0 0 84 84"><circle class="oka-ring__track" cx="42" cy="42" r="34"/>' +
      '<circle class="oka-ring__bar" cx="42" cy="42" r="34" stroke-dasharray="' + C.toFixed(1) + '" stroke-dashoffset="' + (C * (1 - f)).toFixed(1) + '"/></svg><span class="oka-ring__val">' + n + '</span></span>';
  }
  function item(x, kind, L) {
    var lv = x.level || (kind === 'mastered' ? 2 : kind === 'learning' ? 1 : 0);
    var lvText = kind === 'next' ? '还没开始' : '这一次做到：' + (L[lv] || '');
    return '<article class="pf-item' + (kind === 'next' ? ' pf-item--next' : '') + '"' + OK.subjAttr(x.subject) + '><span class="oka-subj-bar"></span><div class="pf-item__body">' +
      '<div class="pf-item__top">' + OK.subj(x.subject || '') + '<span>' + OK.gradeRange(x.grades) + '</span></div>' +
      '<a class="pf-item__text" href="' + OK.atlasUrl(x.id) + '" target="_blank" rel="noopener">' + esc(x.statement) + '</a>' +
      '<div class="pf-item__level">' + OK.meter(lv, 'subj') + '<span>' + esc(lvText) + '</span></div>' +
      (x.note ? '<p class="pf-item__note"><b>' + (kind === 'next' ? '为什么是它' : '老师看到') + '：</b>' + esc(x.note) + '</p>' : '') + '</div></article>';
  }
  function col(title, tag, hint, list, kind, L) {
    return '<section class="pf-col"><h3>' + title + ' <span class="oka-tag ' + tag + '">' + list.length + ' 件</span></h3><p class="pf-col__hint">' + hint + '</p>' +
      (list.length ? list.map(function (x) { return item(x, kind, L); }).join('') : '<p class="oka-muted oka-small">暂无。</p>') + '</section>';
  }
  function bySubject(p) {
    var m = {}, order = [];
    [['mastered', 'm'], ['learning', 'l'], ['next', 'n']].forEach(function (k) {
      p[k[0]].forEach(function (x) {
        var s = x.subject || '其他';
        if (!m[s]) { m[s] = { m: 0, l: 0, n: 0 }; order.push(s); }
        m[s][k[1]]++;
      });
    });
    return order.map(function (s) { return { name: s, c: m[s] }; });
  }

  function sheet(p, demo) {
    var L = OK.levelLabels(null), total = p.mastered.length + p.learning.length + p.next.length, subs = bySubject(p);
    var name = esc(p.name);
    $('#back').classList.toggle('oka-hidden', demo);
    $('#sheet').innerHTML =
      (demo ? '<div class="pf-demo" role="note"><b>示例，非真实学生</b><span>「' + name + '」和每一条备注都是编的，只用来展示一页成长档案长什么样。</span></div>'
        : '<div class="oka-alert oka-alert--ok" style="margin-bottom:var(--oka-sp-5)"><p>由你选的文件在本机生成，没有上传。这是草稿，请核对后再交给家长。</p></div>') +
      '<div class="pf-sheet">' +
      '<div class="pf-head"><div><h2>' + name + (demo ? '<small>（示例）</small>' : '') + '</h2><p>' + esc(p.term || OK.gradeName(p.grade) || '') + ' · 成长档案</p></div>' +
      '<span class="oka-small oka-muted">只说学到了哪一步，不打分、不排名</span></div>' +
      '<div class="pf-rings">' +
      '<div class="pf-ring">' + ring(p.mastered.length, total, 'ok') + '<div><b>会了</b><span>课上已经做到「基本达到」或更好</span></div></div>' +
      '<div class="pf-ring">' + ring(p.learning.length, total) + '<div><b>正在学</b><span>做到了一部分，正在往前走</span></div></div>' +
      '<div class="pf-ring">' + ring(p.next.length, total, 'muted') + '<div><b>下一步</b><span>接下来要学的内容</span></div></div></div>' +
      '<p class="pf-lead">这学期，' + name + '在' + subs.map(function (s) { return esc(s.name); }).join('、') + '上学会了 <b>' + p.mastered.length + '</b> 件事，正在学 <b>' + p.learning.length + '</b> 件，接下来要学 <b>' + p.next.length + '</b> 件。</p>' +
      '<ul class="pf-subjects" aria-label="按学科看">' + subs.map(function (s) {
        var t = s.c.m + s.c.l + s.c.n;
        return '<li' + OK.subjAttr(s.name) + '>' + OK.subj(s.name) + '<span class="pf-track" role="img" aria-label="' + esc(s.name) + '：会了 ' + s.c.m + '，正在学 ' + s.c.l + '，下一步 ' + s.c.n + '">' +
          (s.c.m ? '<i class="m" style="flex-grow:' + s.c.m + '"></i>' : '') + (s.c.l ? '<i class="l" style="flex-grow:' + s.c.l + '"></i>' : '') + (s.c.n ? '<i class="n" style="flex-grow:' + s.c.n + '"></i>' : '') +
          '</span><small>会了 ' + s.c.m + ' / ' + t + '</small></li>';
      }).join('') + '</ul>' +
      '<div class="pf-cols">' +
      col('会了什么', 'oka-tag--ok', '课上的表现已经达到「基本达到」或「熟练运用」', p.mastered, 'mastered', L) +
      col('正在学什么', '', '已经做到一部分，还在往前走', p.learning, 'learning', L) +
      col('下一步学什么', '', '图谱里接在后面的内容', p.next, 'next', L) + '</div>' +
      '<div class="pf-talk" id="talk"></div>' +
      '<p class="pf-foot">每一条的说法来自国家课程标准（经 AI 拆分整理，AI 共创版，尚未经过教研审定）。点开可以看课标原文。档案只说学到了哪一步，不评价孩子是什么样的人；最终内容由老师判断。</p>' +
      '</div>';
    talk(p);
  }
  // 在家可以这样聊：用「正在学」的能力点自带的提问
  function talk(p) {
    var box = $('#talk'), src = p.learning.concat(p.mastered).slice(0, 3);
    if (!src.length) { box.remove(); return; }
    Promise.all(src.map(function (x) { return OK.cap(x.id).catch(function () { return null; }); })).then(function (caps) {
      var asks = caps.map(function (c) { return c && OK.prompt(c, p.name || '你'); }).filter(Boolean).slice(0, 2);
      if (!asks.length) { box.remove(); return; }
      box.innerHTML = '<h3>在家可以这样聊</h3>' + OK.renderList(asks) +
        '<p class="oka-small oka-muted" style="margin:8px 0 0">不用追求标准答案，听孩子怎么想就好。</p>';
    });
  }

  // ---------- 用导出文件生成 ----------
  $('#file').addEventListener('change', function () {
    var f = this.files && this.files[0], msg = $('#genmsg');
    if (!f) return;
    var rd = new FileReader();
    rd.onload = function () {
      try {
        var d = JSON.parse(rd.result);
        if (!d || !Array.isArray(d.records)) throw new Error('格式不对');
        loaded = d;
        var who = {};
        d.records.forEach(function (r) { if (r.student) who[r.student] = (who[r.student] || 0) + 1; });
        var names = Object.keys(who).sort();
        $('#who').innerHTML = '<option value="">选一名学生</option>' + names.map(function (n) {
          return '<option value="' + esc(n) + '">' + esc(n) + '（' + who[n] + ' 条记录）</option>';
        }).join('');
        $('#who').disabled = !names.length;
        msg.textContent = names.length ? '读到 ' + d.records.length + ' 条记录、' + names.length + ' 名学生。' : '文件里没有课堂记录。';
      } catch (e) {
        msg.textContent = '这个文件读不出来。请用教师工作台「导出 JSON」得到的文件。';
      }
    };
    rd.readAsText(f, 'utf-8');
  });
  $('#who').addEventListener('change', function () {
    var name = this.value; if (!name || !loaded) return;
    var latest = {};
    loaded.records.filter(function (r) { return r.student === name; }).forEach(function (r) {
      var o = latest[r.capId];
      if (!o || (r.date || '') >= (o.date || '')) latest[r.capId] = r;
    });
    var mastered = [], learning = [];
    Object.keys(latest).forEach(function (id) {
      var r = latest[id], x = { id: id, statement: r.statement, subject: r.subject, grades: r.grades, level: r.level, note: (r.note ? r.note + ' ' : '') + '（' + r.date + '）' };
      (r.level >= 2 ? mastered : learning).push(x);
    });
    $('#genmsg').textContent = '正在从图谱里找「下一步」……';
    var seeds = learning.concat(mastered).slice(0, 12);
    Promise.all(seeds.map(function (x) { return OK.cap(x.id).catch(function () { return null; }); })).then(function (caps) {
      var next = [], seen = {};
      Object.keys(latest).forEach(function (id) { seen[id] = 1; });
      caps.forEach(function (c, i) {
        if (!c) return;
        (c.next || []).forEach(function (n) {
          if (seen[n.id] || next.length >= 5) return;
          seen[n.id] = 1;
          next.push({ id: n.id, statement: n.statement, subject: n.subject, grades: n.grades, note: '接在「' + seeds[i].statement + '」后面学。' });
        });
      });
      sheet({ name: name, term: '生成于 ' + OK.today(), mastered: mastered, learning: learning, next: next }, false);
      $('#genmsg').textContent = '已生成。可以打印，或回到示例。';
      $('#sheet').scrollIntoView({ behavior: 'smooth' });
    });
  });
  $('#back').addEventListener('click', function () { if (example) sheet(example, true); });
  $('#print').addEventListener('click', function () { window.print(); });

  OK.data('portfolio').then(function (p) {
    if (!p) { $('#sheet').innerHTML = '<div class="oka-empty"><p class="oka-empty__title">示例建设中</p></div>'; return; }
    example = p; sheet(p, true);
  });
})();

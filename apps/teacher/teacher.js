/* 教师工作台。所有老师写的内容只存 localStorage（键 ok12.teacher.v1），不发网络请求。 */
(function () {
  'use strict';
  var $ = OK.$, esc = OK.esc;
  var KEY = 'ok12.teacher.v1';
  var db = OK.store.get(KEY, null) || { version: 1, designs: {}, records: [] };
  db.designs = db.designs || {}; db.records = db.records || [];
  var rubrics = null, index = null, cur = null, curLevel = 0;
  var subjSel = $('#subject'), gradeSel = $('#grade'), q = $('#q');

  function save() {
    if (!OK.store.set(KEY, db)) $('#d-saved').textContent = '这个浏览器不允许本地保存（可能是无痕模式），关掉页面后内容会丢失。';
  }

  for (var g = 1; g <= 12; g++) gradeSel.insertAdjacentHTML('beforeend', '<option value="' + g + '">' + OK.gradeName(g) + '</option>');

  // ---------- ① 选能力点 ----------
  var listTimer = null;
  function refresh() { clearTimeout(listTimer); listTimer = setTimeout(list, 150); }
  function list() {
    var slug = subjSel.value, gr = +gradeSel.value, text = q.value.trim();
    var hits = $('#hits'), count = $('#count');
    var subjName = '';
    if (index && slug) index.subjects.forEach(function (s) { if (s.slug === slug) subjName = s.name; });
    var p;
    if (text) {
      p = OK.api('search.json').then(function (s) {
        var terms = text.split(/\s+/);
        return s.rows.filter(function (r) {
          if (r[5]) return false;
          if (subjName && r[2] !== subjName) return false;
          if (gr && !(r[3] && r[3] <= gr && gr <= (r[4] || r[3]))) return false;
          if (r[0] === text) return true;
          return terms.every(function (t) { return r[1].indexOf(t) >= 0; });
        }).map(function (r) { return { id: r[0], statement: r[1], subject: r[2], grades: { from: r[3], to: r[4] } }; });
      });
    } else if (slug) {
      p = OK.api('subjects/' + slug + '.json').then(function (s) {
        return s.items.filter(function (x) { return !x.deprecated && (!gr || OK.inGrade(x.grades, gr)); });
      });
    } else if (gr) {
      p = OK.api('grades/' + gr + '.json').then(function (s) { return s.items; });
    } else {
      hits.innerHTML = ''; count.textContent = '选一个学科或年级，或者直接搜索。'; return;
    }
    count.textContent = '正在读取……';
    p.then(function (items) {
      var ready = rubrics ? items.filter(function (x) { return rubrics.items[x.id]; }) : [];
      // 有三级量规的排前面
      items = ready.concat(items.filter(function (x) { return !(rubrics && rubrics.items[x.id]); }));
      count.textContent = '共 ' + items.length + ' 条' + (items.length > 120 ? '，先显示前 120 条，可以再加关键词' : '') +
        (ready.length === items.length ? '，都已有三级量规' : ready.length ? '；其中 ' + ready.length + ' 条已有三级量规，排在前面' : '');
      hits.innerHTML = items.slice(0, 120).map(function (x) {
        return '<button class="hit' + (cur && cur.id === x.id ? ' on' : '') + '" data-id="' + esc(x.id) + '">' + esc(x.statement) +
          '<span class="meta">' + esc(x.subject) + ' · ' + OK.gradeRange(x.grades) +
          (rubrics && rubrics.items[x.id] ? ' · <span class="badge ok">有三级量规</span>' : '') + '</span></button>';
      }).join('') || '<p class="wip">没有找到。换个关键词，或者放宽年级。</p>';
    }, function () { count.textContent = '读取失败，请稍后刷新。'; });
  }
  $('#hits').addEventListener('click', function (e) {
    var b = e.target.closest('.hit'); if (!b) return;
    location.hash = b.dataset.id;
  });
  [subjSel, gradeSel].forEach(function (el) { el.addEventListener('change', refresh); });
  q.addEventListener('input', refresh);

  // ---------- 能力点详情 ----------
  function open(id) {
    $('#work').classList.remove('hidden');
    $('#capbox').innerHTML = '<p class="muted">正在读取……</p>';
    OK.cap(id).then(function (c) {
      cur = c; render(c);
      Array.prototype.forEach.call(document.querySelectorAll('.hit'), function (b) { b.classList.toggle('on', b.dataset.id === id); });
      $('#capbox').scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, function () {
      $('#capbox').innerHTML = '<p class="wip">没有找到编号为 ' + esc(id) + ' 的能力点。</p>';
    });
  }
  function render(c) {
    var st = c.standard || {}, rb = OK.rubric(c, rubrics), pits = OK.pitfalls(c, rubrics);
    var pre = OK.sortPre(c.prerequisites);
    var ev = (c.assess && c.assess.evidence) || [];
    $('#capbox').innerHTML =
      '<h2><a href="' + OK.atlasUrl(c.id) + '" target="_blank" rel="noopener">' + esc(c.statement) + '</a></h2>' +
      '<p class="facts"><span>' + esc(c.subject) + '</span><span>' + OK.gradeRange(c.grades) + '</span><span>' + esc(c.kind || '') +
      '</span><span><code>' + esc(c.id) + '</code></span><span><a href="' + OK.atlasUrl(c.id) + '" target="_blank" rel="noopener">能力点网页</a></span></p>' +
      '<h3>课标原文</h3>' + (st.text ? '<blockquote>' + esc(st.text) + '</blockquote><p class="src">' + esc(st.doc || '') +
        (st.page ? ' 第 ' + st.page + ' 页' : '') + (st.literacy && st.literacy.length ? ' · 核心素养：' + esc(st.literacy.join('、')) : '') + '</p>'
        : '<p class="wip">课标原文建设中。</p>') +
      '<h3>三级量规</h3>' + OK.renderRubric(rb) +
      '<h3>常见卡点</h3>' + OK.renderPitfalls(pits) +
      '<h3>学会了的样子</h3>' + (ev.length ? '<ul class="plain">' + ev.map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('') + '</ul>' : '<p class="wip">建设中。</p>') +
      '<h3>学之前要先会</h3>' + (pre.length ? '<ul class="tree">' + pre.map(function (p) {
        return '<li><span class="node">' + OK.strengthTag(p) + '<a href="#' + esc(p.id) + '">' + esc(p.statement) + '</a> <span class="muted small">' +
          OK.gradeRange(p.grades) + '</span><span class="why">' + esc(p.reason || '') + '</span></span></li>';
      }).join('') + '</ul>' : '<p class="wip">图谱里还没有记录它的前置。</p>');
    renderDesign(c, rb);
    renderEvidence(c, rb);
  }

  // ---------- ② 设计任务 ----------
  var dGoal = $('#d-goal'), dEv = $('#d-evidence'), dTask = $('#d-task'), dHw = $('#d-homework');
  function renderDesign(c, rb) {
    var d = db.designs[c.id] || {};
    dGoal.value = d.goal != null ? d.goal : c.statement;
    dEv.value = d.evidence || ''; dTask.value = d.task || ''; dHw.value = d.homework || '';
    var sugg = [];
    if (rb) rb.levels.forEach(function (l) { if (l.level === 2) sugg.push(l.text); });
    ((c.assess && c.assess.evidence) || []).forEach(function (x) { sugg.push(x); });
    $('#d-sugg').innerHTML = sugg.length ? sugg.map(function (s, i) { return '<button type="button" class="chip" data-i="' + i + '">＋ ' + esc(s) + '</button>'; }).join('') : '';
    $('#d-sugg').onclick = function (e) {
      var b = e.target.closest('.chip'); if (!b) return;
      var s = sugg[+b.dataset.i];
      dEv.value = dEv.value.trim() ? dEv.value.trim() + '\n' + s : s;
      onDesign();
    };
    lockTask();
    $('#d-saved').textContent = d.updated ? '上次保存：' + d.updated + '（只在本机）' : '';
  }
  function lockTask() {
    var ok = dEv.value.trim().length > 0;
    dTask.disabled = dHw.disabled = !ok;
    $('#d-task-li').classList.toggle('locked', !ok);
    $('#d-task-hint').textContent = ok ? '任务要让学生「做出」上面那份证据；作业换一个情境，再看一次同一份证据。' : '先写好第 2 步的证据，这里才会打开。';
  }
  function onDesign() {
    if (!cur) return;
    lockTask();
    db.designs[cur.id] = { goal: dGoal.value, evidence: dEv.value, task: dTask.value, homework: dHw.value, statement: cur.statement, updated: OK.today() };
    save();
    $('#d-saved').textContent = '已自动保存在本机';
  }
  [dGoal, dEv, dTask, dHw].forEach(function (el) { el.addEventListener('input', onDesign); });

  // ---------- 打印 ----------
  $('#print-btn').addEventListener('click', function () {
    if (!cur) return;
    var c = cur, st = c.standard || {}, rb = OK.rubric(c, rubrics), pits = OK.pitfalls(c, rubrics);
    function para(t) { return t && t.trim() ? '<p>' + esc(t).replace(/\n/g, '<br>') + '</p>' : '<p class="muted">（未填写）</p>'; }
    $('#print').innerHTML = '<h1>本课目标与量规</h1><p class="muted small">' + esc(c.subject) + ' · ' + OK.gradeRange(c.grades) + ' · 能力点 ' + esc(c.id) + ' · 打印于 ' + OK.today() + '</p>' +
      '<section><h2>目标</h2>' + para(dGoal.value || c.statement) + (st.text ? '<p class="src">课标原文：' + esc(st.text) + '（' + esc(st.doc || '') + (st.page ? ' 第 ' + st.page + ' 页' : '') + '）</p>' : '') + '</section>' +
      '<section><h2>证据：做到这些，就是基本达到</h2>' + para(dEv.value) + '</section>' +
      '<section><h2>任务与作业</h2><h3>课堂任务</h3>' + para(dTask.value) + '<h3>作业</h3>' + para(dHw.value) + '</section>' +
      '<section><h2>三级量规</h2>' + OK.renderRubric(rb) + '<h3>常见卡点</h3>' + OK.renderPitfalls(pits) + '</section>' +
      '<p class="small muted">来源：中国 K12 素养图谱（AI 共创版，尚未经过教研审定）· k12.chaoneng.net/atlas/' + esc(c.id) + '/</p>';
    window.print();
  });

  // ---------- ③ 课堂证据 ----------
  function renderEvidence(c, rb) {
    var labels = {}; [1, 2, 3].forEach(function (n) { labels[n] = OK.LABELS[n]; });
    if (rb) rb.levels.forEach(function (l) { if (l.label) labels[l.level] = l.label; });
    curLevel = 0;
    $('#e-levels').innerHTML = [1, 2, 3].map(function (n) {
      return '<label><input type="radio" name="lv" value="' + n + '"> 第 ' + n + ' 级 · ' + esc(labels[n]) + '</label>';
    }).join('');
    $('#e-msg').textContent = '';
    renderTable();
  }
  $('#e-levels').addEventListener('change', function (e) { curLevel = +e.target.value; });
  $('#e-add').addEventListener('click', function () {
    var who = $('#e-student').value.trim();
    if (!cur) return;
    if (!who) { $('#e-msg').textContent = '先填学生的学号或代号。'; return; }
    if (!curLevel) { $('#e-msg').textContent = '选一下这一次落在第几级。'; return; }
    db.records.push({
      id: Date.now().toString(36) + Math.random().toString(36).slice(2, 6),
      capId: cur.id, statement: cur.statement, subject: cur.subject, grades: cur.grades,
      student: who, level: curLevel, note: $('#e-note').value.trim(), date: OK.today()
    });
    save();
    $('#e-note').value = '';
    $('#e-msg').textContent = '已记下（只在本机）';
    renderTable();
  });
  function renderTable() {
    var rows = db.records.filter(function (r) { return cur && r.capId === cur.id; }).slice().reverse();
    $('#e-table').innerHTML = rows.length ? '<tr><th>日期</th><th>学生</th><th>这一次</th><th>备注</th><th></th></tr>' + rows.map(function (r) {
      return '<tr><td>' + esc(r.date) + '</td><td>' + esc(r.student) + '</td><td>第 ' + r.level + ' 级</td><td>' + esc(r.note) +
        '</td><td><button class="btn sm" data-del="' + esc(r.id) + '" type="button">删除</button></td></tr>';
    }).join('') : '<tr><td class="muted">这个能力点还没有记录。</td></tr>';
    var who = {}; db.records.forEach(function (r) { who[r.student] = 1; });
    $('#e-students').innerHTML = Object.keys(who).map(function (s) { return '<option value="' + esc(s) + '">'; }).join('');
    $('#e-total').textContent = '本机共保存 ' + db.records.length + ' 条课堂记录、' + Object.keys(db.designs).length + ' 份任务设计，涉及 ' + Object.keys(who).length + ' 名学生。';
  }
  $('#e-table').addEventListener('click', function (e) {
    var b = e.target.closest('[data-del]'); if (!b) return;
    if (!confirm('删除这一条记录？')) return;
    db.records = db.records.filter(function (r) { return r.id !== b.dataset.del; });
    save(); renderTable();
  });
  $('#exp-json').addEventListener('click', function () {
    var out = { app: 'openk12-teacher', version: 1, exportedAt: new Date().toISOString(),
      note: '中国 K12 素养图谱 · 教师工作台导出。含学生记录，请按学校规定保管，不要上传到公开网络。',
      designs: db.designs, records: db.records };
    OK.download('课堂证据-' + OK.today() + '.json', JSON.stringify(out, null, 2));
  });
  $('#exp-csv').addEventListener('click', function () {
    function cell(v) { v = String(v == null ? '' : v); return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }
    var lines = [['日期', '学生', '学科', '能力点编号', '能力点', '第几级', '备注'].join(',')].concat(db.records.map(function (r) {
      return [r.date, r.student, r.subject, r.capId, r.statement, r.level, r.note].map(cell).join(',');
    }));
    OK.download('课堂证据-' + OK.today() + '.csv', '﻿' + lines.join('\r\n'), 'text/csv;charset=utf-8');
  });
  $('#clear').addEventListener('click', function () {
    if (!confirm('清空这个浏览器里保存的全部任务设计和课堂记录？清空后无法恢复，建议先导出。')) return;
    db = { version: 1, designs: {}, records: [] };
    OK.store.del(KEY);
    if (cur) render(cur); else renderTable();
  });

  // ---------- 启动 ----------
  function fromHash() {
    var id = decodeURIComponent(location.hash.slice(1));
    if (/^ca_[A-Za-z0-9]+$/.test(id)) open(id);
  }
  window.addEventListener('hashchange', fromHash);
  Promise.all([OK.api('index.json'), OK.data('rubrics')]).then(function (r) {
    index = r[0]; rubrics = r[1];
    index.subjects.forEach(function (s) {
      subjSel.insertAdjacentHTML('beforeend', '<option value="' + esc(s.slug) + '">' + esc(s.name) + '</option>');
    });
    var p = new URLSearchParams(location.search);
    subjSel.value = p.get('subject') || 'chinese';
    gradeSel.value = p.get('grade') || '5';
    if (p.get('q')) q.value = p.get('q');
    list(); fromHash();
  }, function () { $('#count').textContent = '读取图谱失败，请稍后刷新。'; });
})();

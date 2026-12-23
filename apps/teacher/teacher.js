/* 教师工作台：选能力点 → 看量规 → 设计任务 → 记录课堂证据 → 打印本课目标。
 * 老师写的内容和课堂记录只存 localStorage（键 ok12.teacher.v1），本页只发 GET 读公开数据，不上传任何东西。
 * 打开方式：/apps/teacher/?id=<能力点编号>（能力档案页链过来）；旧链接 #<编号> 也认。 */
(function () {
  'use strict';
  var $ = OK.$, $$ = OK.$$, esc = OK.esc;
  var KEY = 'ok12.teacher.v1';
  var db = OK.store.get(KEY, null) || {};
  db.version = 1; db.designs = db.designs || {}; db.records = db.records || []; db.roster = db.roster || [];
  var index = null, cur = null, curRb = null, step = 1, student = null, last = null;
  var subjSel = $('#subject'), gradeSel = $('#grade'), q = $('#q');
  var STEPS = ['', '选能力点', '看量规', '设计任务', '记录课堂证据', '打印本课目标'];
  var storeOk = true;
  const READY = ['AI 共创版·已交叉审定', 'AI 共创版·已按审定修订'];

  function save() {
    storeOk = OK.store.set(KEY, db);
    if (!storeOk) OK.toast('这个浏览器不允许本地保存（可能是无痕模式），关掉页面后会丢失');
  }

  // ---------- 步骤 ----------
  function go(n, opts) {
    n = Math.max(1, Math.min(5, n));
    if (n > 1 && !cur) n = 1;
    step = n;
    $$('.wb-step').forEach(function (s) { s.classList.toggle('is-on', +s.dataset.step === n); });
    $$('#stepper .oka-stepper__item').forEach(function (li, i) {
      var k = i + 1;
      li.classList.toggle('is-current', k === n);
      li.classList.toggle('is-done', k < n);
      var b = li.querySelector('button');
      b.disabled = k > 1 && !cur;
      if (k === n) b.setAttribute('aria-current', 'step'); else b.removeAttribute('aria-current');
    });
    $('#step-now').textContent = '第 ' + n + ' 步，共 5 步 · ' + STEPS[n];
    $('#capbar').classList.toggle('oka-hidden', !cur || n === 1);
    $('#prev').style.visibility = n === 1 ? 'hidden' : '';
    var nx = $('#next');
    nx.textContent = n === 5 ? '备下一课' : '下一步：' + STEPS[n + 1];
    nx.disabled = n === 1 && !cur;
    $('#bar-info').textContent = cur ? cur.statement : '先选一个能力点';
    if (n === 5) renderPaper();
    if (n === 4) renderRoster();
    if (n === 1 && index) refresh();
    if (cur) history.replaceState(null, '', '?id=' + encodeURIComponent(cur.id) + (n !== 2 ? '&step=' + n : ''));
    if (!(opts && opts.noScroll)) {
      // 步骤条是吸顶的：滚到本步内容（第 2 步起是能力点摘要条）刚好露出在步骤条下面
      var el = n > 1 && cur ? $('#capbar') : $('.wb-step.is-on'), bar = $('.wb-steps').getBoundingClientRect();
      var top = el.getBoundingClientRect().top + window.scrollY - bar.height - 72;
      if (window.scrollY > top) window.scrollTo({ top: Math.max(0, top), behavior: 'auto' });
    }
  }
  $('#stepper').addEventListener('click', function (e) { var b = e.target.closest('[data-go]'); if (b && !b.disabled) go(+b.dataset.go); });
  $('#prev').addEventListener('click', function () { go(step - 1); });
  $('#next').addEventListener('click', function () {
    if (step === 5) { go(1); q.focus(); return; }
    go(step + 1);
  });

  // ---------- ① 选能力点 ----------
  for (var g = 1; g <= 12; g++) gradeSel.insertAdjacentHTML('beforeend', '<option value="' + g + '">' + OK.gradeName(g) + '</option>');
  var listTimer = null, listRun = 0;
  function refresh() { clearTimeout(listTimer); listTimer = setTimeout(list, 120); }
  function subjName(slug) { var n = ''; if (index) index.subjects.forEach(function (s) { if (s.slug === slug) n = s.name; }); return n; }
  function list() {
    var slug = subjSel.value, gr = +gradeSel.value, text = q.value.trim(), my = ++listRun;
    var hits = $('#hits'), count = $('#count'), sn = subjName(slug), p;
    if (text) {
      p = OK.search(text, function (x) {
        return (!sn || x.sub === sn) && (!gr || (x.from && x.from <= gr && gr <= (x.to || x.from)));
      }, 2000).then(function (r) { return r.hits; });
    } else if (slug) {
      p = OK.api('subjects/' + slug + '.json').then(function (s) {
        return s.items.filter(function (x) { return !x.deprecated && (!gr || OK.inGrade(x.grades, gr)); });
      });
    } else if (gr) {
      p = OK.api('grades/' + gr + '.json').then(function (s) { return s.items; });
    } else {
      hits.innerHTML = ''; count.textContent = '选一个学科或年级，或者直接搜索。'; return;
    }
    count.innerHTML = '<span class="oka-spinner" style="width:14px;height:14px"></span> 正在读取…';
    p.then(function (items) {
      if (my !== listRun) return;
      count.textContent = '共 ' + items.length + ' 条' + (items.length > 150 ? '，先显示前 150 条，可以再加关键词' : '');
      hits.innerHTML = items.slice(0, 150).map(function (x) {
        return '<li><button class="oka-pick__item" type="button" data-id="' + esc(x.id) + '"' + (cur && cur.id === x.id ? ' aria-current="true"' : '') + '>' + esc(x.statement) +
          '<span class="oka-pick__meta">' + OK.capMeta(x) + '</span></button></li>';
      }).join('') || '<li><p class="oka-muted" style="padding:16px;margin:0">没有找到。换个关键词，或者放宽年级。</p></li>';
    }, function () { if (my === listRun) count.textContent = '读取失败，请稍后刷新。'; });
  }
  $('#hits').addEventListener('click', function (e) { var b = e.target.closest('[data-id]'); if (b) open(b.dataset.id, 2); });
  [subjSel, gradeSel].forEach(function (el) { el.addEventListener('change', refresh); });
  q.addEventListener('input', refresh);
  q.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); var b = $('#hits [data-id]'); if (b) open(b.dataset.id, 2); } });

  function renderRecent() {
    var ids = Object.keys(db.designs).sort(function (a, b) { return (db.designs[b].updated || '') < (db.designs[a].updated || '') ? -1 : 1; }).slice(0, 6);
    $('#recent').classList.toggle('oka-hidden', !ids.length);
    $('#recent-list').innerHTML = ids.map(function (id) {
      return '<button class="oka-chip oka-chip--block" type="button" data-id="' + esc(id) + '">' + esc(db.designs[id].statement || id) + '</button>';
    }).join('');
  }
  $('#recent-list').addEventListener('click', function (e) { var b = e.target.closest('[data-id]'); if (b) open(b.dataset.id, 2); });

  // ---------- 打开一个能力点 ----------
  var openRun = 0;
  function open(id, toStep) {
    var ticket = ++openRun;
    var box = $('#s2');
    box.innerHTML = OK.loading('正在读取能力点…');
    if (toStep) { cur = cur || { id: id, statement: '' }; }
    return OK.cap(id).then(function (c) {
      if (ticket !== openRun || $('#wb-grade').hidden) return;
      if (!READY.includes(c.assess && c.assess.levelsStatus)) {
        c = Object.assign({}, c, {assess: Object.assign({}, c.assess, {levels: [], pitfalls: [], levelsStatus: ''})});
      }
      if (c.samples && !READY.includes(c.samples.status)) c = Object.assign({}, c, {samples: null});
      cur = c; curRb = OK.rubric(c); student = null; last = null;
      // 选择框跟着能力点走，回到第一步时列表就在附近
      if (index) index.subjects.forEach(function (s) { if (s.name === c.subject) subjSel.value = s.slug; });
      if (c.grades && c.grades.from && !q.value.trim()) gradeSel.value = String(c.grades.from);
      renderCapbar(c); renderS2(c); renderDesign(c); renderLevels(); renderLast(); renderRecent();
      $$('#hits [data-id]').forEach(function (b) { if (b.dataset.id === id) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current'); });
      go(toStep || 2);
    }, function () {
      if (ticket !== openRun || $('#wb-grade').hidden) return;
      cur = null;
      go(1, { noScroll: true });
      $('#count').innerHTML = '<span style="color:var(--oka-danger)">没有找到编号为 ' + esc(id) + ' 的能力点，请从下面重新选。</span>';
    });
  }

  function renderCapbar(c) {
    var has = !!curRb, bar = $('#capbar');
    if (OK.slug(c.subject)) bar.setAttribute('data-subject', OK.slug(c.subject)); else bar.removeAttribute('data-subject');
    bar.innerHTML = '<div class="oka-capbar__main"><span class="oka-muted oka-small">本课能力点</span>' +
      '<span class="oka-capbar__title">' + esc(c.statement) + '</span>' +
      '<span class="oka-capbar__meta">' + OK.capMeta(c, (has ? '<span class="oka-tag oka-tag--ok">有三级量规</span>' : '')) + OK.idChip(c.id) +
      '<a href="' + OK.atlasUrl(c.id) + '" target="_blank" rel="noopener">能力档案 ↗</a></span></div>' +
      '<button class="oka-btn oka-btn--sm" type="button" data-go="1">换一个</button>';
  }
  $('#capbar').addEventListener('click', function (e) { if (e.target.closest('[data-go]')) { go(1); q.focus({ preventScroll: true }); } });

  // ---------- ② 看量规 ----------
  function renderS2(c) {
    var rb = curRb, pits = OK.pitfalls(c), ev = OK.evidence(c), pre = OK.sortPre(c.prerequisites);
    var L2 = rb && rb.levels.filter(function (l) { return l.level === 2; })[0];
    var answer = L2 ? '学生做到第 2 级<b>「' + esc(L2.label || '基本达到') + '」</b>就算会了：' + esc(L2.text) + '。'
      : ev.length ? '这一条的三级量规还在建设中。先把这个当作「基本达到」：<b>' + esc(ev[0]) + '</b>。'
      : '这一条的三级量规还在建设中，先用下面的课标原文作为「基本达到」的标准。';
    $('#s2').innerHTML = '<p class="oka-answer">' + answer + '</p>' +
      '<div class="oka-panel"><h3 class="oka-panel__title">三级量规 <small>课上就用它判断「这一次」落在哪一级</small></h3>' + OK.renderRubric(rb) + '</div>' +
      '<div class="wb-two">' +
      '<div class="oka-panel"><h3 class="oka-panel__title">常见卡点</h3>' + OK.renderList(pits, 'warn', '常见卡点还在建设中。') + '</div>' +
      '<div class="oka-panel"><h3 class="oka-panel__title">学会了的样子</h3>' + OK.renderList(ev, 'ok', '还在建设中。') + '</div></div>' +
      '<details class="oka-disclosure" style="margin-top:var(--oka-sp-4)"><summary><span class="oka-disclosure__main"><span class="oka-disclosure__title">课标原文</span><span class="oka-disclosure__meta">' +
      esc((c.standard && c.standard.doc) || '') + (c.standard && c.standard.page ? ' 第 ' + c.standard.page + ' 页' : '') + '</span></span></summary><div class="oka-disclosure__body">' + OK.renderQuote(c) + '</div></details>' +
      '<details class="oka-disclosure"><summary><span class="oka-disclosure__main"><span class="oka-disclosure__title">学之前要先会</span><span class="oka-disclosure__meta">' +
      (pre.length ? pre.length + ' 条，学生卡住时从这里补' : '图谱里还没有记录') + '</span></span></summary><div class="oka-disclosure__body">' +
      (pre.length ? '<ul class="oka-tree">' + pre.map(function (p) {
        return '<li><span class="oka-tree__node"><a href="' + OK.atlasUrl(p.id) + '" target="_blank" rel="noopener">' + esc(p.statement) + '</a>' +
          '<span class="oka-tree__meta">' + OK.strengthTag(p) + '<span>' + OK.gradeRange(p.grades) + '</span>' +
          '<a href="?id=' + esc(p.id) + '" data-open="' + esc(p.id) + '">用它备一课</a></span>' + (p.reason ? '<span class="oka-tree__why">' + esc(p.reason) + '</span>' : '') + '</span></li>';
      }).join('') + '</ul>' : '<p class="oka-muted" style="margin:0">图谱里还没有记录它的前置。</p>') + '</div></details>';
  }
  $('#s2').addEventListener('click', function (e) {
    var a = e.target.closest('[data-open]'); if (!a) return;
    e.preventDefault(); open(a.dataset.open, 2);
  });

  // ---------- ③ 设计任务 ----------
  var dGoal = $('#d-goal'), dEv = $('#d-evidence'), dTask = $('#d-task'), dHw = $('#d-homework'), sugg = [];
  function renderDesign(c) {
    var d = db.designs[c.id] || {};
    dGoal.value = d.goal != null ? d.goal : c.statement;
    dEv.value = d.evidence || ''; dTask.value = d.task || ''; dHw.value = d.homework || '';
    sugg = [];
    if (curRb) curRb.levels.forEach(function (l) { if (l.level === 2) sugg.push(l.text); });
    OK.evidence(c).forEach(function (x) { if (sugg.indexOf(x) < 0) sugg.push(x); });
    $('#d-sugg').innerHTML = sugg.map(function (s, i) { return '<button type="button" class="oka-chip oka-chip--add oka-chip--block" data-i="' + i + '">' + esc(s) + '</button>'; }).join('');
    lockTask();
    var sv = $('#d-saved'); sv.classList.remove('is-ok');
    sv.textContent = d.updated ? '上次保存：' + d.updated + '（只在本机）' : '写的内容会自动保存在本机。';
  }
  $('#d-sugg').addEventListener('click', function (e) {
    var b = e.target.closest('[data-i]'); if (!b) return;
    var s = sugg[+b.dataset.i];
    if (dEv.value.indexOf(s) >= 0) return;
    dEv.value = dEv.value.trim() ? dEv.value.trim() + '\n' + s : s;
    onDesign();
  });
  function lockTask() {
    var ok = dEv.value.trim().length > 0;
    $$('#d-sugg [data-i]').forEach(function (b) { b.setAttribute('aria-pressed', String(dEv.value.indexOf(sugg[+b.dataset.i]) >= 0)); });
    dTask.disabled = dHw.disabled = !ok;
    $('#d-task-li').classList.toggle('is-locked', !ok);
    $('#d-task-hint').textContent = ok ? '任务要让学生「做出」上面那份证据；作业换一个情境，再看一次同一份证据。' : '先写好上一步的证据，这里才会打开。';
  }
  var savedT = 0;
  function onDesign() {
    if (!cur) return;
    lockTask();
    db.designs[cur.id] = { goal: dGoal.value, evidence: dEv.value, task: dTask.value, homework: dHw.value, statement: cur.statement, updated: OK.today() };
    save();
    var sv = $('#d-saved');
    clearTimeout(savedT);
    savedT = setTimeout(function () { sv.textContent = storeOk ? '✓ 已自动保存在本机' : '无法保存在本机'; sv.classList.toggle('is-ok', storeOk); }, 250);
  }
  [dGoal, dEv, dTask, dHw].forEach(function (el) { el.addEventListener('input', onDesign); });

  // ---------- ④ 课堂证据 ----------
  function renderLevels() {
    var L = OK.levelLabels(curRb), sample = cur && cur.samples;
    var assessed = student && todayOf(student);
    $('#e-rating-title').textContent = student ? '给 ' + student + ' 号的作品评分' : '对照样例，给作品评分';
    $('#e-sample-task').textContent = sample && sample.task ? '样例任务 · ' + sample.task : '这条能力点的样例作答尚未收录。';
    $('#e-levels').innerHTML = [1, 2, 3].map(function (n) {
      var level = curRb && curRb.levels.find(function (r) { return r.level === n; });
      var row = sample && sample.answers && sample.answers.find(function (a) { return a.level === n; });
      return '<button type="button" data-lv="' + n + '" aria-pressed="' + Boolean(assessed && assessed.level === n) + '">' +
        '<span><b>第 ' + n + ' 级 · ' + esc(L[n]) + '</b>' + esc(level ? level.text : '这一级的描述还在准备中。') + '</span>' +
        '<span><b>样例作答</b>' + esc(row ? row.answer : '暂缺') + '</span></button>';
    }).join('');
  }
  $('#e-levels').addEventListener('click', function (e) {
    var b = e.target.closest('[data-lv]'); if (!b || !cur) return;
    if (!student) {
      OK.toast('请先选择作品所属的学号');
      ($('#e-roster [data-stu]') || $('#e-n')).focus(); return;
    }
    recordLevel(student, +b.dataset.lv);
    $('#e-levels [data-lv="' + b.dataset.lv + '"]').focus({preventScroll:true});
  });
  function todayOf(stu) {
    var t = OK.today();
    for (var i = db.records.length - 1; i >= 0; i--) {
      var r = db.records[i];
      if (r.capId === cur.id && r.student === stu && r.date === t) return r;
    }
    return null;
  }
  function renderRoster() {
    if (!cur) return;
    var empty = !db.roster.length;
    if (!db.roster.includes(student)) student = null;
    $('#e-roster-setup').classList.toggle('oka-hidden', !empty);
    $('#e-roster-info').textContent = empty ? '' : '共 ' + db.roster.length + ' 人';
    $('#e-roster').innerHTML = db.roster.map(function (s) {
      var r = todayOf(s);
      return '<button class="oka-roster__btn' + (r ? ' is-set' : '') + '" type="button" data-stu="' + esc(s) + '" aria-pressed="' + (student === s) + '" aria-label="' + esc(s) + ' 号' + (r ? '，今天已记第 ' + r.level + ' 级' : '') + '">' +
        '<span>' + esc(s) + '</span>' + OK.meter(r ? r.level : 0, 'sm') + '</button>';
    }).join('');
    renderLevels(); renderSum();
  }
  function pad(n, w) { n = String(n); while (n.length < w) n = '0' + n; return n; }
  $('#e-n').addEventListener('input', function () { var n = Math.max(1, Math.min(80, +this.value || 0)); $('#e-gen').textContent = '生成 ' + pad(1, String(n).length < 2 ? 2 : String(n).length) + ' 到 ' + pad(n, 2) + ' 号'; });
  $('#e-gen').addEventListener('click', function () {
    var n = Math.max(1, Math.min(80, +$('#e-n').value || 0)), w = Math.max(2, String(n).length);
    db.roster = []; for (var i = 1; i <= n; i++) db.roster.push(pad(i, w));
    save(); renderRoster(); OK.toast('已生成 ' + n + ' 个学号');
  });
  $('#e-add').addEventListener('click', function () {
    var v = $('#e-add-name').value.trim(); if (!v) return;
    if (db.roster.indexOf(v) < 0) { db.roster.push(v); save(); renderRoster(); }
    $('#e-add-name').value = '';
  });
  $('#e-add-name').addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); $('#e-add').click(); } });
  $('#e-reset-roster').addEventListener('click', function () {
    if (!confirm('重建学号名单？已经记下的课堂记录不会删除。')) return;
    db.roster = []; save(); renderRoster();
  });
  $('#e-roster').addEventListener('click', function (e) {
    var b = e.target.closest('[data-stu]'); if (!b || !cur) return;
    student = b.dataset.stu;
    last = null;
    renderRoster(); renderLast();
    $('#e-levels [data-lv]').focus();
  });
  function recordLevel(stu, level) {
    var r = todayOf(stu), L = OK.levelLabels(curRb);
    if (r && r.level === level) { OK.toast('这个等级已经记下了'); return; }
    if (r) {
      last = { undo: { type: 'level', rec: r, level: r.level }, rec: r, text: stu + ' 号 · 改为「' + L[level] + '」' };
      r.level = level;
    } else {
      r = { id: Date.now().toString(36) + Math.random().toString(36).slice(2, 6), capId: cur.id, statement: cur.statement, subject: cur.subject, grades: cur.grades,
        student: stu, level: level, note: '', date: OK.today() };
      db.records.push(r);
      last = { undo: { type: 'del', rec: r }, rec: r, text: stu + ' 号 · 「' + L[level] + '」已记下' };
    }
    save(); renderRoster(); renderLast();
  }
  function renderLast() {
    var box = $('#e-last');
    if (!last) { box.innerHTML = '<span class="wb-last__text oka-muted">点选等级后，记录会保存在本机。</span>'; return; }
    var pits = cur ? OK.pitfalls(cur) : [];
    box.innerHTML = '<span class="wb-last__text">' + esc(last.text) + (last.rec && last.rec.note ? '<br><span class="oka-small oka-muted">备注：' + esc(last.rec.note) + '</span>' : '') + '</span>' +
      (last.rec ? '<button class="oka-btn oka-btn--sm" type="button" data-act="note">加一句备注</button>' : '') +
      '<button class="oka-btn oka-btn--sm oka-btn--ghost" type="button" data-act="undo">撤销</button>' +
      (last.editing ? '<div class="wb-last__note"><input class="oka-input" id="e-note" type="text" maxlength="60" placeholder="比如：能引用原文，但还没说清为什么" value="' + esc(last.rec.note || '') + '"><button class="oka-btn oka-btn--sm oka-btn--primary" type="button" data-act="note-save">保存</button></div>' +
        (pits.length ? '<div class="oka-chips" style="flex-basis:100%">' + pits.slice(0, 3).map(function (p, i) { return '<button class="oka-chip" type="button" data-pit="' + i + '">' + esc(p.length > 26 ? p.slice(0, 25) + '…' : p) + '</button>'; }).join('') + '</div>' : '') : '');
    if (last.editing) { var inp = $('#e-note'); inp.focus(); }
  }
  $('#e-last').addEventListener('click', function (e) {
    var b = e.target.closest('[data-act],[data-pit]'); if (!b || !last) return;
    var act = b.dataset.act;
    if (b.dataset.pit != null) { var p = OK.pitfalls(cur)[+b.dataset.pit]; $('#e-note').value = p.slice(0, 60); return; }
    if (act === 'note') { last.editing = true; renderLast(); return; }
    if (act === 'note-save') { last.rec.note = $('#e-note').value.trim(); last.editing = false; save(); renderLast(); renderTable(); OK.toast('备注已保存'); return; }
    if (act === 'undo') {
      var u = last.undo;
      if (u.type === 'del') db.records = db.records.filter(function (x) { return x !== u.rec; });
      else if (u.type === 'add') db.records.push(u.rec);
      else if (u.type === 'level') u.rec.level = u.level;
      last = null; save(); renderRoster(); renderLast(); OK.toast('已撤销');
    }
  });
  $('#e-last').addEventListener('keydown', function (e) { if (e.key === 'Enter' && e.target.id === 'e-note') { e.preventDefault(); $('#e-last [data-act="note-save"]').click(); } });

  function renderSum() {
    var t = OK.today(), L = OK.levelLabels(curRb), c = { 1: 0, 2: 0, 3: 0 }, n = 0;
    db.records.forEach(function (r) { if (r.capId === cur.id && r.date === t) { c[r.level]++; n++; } });
    $('#e-sum').innerHTML = n ? '<div class="wb-sum__line"><b>今天这一课已记 ' + n + ' 人</b><span class="oka-muted">' + (db.roster.length ? '还有 ' + Math.max(0, db.roster.length - n) + ' 人没记' : '') + '</span></div>' +
      '<div class="oka-segbar" role="img" aria-label="' + [1, 2, 3].map(function (k) { return L[k] + ' ' + c[k] + ' 人'; }).join('，') + '">' + [1, 2, 3].map(function (k) { return c[k] ? '<i class="s' + k + '" style="flex-grow:' + c[k] + '"></i>' : ''; }).join('') + '</div>' +
      '<div class="oka-legend">' + [1, 2, 3].map(function (k) { return '<span class="s' + k + '">' + esc(L[k]) + ' ' + c[k] + '</span>'; }).join('') + '</div>' : '';
    renderTable();
  }
  function renderTable() {
    var rows = db.records.filter(function (r) { return cur && r.capId === cur.id; }).slice().reverse(), L = OK.levelLabels(curRb);
    $('#e-table').innerHTML = rows.length ? '<thead><tr><th>日期</th><th>学生</th><th>这一次</th><th>备注</th><th></th></tr></thead><tbody>' + rows.map(function (r) {
      return '<tr><td class="oka-tnum">' + esc(r.date) + '</td><td>' + esc(r.student) + '</td><td>' + OK.meter(r.level, 'sm') + ' ' + esc(L[r.level]) + '</td><td>' + esc(r.note) +
        '</td><td><button class="oka-btn oka-btn--sm oka-btn--ghost" data-del="' + esc(r.id) + '" type="button">删除</button></td></tr>';
    }).join('') + '</tbody>' : '<tbody><tr><td class="oka-muted">这个能力点还没有记录。</td></tr></tbody>';
    var who = {}; db.records.forEach(function (r) { who[r.student] = 1; });
    $('#e-total').textContent = '本机共 ' + db.records.length + ' 条课堂记录、' + Object.keys(db.designs).length + ' 份任务设计，涉及 ' + Object.keys(who).length + ' 名学生';
  }
  $('#e-table').addEventListener('click', function (e) {
    var b = e.target.closest('[data-del]'); if (!b) return;
    if (!confirm('删除这一条记录？')) return;
    db.records = db.records.filter(function (r) { return r.id !== b.dataset.del; });
    save(); renderRoster();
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
    if (!confirm('清空这个浏览器里保存的全部任务设计、课堂记录和学号名单？清空后无法恢复，建议先导出。')) return;
    db = { version: 1, designs: {}, records: [], roster: [] };
    OK.store.del(KEY); last = null;
    if (cur) { renderDesign(cur); renderRoster(); renderLast(); }
    renderRecent();
  });

  // ---------- ⑤ 打印 ----------
  function renderPaper() {
    if (!cur) return;
    var c = cur, st = c.standard || {}, pits = OK.pitfalls(c);
    function para(t) { return t && t.trim() ? '<p>' + esc(t.trim()).replace(/\n/g, '<br>') + '</p>' : '<div class="oka-paper__fill">（课前填写）</div>'; }
    $('#paper').innerHTML = '<h1>本课目标与量规</h1><p class="oka-meta-line">' + esc(c.subject) + ' · ' + OK.gradeRange(c.grades) + ' · 能力点 ' + esc(c.id) + ' · ' + OK.today() + '</p>' +
      '<h2>目标</h2>' + para(dGoal.value || c.statement) +
      (st.text ? '<blockquote class="oka-quote">' + esc(st.text) + '<cite>' + esc(st.doc || '') + (st.page ? ' 第 ' + st.page + ' 页' : '') + '</cite></blockquote>' : '') +
      '<h2>证据：学生做到这些，就是「基本达到」</h2>' + para(dEv.value) +
      '<h2>任务与作业</h2><h3>课堂任务</h3>' + para(dTask.value) + '<h3>课后作业</h3>' + para(dHw.value) +
      '<h2>三级量规</h2>' + OK.renderRubric(curRb, { source: false }) +
      (pits.length ? '<h3>常见卡点</h3>' + OK.renderList(pits) : '') +
      '<p class="oka-meta-line" style="margin-top:18px">来源：中国 K12 素养图谱（AI 共创版，尚未经过教研审定）· k12.chaoneng.net/atlas/' + esc(c.id) + '/</p>';
  }
  $('#print-btn').addEventListener('click', function () { renderPaper(); window.print(); });

  // ---------- 启动 ----------
  function idFromUrl() {
    var p = new URLSearchParams(location.search), id = (p.get('id') || '').trim();
    if (!OK.isId(id)) { var h = decodeURIComponent(location.hash.slice(1)); if (OK.isId(h)) id = h; }
    return OK.isId(id) ? id : null;
  }
  window.addEventListener('hashchange', function () { var h = decodeURIComponent(location.hash.slice(1)); if (OK.isId(h)) open(h, 2); });
  var ready, gradeRun = 0;
  function loadWorkbench() {
    if (!ready) ready = OK.api('index.json').then(function (result) {
      index = result;
      index.subjects.forEach(function (s) { subjSel.add(new Option(s.name, s.slug)); });
      var p = new URLSearchParams(location.search);
      subjSel.value = p.get('subject') || 'chinese';
      gradeSel.value = p.get('grade') || '5';
      if (p.get('q')) q.value = p.get('q');
      renderRecent();
    }).catch(function (err) { ready = null; throw err; });
    return ready;
  }
  window.openTeacherWorkbench(async function (target, fromLesson) {
    var seq = ++gradeRun, p = new URLSearchParams(location.search);
    var id = target || (fromLesson ? null : idFromUrl());
    var n = target ? 4 : Number(p.get('step')) || 2;
    try {
      await loadWorkbench();
      if (seq !== gradeRun || $('#wb-grade').hidden) return;
      if (fromLesson && !id) cur = null;
      if (id && (!cur || cur.id !== id)) await open(id, n);
      else go(id ? n : 1, { noScroll: true });

    } catch (err) {
      if (seq !== gradeRun || $('#wb-grade').hidden) return;
      go(1, {noScroll:true});
      $('#count').textContent = '读取图谱失败。请再点一次「能力点备课与评分」重试。';
    }
  });
})();

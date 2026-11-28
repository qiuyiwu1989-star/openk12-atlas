/* 监测结果翻译器：维度 + 年级 → 每个能力点按四步呈现：
 *   ① 对应能力点  ② 先补哪个前置（往回两层）  ③ 用哪一级量规给反馈  ④ 教学建议（规则拼出）
 * 只读公开数据，不读取、不保存任何学生数据。地址参数：?d=<维度编号>&g=<年级> */
(function () {
  'use strict';
  var $ = OK.$, $$ = OK.$$, esc = OK.esc;
  var mon = null, rubrics = null, items = {}, run = 0, here = [], lower = [], shown = 0;
  var dimSel = $('#dim'), gradeSel = $('#grade');
  var PAGE = 20;

  for (var g = 1; g <= 9; g++) gradeSel.insertAdjacentHTML('beforeend', '<option value="' + g + '">' + OK.gradeName(g) + '</option>');

  // 「作出评价」：区域抽测提法；正式框架里对应「评价与鉴赏」「检视、评价内容和文本」等
  function isEval(it) {
    if (it.name.indexOf('评价') < 0) return false;
    var zh = it.caps.filter(function (x) { return mon.caps[x] && mon.caps[x][1] === '语文'; }).length;
    return zh * 2 >= it.caps.length;
  }
  function q(s) { return '「' + esc(s) + '」'; }
  function capLink(id, text) { return '<a href="' + OK.atlasUrl(id) + '" target="_blank" rel="noopener">' + esc(text) + '</a>'; }

  // 先补哪个前置：必须先会（不算教材惯例）优先，其次最好先会
  function pickPre(tree) {
    var l1 = (tree.pre || []).filter(function (n) { return n.link.kind !== 'convention'; });
    var hard = l1.filter(function (n) { return n.link.strength === 'hard'; });
    return (hard.length ? hard : l1)[0] || null;
  }
  function labels(rb) { return OK.levelLabels(rb); }

  // 规则拼出的教学建议
  function adviceList(c, tree, rb, pits, pick) {
    var out = [], L = labels(rb);
    if (pick) {
      var deeper = (pick.children || []).filter(function (n) { return n.link.strength === 'hard'; })[0] || (pick.children || [])[0];
      out.push('课前用一两道小题检查' + q(pick.link.statement) + '。没过关就先补它' + (deeper ? '；它也吃力，再往回看' + q(deeper.link.statement) : '') + '。');
    } else if (lower.length) {
      out.push('图谱里还没有记录这一条的前置。可以先用低学段的' + q(lower[0][0]) + '做一次快速检查，做得到就直接回到本条。');
    } else {
      out.push('图谱里还没有记录这一条的前置，先用第 1 级' + q(L[1]) + '的描述判断学生已经做到哪一步。');
    }
    if (rb) {
      var L2 = rb.levels.filter(function (l) { return l.level === 2; })[0];
      out.push('反馈先肯定学生已经做到的（对照第 1 级' + q(L[1]) + '），再指向第 2 级' + q(L[2]) + (L2 ? '：' + esc(L2.text) : '') + '。第 3 级留给已经达到的学生往前走。');
    } else {
      var ev = OK.evidence(c);
      out.push('三级量规还在建设中。' + (ev.length ? '先把' + q(ev[0]) + '当作「基本达到」的证据。' : '先用课标原文作为「基本达到」的标准。'));
    }
    if (pits.length) out.push('课堂上留意：' + esc(pits[0]) + (pits[1] ? '；' + esc(pits[1]) : '') + '。');
    var p = OK.prompt(c, '同学');
    if (p) out.push('可以这样问学生：' + q(p));
    return out;
  }

  function node(n, isPick) {
    var p = n.link, kids = n.children || [];
    return '<li><span class="oka-tree__node' + (isPick ? ' is-pick' : '') + '">' + capLink(p.id, p.statement) +
      '<span class="oka-tree__meta">' + (isPick ? '<span class="oka-tag oka-tag--ok mt-pick-tag">建议先补</span>' : '') + OK.strengthTag(p) +
      '<span>' + OK.gradeRange(p.grades) + '</span></span>' + (p.reason ? '<span class="oka-tree__why">' + esc(p.reason) + '</span>' : '') +
      (kids.length ? '<details class="oka-disclosure oka-disclosure--plain mt-deeper"><summary>再往回一层（' + kids.length + ' 条）</summary><div class="oka-disclosure__body"><ul class="oka-tree">' +
        kids.map(function (k) { return node(k, false); }).join('') + '</ul></div></details>' : '') + '</span></li>';
  }

  function body(id) {
    return OK.walk(id, 2, 5).then(function (t) {
      var c = t.cap, rb = OK.rubric(c, rubrics), pits = OK.pitfalls(c, rubrics), pick = pickPre(t), L = labels(rb);
      var others = (t.pre || []).filter(function (n) { return n !== pick; });
      var s1 = OK.renderQuote(c) +
        '<div class="mt-links"><a class="oka-btn oka-btn--sm" href="/apps/teacher/?id=' + encodeURIComponent(c.id) + '">用它在教师工作台备课</a>' +
        '<a class="oka-btn oka-btn--sm oka-btn--ghost" href="' + OK.atlasUrl(c.id) + '" target="_blank" rel="noopener">能力档案 ↗</a></div>';
      var s2 = pick ? '<p class="mt-say">建议先补' + q(pick.link.statement) + '。</p><ul class="oka-tree">' + node(pick, true) + others.map(function (n) { return node(n, false); }).join('') + '</ul>'
        : (t.pre.length ? '<ul class="oka-tree">' + t.pre.map(function (n) { return node(n, false); }).join('') + '</ul>'
          : '<p class="mt-say oka-muted">图谱里还没有记录它的前置。</p>' + (lower.length ? '<p class="oka-small oka-muted" style="margin:0 0 6px">低学段的同类要求（不是图谱记录的前置，仅供参考）：</p><ul class="oka-tree">' +
            lower.map(function (x) { return '<li><span class="oka-tree__node">' + capLink(x[4], x[0]) + '<span class="oka-tree__meta"><span>' + OK.gradeRange({ from: x[2], to: x[3] }) + '</span></span></span></li>'; }).join('') + '</ul>' : ''));
      var s3 = (rb ? '<p class="mt-say">反馈指向第 2 级<b>' + q(L[2]) + '</b>，先肯定学生已经做到的部分。</p>' : '') +
        OK.renderRubric(rb, { flag: '反馈指向这一级' }) +
        (pits.length ? '<h4 class="oka-sub" style="margin-top:16px">课堂上留意</h4>' + OK.renderList(pits, 'warn') : '');
      var s4 = '<ol class="oka-numbered">' + adviceList(c, t, rb, pits, pick).map(function (x) { return '<li>' + x + '</li>'; }).join('') + '</ol>';
      function stp(n, title, sub, h) { return '<li class="oka-flow__step"><span class="oka-flow__no">' + n + '</span><h3 class="oka-flow__title">' + title + (sub ? '<small>' + sub + '</small>' : '') + '</h3>' + h + '</li>'; }
      return { cap: c, pick: pick, rb: rb, html: '<ol class="oka-flow">' + stp(1, '对应能力点', '课标原文', s1) + stp(2, '先补哪个前置', '往回两层', s2) +
        stp(3, '用哪一级量规给反馈', rb ? '' : '量规建设中', s3) + stp(4, '教学建议', '规则生成，供参考', s4) + '</ol>' };
    });
  }

  function loadInto(det) {
    if (det._loaded) return;
    det._loaded = 1;
    var box = det.querySelector('.oka-disclosure__body');
    box.innerHTML = OK.loading('正在往回找前置…');
    body(det.dataset.id).then(function (r) { box.innerHTML = r.html; }, function () { det._loaded = 0; box.innerHTML = '<p class="oka-muted">读取失败，收起再展开试试。</p>'; });
  }

  function capItem(r, i) {
    var gr = OK.gradeRange({ from: r[2], to: r[3] }), has = rubrics && rubrics.items[r[4]];
    return '<details class="oka-disclosure mt-cap" data-id="' + esc(r[4]) + '"' + OK.subjAttr(r[1]) + (i === 0 ? ' open' : '') + '><summary><span class="oka-disclosure__no">' + (i + 1) + '</span>' +
      '<span class="oka-disclosure__main"><span class="oka-disclosure__title">' + esc(r[0]) + '</span><span class="oka-disclosure__meta">' + OK.subj(r[1]) + '<span>' + gr + '</span>' +
      (has ? '<span class="oka-tag oka-tag--ok">有三级量规</span>' : '<span class="oka-tag">量规建设中</span>') + '</span></span></summary><div class="oka-disclosure__body"></div></details>';
  }
  function more() {
    var out = $('#out'), my = run, from = shown;
    shown = Math.min(here.length, shown + PAGE);
    var old = $('#more'); if (old) old.remove();
    out.insertAdjacentHTML('beforeend', here.slice(from, shown).map(function (r, k) { return capItem(r, from + k); }).join('') +
      (shown < here.length ? '<div class="mt-more" id="more"><button class="oka-btn" type="button">再显示 ' + Math.min(PAGE, here.length - shown) + ' 条（共 ' + here.length + ' 条）</button></div>' : ''));
    $$('#out details.mt-cap').forEach(function (d) {
      if (d._wired) return; d._wired = 1;
      d.addEventListener('toggle', function () { if (d.open && my === run) loadInto(d); });
      if (d.open) loadInto(d);
    });
  }

  function translate() {
    var it = items[dimSel.value], gr = +gradeSel.value, my = ++run;
    var out = $('#out'), sum = $('#summary');
    if (!it) { out.innerHTML = '<div class="oka-empty"><p class="oka-empty__title">监测框架建设中</p></div>'; return; }
    $('#dimdesc').textContent = it.desc || '';
    history.replaceState(null, '', '?d=' + encodeURIComponent(it.id) + '&g=' + gr);
    here = []; lower = []; shown = 0;
    it.caps.forEach(function (id) {
      var b = mon.caps[id]; if (!b) return;
      var row = b.concat([id]);
      if (b[2] <= gr && gr <= b[3]) here.push(row);
      else if (b[3] < gr) lower.push(row);
    });
    function score(r) { return rubrics && rubrics.items[r[4]] ? 0 : 1; }
    // 同样有量规时，说法里带着维度名关键字（如「评价」）的排前面，再按起始年级从高到低
    var grams = [];
    for (var k = 0; k + 1 < it.name.length; k++) if (!/[（）()·\s]/.test(it.name.substr(k, 2))) grams.push(it.name.substr(k, 2));
    function hit(r) { return grams.filter(function (x) { return r[0].indexOf(x) >= 0; }).length; }
    here.sort(function (a, b) { return score(a) - score(b) || hit(b) - hit(a) || (b[2] - a[2]); });
    lower.sort(function (a, b) { return b[3] - a[3] || score(a) - score(b); });
    lower = lower.slice(0, 3);
    out.innerHTML = '';
    $('#bar').classList.toggle('oka-hidden', !here.length);
    if (!here.length) {
      sum.innerHTML = '<div class="oka-empty"><p class="oka-empty__title">' + q(it.name) + '在' + OK.gradeName(gr) + '还没有对应的能力点</p><p>映射还在建设中，或者这个年级的课标里没有单独的要求。换一个年级看看。</p></div>';
      return;
    }
    var example = isEval(it) && gr === 5;
    sum.innerHTML = '<div class="oka-answer">' + (example ? '<p class="oka-small oka-muted" style="margin:0 0 6px">示例：杭州春芽实验学校，五年级语文阅读「作出评价」偏弱。可以换维度和年级再看。</p>' : '') +
      '<h2 class="mt-summary__h">' + OK.gradeName(gr) + q(it.name) + '偏弱，对应课标里的 ' + here.length + ' 个能力点</h2>' +
      '<p style="margin:0" class="oka-small oka-muted">建议从第 1 条入手：</p><ol class="mt-route" id="route">' +
      ['对应能力点', '先补哪个前置', '用哪一级量规反馈', '教学建议'].map(function (h) { return '<li><b>' + h + '</b><span><span class="oka-skeleton" style="width:80%"></span></span></li>'; }).join('') + '</ol></div>';
    $('#bar-h').textContent = '逐条看（' + here.length + ' 条，已有三级量规的排在前面）';
    more();
    body(here[0][4]).then(function (r) {
      if (my !== run) return;
      var L = labels(r.rb), pits = OK.pitfalls(r.cap, rubrics), p = OK.prompt(r.cap, '同学');
      var cells = [esc(r.cap.statement),
        r.pick ? esc(r.pick.link.statement) : (lower.length ? '图谱未记录前置，可先查低学段：' + esc(lower[0][0]) : '图谱里还没有记录前置'),
        r.rb ? '第 2 级「' + esc(L[2]) + '」' : '量规建设中，先用「学会了的样子」',
        pits.length ? '留意：' + esc(pits[0]) : p ? '这样问：' + esc(p) : '见下方第 1 条'];
      $$('#route > li > span').forEach(function (s, i) { s.innerHTML = cells[i]; });
    }, function () { });
  }

  $('#expand').addEventListener('click', function () { $$('#out details.mt-cap').forEach(function (d) { d.open = true; }); });
  $('#collapse').addEventListener('click', function () { $$('#out details.mt-cap').forEach(function (d) { d.open = false; }); });
  $('#out').addEventListener('click', function (e) { if (e.target.closest('#more button')) more(); });

  Promise.all([OK.data('monitoring'), OK.data('rubrics')]).then(function (r) {
    mon = r[0]; rubrics = r[1];
    if (!mon || !mon.frameworks || !mon.frameworks.length) {
      dimSel.innerHTML = '<option>建设中</option>';
      $('#out').innerHTML = '<div class="oka-empty"><p class="oka-empty__title">监测框架与映射建设中</p><p>稍后再来。</p></div>';
      return;
    }
    if (mon.source === 'seed') { $('#seednote').textContent = mon.note; $('#seednote').classList.remove('oka-hidden'); }
    var def = null, rank = 9;
    dimSel.innerHTML = mon.frameworks.map(function (fw) {
      return '<optgroup label="' + esc(fw.name) + '">' + fw.items.map(function (it) {
        items[it.id] = it;
        var k = !isEval(it) ? 9 : it.name.indexOf('作出评价') >= 0 ? 0 : it.name.indexOf('评价与鉴赏') >= 0 ? 1 : 2;
        if (k < rank) { rank = k; def = it.id; }
        return '<option value="' + esc(it.id) + '">' + esc(it.name) + '（' + it.caps.length + '）</option>';
      }).join('') + '</optgroup>';
    }).join('');
    var p = new URLSearchParams(location.search);
    dimSel.value = items[p.get('d')] ? p.get('d') : (def || dimSel.options[0].value);
    gradeSel.value = p.get('g') && +p.get('g') >= 1 && +p.get('g') <= 9 ? p.get('g') : '5';
    dimSel.addEventListener('change', translate);
    gradeSel.addEventListener('change', translate);
    translate();
  }, function () { $('#out').innerHTML = '<div class="oka-empty"><p class="oka-empty__title">读取失败</p><p>请稍后刷新。</p></div>'; });
})();

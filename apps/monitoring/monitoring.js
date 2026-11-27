/* 监测结果翻译器：维度 + 年级 → 能力点、前置链（往回两层）、三级量规、常见卡点、规则拼出的教学建议。 */
(function () {
  'use strict';
  var $ = OK.$, esc = OK.esc;
  var mon = null, rubrics = null, slugOf = {}, items = {}, run = 0;
  var dimSel = $('#dim'), gradeSel = $('#grade');
  var MAX_AUTO = 8;

  for (var g = 1; g <= 9; g++) gradeSel.insertAdjacentHTML('beforeend', '<option value="' + g + '">' + OK.gradeName(g) + '</option>');

  // 「作出评价」：临时框架里叫这个名字；正式框架里对应「评价与鉴赏」「评价和批判……」等
  function isEval(it) {
    if (it.name.indexOf('评价') < 0) return false;
    var zh = it.caps.filter(function (x) { return mon.caps[x] && mon.caps[x][1] === '语文'; }).length;
    return zh * 2 >= it.caps.length;
  }
  function q(s) { return '「' + esc(s) + '」'; }
  function capLink(id, text) { return '<a href="' + OK.atlasUrl(id) + '" target="_blank" rel="noopener">' + esc(text) + '</a>'; }

  // 规则拼出的教学建议：先补哪个前置 → 用哪一级量规反馈 → 留意哪个卡点 → 怎么问
  function advice(c, tree, lower, rb, pits) {
    var out = [];
    var l1 = tree.pre || [];
    var hard = l1.filter(function (n) { return n.link.strength === 'hard' && n.link.kind !== 'convention'; });
    var first = hard.length ? hard : l1.filter(function (n) { return n.link.kind !== 'convention'; });
    if (first.length) {
      var a = first[0], deeper = (a.children || []).filter(function (n) { return n.link.strength === 'hard'; })[0] || (a.children || [])[0];
      out.push('先补前置：先确认' + q(a.link.statement) + '（' + (a.link.strength === 'hard' ? '必须先会' : '最好先会') + '）是否已经过关，没过关就从它补起' +
        (first.length > 1 ? '；其次看' + q(first[1].link.statement) : '') +
        (deeper ? '。如果这一条也吃力，再往回看' + q(deeper.link.statement) : '') + '。');
    } else if (lower.length) {
      out.push('先补前置：图谱里还没有记录这一条的前置。可以先用低学段的' + q(lower[0][0]) +
        '做一次快速检查：学生做得到，就直接回到本条；做不到，从它补起。');
    } else {
      out.push('先补前置：图谱里还没有记录这一条的前置，先用下面第 1 级的描述判断学生已经做到哪一步。');
    }
    if (rb) {
      var L = {}; rb.levels.forEach(function (l) { L[l.level] = l; });
      out.push('用量规反馈：先对照第 1 级' + q(L[1] ? L[1].label : '正在形成') + '，看学生已经做到的部分；反馈时指向第 2 级' +
        q(L[2] ? L[2].label : '基本达到') + (L[2] ? '——' + esc(L[2].text) : '') + '。第 3 级留给已经达到的学生，作为往前走的一步。');
    } else {
      var ev = (c.assess && c.assess.evidence) || [];
      out.push('用量规反馈：这一条的三级量规还在建设中。' + (ev.length ? '先把「学会了的样子」里的' + q(ev[0]) + '当作「基本达到」的证据。' : '先用课标原文作为「基本达到」的标准。'));
    }
    if (pits.length) out.push('课堂上留意：' + esc(pits[0]) + (pits[1] ? '；' + esc(pits[1]) : '') + '。');
    var p = OK.prompt(c, '同学');
    if (p) out.push('可以这样问学生：' + q(p));
    return '<div class="advice"><h3>教学建议（规则生成）</h3><ol>' + out.map(function (x) { return '<li>' + x + '</li>'; }).join('') + '</ol></div>';
  }

  function treeHtml(nodes) {
    if (!nodes || !nodes.length) return '';
    return '<ul class="tree">' + nodes.map(function (n) {
      var p = n.link;
      return '<li><span class="node">' + OK.strengthTag(p) + capLink(p.id, p.statement) + ' <span class="muted small">' + OK.gradeRange(p.grades) +
        '</span>' + (p.reason ? '<span class="why">' + esc(p.reason) + '</span>' : '') + '</span>' + treeHtml(n.children) + '</li>';
    }).join('') + '</ul>';
  }

  function capCard(id, lower, box) {
    box.innerHTML = '<p class="muted">正在读取前置链……</p>';
    OK.walk(id, 2, 5).then(function (t) {
      var c = t.cap, rb = OK.rubric(c, rubrics), pits = OK.pitfalls(c, rubrics), st = c.standard || {};
      var preHtml = t.pre.length ? treeHtml(t.pre) :
        '<p class="wip">图谱里还没有记录它的前置。</p>' + (lower.length ? '<h3>低学段的同类要求 <span class="muted small">不是图谱记录的前置，仅供参考</span></h3><ul class="plain">' +
          lower.map(function (x) {
            return '<li>' + capLink(x[4], x[0]) + ' <span class="muted small">' + OK.gradeRange({ from: x[2], to: x[3] }) + '</span>' +
              (rubrics && rubrics.items[x[4]] ? ' <span class="badge ok">有量规</span>' : '') + '</li>';
          }).join('') + '</ul>' : '');
      var slug = slugOf[c.subject] || '';
      box.innerHTML =
        '<p class="facts"><span>' + esc(c.subject) + '</span><span>' + OK.gradeRange(c.grades) + '</span><span><code>' + esc(c.id) + '</code></span>' +
        '<span><a href="/apps/teacher/?subject=' + encodeURIComponent(slug) + '&grade=' + gradeSel.value + '#' + esc(c.id) + '">在教师工作台打开</a></span></p>' +
        (st.text ? '<blockquote>' + esc(st.text) + '</blockquote><p class="src">' + esc(st.doc || '') + (st.page ? ' 第 ' + st.page + ' 页' : '') + '</p>' : '') +
        '<h3>前置链（往回两层）</h3>' + preHtml +
        '<h3>三级量规</h3>' + OK.renderRubric(rb) +
        '<h3>常见卡点</h3>' + OK.renderPitfalls(pits) +
        advice(c, t, lower, rb, pits);
    }, function () { box.innerHTML = '<p class="wip">读取失败，请稍后刷新。</p>'; });
  }

  function translate() {
    var it = items[dimSel.value], gr = +gradeSel.value, my = ++run;
    var out = $('#out');
    if (!it) { out.innerHTML = '<section><p class="wip">监测框架建设中。</p></section>'; return; }
    $('#dimdesc').textContent = it.desc || '';
    $('#example').classList.toggle('hidden', !(isEval(it) && gr === 5));
    history.replaceState(null, '', '?d=' + encodeURIComponent(it.id) + '&g=' + gr);
    var here = [], lower = [];
    it.caps.forEach(function (id) {
      var b = mon.caps[id]; if (!b) return;
      var row = b.concat([id]);
      if (b[2] <= gr && gr <= b[3]) here.push(row);
      else if (b[3] < gr) lower.push(row);
    });
    function score(r) { return rubrics && rubrics.items[r[4]] ? 0 : 1; }
    here.sort(function (a, b) { return score(a) - score(b) || (b[2] - a[2]); });
    lower.sort(function (a, b) { return b[3] - a[3] || score(a) - score(b); });
    lower = lower.slice(0, 3);
    if (!here.length) {
      out.innerHTML = '<section><h2>' + q(it.name) + '在' + OK.gradeName(gr) + '还没有对应的能力点</h2><p class="wip">映射建设中，或者这个维度在这个年级的课标里没有单独的要求。可以换一个年级看看。</p></section>';
      return;
    }
    out.innerHTML = '<section class="bare"><h2>' + q(it.name) + '在' + OK.gradeName(gr) + '对应 ' + here.length + ' 个能力点</h2>' +
      '<p class="sub">每个能力点下面是：前置链、三级量规、常见卡点和一段教学建议。已有三级量规的排在前面。</p></section>' +
      here.map(function (r, i) {
        return '<section class="cap"><h2>' + (i + 1) + '. ' + capLink(r[4], r[0]) + '</h2><div data-i="' + i + '">' +
          (i < MAX_AUTO ? '' : '<button class="btn sm" type="button" data-load="' + i + '">展开前置链、量规和建议</button>') + '</div></section>';
      }).join('');
    here.forEach(function (r, i) {
      if (i < MAX_AUTO) capCard(r[4], lower, out.querySelector('[data-i="' + i + '"]'));
    });
    out.onclick = function (e) {
      var b = e.target.closest('[data-load]'); if (!b || my !== run) return;
      var i = +b.dataset.load; capCard(here[i][4], lower, b.parentNode);
    };
  }

  Promise.all([OK.data('monitoring'), OK.data('rubrics'), OK.api('index.json')]).then(function (r) {
    mon = r[0]; rubrics = r[1];
    r[2].subjects.forEach(function (s) { slugOf[s.name] = s.slug; });
    if (!mon || !mon.frameworks || !mon.frameworks.length) {
      dimSel.innerHTML = '<option>建设中</option>';
      $('#out').innerHTML = '<section><p class="wip">监测框架与映射建设中，稍后再来。</p></section>';
      return;
    }
    if (mon.source === 'seed') { $('#seednote').textContent = mon.note; $('#seednote').classList.remove('hidden'); }
    var def = null, rank = 9;
    dimSel.innerHTML = mon.frameworks.map(function (fw) {
      return '<optgroup label="' + esc(fw.name) + '">' + fw.items.map(function (it) {
        items[it.id] = it;
        var r = !isEval(it) ? 9 : it.name.indexOf('作出评价') >= 0 ? 0 : it.name.indexOf('评价与鉴赏') >= 0 ? 1 : 2;
        if (r < rank) { rank = r; def = it.id; }
        return '<option value="' + esc(it.id) + '">' + esc(it.name) + '（' + it.caps.length + '）</option>';
      }).join('') + '</optgroup>';
    }).join('');
    var p = new URLSearchParams(location.search);
    dimSel.value = items[p.get('d')] ? p.get('d') : (def || dimSel.options[0].value);
    gradeSel.value = p.get('g') && +p.get('g') >= 1 && +p.get('g') <= 9 ? p.get('g') : '5';
    dimSel.addEventListener('change', translate);
    gradeSel.addEventListener('change', translate);
    translate();
  }, function () { $('#out').innerHTML = '<section><p class="wip">读取失败，请稍后刷新。</p></section>'; });
})();

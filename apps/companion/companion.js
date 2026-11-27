/* 学伴接入说明 · 演示：选能力点 → 往回两层的路径 + 每一步的提问。只读公开接口。 */
(function () {
  'use strict';
  var $ = OK.$, esc = OK.esc;
  var curId = 'ca_juXGkySv', timer = null;

  function name() { return $('#name').value.trim() || '你'; }

  function step(label, c, link) {
    var ask = OK.prompt(c, name()), ev = (c.assess && c.assess.evidence) || [];
    return '<div class="lv' + (link ? '' : ' l2') + '"><b>' + label + (link ? ' ' + OK.strengthTag(link) : '') + '</b>' +
      '<p><a href="' + OK.atlasUrl(c.id) + '" target="_blank" rel="noopener">' + esc(c.statement) + '</a> <span class="muted small">' +
      esc(c.subject) + ' · ' + OK.gradeRange(c.grades) + '</span></p>' +
      (link && link.reason ? '<p class="small muted">为什么先会它：' + esc(link.reason) + '</p>' : '') +
      '<p class="node"><span class="ask">学伴问：' + esc(ask || '（这一条还没有现成的提问，可以用「学会了的样子」改写）') + '</span></p>' +
      (ev.length ? '<p class="small">答成这样就算会：' + esc(ev[0]) + '</p>' : '') + '</div>';
  }

  function show(id) {
    curId = id;
    var box = $('#path');
    box.innerHTML = '<p class="muted">正在往回找……</p>';
    OK.walk(id, 2, 3, true).then(function (t) {
      var h = [step('孩子卡在这里', t.cap, null)];
      if (!t.pre.length) {
        h.push('<p class="wip">图谱里还没有记录这一条的前置。学伴可以改用这一条的「学会了的样子」拆成小步来问，或者请老师判断从哪里补。</p>');
      }
      t.pre.forEach(function (n, i) {
        if (!n.cap) return;
        h.push('<h3>往回第 1 层 · ' + (i + 1) + '</h3>' + step('答不上，先问这一步', n.cap, n.link));
        n.children.slice(0, 2).forEach(function (m) {
          if (m.cap) h.push('<div style="margin-left:18px">' + step('还答不上，再往回一步', m.cap, m.link) + '</div>');
        });
      });
      h.push('<div class="advice"><h3>对话顺序</h3><ol>' +
        '<li>先问卡住的这一条。答得上，就继续原来的题。</li>' +
        '<li>答不上，按顺序问往回第 1 层，先问「必须先会」。</li>' +
        '<li>第 1 层也答不上，再往回一层。找到第一条答得上的，就从它的下一层开始练。</li>' +
        '<li>练会一层，回到上一层再问一次，直到回到卡住的那一条。</li>' +
        '<li>把「卡在哪一层、练了什么」记下来交给老师，不对孩子下结论。</li></ol></div>');
      box.innerHTML = h.join('');
    }, function () { box.innerHTML = '<p class="wip">读取失败，请稍后再试。</p>'; });
  }

  function search() {
    var text = $('#q').value.trim(), hits = $('#hits');
    if (!text) { hits.innerHTML = ''; return; }
    OK.api('search.json').then(function (s) {
      var terms = text.split(/\s+/);
      var r = s.rows.filter(function (x) {
        return !x[5] && (x[0] === text || terms.every(function (t) { return x[1].indexOf(t) >= 0; }));
      }).slice(0, 30);
      hits.innerHTML = r.map(function (x) {
        return '<button class="hit" data-id="' + esc(x[0]) + '">' + esc(x[1]) + '<span class="meta">' + esc(x[2]) + ' · ' +
          OK.gradeRange({ from: x[3], to: x[4] }) + '</span></button>';
      }).join('') || '<p class="wip">没有找到，换个关键词。</p>';
    });
  }
  $('#q').addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(search, 150); });
  $('#hits').addEventListener('click', function (e) {
    var b = e.target.closest('.hit'); if (!b) return;
    $('#hits').innerHTML = '';
    show(b.dataset.id);
  });
  $('#name').addEventListener('change', function () { show(curId); });
  var h = decodeURIComponent(location.hash.slice(1));
  show(/^ca_[A-Za-z0-9]+$/.test(h) ? h : curId);
})();

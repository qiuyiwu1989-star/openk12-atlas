/* 成长档案示例。示例数据是虚构的；「用导出文件生成」只在浏览器里用 FileReader 读文件，不上传。 */
(function () {
  'use strict';
  var $ = OK.$, esc = OK.esc;
  var example = null, loaded = null;

  function li(x) {
    return '<li><span class="node"><a href="' + OK.atlasUrl(x.id) + '" target="_blank" rel="noopener">' + esc(x.statement) + '</a>' +
      ' <span class="muted small">' + esc(x.subject || '') + ' · ' + OK.gradeRange(x.grades) + '</span>' +
      (x.note ? '<span class="why">' + esc(x.note) + '</span>' : '') + '</span></li>';
  }
  function block(title, hint, list) {
    return '<h3>' + title + ' <span class="muted small">' + hint + '</span></h3>' +
      (list.length ? '<ul class="tree">' + list.map(li).join('') + '</ul>' : '<p class="wip">暂无。</p>');
  }
  function sheet(p, demo) {
    $('#sheet').innerHTML = '<section>' +
      '<h2>' + esc(p.name) + (demo ? '（虚构）' : '') + ' <span class="n">' + esc(p.term || OK.gradeName(p.grade) || '') + '</span></h2>' +
      (demo ? '<p class="notice small">这是示例，非真实学生。名字和每一条备注都是编的，只用来展示一页成长档案长什么样。</p>'
        : '<p class="privacy small">由你选的文件在本机生成，没有上传。这是草稿，请核对后再交给家长。</p>') +
      block('会了什么', '课堂记录达到「基本达到」或「熟练运用」', p.mastered) +
      block('正在学什么', '已经做到一部分，正在往前走', p.learning) +
      block('下一步学什么', '图谱里接在后面的内容', p.next) +
      '<p class="src">每一条的说法来自国家课程标准（经 AI 拆分整理，AI 共创版）。点开可以看课标原文和「学会了的样子」。档案只说学到了哪一步，不评价孩子是什么样的人。</p>' +
      '</section>';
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
        msg.textContent = '这个文件读不出来。请用教师工作台「导出（JSON）」得到的文件。';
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
      var r = latest[id], x = { id: id, statement: r.statement, subject: r.subject, grades: r.grades, note: (r.note ? r.note + ' ' : '') + '（' + r.date + '）' };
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

  OK.data('portfolio').then(function (p) {
    if (!p) { $('#sheet').innerHTML = '<section><p class="wip">示例建设中。</p></section>'; return; }
    example = p; sheet(p, true);
  });
})();

/* 教材目录、各册目录和能力档案均来自本站只读接口。 */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const esc = OK.esc;
  const labels = ['学段', '学科', '出版社', '册', '单元', '课'];
  const keys = ['stage', 'subject', 'publisher', 'volume', 'unit', 'lesson'];
  const children = ['subjects', 'publishers', 'volumes'];
  const stagesUrl = 'lessons/index.json';
  const options = [];
  let book;
  let generation = 0;

  // Only the same-origin teacher workbench receives the selected lesson.
  let embedded = false;
  if (new URLSearchParams(location.search).get('workbench') === '1' && window.parent !== window) {
    try { embedded = window.parent.location.origin === location.origin; }
    catch { /* Third-party frames retain the standalone experience. */ }
  }
  document.documentElement.classList.toggle('lesson-embedded', embedded);
  function notifyWorkbench(title, caps) {
    if (!embedded) return;
    const main = caps.filter(cap => cap.fit === 'main');
    const selectedCaps = main.length ? main : caps.filter(cap => cap.fit === 'part');
    window.parent.postMessage({type: 'openk12:lesson-selected', title, ids: selectedCaps.map(cap => cap.id)}, location.origin);
  }

  $('selectors').innerHTML = labels.map((label, i) => `
    <label class="oka-field"><span class="oka-field__label">${label}</span>
      <span class="oka-select-wrap"><select id="${keys[i]}" class="oka-select" disabled></select></span>
    </label>`).join('');
  const fields = keys.map($);
  const selected = index => options[index]?.[fields[index].selectedIndex];
  const quiet = text => `<p class="lesson-meta">${esc(text)}</p>`;
  const list = values => `<ul>${values.map(value => '<li>' + value + '</li>').join('')}</ul>`;
  const section = (title, content) => `<section class="lesson-material"><h4>${esc(title)}</h4>${content}</section>`;
  const capLink = (id, title) => `<a href="${OK.atlasUrl(id)}">${esc(title || id)}</a>`;
  const bookName = name => name.replace(/^（[^）]*修订）/, '').replace(/^(义务教育教科书|普通高中教科书)\s*[•·]?\s*/, '');

  function fill(index, rows, chosen = 0) {
    options[index] = rows;
    const field = fields[index];
    field.replaceChildren(...rows.map(row => {
      const title = row.title || row.name || '未分单元';
      const label = index === 3 ? (bookName(title) || title) : title;
      return new Option(label, row.id || title);
    }));
    if (rows.length) field.selectedIndex = Math.max(0, chosen);
    field.disabled = !rows.length;
  }

  function setStatus(message) {
    $('status').textContent = message;
  }

  function failure(message, retry) {
    const button = document.createElement('button');
    button.className = 'oka-btn';
    button.type = 'button';
    button.textContent = '重新读取';
    button.addEventListener('click', retry);
    $('result').append(button);
    setStatus(message);
  }

  async function update(changed) {
    const version = ++generation;
    notifyWorkbench('', []);
    $('result').replaceChildren();
    $('sheets').replaceChildren();
    try {
      if (changed < 0) {
        setStatus('正在读取教材目录…');
        const catalog = await OK.api(stagesUrl);
        if (version !== generation) return;
        fill(0, catalog.stages, catalog.stages.findIndex(r => r.name === '小学'));
      }
      for (let i = Math.max(changed + 1, 1); i <= 3; i++) {
        const rows = selected(i - 1)?.[children[i - 1]] || [];
        fill(i, rows, i === 1 ? rows.findIndex(r => r.name === '数学') : 0);
      }
      if (changed <= 3) {
        fill(4, []);
        fill(5, []);
        book = null;
        const volume = selected(3);
        if (!volume) { setStatus('这里还没有教材。'); return; }
        setStatus('正在读取这册教材…');
        const data = await OK.api(volume.url.slice('/api/v1/'.length));
        if (version !== generation) return;
        book = data;
        fill(4, book.units, book.units.findIndex(u => u.lessons.some(l => l.caps.some(c => c.fit === 'main'))));
      }
      if (changed <= 4) {
        const rows = selected(4)?.lessons || [];
        fill(5, rows, rows.findIndex(l => l.caps.some(c => c.fit === 'main')));
      }
      const lesson = selected(5);
      if (!lesson) { setStatus('这个单元暂时没有课时。'); return; }
      const unit = selected(4);
      const context = [selected(2).name, bookName(book.name), unit.name].filter(Boolean).join(' · ');
      $('result').innerHTML = `<header class="lesson-heading">
        <div><p class="lesson-context">${esc(context)}</p><h2 class="oka-h2">${esc(lesson.title)}</h2>
        <p class="lesson-meta" id="count"></p></div><div class="lesson-print" id="print-tools"></div>
        </header><div id="materials"></div>`;
      if (!lesson.caps.length) {
        notifyWorkbench(lesson.title, []);
        $('materials').innerHTML = '<p class="oka-empty">这一课还没对上能力点</p>';
        setStatus('');
        return;
      }
      setStatus('正在读取本课能力档案…');
      const cards = await Promise.all(lesson.caps.map(async ({ id, fit }) => {
        try { return { id, fit, cap: await OK.cap(id) }; }
        catch { return { id, fit, cap: null }; }
      }));
      if (version !== generation) return;
      notifyWorkbench(lesson.title, lesson.caps);
      const core = cards.filter(row => row.fit === 'main');
      const part = cards.filter(row => row.fit === 'part');
      $('count').textContent = `核心 ${core.length} 项 · 部分涉及 ${part.length} 项`;
      $('materials').innerHTML = group('本课核心', core, true) + group('部分涉及', part, !core.length);
      const count = prepareSheets(context, lesson.title, core);
      if (count) {
        $('print-tools').innerHTML = '<button type="button" id="print" class="oka-btn oka-btn--primary">打印课堂诊断单</button>' +
          quiet(`${count} 道题 · 学生、教师各一页 A4`);
        $('print').addEventListener('click', () => window.print());
      } else {
        $('print-tools').innerHTML = quiet(core.some(({cap}) => !cap)
          ? '能力档案尚未读全，暂不能生成诊断单。' : '本课暂无可放入诊断单的核心题目。');
      }
      if (cards.some(row => !row.cap)) failure('部分能力档案未能读取。', () => update(5));
      else setStatus('');
    } catch {
      if (version === generation) failure('教材资料未能读取，请重试。', () => update(changed));
    }
  }

  function group(title, rows, expandFirst) {
    if (!rows.length) return '';
    return `<section class="lesson-group"><h3>${title}<small>${rows.length} 项</small></h3>${rows.map(({id, cap}, i) => {
      if (!cap) return `<p class="oka-card">档案暂未载入 · ${capLink(id)}</p>`;
      return `<details class="oka-disclosure"${expandFirst && i === 0 ? ' open' : ''}>
        <summary><span class="oka-disclosure__title">${esc(cap.statement)}</span></summary>
        <div class="oka-disclosure__body">${materials(cap)}
        <a class="lesson-ref" href="${OK.atlasUrl(id)}">查看完整能力档案</a></div></details>`;
    }).join('')}</section>`;
  }

  function back(cap, id) {
    if (!id) return '暂未指定前置';
    const pre = cap.prerequisites?.find(p => p.id === id);
    return '也可能是前面没学扎实，可回看 ' + capLink(id, pre?.statement);
  }

  function studentQuestion(item) {
    let content = '<p>' + esc(item.stem) + '</p>';
    if (item.type === 'choice') {
      const choices = Object.entries(item.options).map(([key, value]) => `<li><b>${esc(key)}.</b> ${esc(value)}</li>`);
      content += '<ul class="choices">' + choices.join('') + '</ul>';
    }
    return content;
  }

  function teacherNotes(item, cap) {
    if (item.type === 'choice') {
      const notes = Object.entries(item.distractors || {}).map(([key, option]) =>
        `<b>选 ${esc(key)}</b> · ${esc(option.why)}（${back(cap, option.prereq)}）`);
      return `<p><b>参考答案</b>　${esc(item.answer)}</p>` + list(notes);
    }
    const notes = (item.stuck || []).map(s => `<b>${esc(s.sign)}</b>　${esc(s.why)}（${back(cap, s.prereq)}）`);
    return '<p><b>观察要点</b></p>' + list((item.lookFor || []).map(esc)) +
      (notes.length ? '<p><b>卡住时</b></p>' + list(notes) : '');
  }

  function questions(label, set, cap) {
    if (!set?.items?.length) return quiet(label + '暂无题目。');
    const items = set.items.map((item, i) => `<div class="lesson-question">
      <b>第 ${i + 1} 题</b>${studentQuestion(item)}<details class="lesson-answer">
      <summary>查看${item.type === 'choice' ? '答案与选项分析' : '观察要点与卡点'}</summary>${teacherNotes(item, cap)}</details>
      </div>`);
    return `<details class="lesson-question"><summary>${label} · ${items.length} 题</summary>${items.join('')}</details>`;
  }

  // 课堂活动：对准量规哪一级、做什么、盯哪个卡点、准备什么。没有审定内容的能力点不显示这一段。
  function activities(cap, rubric) {
    const rows = cap.teaching?.activities || [];
    if (!rows.length) return '';
    const label = n => rubric?.levels.find(level => level.level === n)?.label || '';
    return section('课堂活动', '<div class="lesson-acts">' + rows.map(a => `<div class="lesson-level">
      <b>对准第 ${esc(a.level)} 级${label(a.level) ? ' · ' + esc(label(a.level)) : ''}</b><p>${esc(a.activity)}</p>
      <p class="lesson-meta">盯住卡点：${esc(a.pitfall)}</p><p class="lesson-meta">准备：${esc(a.materials)}</p></div>`).join('') + '</div>');
  }

  function materials(cap) {
    const rubric = OK.rubric(cap);
    const levels = rubric?.levels.map(level => `<div class="lesson-level"><b>${esc(level.label)}</b><p>${esc(level.text)}</p></div>`);
    const pitfalls = OK.pitfalls(cap);
    const sample = cap.samples;
    const companion = cap.companion;
    const pre = OK.sortPre(cap.prerequisites);
    return section('学到什么程度算会', levels?.length ? '<div class="lesson-levels">' + levels.join('') + '</div>' : quiet('暂无三级量规。')) +
      section('常见卡点', pitfalls.length ? list(pitfalls.map(esc)) : quiet('暂无卡点说明。')) +
      activities(cap, rubric) +
      section('课堂小诊断', questions('第一套', cap.diagnostics, cap) + questions('第二套', cap.diagnostics2, cap)) +
      section('样例作答', sample ? '<p><b>任务</b>　' + esc(sample.task) + '</p>' +
        list(sample.answers.map(a => `<b>第 ${esc(a.level)} 级</b>　${esc(a.answer)}<p class="lesson-meta">${esc(a.why)}</p>`)) : quiet('暂无作答样例。')) +
      section('学伴追问', companion ? list(companion.probes.map(esc)) +
        `<p><b>卡住时可以这样问</b>　${esc(companion.ifStuck)}</p>` : quiet('暂无学伴追问。')) +
      section('学生卡住先回哪', pre.length ? list(pre.map(p => capLink(p.id, p.statement))) : quiet('暂未记录前置能力点。'));
  }

  function sheetHeader(context, title, role) {
    return `<header><p>课堂诊断单 · ${role}版</p><h1>${esc(title)}</h1><p>${esc(context)}</p></header>`;
  }

  function prepareSheets(context, title, core) {
    const root = $('sheets');
    root.innerHTML = `<article class="sheet">${sheetHeader(context, title, '学生')}<p>姓名　_______________　　 日期　_______________</p></article>
      <article class="sheet">${sheetHeader(context, title, '教师')}</article>`;
    const [student, teacher] = root.children;
    // Leave 7 mm for rounding, font differences and browser print settings.
    const budget = student.getBoundingClientRect().width * 260 / 180;
    let count = 0;
    for (const {cap} of core) {
      if (!cap) continue;
      const candidates = [...(cap.diagnostics?.items || []), ...(cap.diagnostics2?.items || [])];
      for (const item of candidates) {
        const num = count + 1;
        student.insertAdjacentHTML('beforeend', `<section class="question"><h2>第 ${num} 题</h2>${studentQuestion(item)}
          ${item.type === 'choice' ? '<p>我的选择　________</p>' : '<div class="writing"></div>'}</section>`);
        teacher.insertAdjacentHTML('beforeend', `<section class="question"><h2>第 ${num} 题 · ${esc(cap.statement)}</h2>${teacherNotes(item, cap)}</section>`);
        if (Math.max(student.offsetHeight, teacher.offsetHeight) <= budget) { count++; break; }
        student.lastElementChild.remove();
        teacher.lastElementChild.remove();
      }
    }
    if (!count) root.replaceChildren();
    return count;
  }

  fields.forEach((field, i) => field.addEventListener('change', () => update(i)));
  window.addEventListener('beforeprint', () => {
    $('sheets').inert = false;
    $('sheets').removeAttribute('aria-hidden');
  });
  window.addEventListener('afterprint', () => {
    $('sheets').inert = true;
    $('sheets').setAttribute('aria-hidden', 'true');
  });
  update(-1);
})();

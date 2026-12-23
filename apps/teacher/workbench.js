/* 工作台负责工具间传递公开能力点编号。评分与测评各自负责本地课堂记录。 */
window.openTeacherWorkbench = function (showGrading) {
  'use strict';
  const { $, $$ } = OK;
  const lesson = $('#lesson-frame'), assessment = $('#assessment-frame');
  const selector = $('#wb-targets'), target = $('#wb-target');
  const context = $('#wb-context');
  let ids = [], title = '', revision = 0;
  const modes = ['lesson', 'assessment', 'grade'];

  function show(mode) {
    for (const name of modes) $('#wb-' + name).hidden = mode !== name;
    for (const b of $$('#wb-modes button')) b.setAttribute('aria-pressed', String(b.dataset.mode === mode));
    context.hidden = !title || mode === 'lesson';
    $('.oka-pagehead .oka-lede').hidden = mode !== 'grade';
    const url = new URL(location.href);
    url.searchParams.set('tool', mode);
    if (mode === 'grade' && title && !selector.value) {
      url.searchParams.delete('id'); url.searchParams.delete('step');
    }
    history.replaceState(null, '', url);
    if (mode === 'grade') {
      showGrading(selector.value, Boolean(title));
      return;
    }
    if (mode === 'lesson') {
      if (!lesson.hasAttribute('src')) lesson.src = '/apps/lesson/?workbench=1';
    } else {
      const link = new URL('/apps/teacher/unit-tests/', location.origin);
      link.searchParams.set('workbench', '1');
      if (ids.length) link.searchParams.set('ids', ids.join(','));
      if (assessment.src !== link.href) assessment.src = link.href;
    }
  }
  document.addEventListener('click', event => {
    const button = event.target.closest('button[data-mode]');
    if (!button || !modes.includes(button.dataset.mode)) return;
    show(button.dataset.mode);
    const tab = $('#wb-modes [data-mode="' + button.dataset.mode + '"]');
    tab.focus();
    tab.scrollIntoView({ block: 'nearest' });
  });
  // 只接受当前同源备课页发送的课时，子页面载入下一课时先清空旧目标。
  window.addEventListener('message', async event => {
    if (event.origin !== location.origin || event.source !== lesson.contentWindow) return;
    const data = event.data;
    if (data?.type !== 'openk12:lesson-selected' || !Array.isArray(data.ids)) return;
    const seq = ++revision;
    ids = [...new Set(data.ids.filter(id => typeof id === 'string' && OK.isId(id)))];
    title = typeof data.title === 'string' ? data.title : '';
    selector.replaceChildren(...ids.map(id => new Option(id, id)));
    target.hidden = !ids.length;
    context.textContent = title ? '当前课时 · ' + title : '';
    context.hidden = !title || !$('#wb-lesson').hidden;
    const labels = await Promise.all(ids.map(id => OK.cap(id).then(c => c.statement, () => id)));
    if (seq !== revision) return;
    labels.forEach((text, i) => { selector.options[i].text = text; });
  });
  selector.addEventListener('change', () => showGrading(selector.value, true));
  // 将高度交给子页内容决定，移动端和键盘用户只需在工作台滚动。
  [lesson, assessment].forEach(frame => {
    let observer;
    frame.addEventListener('load', () => {
      if (observer) observer.disconnect();
      let body;
      try { body = frame.contentDocument?.body; } catch { return; }
      if (!body || !window.ResizeObserver) return;
      observer = new ResizeObserver(() => {
        if (body.offsetHeight) frame.style.height = Math.ceil(body.getBoundingClientRect().height) + 4 + 'px';
      });
      observer.observe(body);
    });
  });
  const p = new URLSearchParams(location.search);
  const initial = p.get('tool');
  show(modes.includes(initial) ? initial :
    ['id', 'q', 'grade', 'subject'].some(k => p.has(k)) || OK.isId(location.hash.slice(1)) ? 'grade' : 'lesson');
};

(function () {
  'use strict';
  const { $, $$, esc } = OK;
  const practice = $('#practice'), trail = $('#trail'), query = $('#q'), hits = $('#hits');
  const results = { correct: '这道题答对了', practice: '这道确认题还可以再练', startingPoint: '起点题需要再看看' };
  const reasons = {
    correct: '起点题答对了，这次无需补练前置。',
    practice: '以下能力点在各自的确认题中仍有困难，可以先练一练。',
    unconfirmed: '这次还没有发现需要补练的前置。请老师当面问一问这道题是怎么想的。',
    noQuestion: '这一步暂无可用的确认题，先停在这里，请老师当面了解作答思路。',
    missing: '这一步的能力档案暂时找不到，请老师当面了解作答思路。'
  };
  let rootId, walk, view, retry, searchRun = 0, timer;

  function capLink(step) {
    return '<a href="' + OK.atlasUrl(step.id) + '">' + esc(step.statement) + '</a>';
  }
  function showTrail(steps) {
    trail.innerHTML = steps.length ? '<ol class="cp-list">' + steps.map(step =>
      '<li>' + capLink(step) + '<div class="oka-small oka-muted">' + esc(results[step.result] || '正在作答') + '</div></li>'
    ).join('') + '</ol>' : '<p class="oka-muted">选择一个能力点开始练习。</p>';
  }
  function render(next) {
    view = next;
    const causes = next.candidates.length ? '<section><h3>可能的原因</h3><ul>' + next.candidates.map(c =>
      '<li>' + (c.id ? '可能需要再练：' + capLink(c) : esc(c.statement)) + '</li>').join('') + '</ul></section>' : '';
    if (next.type === 'question') {
      practice.innerHTML = causes + '<span class="oka-tag">第 ' + next.step + ' 步</span>' +
        (next.step > 1 ? '<p class="cp-hint">用这道题确认：' + esc(next.statement) + '</p>' : '') +
        '<h2 class="cp-stem" tabindex="-1">' + esc(next.stem) + '</h2><div class="cp-options">' +
        Object.entries(next.options).sort(([a], [b]) => a.localeCompare(b)).map(([letter, text]) =>
          '<button type="button" class="cp-option" data-option="' + esc(letter) + '"><b>' +
          esc(letter) + '</b><span>' + esc(text) + '</span></button>').join('') + '</div>';
      showTrail(next.trail.concat(next));
      return;
    }
    practice.innerHTML = '<h2 class="oka-panel__title" tabindex="-1">你的练习路线</h2><p>这是根据几道小题的推测。</p>' + causes + '<p>' + esc(reasons[next.reason]) + '</p>' +
      '<ol class="cp-list cp-steps">' + next.steps.map(step =>
        '<li><b>' + capLink(step) + '</b><p class="oka-small oka-muted">' + esc(results[step.result]) + '</p>' +
        (step.why ? '<p>' + esc(step.why) + '</p>' : '') +
        (step.probes.length ? '<h3 class="oka-sub">想一想</h3>' + OK.renderList(step.probes) : '<p>这一步的追问还在准备中。</p>') +
        '<p class="cp-hint"><b>卡住时</b>　' + esc(step.ifStuck) + '</p></li>').join('') +
      '</ol><button class="oka-btn" type="button" data-restart>从头再练</button>';
    showTrail(next.trail);
  }
  async function update(instance, action, focus) {
    practice.setAttribute('aria-busy', 'true');
    practice.innerHTML = OK.loading('正在读题…');
    try {
      const next = await action();
      if (walk !== instance) return;
      render(next);
      if (focus) practice.querySelector('h2').focus({ preventScroll: false });
    } catch (error) {
      if (walk !== instance) return;
      retry = () => update(instance, action, true);
      practice.innerHTML = '<p>这一步没有读取成功。请检查网络后再试。</p>' +
        '<button class="oka-btn" type="button" data-retry>重新读取</button>';
    } finally {
      if (walk === instance) practice.setAttribute('aria-busy', 'false');
    }
  }
  function start(id, focus) {
    rootId = id;
    const instance = AtlasCompanion.createWalk(async key => {
      const res = await fetch('/api/v1/capabilities/' + encodeURIComponent(key) + '.json', { credentials: 'omit' });
      if (res.status === 404) return null;
      if (!res.ok) throw new Error('无法读题');
      return res.json();
    });
    walk = instance;
    showTrail([]);
    $$('#examples [data-id]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.id === id)));
    return update(instance, () => instance.start({ id }), focus);
  }
  practice.addEventListener('click', function (event) {
    const button = event.target.closest('button');
    if (!button || practice.getAttribute('aria-busy') === 'true') return;
    if (button.hasAttribute('data-restart')) return start(rootId, true);
    if (button.hasAttribute('data-retry')) return retry();
    if (button.dataset.option) {
      const input = { id: view.id, option: button.dataset.option };
      const instance = walk;
      update(instance, () => instance.answer(input), true);
    }
  });
  query.addEventListener('input', () => {
    const key = ++searchRun, value = query.value.trim();
    clearTimeout(timer);
    hits.hidden = true;
    if (!value) return;
    timer = setTimeout(async () => {
      try {
        const data = await OK.search(value, null, 30);
        if (key !== searchRun) return;
        hits.innerHTML = data.hits.map(cap => '<li><button type="button" class="oka-pick__item" data-id="' +
          esc(cap.id) + '">' + esc(cap.statement) + '<span class="oka-pick__meta">' + OK.capMeta(cap) + '</span></button></li>'
        ).join('') || '<li>没有找到，可以换个关键词。</li>';
      } catch (error) {
        if (key !== searchRun) return;
        hits.innerHTML = '<li>搜索暂时不可用，可以用下方的例题开始。</li>';
      }
      hits.hidden = false;
    }, 160);
  });
  $('.cp-pick').addEventListener('click', event => {
    const choice = event.target.closest('button[data-id]');
    if (!choice) return;
    ++searchRun;
    hits.hidden = true;
    query.value = '';
    start(choice.dataset.id, true);
  });
  $('[data-copy-pre]').addEventListener('click', e => {
    const btn = e.currentTarget;
    OKA.copy(btn.parentElement.querySelector('pre').textContent).then(() => OK.toast('已复制代码'));
  });
  const id = new URLSearchParams(location.search).get('id') || location.hash.slice(1);
  start(OK.isId(id) ? id : $('#examples button').dataset.id, false);
}());

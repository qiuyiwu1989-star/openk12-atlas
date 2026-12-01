/* 共用的学伴诊断流程。浏览器使用 AtlasCompanion，小程序和 Node 使用 require。 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.AtlasCompanion = factory();
}(typeof self === 'undefined' ? this : self, function () {
  'use strict';
  const LIMIT = 6;
  const READY = ['AI 共创版·已交叉审定', 'AI 共创版·已按审定修订'];

  function questionFor(cap) {
    for (const set of [cap.diagnostics, cap.diagnostics2]) {
      if (!set || !READY.includes(set.status)) continue;
      const item = set.items.find(q => q.type === 'choice' && q.stem && q.options &&
        Object.prototype.hasOwnProperty.call(q.options, q.answer) && Object.keys(q.options).length > 1);
      if (item) return item;
    }
    return null;
  }

  function prerequisites(cap) {
    const weight = p => (p.strength === 'hard' ? 0 : 2) + (p.kind === 'convention' ? 4 : 0);
    return (cap.prerequisites || []).slice().sort((a, b) => weight(a) - weight(b));
  }

  function routeStep(node) {
    const cap = node.cap;
    const support = cap.companion && READY.includes(cap.companion.status) ? cap.companion : {};
    const prompt = (cap.assess && cap.assess.prompt || '').replace(/\{\{\s*name\s*\}\}\s*[，,]\s*(?=你)/g, '').replace(/\{\{\s*name\s*\}\}/g, '你');
    const prior = prerequisites(cap);
    const target = prior.find(p => p.id === node.prereq) || prior[0];
    return {
      id: cap.id, statement: cap.statement, result: node.result,
      why: node.why || '', probes: support.probes && support.probes.length ? support.probes : prompt ? [prompt] : [],
      ifStuck: support.ifStuck || (target ? '先一起看一看：' + target.statement : '把这一步的想法说给老师听，让老师帮你找一个更具体的例子。'),
    };
  }

  // load(id) 只读取单个公开能力点；缺失返回 null，网络错误应 reject 以便重试。
  function createWalk(load) {
    let history = [], current = null, busy = false;
    function finish(nodes, reason) {
      history = nodes;
      current = null;
      return { type: 'route', reason, steps: nodes.map(routeStep).reverse() };
    }
    async function advance(nodes, id) {
      const seen = new Set(nodes.map(n => n.cap.id));
      while (id) {
        if (seen.has(id)) return finish(nodes, 'cycle');
        if (nodes.length >= LIMIT) return finish(nodes, 'limit');
        const cap = await load(id);
        if (!cap || cap.id !== id) return finish(nodes, 'missing');
        seen.add(id);
        const item = questionFor(cap);
        if (item) {
          history = nodes;
          current = { cap, item };
          return { type: 'question', id, statement: cap.statement, step: nodes.length + 1,
            stem: item.stem, options: Object.assign({}, item.options),
            trail: nodes.map(n => ({ id: n.cap.id, statement: n.cap.statement, result: n.result, why: n.why || '' })) };
        }
        nodes.push({ cap, result: 'skipped' });
        const prior = prerequisites(cap);
        const next = prior.find(p => !seen.has(p.id));
        if (!next) return finish(nodes, prior.length ? 'cycle' : 'noQuestion');
        id = next.id;
      }
    }
    async function locked(action) {
      if (busy) throw new Error('请等待本次读题完成。');
      busy = true;
      try { return await action(); } finally { busy = false; }
    }
    return {
      start({ id }) {
        if (!/^ca_[A-Za-z0-9]+$/.test(id)) throw new Error('能力点编号无效。');
        return locked(() => advance([], id));
      },
      answer({ id, option }) {
        return locked(() => {
          if (!current || current.cap.id !== id || !Object.prototype.hasOwnProperty.call(current.item.options, option))
            throw new Error('请为当前题目选择一个有效选项。');
          const { cap, item } = current;
          if (option === item.answer) return finish(history.concat({ cap, result: 'correct' }), 'correct');
          const cue = (item.distractors || {})[option] || {};
          const nodes = history.concat({ cap, result: 'practice', why: cue.why, prereq: cue.prereq });
          return cue.prereq ? advance(nodes, cue.prereq) : finish(nodes, 'noMapping');
        });
      }
    };
  }
  return { createWalk };
}));

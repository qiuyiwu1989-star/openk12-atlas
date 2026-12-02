/* 共用的学伴诊断流程。浏览器使用 AtlasCompanion，小程序和 Node 使用 require。 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.AtlasCompanion = factory();
}(typeof self === 'undefined' ? this : self, function () {
  'use strict';
  const READY = ['AI 共创版·已交叉审定', 'AI 共创版·已按审定修订'];

  function questionFor(cap) {
    for (const set of [cap.diagnostics, cap.diagnostics2]) {
      if (!set || !READY.includes(set.status)) continue;
      const item = (set.items || []).find(q => q.type === 'choice' && q.stem && q.options &&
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
    return {
      id: cap.id, statement: cap.statement, result: node.result,
      why: node.why || '', probes: support.probes && support.probes.length ? support.probes : prompt ? [prompt] : [],
      ifStuck: support.ifStuck || '把这一步的想法说给老师听，让老师帮你找一个更具体的例子。',
    };
  }

  function hypotheses(cap, cue) {
    const direct = prerequisites(cap).filter(p => p.id !== cap.id);
    const marked = [cue.prereq, cue.prereqs].flat();
    const ordered = [...direct.filter(p => marked.includes(p.id)), ...direct];
    const candidates = [];
    for (const p of ordered) {
      if (candidates.some(c => c.id === p.id)) continue;
      candidates.push({ id: p.id, statement: p.statement, kind: 'prerequisite' });
      if (candidates.length === 2) break;
    }
    candidates.push({ kind: 'other', statement: '也可能是审题时看漏了条件，或表达时出了差错。' });
    return candidates;
  }

  function createWalk(load) {
    let current = null, busy = false;

    function finish(reason, state) {
      current = null;
      return { type: 'route', reason, candidates: state.candidates, trail: state.trail,
        steps: state.confirmed.map(routeStep) };
    }

    async function ask(id, state) {
      const cap = await load(id);
      if (!cap || cap.id !== id) return finish('missing', state);
      const item = questionFor(cap);
      if (!item) return finish('noQuestion', state);
      current = { cap, item, state };
      return { type: 'question', id, statement: cap.statement, step: state.trail.length + 1,
        stem: item.stem, options: Object.assign({}, item.options),
        trail: state.trail, candidates: state.candidates };
    }

    async function locked(action) {
      if (busy) throw new Error('请等待本次读题完成。');
      busy = true;
      try { return await action(); } finally { busy = false; }
    }
    return {
      start({ id }) {
        if (!/^ca_[A-Za-z0-9]+$/.test(id)) throw new Error('能力点编号无效。');
        return locked(() => ask(id, { candidates: [], confirmed: [], trail: [] }));
      },
      answer({ id, option }) {
        return locked(async () => {
          if (!current || current.cap.id !== id || !Object.hasOwn(current.item.options, option))
            throw new Error('请为当前题目选择一个有效选项。');
          const { cap, item, state } = current;
          const correct = option === item.answer;
          const initial = state.trail.length === 0;
          const cue = (item.distractors || {})[option] || {};
          const result = correct ? 'correct' : initial ? 'startingPoint' : 'practice';
          const entry = { id, statement: cap.statement, result };
          const next = {
            candidates: initial && !correct ? hypotheses(cap, cue) : state.candidates,
            trail: [...state.trail, entry],
            confirmed: !initial && !correct ? [...state.confirmed, {cap, result, why: cue.why}] : state.confirmed
          };
          if (initial && correct) return finish('correct', next);
          const candidate = next.candidates.find(c => c.id && !next.trail.some(p => p.id === c.id));
          if (candidate) return ask(candidate.id, next);
          return finish(next.confirmed.length ? 'practice' : 'unconfirmed', next);
        });
      }
    };
  }
  return { createWalk };
}));

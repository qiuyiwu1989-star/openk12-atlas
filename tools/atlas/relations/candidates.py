#!/usr/bin/env python3
"""candidates.py — 为义务段「没有任何关系」的能力点召回前置候选。

义务段 = grades.from <= 9 且未弃用。对每个孤立点 X：
  前置候选（candidates，最多 15 个）：同学科、未弃用、grades.from <= X 的 grades.from 的能力点，
      按 领域重合 + 说法关键词相近 + 课标原文相近 打分；
      跨学科只在「明显相关」时召回：学科对在白名单里、说法相近度很高，最多 3 个。
  后继候选（asPrereqOf，最多 5 个，供判断「X 应作为别人的前置」）：同学科、grades.from >= X 的能力点。
两类都排除：自己、弃用条目、同一句课标拆出来的碎片（atlas/process 的 provenance.srcText 相同；
没有过程记录时用 standard.text）。

输出 atlas/proposals/candidates-isolated.jsonl，每行一个孤立点。只读数据，不改任何已有文件。
用法：python3 tools/atlas/relations/candidates.py [--top 15] [--succ 5]
"""
import argparse
import collections
import glob
import json
import math
import os
import re

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
A = os.path.join(ROOT, 'atlas')

# 领域里这些是通用标签（学科内容、核心素养名），重合只给很小的分
GENERIC_DOMAINS = {'学科内容'}
# 高中学科名和义务段不同的，召回时把义务段的同族学科一起算（高中点可以以初中点为前置）
FAMILY = {'思想政治': ('思想政治', '道德与法治'), '信息技术': ('信息技术', '信息科技'),
          '音乐': ('音乐', '艺术'), '美术': ('美术', '艺术'), '通用技术': ('通用技术', '劳动', '信息科技')}
# 跨学科白名单：只在这些学科之间考虑，而且要求说法高度相近
CROSS_PAIRS = {
    '科学': {'物理', '化学', '生物学', '地理', '数学', '劳动', '信息科技'},
    '物理': {'科学', '数学'}, '化学': {'科学'}, '生物学': {'科学', '体育与健康'},
    '地理': {'科学', '历史'}, '数学': {'科学', '物理', '信息科技'},
    '历史': {'语文', '道德与法治', '地理'}, '语文': {'历史', '道德与法治', '英语'},
    '道德与法治': {'历史', '语文'}, '体育与健康': {'生物学', '科学'},
    '艺术': {'语文', '音乐', '美术'}, '英语': {'语文'},
    '劳动': {'科学', '信息科技', '体育与健康'}, '信息科技': {'数学', '劳动', '科学'},
}
CROSS_MIN = 0.45
STOP = set('能的了和与及或在对是把被等一个说出知道理解认识简单基本初步')


def rows(path):
    with open(path, encoding='utf-8') as fh:
        return [json.loads(l) for l in fh if l.strip()]


def grams(text):
    t = re.sub(r'[\s，。、；：！？“”‘’（）()《》〈〉,.;:!?\-—…·]', '|', text or '')
    out = []
    for seg in t.split('|'):
        seg = ''.join(ch for ch in seg if ch not in STOP) if len(seg) > 2 else seg
        out += [seg[i:i + 2] for i in range(len(seg) - 1)]
    return out


def tfidf(docs):
    df = collections.Counter()
    for g in docs.values():
        df.update(set(g))
    n = len(docs) or 1
    vec = {}
    for k, g in docs.items():
        tf = collections.Counter(g)
        v = {w: c * math.log(1 + n / df[w]) for w, c in tf.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        vec[k] = {w: x / norm for w, x in v.items()}
    return vec


def cos(a, b):
    if len(a) > len(b):
        a, b = b, a
    return sum(x * b.get(w, 0.0) for w, x in a.items())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--top', type=int, default=15)
    ap.add_argument('--succ', type=int, default=5)
    ap.add_argument('--out', default=os.path.join(A, 'proposals', 'candidates-isolated.jsonl'))
    ap.add_argument('--scope', choices=('isolated', 'noprereq'), default='isolated',
                    help='isolated=没有任何前置关系的点；noprereq=还没有前置（没有入边）的点')
    ap.add_argument('--stage', choices=('compulsory', 'all'), default='compulsory', help='compulsory=只看义务段；all=含高中')
    args = ap.parse_args()

    caps = {c['id']: c for f in sorted(glob.glob(os.path.join(A, 'capabilities', '*.jsonl'))) for c in rows(f)}
    src = {}
    for f in glob.glob(os.path.join(A, 'process', '*.jsonl')):
        for p in rows(f):
            src[p['id']] = (p.get('provenance') or {}).get('srcText')
    for i, c in caps.items():
        if not src.get(i):
            src[i] = (c.get('standard') or {}).get('text') or None

    deg, indeg = collections.Counter(), collections.Counter()
    for r in rows(os.path.join(A, 'relations.jsonl')):
        deg[r['from']] += 1
        deg[r['to']] += 1
        indeg[r['to']] += 1

    live = {i: c for i, c in caps.items() if not c['status']['deprecated']}
    v_stmt = tfidf({i: grams(c['statement']) for i, c in live.items()})
    v_std = tfidf({i: grams((c.get('standard') or {}).get('text')) for i, c in live.items()})
    by_subj = collections.defaultdict(list)
    for i, c in live.items():
        by_subj[c['subject']].append(i)

    def gfrom(i):
        return live[i]['grades']['from']

    def score(x, y):
        cx, cy = live[x], live[y]
        s1 = cos(v_stmt[x], v_stmt[y])
        s2 = cos(v_std[x], v_std[y]) if src.get(x) != src.get(y) else 0.0
        dx, dy = set(cx.get('domain') or []), set(cy.get('domain') or [])
        spec = (dx & dy) - GENERIC_DOMAINS
        sd = 0.25 * min(len(spec), 2) + (0.03 if (dx & dy & GENERIC_DOMAINS) else 0.0)
        gap = abs(gfrom(x) - gfrom(y))
        sg = 0.06 if gap <= 2 else (0.02 if gap <= 4 else 0.0)
        why = []
        if spec:
            why.append('领域:' + '/'.join(sorted(spec)))
        if s1 >= 0.15:
            why.append('关键词%.2f' % s1)
        if s2 >= 0.15:
            why.append('课标原文%.2f' % s2)
        return 0.55 * s1 + 0.25 * s2 + sd + sg, s1, why

    def same_sentence(x, y):
        return bool(src.get(x)) and src.get(x) == src.get(y)

    need = indeg if args.scope == 'noprereq' else deg
    top_grade = 99 if args.stage == 'all' else 9
    iso = sorted(i for i, c in live.items() if (c['grades']['from'] or 99) <= top_grade and need[i] == 0)
    out = []
    for x in iso:
        cx = live[x]
        pre, succ = [], []
        for y in [z for sj in FAMILY.get(cx['subject'], (cx['subject'],)) for z in by_subj[sj]]:
            if y == x or same_sentence(x, y):
                continue
            sc, s1, why = score(x, y)
            if sc < 0.05:
                continue
            if gfrom(y) <= gfrom(x):
                pre.append((sc, y, why))
            if gfrom(y) >= gfrom(x):
                succ.append((sc, y, why))
        pre.sort(key=lambda t: -t[0])
        succ.sort(key=lambda t: -t[0])
        cross = []
        for subj in CROSS_PAIRS.get(cx['subject'], ()):
            for y in by_subj.get(subj, ()):
                if gfrom(y) > gfrom(x) or same_sentence(x, y):
                    continue
                s1 = cos(v_stmt[x], v_stmt[y])
                if s1 >= CROSS_MIN:
                    cross.append((s1, y, ['跨学科%s 关键词%.2f' % (subj, s1)]))
        cross.sort(key=lambda t: -t[0])
        cross = cross[:3]
        k = args.top - len(cross)
        cand = [dict(id=y, score=round(sc, 3), why=w, cross=False) for sc, y, w in pre[:k]]
        cand += [dict(id=y, score=round(sc, 3), why=w, cross=True) for sc, y, w in cross]
        out.append(dict(id=x, subject=cx['subject'], grades=cx['grades'], statement=cx['statement'],
                        candidates=cand,
                        asPrereqOf=[dict(id=y, score=round(sc, 3), why=w) for sc, y, w in succ[:args.succ]]))

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as fh:
        for r in out:
            fh.write(json.dumps(r, ensure_ascii=False) + '\n')
    per = collections.Counter(r['subject'] for r in out)
    empty = sum(1 for r in out if not r['candidates'])
    print('孤立义务段能力点 %d 条，写入 %s' % (len(out), os.path.relpath(args.out, ROOT)))
    print('无前置候选 %d 条；跨学科候选 %d 个' % (empty, sum(c['cross'] for r in out for c in r['candidates'])))
    print('  ' + '，'.join('%s %d' % kv for kv in per.most_common()))


if __name__ == '__main__':
    main()

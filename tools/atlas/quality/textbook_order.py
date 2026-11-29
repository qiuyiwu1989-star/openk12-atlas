#!/usr/bin/env python3
"""textbook_order.py — 用教材顺序印证「学之前要先会」：不靠模型，只看教材先教哪个。

每个能力点取它在教材里**第一次作为正课内容出现**的位置（年级 → 上下册 → 册内顺序）。
对每条前置 A → B（学 B 之前要先会 A）：
  印证    A 在教材里比 B 先教
  同单元  A、B 在同一单元 / 同一课里一起教（不矛盾，但也不算印证）
  倒序    教材先教 B、后教 A —— 疑点，要人看
  无法判断  A 或 B 没有教材位置，或不在同一套教材里（不同套教材的顺序不可比）

位置来源：
  1) 能力档案里的 textbook 字段（逐张核对过目录页的册：人教数学、物理，统编语文，浙教科学），按单元算；
  2) atlas/mappings/lesson-capabilities.jsonl（智慧教育平台全学科课时，MiMo 标注），按课算。
     默认只用审定过的；加 --with-drafts 把待审草稿也算上（只用来预览，不发布）。
复习、整理、活动类的单元和课不算「第一次教」。

用法：python3 tools/atlas/quality/textbook_order.py [--with-drafts] [--write]
  --write 写 atlas/quality/textbook-order.jsonl（一条前置一行）和 textbook-order-summary.json
"""
import argparse
import collections
import glob
import json
import os
import re

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
A = os.path.join(ROOT, 'atlas')
READY = ('AI 共创版·已交叉审定', 'AI 共创版·已按审定修订')
TERM = {'上册': 0, '全一册': 0, '下册': 1}
REVIEW_UNIT = re.compile(r'复习|整理|总复习|回顾|期末|期中')


def rows(p):
    return [json.loads(l) for l in open(p, encoding='utf-8') if l.strip()] if os.path.exists(p) else []


def hs_rank(term):
    """高中按册名排：必修 → 选择性必修 → 选修，再按第几册 / 数字。"""
    t = term or ''
    big = 2 if t.startswith('选修') else 1 if t.startswith('选择性必修') else 0
    m = re.search(r'第([一二三四五六七八九])册|(\d+)', t)
    n = 0
    if m:
        n = '一二三四五六七八九'.index(m.group(1)) + 1 if m.group(1) else int(m.group(2))
    return big * 10 + n


def positions(with_drafts):
    pos = collections.defaultdict(list)  # 能力点 → [(位置元组, 来源, 说明)]
    # 1) 核对过目录页的教材：册内按单元顺序
    order = {}
    for f in glob.glob(os.path.join(A, 'textbooks', '*.json')):
        if os.path.basename(f).startswith('toc-'):
            continue
        d = json.load(open(f, encoding='utf-8'))
        for v in d.get('volumes', []):
            for i, u in enumerate(v.get('units', [])):
                order[u['id']] = (v.get('grade'), TERM.get(v.get('term'), 0), i, u.get('title', ''), v.get('title', ''), d.get('series'))
    for f in glob.glob(os.path.join(A, 'capabilities', '*.jsonl')):
        for c in rows(f):
            for t in c.get('textbook') or []:
                o = order.get(t.get('chapter'))
                if not o or o[0] is None or REVIEW_UNIT.search(o[3]) or t.get('confidence') == 'low':
                    continue
                key = (0 if o[0] <= 9 else 1, o[0], o[1])
                pos[c['id']].append((key, 'toc:' + str(o[5]), o[2], '%s · %s' % (t.get('book') or o[4], o[3])))
    # 2) 全学科课时标注
    lessons = {L['id']: L for L in rows(os.path.join(A, 'textbooks', 'lessons.jsonl'))}
    for r in rows(os.path.join(A, 'mappings', 'lesson-capabilities.jsonl')):
        if r.get('kind') != 'teach' or not (r.get('status') in READY or with_drafts):
            continue
        L = lessons.get(r['lesson'])
        if not L:
            continue
        if L['stage'] == '高中':
            key = (1, 10, hs_rank(L['term']))
        else:
            key = (0, L['grade'] or 0, TERM.get(L['term'], 0))
        fine = int(r['lesson'].rsplit('-', 1)[1])
        for x in r['caps']:
            if x.get('fit') == 'main':
                pos[x['id']].append((key, 'lesson:%s|%s' % (L['publisher'], L['platformSubject']), fine, '%s · %s' % (L['volume'], L['title'])))
    return pos


def first(ps):
    return min(ps, key=lambda p: (p[0], p[2])) if ps else None


def by_series(ps):
    """同一套教材里第一次出现的位置。不同套教材的顺序不可比（如浙教科学把分科内容重排到 7–9 各年级）。"""
    out = {}
    for p in ps or []:
        if p[1] not in out or (p[0], p[2]) < (out[p[1]][0], out[p[1]][2]):
            out[p[1]] = p
    return out


def pair(pa, pb):
    """取两点共同出现的那套教材（核对过目录页的优先）；没有共同的就不可比。"""
    sa, sb = by_series(pa), by_series(pb)
    common = sorted(set(sa) & set(sb), key=lambda k: (not k.startswith('toc:'), k))
    return (sa[common[0]], sb[common[0]]) if common else (None, None)


def judge(a, b):
    if not a or not b:
        return '无法判断'
    if a[0] != b[0]:
        return '印证' if a[0] < b[0] else '倒序'
    if a[2] == b[2]:
        return '同单元'
    return '印证' if a[2] < b[2] else '倒序'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--with-drafts', action='store_true')
    ap.add_argument('--write', action='store_true')
    args = ap.parse_args()
    pos = positions(args.with_drafts)
    out, stat, by_subj = [], collections.Counter(), collections.defaultdict(collections.Counter)
    caps = {c['id']: c for f in glob.glob(os.path.join(A, 'capabilities', '*.jsonl')) for c in rows(f)}
    for r in rows(os.path.join(A, 'relations.jsonl')):
        fa, fb = pair(pos.get(r['from']), pos.get(r['to']))
        v = judge(fa, fb)
        stat[v] += 1
        by_subj[caps[r['to']]['subject'] if r['to'] in caps else '?'][v] += 1
        if v != '无法判断':
            out.append({'from': r['from'], 'to': r['to'], 'verdict': v, 'strength': r['strength'],
                        'fromAt': fa[3], 'toAt': fb[3]})
    n = sum(stat.values())
    print('前置共 %d 条；有教材位置可比 %d 条' % (n, n - stat['无法判断']))
    for k in ('印证', '同单元', '倒序', '无法判断'):
        print('  %s %d' % (k, stat[k]))
    for s, c in sorted(by_subj.items(), key=lambda x: -(sum(x[1].values()) - x[1]['无法判断'])):
        m = sum(c.values()) - c['无法判断']
        if m:
            print('  %-8s 可比 %4d：印证 %d，同单元 %d，倒序 %d' % (s, m, c['印证'], c['同单元'], c['倒序']))
    if args.write:
        with open(os.path.join(A, 'quality', 'textbook-order.jsonl'), 'w', encoding='utf-8') as fh:
            for x in out:
                fh.write(json.dumps(x, ensure_ascii=False) + '\n')
        json.dump({'relations': n, 'counts': dict(stat), 'withDrafts': args.with_drafts,
                   'bySubject': {s: dict(c) for s, c in by_subj.items()}},
                  open(os.path.join(A, 'quality', 'textbook-order-summary.json'), 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=1)
        print('已写 atlas/quality/textbook-order.jsonl（%d 条）' % len(out))


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""check_proposals.py — 检查关系建议文件（默认 atlas/proposals/relations-isolated.jsonl），并统计覆盖。

六道检查，任何一道不过就退出码 1：
1 两端都存在且未弃用
2 不自指
3 不和现有关系重复（同向重复、反向重复都算），建议内部也不重复
4 不成环：与 atlas/relations.jsonl 合并后做环检测
5 hard 只出现在数学、物理学科内部
6 不连同一句课标的碎片：atlas/process 的 provenance.srcText 相同即同一句（空原文不算）
另查格式：strength/kind 合法、reason 与 signal 非空、status 为「AI 草稿·待审」、proposedBy 存在。

统计：义务段（grades.from <= 9、未弃用）没有任何关系的能力点占比，现状 vs 假设建议全部采纳，分学科列出。
用法：python3 tools/atlas/relations/check_proposals.py [建议文件]
"""
import collections
import glob
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
A = os.path.join(ROOT, 'atlas')
HARD_OK = ('数学', '物理')
KINDS = {'component', 'semantic', 'instrument', 'convention'}


def rows(path):
    with open(path, encoding='utf-8') as fh:
        return [json.loads(l) for l in fh if l.strip()]


def find_cycle(edges):
    """返回一个环（节点列表）或 None。迭代式三色 DFS。"""
    g = collections.defaultdict(list)
    for a, b in edges:
        g[a].append(b)
    color = {}
    for s in list(g):
        if color.get(s):
            continue
        stack, path = [(s, iter(g[s]))], [s]
        color[s] = 1
        while stack:
            node, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                stack.pop()
                path.pop()
                color[node] = 2
            elif color.get(nxt) == 1:
                return path[path.index(nxt):] + [nxt]
            elif not color.get(nxt):
                color[nxt] = 1
                stack.append((nxt, iter(g[nxt])))
                path.append(nxt)
    return None


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(A, 'proposals', 'relations-isolated.jsonl')
    caps = {c['id']: c for f in sorted(glob.glob(os.path.join(A, 'capabilities', '*.jsonl'))) for c in rows(f)}
    src = {}
    for f in glob.glob(os.path.join(A, 'process', '*.jsonl')):
        for p in rows(f):
            src[p['id']] = (p.get('provenance') or {}).get('srcText')
    rels = rows(os.path.join(A, 'relations.jsonl'))
    props = rows(path)
    fail = []

    def report(no, name, bad, show):
        if bad:
            fail.append('%s %d 条，例如 %s' % (name, len(bad), show(bad[0])))
        print('%d %-10s %s' % (no, name, '通过' if not bad else '不通过（%d）' % len(bad)))

    pair = lambda r: '%s → %s' % (r['from'], r['to'])

    fmt = [r for r in props if r.get('strength') not in ('hard', 'soft') or r.get('kind') not in KINDS
           or not (r.get('reason') or '').strip() or not (r.get('signal') or '').strip()
           or '无可观测' in r.get('signal', '') or r.get('status') != 'AI 草稿·待审' or not r.get('proposedBy')]
    report(0, '格式', fmt, pair)

    ends = [r for r in props if r['from'] not in caps or r['to'] not in caps
            or caps[r['from']]['status']['deprecated'] or caps[r['to']]['status']['deprecated']]
    report(1, '两端存在', ends, pair)
    ok = [r for r in props if r not in ends]

    report(2, '不自指', [r for r in props if r['from'] == r['to']], pair)

    old = {(r['from'], r['to']) for r in rels}
    cnt = collections.Counter((r['from'], r['to']) for r in props)
    dup = [r for r in props if (r['from'], r['to']) in old or (r['to'], r['from']) in old
           or cnt[(r['from'], r['to'])] > 1 or (r['to'], r['from']) in cnt]
    report(3, '不重复', dup, pair)

    cyc = find_cycle([(r['from'], r['to']) for r in rels] + [(r['from'], r['to']) for r in props])
    report(4, '不成环', [cyc] if cyc else [], lambda c: ' → '.join(c))

    hard = [r for r in ok if r['strength'] == 'hard' and not (
        caps[r['from']]['subject'] == caps[r['to']]['subject'] and caps[r['to']]['subject'] in HARD_OK)]
    report(5, 'hard 越界', hard, pair)

    same = [r for r in ok if src.get(r['from']) and src.get(r['from']) == src.get(r['to'])]
    report(6, '同句碎片', same, pair)

    # ---- 统计 ----
    def iso_by_subject(edges):
        deg = collections.Counter()
        for a, b in edges:
            deg[a] += 1
            deg[b] += 1
        st = collections.defaultdict(lambda: [0, 0])
        for c in caps.values():
            if c['grades']['from'] <= 9 and not c['status']['deprecated']:
                st[c['subject']][0] += 1
                st[c['subject']][1] += deg[c['id']] == 0
        return st

    old_e = [(r['from'], r['to']) for r in rels]
    before = iso_by_subject(old_e)
    after = iso_by_subject(old_e + [(r['from'], r['to']) for r in ok])
    sc = collections.Counter(r['strength'] for r in props)
    print('\n建议 %d 条：soft %d，hard %d；跨学科 %d' % (len(props), sc['soft'], sc['hard'],
                                                sum(bool(r.get('crossSubject')) for r in props)))
    print('义务段没有关系的能力点（假设建议全部采纳）')
    print('  %-8s %6s %14s %14s' % ('学科', '总数', '现在', '采纳后'))
    tb = ta = tn = 0
    for s in sorted(before, key=lambda s: -before[s][1]):
        n, b = before[s]
        a = after[s][1]
        tn, tb, ta = tn + n, tb + b, ta + a
        print('  %-8s %6d %6d %5.1f%% %6d %5.1f%%' % (s, n, b, 100.0 * b / n, a, 100.0 * a / n))
    print('  %-8s %6d %6d %5.1f%% %6d %5.1f%%' % ('合计', tn, tb, 100.0 * tb / tn, ta, 100.0 * ta / tn))

    if fail:
        print('\n✗ 不通过：\n  ' + '\n  '.join(fail))
        sys.exit(1)
    print('\n✓ 检查全部通过')


if __name__ == '__main__':
    main()

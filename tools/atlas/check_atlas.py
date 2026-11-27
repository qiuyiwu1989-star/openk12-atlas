#!/usr/bin/env python3
"""check_atlas.py — 2.0 能力档案的五道检查。任何一道不过就退出码 1，不发布。

1 编号：不重复，编号台账里的每个编号都在（发布过的编号永不删除、永不复用）
2 必填：每条都有说法、学科、年级、课标出处
3 关系：两端都存在，不自指，不重复
4 规则：「必须先会」只出现在数学、物理学科内部
5 不缩水：在用能力点数不少于上一次发布（atlas/released.json，没有就跳过）
"""
import collections
import glob
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
A = os.path.join(ROOT, 'atlas')
fail = []


def rows(path):
    with open(path, encoding='utf-8') as fh:
        return [json.loads(l) for l in fh if l.strip()]


caps = [r for f in sorted(glob.glob(os.path.join(A, 'capabilities', '*.jsonl'))) for r in rows(f)]
by_id = {}
for c in caps:
    if c['id'] in by_id:
        fail.append('编号重复：' + c['id'])
    by_id[c['id']] = c
ledger = {json.loads(l)['id'] for l in open(os.path.join(ROOT, 'ledger/ids.jsonl'), encoding='utf-8') if l.strip()}
lost = ledger - set(by_id)
if lost:
    fail.append('台账里有 %d 个编号丢了，例如 %s' % (len(lost), sorted(lost)[0]))
print('1 编号      %d 条，台账 %d 个，%s' % (len(caps), len(ledger), '通过' if not lost else '不通过'))

bad = [c['id'] for c in caps if not (c.get('statement') and c.get('subject') and (c.get('grades') or {}).get('from')
                                     and (c.get('standard') or {}).get('doc'))]
no_src = sum(1 for c in caps if not (c['standard'].get('page') or c['standard'].get('text')))
if bad:
    fail.append('%d 条缺必填项，例如 %s' % (len(bad), bad[0]))
print('2 必填      缺项 %d 条；没有课标页码和原文的 %d 条（只提示）' % (len(bad), no_src))

rels = rows(os.path.join(A, 'relations.jsonl'))
_rp = os.path.join(A, 'related.jsonl')
_rel = rows(_rp) if os.path.exists(_rp) else []
_rbad = [r for r in _rel if r['a'] not in by_id or r['b'] not in by_id or r['a'] == r['b']]
if _rbad:
    fail.append('同主题相关里有 %d 条两端不存在或自指' % len(_rbad))
dang = [r for r in rels if r['from'] not in by_id or r['to'] not in by_id]
selfl = [r for r in rels if r['from'] == r['to']]
dup = [k for k, v in collections.Counter((r['from'], r['to']) for r in rels).items() if v > 1]

# 成环检测：前置关系必须是有向无环图（A 要先会 B、B 又要先会 A 就无从开始）
graph = collections.defaultdict(list)
for r in rels:
    if r['from'] in by_id and r['to'] in by_id:
        graph[r['from']].append(r['to'])
WHITE, GREY, BLACK = 0, 1, 2
color = collections.defaultdict(int)
cycle = []
for start in list(graph):
    if color[start] != WHITE or cycle:
        continue
    stack = [(start, iter(graph[start]))]
    color[start] = GREY
    path = [start]
    while stack and not cycle:
        node, it = stack[-1]
        nxt = next(it, None)
        if nxt is None:
            color[node] = BLACK
            stack.pop()
            path.pop()
        elif color[nxt] == GREY:
            cycle = path[path.index(nxt):] + [nxt]
        elif color[nxt] == WHITE:
            color[nxt] = GREY
            stack.append((nxt, iter(graph[nxt])))
            path.append(nxt)
for name, xs in (('悬空', dang), ('自指', selfl), ('重复', dup), ('成环', cycle)):
    if xs:
        fail.append('关系%s %d 条%s' % (name, len(xs), '：' + ' → '.join(cycle) if name == '成环' else ''))
print('3 关系      %d 条，悬空 %d，自指 %d，重复 %d，成环 %s' % (len(rels), len(dang), len(selfl), len(dup), '有' if cycle else '无'))

hard_bad = [r for r in rels if r['strength'] == 'hard' and not (
    by_id[r['to']]['subject'] in ('数学', '物理') and by_id[r['from']]['subject'] == by_id[r['to']]['subject'])]
if hard_bad:
    fail.append('数学物理以外出现「必须先会」%d 条' % len(hard_bad))
print('4 规则      必须先会 %d 条，越界 %d' % (sum(r['strength'] == 'hard' for r in rels), len(hard_bad)))

live = sum(1 for c in caps if not c['status']['deprecated'])
rel_path = os.path.join(A, 'released.json')
if os.path.exists(rel_path):
    prev = json.load(open(rel_path, encoding='utf-8'))['live']
    if live < prev:
        fail.append('在用能力点从 %d 缩到 %d' % (prev, live))
    print('5 不缩水    在用 %d，上次发布 %d' % (live, prev))
else:
    print('5 不缩水    在用 %d（还没有发布记录，跳过）' % live)

if fail:
    print('\n✗ 不通过：\n  ' + '\n  '.join(fail))
    sys.exit(1)
print('\n✓ 五道检查全部通过')

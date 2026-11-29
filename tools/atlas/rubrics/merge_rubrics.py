#!/usr/bin/env python3
"""merge_rubrics.py — 把审定过的三级量规（atlas/rubrics/*.jsonl）并入能力档案的 assess 字段，网页和接口从这里读。

只并「AI 共创版·已交叉审定 / 已按审定修订」的；待审、草稿不并（已并进去的也不动）。
用法：python3 tools/atlas/rubrics/merge_rubrics.py
"""
import glob
import json
import os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
A = os.path.join(ROOT, 'atlas')
READY = ('AI 共创版·已交叉审定', 'AI 共创版·已按审定修订')


def rows(p):
    return [json.loads(l) for l in open(p, encoding='utf-8') if l.strip()]


rub = {r['id']: r for f in glob.glob(os.path.join(A, 'rubrics', '*.jsonl')) for r in rows(f) if r.get('status') in READY}
n = changed = 0
for f in sorted(glob.glob(os.path.join(A, 'capabilities', '*.jsonl'))):
    cs, dirty = rows(f), False
    for c in cs:
        r = rub.get(c['id'])
        if not r:
            continue
        n += 1
        a = c.setdefault('assess', {})
        new = {'levels': r['levels'], 'pitfalls': r['pitfalls'], 'levelsStatus': r['status']}
        if any(a.get(k) != v for k, v in new.items()):
            a.update(new)
            dirty = True
            changed += 1
    if dirty:
        with open(f, 'w', encoding='utf-8') as fh:
            for c in cs:
                fh.write(json.dumps(c, ensure_ascii=False) + '\n')
print('审定量规 %d 条，这次并入或更新 %d 条' % (n, changed))

#!/usr/bin/env python3
"""把换家审过的量规提案换上：量规、能力点里的同一份副本、样例作答三处一起改。

用法：apply_rubric_proposals.py 提案.jsonl 审定.json [--write]
审定.json：{"能力点编号": "ok" | "fixed"}；没有写进审定的提案一律不动。
ok 记「已交叉审定」，fixed（按审定意见改过）记「已按审定修订」。
"""
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
os.chdir(ROOT)
STATUS = {'ok': 'AI 共创版·已交叉审定', 'fixed': 'AI 共创版·已按审定修订'}
LABEL = ['正在形成', '基本达到', '熟练运用']


def main():
    args = [a for a in sys.argv[1:] if a != '--write']
    P = {x['id']: x for x in map(json.loads, open(args[0], encoding='utf-8'))}
    V = json.load(open(args[1], encoding='utf-8'))
    assert set(V) <= set(P) and set(V.values()) <= set(STATUS), '审定里有提案没有的编号，或结论写法不对'
    left = {k: set(V) for k in ('量规', '能力点', '样例')}

    def rubric(i):
        return [{'level': n + 1, 'label': LABEL[n], 'text': t} for n, t in enumerate(P[i]['levels'])]

    def walk(files, kind, change):
        for f in files:
            out, hit = [], False
            for line in open(f, encoding='utf-8'):
                x = json.loads(line) if line.strip() else {}
                if x.get('id') in V:
                    change(x)
                    left[kind].discard(x['id'])
                    line, hit = json.dumps(x, ensure_ascii=False) + '\n', True
                out.append(line)
            if hit and '--write' in sys.argv:
                open(f, 'w', encoding='utf-8').writelines(out)

    def on_rubric(x):
        x.update(levels=rubric(x['id']), pitfalls=P[x['id']]['pitfalls'], status=STATUS[V[x['id']]])

    def on_cap(x):
        x['assess'].update(levels=rubric(x['id']), pitfalls=P[x['id']]['pitfalls'], levelsStatus=STATUS[V[x['id']]])
        for k in ('evidence', 'prompt'):
            if k in P[x['id']]:
                x['assess'][k] = P[x['id']][k]

    def on_sample(x):
        p = P[x['id']]
        x.update(task=p['task'], answers=p['answers'], status=STATUS[V[x['id']]], draftedBy=p['draftedBy'], reviewedBy='codex')

    walk(glob.glob('atlas/rubrics/*.jsonl'), '量规', on_rubric)
    walk(glob.glob('atlas/capabilities/*.jsonl'), '能力点', on_cap)
    walk(['atlas/samples/anchors.jsonl'], '样例', on_sample)
    print('已写' if '--write' in sys.argv else '空跑', len(V), '条；没找到：', {k: sorted(v) for k, v in left.items() if v})


main()

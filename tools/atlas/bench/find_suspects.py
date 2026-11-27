#!/usr/bin/env python3
"""用模型的“自信错答”反查图谱，写 bench/v1/suspect-items.jsonl 供质量复核。

    python3 tools/atlas/bench/find_suspects.py [--conf 80]

思路：模型很有把握、却和图谱答案不一致的题，可能是图谱本身错了（学段标错、素养标错、
原文挂错能力点、hard 关系不成立），也可能是题出得不唯一。这里只负责把它们挑出来排好序，
不判断谁对，也不改图谱。

入选条件（任一）：
  - 任一模型答错且把握 ≥ --conf；
  - 两个模型都答错、选了同一个错误选项、把握都 ≥ 60。
优先级：
  high   两个模型选了同一个错误选项，且把握都 ≥ --conf
  medium 两个模型都错（同一错误选项、把握都 ≥ 60，或各自错但至少一个 ≥ --conf）
  low    只有一个模型自信答错
前置判断题（prereq）的标准答案本身是 MiMo 生成的 hard 关系，单独标 `group: prereq-mimo-gold`。
"""
import argparse
import glob
import json
import os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
BENCH = os.path.join(ROOT, 'bench', 'v1')

CHECK = {
    'stage': '复核该能力点的 grades 与 standard.stage 是否和课标原文所在学段一致；或说法是否在多个学段都出现',
    'source': '复核 standard.doc / stage 是否正确，或这段原文是否挂错了能力点',
    'literacy': '复核 standard.literacy 是否标错，或该能力点其实对应多项素养',
    'prereq': '复核 relations.jsonl 中这条 hard 关系是否成立（或对照组是否其实相关）；答案由 MiMo 生成',
}


def load(path):
    with open(path, encoding='utf-8') as fh:
        return [json.loads(l) for l in fh if l.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--conf', type=int, default=80)
    args = ap.parse_args()
    items = {it['id']: it for it in load(os.path.join(BENCH, 'items.jsonl'))}
    res = {}
    for path in sorted(glob.glob(os.path.join(BENCH, 'results', '*.jsonl'))):
        rows = load(path)
        if not rows:
            continue
        model = rows[0]['model']
        res[model] = {}
        for r in rows:
            if r.get('pred') or r['id'] not in res[model]:
                res[model][r['id']] = r
    models = sorted(res)
    out = []
    for iid, it in items.items():
        ans = {m: res[m].get(iid) for m in models if res[m].get(iid) and res[m][iid].get('pred')}
        wrong = {m: r for m, r in ans.items() if r['pred'] != it['answer']}
        if not wrong:
            continue
        conf = {m: (r.get('confidence') or 0) for m, r in wrong.items()}
        preds = {r['pred'] for r in wrong.values()}
        all_wrong = len(wrong) == len(models) and len(models) > 1
        same = all_wrong and len(preds) == 1
        confident = [m for m in wrong if conf[m] >= args.conf]
        if not (confident or (same and min(conf.values()) >= 60)):
            continue
        if same and min(conf.values()) >= args.conf:
            pri = 'high'
        elif all_wrong:
            pri = 'medium'
        else:
            pri = 'low'
        out.append({
            'id': iid, 'priority': pri,
            'group': 'prereq-mimo-gold' if it['type'] == 'prereq' else 'main',
            'type': it['type'], 'type_zh': it['type_zh'], 'subtype': it.get('subtype'),
            'subject': it['subject'], 'band': it.get('band'),
            'capability_ids': it['capability_ids'],
            'question': it['question'], 'options': it['options'],
            'atlas_answer': it['answer'], 'atlas_answer_text': it['options'][it['answer']],
            'models': {m: {'pred': r['pred'], 'pred_text': it['options'].get(r['pred']),
                           'confidence': r.get('confidence'), 'reason': r.get('reason')}
                       for m, r in ans.items()},
            'basis': it['basis'],
            'check': CHECK[it['type']],
        })
    order = {'high': 0, 'medium': 1, 'low': 2}
    out.sort(key=lambda s: (s['group'] != 'main', order[s['priority']],
                            -max((v['confidence'] or 0) for v in s['models'].values()), s['id']))
    path = os.path.join(BENCH, 'suspect-items.jsonl')
    with open(path, 'w', encoding='utf-8') as fh:
        for s in out:
            fh.write(json.dumps(s, ensure_ascii=False) + '\n')
    from collections import Counter
    print('可疑题', len(out), dict(Counter((s['group'], s['type'], s['priority']) for s in out)))


if __name__ == '__main__':
    main()

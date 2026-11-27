#!/usr/bin/env python3
"""adopt_reviewed.py — 按交叉审定结论，把关系建议并入 atlas/relations.jsonl 或 atlas/related.jsonl。

规则（审定提示词里「过强」的定义：必须先会→其实只算最好先会；最好先会→有关联但谈不上先后）：
  成立                    → 按原强度并入前置关系（hard 只保留在数学、物理学科内部）
  必须先会 + 过强          → 降为「最好先会」并入前置关系
  最好先会 + 过强          → 并入「同主题相关」
  不成立                  → 不采纳（留在建议文件里备查）
已存在的关系不重复并入。并入后请运行 check_atlas.py（会做成环检测）。

用法：python3 tools/atlas/quality/adopt_reviewed.py <建议文件> <审定结果文件> [--write]
"""
import glob
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
A = os.path.join(ROOT, 'atlas')


def rows(p):
    with open(p, encoding='utf-8') as fh:
        return [json.loads(l) for l in fh if l.strip()]


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    prop_path, rev_path, write = sys.argv[1], sys.argv[2], '--write' in sys.argv
    caps = {c['id']: c for f in glob.glob(os.path.join(A, 'capabilities', '*.jsonl')) for c in rows(f)}
    rels = rows(os.path.join(A, 'relations.jsonl'))
    relp = os.path.join(A, 'related.jsonl')
    related = rows(relp) if os.path.exists(relp) else []
    have = {(r['from'], r['to']) for r in rels} | {(r['to'], r['from']) for r in rels}
    have_rel = {frozenset((r['a'], r['b'])) for r in related}
    props = {(r['from'], r['to']): r for r in rows(prop_path)}
    stat = {'hard': 0, 'soft': 0, 'downgraded': 0, 'related': 0, 'dropped': 0, 'exists': 0}
    for v in rows(rev_path):
        k = tuple(v['qid'].split('>'))
        p = props.get(k)
        if not p or k[0] not in caps or k[1] not in caps:
            continue
        if k in have or frozenset(k) in have_rel:
            stat['exists'] += 1
            continue
        same = caps[k[0]]['subject'] == caps[k[1]]['subject']
        verdict, strength = v['verdict'], p['strength']
        if verdict == '成立' or (verdict == '过强' and strength == 'hard'):
            new = 'hard' if (verdict == '成立' and strength == 'hard' and same and caps[k[1]]['subject'] in ('数学', '物理')) else 'soft'
            rec = {'from': k[0], 'to': k[1], 'strength': new, 'kind': p.get('kind'), 'reason': p.get('reason'),
                   'signal': p.get('signal'), 'crossSubject': not same, 'inference': False,
                   'status': 'AI 共创版·已交叉审定', 'proposedBy': p.get('proposedBy'), 'reviewedBy': [v.get('model')]}
            if verdict == '过强':
                rec['downgraded'] = ['交叉审定：必须先会过强，降为最好先会']
                stat['downgraded'] += 1
            stat[new] += 1
            rels.append(rec)
            have.add(k)
        elif verdict == '过强':
            related.append({'a': k[0], 'b': k[1], 'reason': p.get('reason'), 'status': 'AI 共创版·同主题相关',
                            'note': '交叉审定认为两者有关联，但谈不上谁要先学', 'proposedBy': p.get('proposedBy'),
                            'reviewedBy': [v.get('model')]})
            have_rel.add(frozenset(k))
            stat['related'] += 1
        else:
            stat['dropped'] += 1
    print('%s：并入前置 必须先会 %d、最好先会 %d（其中由必须先会降级 %d）；同主题相关 %d；不采纳 %d；已存在 %d' % (
        '已写入' if write else '预览', stat['hard'], stat['soft'], stat['downgraded'], stat['related'], stat['dropped'], stat['exists']))
    if not write:
        return
    rels.sort(key=lambda r: (r['to'], r['from']))
    with open(os.path.join(A, 'relations.jsonl'), 'w', encoding='utf-8') as fh:
        for r in rels:
            fh.write(json.dumps(r, ensure_ascii=False) + '\n')
    with open(relp, 'w', encoding='utf-8') as fh:
        for r in sorted(related, key=lambda r: (r['a'], r['b'])):
            fh.write(json.dumps(r, ensure_ascii=False) + '\n')
    m = json.load(open(os.path.join(A, 'manifest.json'), encoding='utf-8'))
    m['relations'] = {'total': len(rels), 'hard': sum(r['strength'] == 'hard' for r in rels),
                      'soft': sum(r['strength'] == 'soft' for r in rels)}
    m['related'] = {'total': len(related), 'file': 'related.jsonl'}
    json.dump(m, open(os.path.join(A, 'manifest.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)


if __name__ == '__main__':
    main()

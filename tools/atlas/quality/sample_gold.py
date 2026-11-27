#!/usr/bin/env python3
"""sample_gold.py — 抽 50 条给负责人亲审，作为测 AI 审定一致率的标准答案。

固定随机种子，分层抽样：
  · 25 条前置关系：必须先会 14 条（数学 8、物理 6，「必须先会」只在这两科）；
    最好先会 11 条（语文 3、科学 3、跨学科 3、数学 1、物理 1）。
  · 25 条能力点：
    已知问题类 8 条 —— grade_mismatch.py 查出的年级错配全部放进来，不够的从「小学语文·评价人物作品」
    这一类补足（孔乙己那条就出在这一类，词表只认得出点名的课文，认不出的就靠人看）；
    其余 17 条按学段分层：小学 5、初中 5、高中 7，同一学科最多 2 条。
  · 只抽在用的能力点；关系两端都必须在用。样本里不放任何生成理由（人审和 AI 审都是盲审）。

    python3 tools/atlas/quality/sample_gold.py            # 写 atlas/quality/gold-sample.json，并把样本嵌进审核页
    python3 tools/atlas/quality/sample_gold.py --seed 7   # 换种子（换了就不是同一份标准答案了）
"""
import argparse
import collections
import datetime
import hashlib
import json
import os
import random
import re
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import QDIR, ROOT, cap_brief, load_caps, load_relations, stage  # noqa: E402
import grade_mismatch  # noqa: E402

SEED = 20261127
HTML = os.path.join(HERE, 'gold-review.html')
REL_PLAN = [  # (分层名, 强度, 筛选, 条数)
    ('必须先会·数学', 'hard', lambda a, b, r: b['subject'] == '数学', 8),
    ('必须先会·物理', 'hard', lambda a, b, r: b['subject'] == '物理', 6),
    ('最好先会·语文', 'soft', lambda a, b, r: not r['crossSubject'] and b['subject'] == '语文', 3),
    ('最好先会·科学', 'soft', lambda a, b, r: not r['crossSubject'] and b['subject'] == '科学', 3),
    ('最好先会·跨学科', 'soft', lambda a, b, r: r['crossSubject'], 3),
    ('最好先会·数学', 'soft', lambda a, b, r: not r['crossSubject'] and b['subject'] == '数学', 1),
    ('最好先会·物理', 'soft', lambda a, b, r: not r['crossSubject'] and b['subject'] == '物理', 1),
]
CAP_PLAN = [('小学', 5), ('初中', 5), ('高中', 7)]
KNOWN_N = 8
PER_SUBJECT = 2
EVAL_RX = re.compile(r'评价|人物|作品|形象')


def pick_relations(rng, caps, rels):
    out, used = [], set()
    for name, strength, ok, n in REL_PLAN:
        pool = [r for r in rels if r['strength'] == strength and r['from'] in caps and r['to'] in caps
                and ok(caps[r['from']], caps[r['to']], r)]
        pool.sort(key=lambda r: (r['from'], r['to']))
        rng.shuffle(pool)
        got = 0
        for r in pool:
            if got == n:
                break
            if r['from'] in used or r['to'] in used:   # 同一个能力点不重复出现，题目更分散
                continue
            used |= {r['from'], r['to']}
            out.append({'type': 'relation', 'stratum': name, 'strength': strength,
                        'claim': '必须先会' if strength == 'hard' else '最好先会',
                        'relKind': r.get('kind'), 'crossSubject': r['crossSubject'],
                        'downgraded': r.get('downgraded') or [],
                        'A': cap_brief(caps[r['from']]), 'B': cap_brief(caps[r['to']])})
            got += 1
        if got < n:
            sys.exit('分层「%s」只够 %d 条，要 %d 条' % (name, got, n))
    return out, used


def pick_caps(rng, caps, avoid):
    out, used = [], set(avoid)
    known = [r['id'] for r in grade_mismatch.find(caps)]
    extra = sorted(c['id'] for c in caps.values() if c['subject'] == '语文' and c['grades']['to'] <= 6
                   and EVAL_RX.search(c['statement']) and c['id'] not in known)
    rng.shuffle(extra)
    for i, cid in enumerate((known + extra)[:KNOWN_N]):
        tag = '已知问题类·年级错配' if cid in known else '已知问题类·小学语文评价'
        out.append({'type': 'capability', 'stratum': tag, 'cap': cap_brief(caps[cid])})
        used.add(cid)
    per_sub = collections.Counter()
    for st, n in CAP_PLAN:
        pool = sorted(cid for cid, c in caps.items() if stage(c['grades']) == st and cid not in used)
        rng.shuffle(pool)
        got = 0
        for cid in pool:
            if got == n:
                break
            s = caps[cid]['subject']
            if per_sub[s] >= PER_SUBJECT:
                continue
            per_sub[s] += 1
            used.add(cid)
            out.append({'type': 'capability', 'stratum': '分层·' + st, 'cap': cap_brief(caps[cid])})
            got += 1
    return out


def embed(sample):
    with open(HTML, encoding='utf-8') as fh:
        html = fh.read()
    data = json.dumps(sample, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    new, n = re.subn(r'(<script id="sample-data" type="application/json">)(.*?)(</script>)',
                     lambda m: m.group(1) + data + m.group(3), html, count=1, flags=re.S)
    if n != 1:
        sys.exit('审核页里没找到 <script id="sample-data">，没有嵌入')
    with open(HTML, 'w', encoding='utf-8') as fh:
        fh.write(new)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--seed', type=int, default=SEED)
    ap.add_argument('--out', default=os.path.join(QDIR, 'gold-sample.json'))
    ap.add_argument('--no-embed', action='store_true', help='不改审核页')
    args = ap.parse_args()

    rng = random.Random(args.seed)
    caps, rels = load_caps(), load_relations()
    rel_items, used = pick_relations(rng, caps, rels)
    cap_items = pick_caps(rng, caps, used)
    rng.shuffle(rel_items)   # 打乱，审的人看不出分层
    rng.shuffle(cap_items)
    for i, it in enumerate(rel_items):
        it['qid'] = 'R%02d' % (i + 1)
    for i, it in enumerate(cap_items):
        it['qid'] = 'C%02d' % (i + 1)
    items = [dict([('qid', it.pop('qid'))] + list(it.items())) for it in rel_items + cap_items]
    body = json.dumps(items, ensure_ascii=False, sort_keys=True)
    sample = {
        'sampleId': 'gold-%d-%s' % (args.seed, hashlib.sha1(body.encode('utf-8')).hexdigest()[:8]),
        'seed': args.seed,
        'generated': datetime.date.today().isoformat(),
        'source': 'atlas/capabilities + atlas/relations.jsonl @ ' + os.popen(
            'git -C "%s" rev-parse --short HEAD 2>/dev/null' % ROOT).read().strip(),
        'note': '盲审样本：不含生成理由。stratum 只供统计，审核页不显示。',
        'items': items,
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as fh:
        json.dump(sample, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    if not args.no_embed:
        embed(sample)

    print('样本 %s → %s' % (sample['sampleId'], os.path.relpath(args.out)))
    for t in ('relation', 'capability'):
        xs = [i for i in items if i['type'] == t]
        print('  %s %d 条：%s' % ('关系' if t == 'relation' else '能力点', len(xs), '，'.join(
            '%s %d' % kv for kv in collections.Counter(i['stratum'] for i in xs).items())))
    cs = [i['cap'] for i in items if i['type'] == 'capability']
    print('  能力点学段：' + '，'.join('%s %d' % kv for kv in collections.Counter(stage(c['grades']) for c in cs).items()))
    print('  能力点学科：' + '，'.join('%s %d' % kv for kv in collections.Counter(c['subject'] for c in cs).most_common()))
    if not args.no_embed:
        print('  已嵌入审核页 ' + os.path.relpath(HTML))


if __name__ == '__main__':
    main()

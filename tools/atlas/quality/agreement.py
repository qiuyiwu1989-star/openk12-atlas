#!/usr/bin/env python3
"""agreement.py — 拿负责人的亲审答案当标准，算 AI 审定的一致率和 Wilson 95% 置信下限。

    python3 tools/atlas/quality/agreement.py --gold 亲审结果-20261128.json --ai atlas/quality/reviews/gold-sample.jsonl

口径：
  · 关系按三分类（成立 / 过强 / 不成立）比，完全一样才算一致；另给一个宽口径（成立 vs 不成立，过强并入不成立）。
  · 能力点按「有没有问题」比；负责人勾了问题方面的，再按年级、说法、证据逐项比。
  · 负责人没做的题不计；AI 缺了的题算不一致（保守）。
  · 闸门：全部 50 条的一致率，95% 置信下限 ≥ 80% 才往下推（--threshold 可改）。
    样本 50 条时，大约要 46 条一致才过得去；按类别拆开后每类只有二十来条，下限会很低，只看趋势，不当闸门。
"""
import argparse
import collections
import json
import math
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import QDIR  # noqa: E402

Z = 1.959963984540054
REL = ('成立', '过强', '不成立')
ASPECTS = ('年级', '说法', '证据')


def wilson(k, n, z=Z):
    """Wilson 得分区间，返回 (下限, 上限)。n=0 返回 (0, 1)。"""
    if n == 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (c - m) / d), min(1.0, (c + m) / d)


def kappa(pairs, labels):
    n = len(pairs)
    if not n:
        return None
    po = sum(a == b for a, b in pairs) / n
    ca, cb = collections.Counter(a for a, _ in pairs), collections.Counter(b for _, b in pairs)
    pe = sum(ca[l] * cb[l] for l in labels) / (n * n)
    return None if pe == 1 else (po - pe) / (1 - pe)


def load_ai(path):
    out = {}
    with open(path, encoding='utf-8') as fh:
        for l in fh:
            if l.strip():
                r = json.loads(l)
                out[r['qid']] = r   # 同一 qid 多条时以最后一条为准
    return out


def compare(gold, ai, sample):
    strata = {it['qid']: it for it in sample['items']} if sample else {}
    cats = collections.defaultdict(lambda: [0, 0])     # 类别 -> [一致, 总数]
    rel_pairs, cap_pairs, rel_confusion = [], [], collections.Counter()
    aspect = collections.defaultdict(lambda: [0, 0])
    missing, disagree = [], []

    def add(names, ok):
        for nm in names:
            cats[nm][1] += 1
            cats[nm][0] += int(ok)

    for g in gold['answers']:
        qid, gv = g['qid'], g.get('verdict')
        if not gv:
            continue
        a = ai.get(qid)
        it = strata.get(qid, {})
        if a and g.get('id') and a.get('id') and a['id'] != g['id']:
            sys.exit('题号 %s 对不上：亲审是 %s，AI 是 %s —— 两边不是同一份样本' % (qid, g['id'], a['id']))
        av = a['verdict'] if a else None
        if a is None:
            missing.append(qid)
        if g['type'] == 'relation':
            strength = it.get('claim') or ''
            names = ['全部', '关系（三分类）'] + (['关系·' + strength] if strength else []) + \
                    (['分层·' + it['stratum']] if it.get('stratum') else [])
            add(names, av == gv)
            add(['关系（宽口径：成立 vs 不成立）'], av is not None and (av == '成立') == (gv == '成立'))
            if av:
                rel_pairs.append((gv, av))
                rel_confusion[(gv, av)] += 1
        else:
            names = ['全部', '能力点（有没有问题）'] + (['分层·' + it['stratum']] if it.get('stratum') else [])
            add(names, av == gv)
            if av:
                cap_pairs.append((gv, av))
            gasp = set(g.get('aspects') or [])
            if a and (gv == '没问题' or gasp):    # 负责人说有问题但没勾方面的，不比方面
                aasp = set(a.get('aspects') or [])
                for x in ASPECTS:
                    aspect[x][1] += 1
                    aspect[x][0] += int((x in gasp) == (x in aasp))
        if av != gv:
            disagree.append({'qid': qid, 'type': g['type'], '亲审': gv, 'AI': av, '备注': g.get('note') or ''})
    return cats, aspect, rel_pairs, cap_pairs, rel_confusion, missing, disagree


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--gold', required=True, help='审核页导出的亲审结果 JSON')
    ap.add_argument('--ai', required=True, help='cross_review.py 输出的 reviews/<批次>.jsonl')
    ap.add_argument('--sample', default=os.path.join(QDIR, 'gold-sample.json'), help='用来按分层拆开；没有也能算')
    ap.add_argument('--threshold', type=float, default=0.80)
    ap.add_argument('--out', help='把结果另存为 JSON')
    args = ap.parse_args()

    with open(args.gold, encoding='utf-8') as fh:
        gold = json.load(fh)
    sample = None
    if args.sample and os.path.exists(args.sample):
        with open(args.sample, encoding='utf-8') as fh:
            sample = json.load(fh)
        if gold.get('sampleId') and sample.get('sampleId') != gold['sampleId']:
            sys.exit('亲审结果对应样本 %s，但 --sample 是 %s' % (gold['sampleId'], sample.get('sampleId')))
    ai = load_ai(args.ai)
    cats, aspect, rel_pairs, cap_pairs, conf, missing, disagree = compare(gold, ai, sample)

    def row(name, k, n):
        lo, hi = wilson(k, n)
        return {'类别': name, '一致': k, '总数': n, '一致率': round(k / n, 4) if n else None,
                '下限95': round(lo, 4), '上限95': round(hi, 4)}

    order = ['全部', '关系（三分类）', '关系（宽口径：成立 vs 不成立）', '关系·必须先会', '关系·最好先会', '能力点（有没有问题）']
    rows = [row(c, *cats[c]) for c in order if c in cats] + \
           [row(c, *cats[c]) for c in sorted(cats) if c not in order] + \
           [row('能力点·' + x, *aspect[x]) for x in ASPECTS if aspect[x][1]]
    total = cats.get('全部', [0, 0])
    lo = wilson(*total)[0]
    passed = total[1] > 0 and lo >= args.threshold
    report = {
        'sampleId': gold.get('sampleId'), 'ai': os.path.basename(args.ai),
        'models': sorted({r.get('model') for r in ai.values() if r.get('model')}),
        'rows': rows,
        'kappa': {'关系（三分类）': kappa(rel_pairs, REL), '能力点': kappa(cap_pairs, ('没问题', '有问题'))},
        'relationConfusion': {'%s→%s' % k: v for k, v in sorted(conf.items())},
        'aiMissing': missing, 'disagreements': disagree,
        'gate': {'threshold': args.threshold, 'lower95': round(lo, 4), 'pass': passed},
    }

    print('亲审 %s 对 AI %s（%s）' % (report['sampleId'], report['ai'], '、'.join(report['models']) or '未知模型'))
    print('%-28s %6s %8s %14s' % ('类别', '一致/总数', '一致率', '95% 区间'))
    for r in rows:
        if r['总数']:
            print('%-28s %3d/%-3d %7.1f%%   %5.1f%%–%5.1f%%' % (r['类别'], r['一致'], r['总数'], r['一致率'] * 100,
                                                          r['下限95'] * 100, r['上限95'] * 100))
    k = report['kappa']
    print('Cohen κ：关系 %s，能力点 %s' % tuple('%.2f' % v if v is not None else '—' for v in (k['关系（三分类）'], k['能力点'])))
    if conf:
        print('关系对照（亲审→AI）：' + '，'.join('%s %d' % kv for kv in report['relationConfusion'].items()))
    if missing:
        print('AI 缺了 %d 题（算不一致）：%s' % (len(missing), ','.join(missing)))
    print('闸门：全部 %d 条，一致率 %.1f%%，95%% 置信下限 %.1f%%，门槛 %.0f%% → %s' % (
        total[1], (total[0] / total[1] * 100) if total[1] else 0, lo * 100, args.threshold * 100,
        '通过，可以往下推' if passed else '不通过，不往下推'))
    if args.out:
        with open(args.out, 'w', encoding='utf-8') as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1)
    return 0 if passed else 2


if __name__ == '__main__':
    sys.exit(main())

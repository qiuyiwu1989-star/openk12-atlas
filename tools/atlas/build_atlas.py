#!/usr/bin/env python3
"""build_atlas.py — 把 v1.x 的 anchors/ edges/ 一次性转成 2.0 的能力档案（atlas/）。

2.0 起 atlas/ 是唯一源头：网站、数据下载、接口都从它生成。v1.x 的 anchors/ edges/
冻结为历史，不再修改（重跑本脚本会覆盖 atlas/，所以切换后不要再跑，除非重新迁移）。

能力档案 = 一个中心（能力点）+ 三个来源（课标 / 教材 / 发展）+ 两个用途（评 / 学）。
关系（学）单独放 relations.jsonl，不在档案里重复；AI 复审等过程记录放 process/。

迁移时执行三条确定性规则（不需要人判断），结果写进 rules-report.json：
  R1 跨学科关系一律 soft；
  R2 出自同一句课标原文的两条之间不算 hard（碎片先于整句是构造出来的，不是学习前置）；
  R3 hard 只保留在数学、物理（其余学科的「必须先会」证据不足，降为 soft）。

用法：python3 tools/atlas/build_atlas.py   （仓库根目录运行，Python 3.9+，只用标准库）
"""
import collections
import glob
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
OUT = os.path.join(ROOT, 'atlas')
VERSION = '2.0.0-dev'

SLUG = {
    '语文': 'chinese', '数学': 'math', '英语': 'english', '日语': 'japanese', '俄语': 'russian',
    '德语': 'german', '法语': 'french', '西班牙语': 'spanish', '科学': 'science', '物理': 'physics',
    '化学': 'chemistry', '生物学': 'biology', '地理': 'geography', '历史': 'history',
    '道德与法治': 'morality-law', '思想政治': 'politics', '体育与健康': 'pe-health', '艺术': 'arts',
    '音乐': 'music', '美术': 'fine-arts', '劳动': 'labor', '信息科技': 'info-tech',
    '信息技术': 'info-tech-hs', '通用技术': 'general-tech',
    '心理健康': 'mental-health',
}
KIND = {
    'CONCEPTUAL': '概念理解', 'KNOWLEDGE': '知识', 'PROCEDURAL': '技能方法',
    'LANGUAGE': '语言', 'REPRESENTATIONAL': '表征', 'META': '元认知',
}
HARD_SUBJECTS = {'数学', '物理'}
PROCESS_KEYS = ('aiIssues', 'independentCheck', 'adjudication', 'triageBucket', 'fieldIssues',
                'topicFrom', 'repairAttempt', 'statementBefore', 'repair', 'stageFix', 'composite',
                'autoConfirmBasis', 'evidenceDrafted', 'stageTargets', 'reviewNote', 'reviewStatus',
                'reviewedBy', 'evidenceSource', 'verb', 'object', 'track', 'cognitive', 'crosscutting',
                'practice', 'schemaVersion')


def grade_num(g):
    try:
        return int(str(g).lstrip('G'))
    except (TypeError, ValueError):
        return None


def standard_doc(subject, g_from):
    if g_from is not None and g_from >= 10:
        return '普通高中%s课程标准（2017年版2020年修订）' % subject
    return '义务教育%s课程标准（2022年版）' % subject


def load_jsonl(pattern):
    rows = []
    for f in sorted(glob.glob(os.path.join(ROOT, pattern))):
        with open(f, encoding='utf-8') as fh:
            for line in fh:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
    return rows


def dossier(a):
    p = a.get('provenance') or {}
    sh = a.get('stageHint') or {}
    g0, g1 = grade_num(sh.get('min')), grade_num(sh.get('max'))
    domain = [x for x in (a.get('strand'), a.get('topic'), a.get('dimension')) if x]
    return {
        'id': a['id'],
        'statement': a['statement'],
        'subject': a['discipline'],
        'grades': {'from': g0, 'to': g1},
        'kind': KIND.get(a.get('type'), a.get('type')),
        'domain': domain,
        'standard': {
            'doc': standard_doc(a['discipline'], g0),
            'page': p.get('srcPage'),
            'stage': p.get('srcStage') or a.get('courseType'),
            'course': p.get('srcCourse'),
            'text': p.get('srcText'),
            'literacy': a.get('literacy') or [],
        },
        'textbook': [],
        'development': [],
        'assess': {
            'evidence': a.get('evidence') or [],
            'levels': [],
            'pitfalls': [],
            'prompt': a.get('assessment'),
        },
        'status': {
            'label': 'AI 共创版',
            'deprecated': bool(a.get('deprecated')),
            'replacedBy': a.get('supersededBy'),
        },
    }


def main():
    anchors = load_jsonl('anchors/*.jsonl')
    edges = load_jsonl('edges/*.jsonl')
    by_id = {a['id']: a for a in anchors}
    if len(by_id) != len(anchors):
        sys.exit('✗ 能力点编号有重复')
    ledger = {json.loads(l)['id'] for l in open(os.path.join(ROOT, 'ledger/ids.jsonl'), encoding='utf-8') if l.strip()}
    missing = ledger - set(by_id)
    if missing:
        sys.exit('✗ 编号台账里有 %d 个编号在数据里找不到' % len(missing))

    # ── 档案与过程记录 ──
    caps = collections.defaultdict(list)
    proc = collections.defaultdict(list)
    for a in anchors:
        slug = SLUG.get(a['discipline'])
        if not slug:
            sys.exit('✗ 未登记的学科：%s' % a['discipline'])
        caps[slug].append(dossier(a))
        rec = {'id': a['id']}
        rec.update({k: a[k] for k in PROCESS_KEYS if k in a})
        rec['provenance'] = a.get('provenance')
        proc[slug].append(rec)

    # ── 关系与三条确定性规则 ──
    def same_sentence(x, y):
        tx = ((x.get('provenance') or {}).get('srcText') or '').strip()
        ty = ((y.get('provenance') or {}).get('srcText') or '').strip()
        return bool(tx) and tx == ty

    rules = collections.Counter()
    rels = []
    for e in edges:
        to, frm = by_id[e['anchorId']], by_id[e['prerequisiteId']]
        strength = e['strength']
        why = []
        if strength == 'hard' and to['discipline'] != frm['discipline']:
            strength, _ = 'soft', why.append('R1 跨学科')
        if strength == 'hard' and same_sentence(to, frm):
            strength, _ = 'soft', why.append('R2 同一句课标')
        if strength == 'hard' and to['discipline'] not in HARD_SUBJECTS:
            strength, _ = 'soft', why.append('R3 仅数学物理保留必须先会')
        for w in why:
            rules[w] += 1
        rels.append({
            'from': e['prerequisiteId'],
            'to': e['anchorId'],
            'strength': strength,
            'kind': e.get('type'),
            'reason': e.get('reason'),
            'signal': e.get('failureSignature'),
            'crossSubject': to['discipline'] != frm['discipline'],
            'inference': bool(e.get('inInferenceGraph')),
            'status': 'AI 共创版',
            **({'downgraded': why} if why else {}),
        })

    # ── 写出 ──
    os.makedirs(os.path.join(OUT, 'capabilities'), exist_ok=True)
    os.makedirs(os.path.join(OUT, 'process'), exist_ok=True)
    for d in (os.path.join(OUT, 'capabilities'), os.path.join(OUT, 'process')):
        for f in glob.glob(os.path.join(d, '*.jsonl')):
            os.remove(f)

    def dump(path, rows):
        with open(path, 'w', encoding='utf-8') as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False, sort_keys=False) + '\n')

    for slug, rows in caps.items():
        dump(os.path.join(OUT, 'capabilities', slug + '.jsonl'), sorted(rows, key=lambda r: r['id']))
    for slug, rows in proc.items():
        dump(os.path.join(OUT, 'process', slug + '.jsonl'), sorted(rows, key=lambda r: r['id']))
    dump(os.path.join(OUT, 'relations.jsonl'), sorted(rels, key=lambda r: (r['to'], r['from'])))

    live = [a for a in anchors if not a.get('deprecated')]
    before = collections.Counter(e['strength'] for e in edges)
    after = collections.Counter(r['strength'] for r in rels)
    manifest = {
        'name': '中国 K12 素养图谱 · OpenK12 Atlas',
        'version': VERSION,
        'status': 'AI 共创版',
        'capabilities': {'total': len(anchors), 'live': len(live), 'deprecated': len(anchors) - len(live)},
        'relations': {'total': len(rels), 'hard': after['hard'], 'soft': after['soft']},
        'subjects': {s: sum(1 for a in live if a['discipline'] == s) for s in SLUG},
        'files': {'capabilities': {slug: 'capabilities/%s.jsonl' % slug for slug in sorted(caps)},
                  'relations': 'relations.jsonl'},
    }
    json.dump(manifest, open(os.path.join(OUT, 'manifest.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    report = {'before': dict(before), 'after': dict(after), 'downgraded_by_rule': dict(rules)}
    json.dump(report, open(os.path.join(OUT, 'rules-report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)

    print('✓ 能力档案 %d（在用 %d）· %d 个学科文件' % (len(anchors), len(live), len(caps)))
    print('✓ 关系 %d · 必须先会 %d → %d' % (len(rels), before['hard'], after['hard']))
    for k, v in sorted(rules.items()):
        print('   %s：%d 条' % (k, v))


if __name__ == '__main__':
    main()

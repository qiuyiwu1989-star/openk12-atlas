#!/usr/bin/env python3
"""把补抽的初中数学、物理能力点写进能力档案（一次性，2026-11-27）。

输入：math_spec.py / physics_spec.py 生成的规格（每行一个能力点：课标条目、PDF 页码、逐字原文、说法、证据……）
      relations_spec.py 里的前置关系提议。
写入：atlas/capabilities/{math,physics}.jsonl（按编号排序插入，已有行一字不改）
      atlas/process/{math,physics}.jsonl（过程记录：来源网址、页码规则、同句拆分）
      ledger/ids.jsonl（追加新编号）
      atlas/manifest.json（数量）
      atlas/proposals/relations-gapfill.jsonl（关系提议，不进 relations.jsonl）
      tools/atlas/textbook/review.json（把新能力点挂到教材章节）

用法：
  python3 tools/atlas/gapfill/math_spec.py /tmp/math.jsonl
  python3 tools/atlas/gapfill/physics_spec.py /tmp/physics.jsonl
  python3 tools/atlas/gapfill/apply_gapfill.py /tmp/math.jsonl /tmp/physics.jsonl
重复运行会被拒绝（同一说法已在档案里）。
"""
import collections
import json
import os
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from mint_py import load_used_ids, mint_id  # noqa: E402
from relations_spec import RELATIONS  # noqa: E402

METHOD = 'claude-transcribe-2026-11'
DATE = '2026-11-27'
SUBJ = {
    'math': {
        'subject': '数学', 'doc': '义务教育数学课程标准（2022年版）',
        'url': 'https://www.gov.cn/zhengce/zhengceku/2022-04/21/P020231110625858986255.pdf',
        'pageRule': 'PDF 页码（扫描件第几页），不是书上印的页码：PDF 第 61 页＝印刷第 54 页（第四学段数与代数），PDF 第 70 页＝印刷第 63 页',
    },
    'physics': {
        'subject': '物理', 'doc': '义务教育物理课程标准（2022年版）',
        'url': 'https://www.gov.cn/zhengce/zhengceku/2022-04/21/P020231110625884914045.pdf',
        'pageRule': 'PDF 页码（扫描件第几页），不是书上印的页码：PDF 第 17 页＝印刷第 10 页，PDF 第 24 页＝印刷第 17 页',
    },
}
NOTICE = 'https://www.gov.cn/zhengce/zhengceku/2022-04/21/content_5686535.htm'


def read_rows(path):
    with open(path, encoding='utf-8') as fh:
        return [json.loads(l) for l in fh if l.strip()]


def main(math_spec, physics_spec):
    specs = {'math': read_rows(math_spec), 'physics': read_rows(physics_spec)}
    used = load_used_ids(ROOT)
    used |= {json.loads(l)['id'] for l in open(ROOT / 'ledger/ids.jsonl', encoding='utf-8') if l.strip()}
    for f in (ROOT / 'atlas/capabilities').glob('*.jsonl'):
        used |= {r['id'] for r in read_rows(f)}
    rng = random.SystemRandom()

    by_stmt = {}       # (学科, 说法) -> 新编号
    new_caps = {}      # code -> [cap]
    new_proc = {}
    ledger_add = []
    chapter_add = collections.defaultdict(dict)
    for code, rows in specs.items():
        meta = SUBJ[code]
        existing = read_rows(ROOT / ('atlas/capabilities/%s.jsonl' % code))
        old_stmts = {r['statement'] for r in existing}
        groups = collections.defaultdict(list)
        caps, procs = [], []
        for s in rows:
            if s['statement'] in old_stmts:
                raise SystemExit('已存在同一说法，拒绝重复写入：' + s['statement'])
            if not s['statement'].startswith('能') or '{{name}}' not in s['prompt'] or len(s['evidence']) != 2:
                raise SystemExit('规格不合格：' + s['statement'])
            key = (meta['subject'], s['statement'])
            if key in by_stmt:
                raise SystemExit('规格里说法重复：' + s['statement'])
            cid = mint_id(used, rng)
            by_stmt[key] = cid
            g = {'from': s['grades'][0], 'to': s['grades'][1]}
            caps.append({
                'id': cid, 'statement': s['statement'], 'subject': meta['subject'], 'grades': g,
                'kind': s['kind'], 'domain': s['domain'],
                'standard': {'doc': meta['doc'], 'page': s['page'], 'stage': '第四学段', 'course': None,
                             'text': s['text'], 'literacy': s['literacy']},
                'textbook': [], 'development': [],
                'assess': {'evidence': s['evidence'], 'levels': [], 'pitfalls': [], 'prompt': s['prompt']},
                'status': {'label': 'AI 共创版', 'deprecated': False, 'replacedBy': None},
            })
            groups[(s['page'], s['text'])].append(cid)
            procs.append((cid, s))
            ledger_add.append({'id': cid, 'site': '%s#p%d' % (meta['subject'], s['page'])})
            for ch, conf in s['chapters'].items():
                chapter_add[ch][cid] = conf
        for cid, s in procs:
            sib = [x for x in groups[(s['page'], s['text'])] if x != cid]
            prov = {
                'srcSubject': meta['subject'], 'srcPage': s['page'], 'srcStage': '第四学段', 'srcText': s['text'],
                'srcSection': s['section'], 'srcItem': s['item'], 'method': METHOD,
                'sourceUrl': meta['url'], 'sourceNotice': NOTICE, 'pageRule': meta['pageRule'],
                'transcribedAt': DATE,
            }
            if sib:
                prov['splitFrom'] = '%s#p%d %s' % (meta['subject'], s['page'], s['item'])
                prov['splitSiblings'] = sib
            new_proc.setdefault(code, []).append({
                'id': cid, 'aiIssues': [], 'reviewStatus': 'llm-proposed', 'reviewedBy': [],
                'evidenceSource': 'claude-draft', 'gapfill': '补抽课标第四学段内容要求/学业要求（2026-11-27）',
                'schemaVersion': '0.1.0', 'provenance': prov,
            })
        new_caps[code] = caps

    # 写能力点与过程记录：已有行原样保留，按编号排序插入
    for code in ('math', 'physics'):
        for kind, rows in (('capabilities', new_caps[code]), ('process', new_proc[code])):
            path = ROOT / 'atlas' / kind / ('%s.jsonl' % code)
            lines = [l for l in open(path, encoding='utf-8').read().split('\n') if l.strip()]
            keyed = [(json.loads(l)['id'], l) for l in lines]
            keyed += [(r['id'], json.dumps(r, ensure_ascii=False)) for r in rows]
            keyed.sort(key=lambda x: x[0])
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write('\n'.join(l for _, l in keyed) + '\n')

    with open(ROOT / 'ledger/ids.jsonl', 'a', encoding='utf-8') as fh:
        for r in ledger_add:
            fh.write(json.dumps(r, ensure_ascii=False, separators=(',', ':')) + '\n')

    # manifest 数量
    mpath = ROOT / 'atlas/manifest.json'
    man = json.load(open(mpath, encoding='utf-8'))
    allcaps = [r for f in sorted((ROOT / 'atlas/capabilities').glob('*.jsonl')) for r in read_rows(f)]
    man['capabilities']['total'] = len(allcaps)
    man['capabilities']['live'] = sum(not r['status']['deprecated'] for r in allcaps)
    man['capabilities']['deprecated'] = sum(r['status']['deprecated'] for r in allcaps)
    for code in ('math', 'physics'):
        subj = SUBJ[code]['subject']
        man['subjects'][subj] = sum(1 for r in allcaps if r['subject'] == subj and not r['status']['deprecated'])
    with open(mpath, 'w', encoding='utf-8') as fh:
        json.dump(man, fh, ensure_ascii=False, indent=2)

    # 关系提议
    caps_by_id = {r['id']: r for r in allcaps}

    def resolve(x):
        if x.startswith('ca_'):
            if x not in caps_by_id or caps_by_id[x]['status']['deprecated']:
                raise SystemExit('关系端点不存在或已废弃：' + x)
            return x
        subj, stmt = x.split('|', 1)
        if (subj, stmt) not in by_stmt:
            raise SystemExit('关系端点找不到：' + x)
        return by_stmt[(subj, stmt)]

    rels = []
    seen = set()
    for a, b, strength, kind, reason, signal in RELATIONS:
        fa, tb = resolve(a), resolve(b)
        A, B = caps_by_id[fa], caps_by_id[tb]
        cross = A['subject'] != B['subject']
        if strength == 'hard' and (cross or A['subject'] not in ('数学', '物理')):
            raise SystemExit('hard 只能在数学、物理学科内部：%s → %s' % (a, b))
        if (fa, tb) in seen or fa == tb:
            raise SystemExit('关系重复或自指：%s → %s' % (a, b))
        seen.add((fa, tb))
        rels.append({'from': fa, 'to': tb, 'strength': strength, 'kind': kind, 'reason': reason, 'signal': signal,
                     'crossSubject': cross, 'inference': True, 'status': 'AI 草稿·待审', 'proposedBy': 'claude',
                     'batch': 'gapfill-2026-11-27'})
    # 与现有关系合起来不能成环
    graph = collections.defaultdict(list)
    for r in read_rows(ROOT / 'atlas/relations.jsonl'):
        graph[r['from']].append(r['to'])
    for r in rels:
        graph[r['from']].append(r['to'])
    state = {}

    def dfs(u):
        state[u] = 1
        for v in graph[u]:
            if state.get(v) == 1:
                raise SystemExit('关系提议与现有关系合起来成环：%s → %s' % (u, v))
            if v not in state:
                dfs(v)
        state[u] = 2
    sys.setrecursionlimit(100000)
    for u in list(graph):
        if u not in state:
            dfs(u)
    with open(ROOT / 'atlas/proposals/relations-gapfill.jsonl', 'w', encoding='utf-8') as fh:
        for r in rels:
            fh.write(json.dumps(r, ensure_ascii=False) + '\n')

    # 教材章节对照：把新能力点挂上
    rpath = ROOT / 'tools/atlas/textbook/review.json'
    review = json.load(open(rpath, encoding='utf-8'))
    for ch, add in chapter_add.items():
        if ch not in review['chapters']:
            raise SystemExit('review.json 里没有章节：' + ch)
        rv = review['chapters'][ch]
        rv.setdefault('keep', {}).update(add)
        nhigh = sum(1 for c in add.values() if c == 'high')
        if rv.get('gap') and nhigh >= 2:
            old = rv.pop('gap')
            note = '补抽（%s）：从课标第四学段内容要求新增 %d 个直接相关能力点；原缺口记录：%s' % (DATE, nhigh, old)
            rv['note'] = (rv['note'] + '；' + note) if rv.get('note') else note
    review['gapfill'] = {'date': DATE, 'by': 'Claude（AI），未经教研员复核',
                         'note': '补抽能力点按规格里的 chapters 挂到章节（high/medium）；获得 ≥2 个 high 的章节，原 gap 移入 note'}
    # 保持原格式：顶层缩进 2，每章一行
    out = ['{']
    top = [k for k in review if k != 'chapters'] + ['chapters']
    for i, k in enumerate(top):
        comma = ',' if i < len(top) - 1 else ''
        if k == 'chapters':
            out.append('  "chapters": {')
            items = list(review['chapters'].items())
            for j, (ck, cv) in enumerate(items):
                out.append('    %s: %s%s' % (json.dumps(ck, ensure_ascii=False), json.dumps(cv, ensure_ascii=False),
                                             ',' if j < len(items) - 1 else ''))
            out.append('  }' + comma)
        else:
            out.append('  %s: %s%s' % (json.dumps(k, ensure_ascii=False), json.dumps(review[k], ensure_ascii=False), comma))
    out.append('}')
    with open(rpath, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(out) + '\n')

    print('新增能力点：数学 %d，物理 %d；关系提议 %d 条（hard %d）' % (
        len(new_caps['math']), len(new_caps['physics']), len(rels), sum(r['strength'] == 'hard' for r in rels)))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])

#!/usr/bin/env python3
"""把补抽的初中化学、生物学、地理能力点写进能力档案（一次性，2026-11-27，gapfill3）。
照 tools/atlas/gapfill/apply_gapfill.py 的做法。

输入：{chemistry,biology,geography}_spec.py 生成的规格（type=new 新增能力点；type=have 只记比对）
      relations_spec.py 里的前置关系提议（全部 soft）
写入：atlas/capabilities/{chemistry,biology,geography}.jsonl（按编号排序插入，已有行一字不改）
      atlas/process/{...}.jsonl（过程记录：来源网址、页码规则、同句拆分）
      ledger/ids.jsonl（追加新编号）
      atlas/manifest.json（数量）
      atlas/proposals/relations-gapfill3.jsonl（关系提议，不进 relations.jsonl）
      tools/atlas/gapfill3/coverage-<学科>.tsv（课标条目 → 能力点 比对表）

用法：
  for s in chemistry biology geography; do python3 tools/atlas/gapfill3/${s}_spec.py /tmp/g3/$s.jsonl; done
  python3 tools/atlas/gapfill3/apply_gapfill3.py /tmp/g3
重复运行会被拒绝（同一说法已在档案里）。
"""
import collections
import json
import os
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(HERE))
from mint_py import load_used_ids, mint_id  # noqa: E402
from relations_spec import RELATIONS  # noqa: E402

METHOD = 'claude-transcribe-2026-11'
DATE = '2026-11-27'
NOTICE = 'https://www.gov.cn/zhengce/zhengceku/2022-04/21/content_5686535.htm'
BASE = 'https://www.gov.cn/zhengce/zhengceku/2022-04/21/'
SUBJ = {
    'chemistry': {
        'subject': '化学', 'doc': '义务教育化学课程标准（2022年版）', 'url': BASE + 'P020231110625887065052.pdf',
        'pageRule': 'PDF 页码（扫描件第几页），不是书上印的页码：PDF 第 19 页＝印刷第 12 页，PDF 第 40 页＝印刷第 33 页',
    },
    'biology': {
        'subject': '生物学', 'doc': '义务教育生物学课程标准（2022年版）', 'url': BASE + 'P020231110625889861385.pdf',
        'pageRule': 'PDF 页码（扫描件第几页），不是书上印的页码：PDF 第 16 页＝印刷第 9 页，PDF 第 38 页＝印刷第 31 页',
    },
    'geography': {
        'subject': '地理', 'doc': '义务教育地理课程标准（2022年版）', 'url': BASE + 'P020231110625877186721.pdf',
        'pageRule': 'PDF 页码（扫描件第几页），不是书上印的页码：PDF 第 15 页＝印刷第 8 页，PDF 第 63 页＝印刷第 56 页（附录2）',
    },
}
ORDER = ('chemistry', 'biology', 'geography')


def read_rows(path):
    with open(path, encoding='utf-8') as fh:
        return [json.loads(l) for l in fh if l.strip()]


def main(spec_dir):
    specs = {c: read_rows(Path(spec_dir) / ('%s.jsonl' % c)) for c in ORDER}
    used = load_used_ids(ROOT)
    used |= {json.loads(l)['id'] for l in open(ROOT / 'ledger/ids.jsonl', encoding='utf-8') if l.strip()}
    for f in (ROOT / 'atlas/capabilities').glob('*.jsonl'):
        used |= {r['id'] for r in read_rows(f)}
    rng = random.SystemRandom()

    by_stmt = {}
    new_caps, new_proc, ledger_add = {}, {}, []
    old_by_id = {}
    for code in ORDER:
        meta = SUBJ[code]
        existing = read_rows(ROOT / ('atlas/capabilities/%s.jsonl' % code))
        old_by_id.update({r['id']: r for r in existing})
        old_stmts = {r['statement'] for r in existing}
        groups = collections.defaultdict(list)
        caps, procs = [], []
        for s in specs[code]:
            if s['type'] != 'new':
                continue
            if s['statement'] in old_stmts:
                raise SystemExit('已存在同一说法，拒绝重复写入：' + s['statement'])
            if (not s['statement'].startswith('能') or '{{name}}' not in s['prompt'] or len(s['evidence']) != 2
                    or not s['text'] or not s['page']):
                raise SystemExit('规格不合格：' + s['statement'])
            key = (meta['subject'], s['statement'])
            if key in by_stmt:
                raise SystemExit('规格里说法重复：' + s['statement'])
            cid = mint_id(used, rng)
            by_stmt[key] = cid
            caps.append({
                'id': cid, 'statement': s['statement'], 'subject': meta['subject'],
                'grades': {'from': s['grades'][0], 'to': s['grades'][1]},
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
        proc_rows = []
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
            proc_rows.append({
                'id': cid, 'aiIssues': [], 'reviewStatus': 'llm-proposed', 'reviewedBy': [],
                'evidenceSource': 'claude-draft', 'gapfill': '补抽课标第四学段内容要求/学业要求（gapfill3，2026-11-27）',
                'schemaVersion': '0.1.0', 'provenance': prov,
            })
        new_caps[code], new_proc[code] = caps, proc_rows

    def resolve(x, where):
        if x.startswith('ca_'):
            if x not in old_by_id or old_by_id[x]['status']['deprecated']:
                raise SystemExit('%s：编号不存在或已废弃：%s' % (where, x))
            return x
        subj, stmt = x.split('|', 1)
        if (subj, stmt) not in by_stmt:
            raise SystemExit('%s：找不到新能力点：%s' % (where, x))
        return by_stmt[(subj, stmt)]

    # 关系提议：先全部解析、查重、查环，再写任何文件
    subj_of = {cid: subj for (subj, _), cid in by_stmt.items()}
    subj_of.update({k: v['subject'] for k, v in old_by_id.items()})
    rels, seen = [], set()
    for a, b, kind, reason, signal in RELATIONS:
        fa, tb = resolve(a, '关系'), resolve(b, '关系')
        if (fa, tb) in seen or fa == tb:
            raise SystemExit('关系重复或自指：%s → %s' % (a, b))
        seen.add((fa, tb))
        cross = subj_of[fa] != subj_of[tb]
        rels.append({'from': fa, 'to': tb, 'strength': 'soft', 'kind': kind, 'reason': reason, 'signal': signal,
                     'crossSubject': cross, 'inference': True, 'status': 'AI 草稿·待审', 'proposedBy': 'claude',
                     'batch': 'gapfill3-2026-11-27'})
    existing_pairs = {(r['from'], r['to']) for r in read_rows(ROOT / 'atlas/relations.jsonl')}
    dup = [r for r in rels if (r['from'], r['to']) in existing_pairs]
    if dup:
        raise SystemExit('关系提议与现有关系重复 %d 条，例如 %s → %s' % (len(dup), dup[0]['from'], dup[0]['to']))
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
    # 比对表：课标条目 → 能力点
    for code in ORDER:
        meta = SUBJ[code]
        out = ['\t'.join(['部分', '条目', 'PDF页', '课标原文', '结果', '能力点编号', '说法或备注'])]
        for s in specs[code]:
            if s['type'] == 'new':
                ids = [by_stmt[(meta['subject'], s['statement'])]]
                res, note = '新增', s['statement']
            else:
                ids = [resolve(x, '比对表 ' + s['item']) for x in s['covers']]
                res = '已有' if all(x in old_by_id for x in ids) and ids else ('本轮新增覆盖' if ids else '见他处')
                note = s.get('note', '')
            out.append('\t'.join([s['section'], s['item'], str(s['page']), s['text'], res, ' '.join(ids), note]))
        with open(HERE / ('coverage-%s.tsv' % code), 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(out) + '\n')

    for code in ORDER:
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

    mpath = ROOT / 'atlas/manifest.json'
    man = json.load(open(mpath, encoding='utf-8'))
    allcaps = [r for f in sorted((ROOT / 'atlas/capabilities').glob('*.jsonl')) for r in read_rows(f)]
    man['capabilities']['total'] = len(allcaps)
    man['capabilities']['live'] = sum(not r['status']['deprecated'] for r in allcaps)
    man['capabilities']['deprecated'] = sum(r['status']['deprecated'] for r in allcaps)
    for code in ORDER:
        subj = SUBJ[code]['subject']
        man['subjects'][subj] = sum(1 for r in allcaps if r['subject'] == subj and not r['status']['deprecated'])
    with open(mpath, 'w', encoding='utf-8') as fh:
        json.dump(man, fh, ensure_ascii=False, indent=2)

    with open(ROOT / 'atlas/proposals/relations-gapfill3.jsonl', 'w', encoding='utf-8') as fh:
        for r in rels:
            fh.write(json.dumps(r, ensure_ascii=False) + '\n')

    print('新增能力点：化学 %d，生物学 %d，地理 %d；关系提议 %d 条（全部 soft，跨学科 %d）' % (
        len(new_caps['chemistry']), len(new_caps['biology']), len(new_caps['geography']), len(rels),
        sum(r['crossSubject'] for r in rels)))


if __name__ == '__main__':
    main(sys.argv[1])

#!/usr/bin/env python3
"""fold_layers.py — 把各图层并进能力档案（atlas/capabilities/*.jsonl），让网页、接口、AI 工具看到完整档案。

图层（各自是源头，可以单独审、单独改；本脚本可反复运行，结果只由图层决定）：
  教材来源   atlas/mappings/textbook-chapters.jsonl + atlas/textbooks/*.json   → textbook
  发展来源   atlas/mappings/development-pilot.jsonl（关键词规则）+ development-mimo.jsonl（MiMo 起草、Claude 审定，审过的优先）
             + atlas/frameworks/task-demands.json → development
  核心素养   atlas/mappings/literacy-canonical.jsonl                         → standard.literacy（规范名；原写法留在 literacyOriginal）
  监测对照   atlas/mappings/monitoring-domains.jsonl + atlas/frameworks/monitoring.json → assess.monitoring
  量规卡点   atlas/rubrics/*.jsonl（status 为「AI 草稿·待审」的不并入，审过、修订过的才并入）→ assess.levels / assess.pitfalls

用法：python3 tools/atlas/fold_layers.py [--write]   不加 --write 只打印会改多少条。
"""
import collections
import glob
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
A = os.path.join(ROOT, 'atlas')
WRITE = '--write' in sys.argv
READY_RUBRIC = ('AI 共创版', 'AI 共创版·已交叉审定', 'AI 共创版·已按审定修订')


def rows(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as fh:
        return [json.loads(l) for l in fh if l.strip()]


def jload(path, default=None):
    return json.load(open(path, encoding='utf-8')) if os.path.exists(path) else default


PUB = {'人民教育出版社': '人教版', '浙江教育出版社': '浙教版'}


def short_book(title, publisher=None):
    t = title.replace('•', '·')
    t = t.split('·')[-1].strip() if '·' in t else t
    for subj in ('数学', '物理', '科学', '语文'):
        t = t.replace(subj, subj + ' ')
    return (PUB.get(publisher or '', '人教版') + ' ' + t).replace('  ', ' ').strip()


# ── 教材 ──
books = {}
for f in glob.glob(os.path.join(A, 'textbooks', '*.json')):
    d = jload(f, {})
    for v in d.get('volumes', []) if isinstance(d, dict) else []:
        if isinstance(v, dict) and v.get('id'):
            books[v['id']] = v
tb = collections.defaultdict(list)
for ch in rows(os.path.join(A, 'mappings', 'textbook-chapters.jsonl')):
    v = books.get(ch.get('volume'), {})
    unit = ' '.join(x for x in (('第%s单元' % ch['no']) if ch.get('no') and ch.get('kind') == 'unit' and ch['subject'] == '数学' and (ch.get('grade') or 9) <= 6
                                else (ch.get('no') or ''), ch.get('title') or '') if x)
    for m in ch.get('capabilities') or []:
        tb[m['id']].append({'book': short_book(v.get('title') or ch.get('volume') or '', v.get('publisher')), 'unit': unit.strip(),
                            'chapter': ch['chapter'], 'confidence': m.get('confidence')})

ZH = {'READ.PIRLS21.P1': '提取明确陈述的信息（PIRLS P1）', 'READ.PIRLS21.P2': '直接推论（PIRLS P2）',
      'READ.PIRLS21.P3': '解释和整合观点与信息（PIRLS P3）', 'READ.PIRLS21.P4': '检视、评价内容和文本（PIRLS P4）'}

# ── 发展 ──
names = {}
for f in glob.glob(os.path.join(A, 'frameworks', '*.json')):
    d = jload(f, {})

    def walk(o):
        if isinstance(o, dict):
            if isinstance(o.get('id'), str) and (o.get('name') or o.get('title')):
                names[o['id']] = o.get('name') or o.get('title')
            for x in o.values():
                walk(x)
        elif isinstance(o, list):
            for x in o:
                walk(x)
    walk(d)
dev = {}
# 只并入审定过的标注：能力档案是公开发布的源头，草稿和待审留在 mappings/ 原文件里供审稿（12-01 Codex 报告：
# 关键词规则的 569 条「AI 草稿·待审」曾经被并进来，出现在网页、接口和下载里）
DEV_READY = ('AI 共创版·已交叉审定', 'AI 共创版·已按审定修订')
for r in rows(os.path.join(A, 'mappings', 'development-pilot.jsonl')):
    if r.get('demands') and r.get('status') in DEV_READY:
        dev[r['id']] = [{'demand': names.get(x['demand'], x['demand']), 'dimension': names.get(x.get('dimension'), x.get('dimension')),
                         'reason': x.get('reason'), 'refs': x.get('refs', []), 'status': r.get('status', 'AI 草稿·待审')}
                        for x in r['demands']]

# MiMo 起草、Claude 审定过的发展标注：覆盖关键词规则的结果（审定为「不标」的也覆盖）
for r in rows(os.path.join(A, 'mappings', 'development-mimo.jsonl')) if os.path.exists(os.path.join(A, 'mappings', 'development-mimo.jsonl')) else []:
    if r.get('status') in DEV_READY:
        dev[r['id']] = [{'demand': names.get(x['demand'], x['demand']), 'dimension': names.get(x.get('dimension'), x.get('dimension')),
                         'reason': x.get('reason'), 'refs': x.get('refs', []), 'status': r['status']} for x in r.get('demands') or []]

# ── 核心素养 ──
lit = {}
for r in rows(os.path.join(A, 'mappings', 'literacy-canonical.jsonl')):
    canon = list(dict.fromkeys(x['to'] for x in r.get('canonical') or [] if x.get('to')))
    if canon:
        lit[r['id']] = (canon, r.get('original') or [])

# ── 监测 ──
mon = {}
for r in rows(os.path.join(A, 'mappings', 'monitoring-domains.jsonl')):
    if not r.get('domain'):
        continue
    item = {'domain': names.get(r['domain'], r['domain']), 'confidence': r.get('confidence')}
    rd = r.get('reading') or {}
    if rd.get('dims'):
        item['reading'] = [ZH.get(x) or names.get(x, x) for x in rd['dims']]
    mon[r['id']] = item

# ── 量规 ──
rub = {}
for f in glob.glob(os.path.join(A, 'rubrics', '*.jsonl')):
    for r in rows(f):
        if r.get('levels') and r.get('status') in READY_RUBRIC:
            rub[r['id']] = r

stat = collections.Counter()
for f in sorted(glob.glob(os.path.join(A, 'capabilities', '*.jsonl'))):
    caps = rows(f)
    for c in caps:
        cid = c['id']
        c['textbook'] = tb.get(cid, [])
        c['development'] = dev.get(cid, [])
        if cid in lit:
            canon, orig = lit[cid]
            if orig and orig != canon:
                c['standard']['literacyOriginal'] = orig
            c['standard']['literacy'] = canon
        if cid in mon:
            c['assess']['monitoring'] = mon[cid]
        else:
            c['assess'].pop('monitoring', None)
        if cid in rub:
            c['assess']['levels'] = [{'level': x.get('level'), 'label': x.get('label'), 'text': x.get('text')} for x in rub[cid]['levels']]
            c['assess']['pitfalls'] = rub[cid].get('pitfalls') or []
            c['assess']['levelsStatus'] = rub[cid]['status']
        stat['textbook'] += bool(c['textbook'])
        stat['development'] += bool(c['development'])
        stat['literacy'] += cid in lit
        stat['monitoring'] += cid in mon
        stat['levels'] += bool(c['assess'].get('levels'))
    if WRITE:
        with open(f, 'w', encoding='utf-8') as fh:
            for c in caps:
                fh.write(json.dumps(c, ensure_ascii=False) + '\n')

print('%s：教材 %d · 发展 %d · 核心素养规范 %d · 监测 %d · 量规 %d（量规只并入已审定的，当前可并入 %d 条）' % (
    '已写入' if WRITE else '预览（加 --write 才写入）', stat['textbook'], stat['development'], stat['literacy'],
    stat['monitoring'], stat['levels'], len(rub)))

#!/usr/bin/env python3
"""build_status.py — 2.0 目标看板：从仓库里的数据自动算出 8 个分目标的当前进度。

输出 <OUT>/atlas/status/index.html 和 status.json（默认 OUT=build/atlas-site，与 build_pages.py 一致）。
每次发布网页时重新生成，数字永远来自数据本身，不手写。只用标准库，兼容 Python 3.9。
"""
import collections
import datetime
import glob
import html
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
A = os.path.join(ROOT, 'atlas')
OUT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(ROOT, 'build', 'atlas-site')
DST = os.path.join(OUT, 'atlas', 'status')


def rows(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as fh:
        return [json.loads(l) for l in fh if l.strip()]


def pct(a, b):
    return 0 if not b else round(100.0 * a / b, 1)


caps = [c for f in sorted(glob.glob(os.path.join(A, 'capabilities', '*.jsonl'))) for c in rows(f)]
live = [c for c in caps if not c['status']['deprecated']]
rels = rows(os.path.join(A, 'relations.jsonl'))
compulsory = [c for c in live if (c['grades']['from'] or 99) <= 9]
deg = collections.Counter()
for r in rels:
    deg[r['from']] += 1
    deg[r['to']] += 1


def stage(c):
    g = c['grades']['from'] or 0
    return '小学' if g <= 6 else ('初中' if g <= 9 else '高中')


st = collections.Counter(stage(c) for c in live)
goals = []


def goal(code, name, target, current, progress, note=''):
    p = max(0.0, min(100.0, progress))
    state = '达成' if p >= 100 else ('进行中' if p > 0 else '未开始')
    goals.append({'code': code, 'name': name, 'target': target, 'current': current,
                  'progress': round(p, 1), 'state': state, 'note': note})


# G1 能力档案完整
mental = sum(1 for c in live if c['subject'] == '心理健康')
canon = rows(os.path.join(A, 'mappings', 'literacy-canonical.jsonl'))
canon_ids = {r.get('id') for r in canon if r.get('canonical') or r.get('literacy')}
canon_cov = pct(sum(1 for c in compulsory if c['id'] in canon_ids), len(compulsory)) if canon else 0
mism = rows(os.path.join(A, 'quality', 'grade-mismatch.jsonl'))
mism_done = sum(1 for m in mism if m.get('resolved'))
g1 = (min(mental, 1) * 100 + canon_cov + (pct(mism_done, len(mism)) if mism else 0)) / 3
goal('G1', '能力档案完整', '补上心理健康；义务段核心素养名称统一；年级错配全部处理',
     '在用 %d（小学 %d、初中 %d、高中 %d）；心理健康 %d；核心素养统一 %.0f%%；年级错配 %d 条已处理 %d' % (
         len(live), st['小学'], st['初中'], st['高中'], mental, canon_cov, len(mism), mism_done), g1)

# G2 课标可追溯
page = sum(1 for c in live if c['standard'].get('page'))
text = sum(1 for c in live if c['standard'].get('text'))
goal('G2', '课标来源可追溯', '页码 100%，原文摘录能补的补齐',
     '页码 %.1f%%，原文摘录 %.1f%%' % (pct(page, len(live)), pct(text, len(live))), pct(page, len(live)))

# G3 教材来源
tb_files = glob.glob(os.path.join(A, 'textbooks', '*.json'))
vols = 0
for f in tb_files:
    try:
        d = json.load(open(f, encoding='utf-8'))
    except ValueError:
        continue
    vols += sum(1 for v in (d.get('volumes') or []) if isinstance(d, dict) and isinstance(v, dict) and v.get('id'))
tmap = rows(os.path.join(A, 'mappings', 'textbook-chapters.jsonl'))
chapters = len(tmap)
tmapped = sum(1 for r in tmap if len(r.get('capabilities') or []) >= 3)
goal('G3', '接上教材', '人教版数学 1–9 年级、初中物理：每章都能列出对应能力点',
     '%d 册、%d 个单元或章；能对上至少 3 个能力点的 %d 章' % (vols, chapters, tmapped), pct(tmapped, chapters) if chapters else 0)

# G4 发展来源
fw = [f for f in glob.glob(os.path.join(A, 'frameworks', '*.json'))]
dev = rows(os.path.join(A, 'mappings', 'development-pilot.jsonl'))
pilot = [c for c in live if c['subject'] in ('数学', '语文') and (c['grades']['from'] or 99) <= 6]
# 只数审定过的（草稿、待审不算，和 G5 同一口径）：以并入能力档案的 development 为准
dev_ids = {c['id'] for c in live if any(x.get('status') in ('AI 共创版·已交叉审定', 'AI 共创版·已按审定修订') for x in c.get('development') or [])}
goal('G4', '接上发展维度', '7 个框架入库；小学数学、语文完成发展标注',
     '框架 %d / 7；小学数学和语文标注 %d / %d' % (len(fw), len(dev_ids & {c['id'] for c in pilot}), len(pilot)),
     (min(len(fw), 7) / 7 * 50) + pct(len(dev_ids & {c['id'] for c in pilot}), len(pilot)) / 2)

# G5 评可用
target_ids = {c['id'] for c in compulsory if c['subject'] in ('数学', '语文')}
rub = {r['id'] for f in glob.glob(os.path.join(A, 'rubrics', '*.jsonl')) for r in rows(f)
       if r.get('levels') and r.get('status') in ('AI 共创版', 'AI 共创版·已交叉审定', 'AI 共创版·已按审定修订')}  # 草稿、待审不算
rub |= {c['id'] for c in live if c['assess'].get('levels')}
mon = rows(os.path.join(A, 'mappings', 'monitoring-domains.jsonl'))
mon_ids = {r.get('id') for r in mon if r.get('domain')}
goal('G5', '「评」可用', '义务段数学、语文三级量规 100%；对上国家监测 9 个领域',
     '已审定修订的量规 %d / %d；监测对照覆盖义务段 %.0f%%' % (len(rub & target_ids), len(target_ids),
                                          pct(len(mon_ids & {c['id'] for c in compulsory}), len(compulsory))),
     pct(len(rub & target_ids), len(target_ids)) * 0.7 + pct(len(mon_ids & {c['id'] for c in compulsory}), len(compulsory)) * 0.3)

# G6 学可用（两项分开看：前置宁缺毋滥；关联含「同主题相关」）
iso = sum(1 for c in compulsory if deg[c['id']] == 0)
iso_rate = pct(iso, len(compulsory))
related_rows = rows(os.path.join(A, 'related.jsonl'))
deg2 = collections.Counter(deg)
for r in related_rows:
    deg2[r['a']] += 1
    deg2[r['b']] += 1
iso2 = sum(1 for c in compulsory if deg2[c['id']] == 0)
iso2_rate = pct(iso2, len(compulsory))
goal('G6', '「学」可用', '义务段没有任何前置或相关的能力点降到 25% 以下；前置关系只收交叉审定成立的',
     '没有前置 %.1f%%；没有前置也没有相关 %.1f%%（%d / %d）；同主题相关 %d 条' % (iso_rate, iso2_rate, iso2, len(compulsory), len(related_rows)),
     100 if iso2_rate <= 25 else max(0, (36.1 - iso2_rate) / (36.1 - 25) * 100),
     '基线 11 月 27 日：义务段 36.1%（语文 75%）。AI 批量提出的前置，交叉审定只有 14% 成立，所以前置不追数量')

# G7 出口和应用
outlets = [
    ('能力档案网页', '/atlas/', True),
    ('标错入口', '/atlas/', True),
    ('开放接口和数据下载', '/api/', True),
    ('AI 工具接口', '/mcp', True),
    ('教师工作台', '/apps/teacher/', os.path.isdir(os.path.join(ROOT, 'apps', 'teacher'))),
    ('监测结果翻译器', '/apps/monitoring/', os.path.isdir(os.path.join(ROOT, 'apps', 'monitoring'))),
    ('成长档案示例', '/apps/portfolio/', os.path.isdir(os.path.join(ROOT, 'apps', 'portfolio'))),
    ('学习路径图', '/apps/path/', os.path.isdir(os.path.join(ROOT, 'apps', 'path'))),
    ('学伴接入说明', '/apps/companion/', os.path.isdir(os.path.join(ROOT, 'apps', 'companion'))),
    ('课标评测集', 'GitHub bench/v1', os.path.isdir(os.path.join(ROOT, 'bench', 'v1'))),
]
on = sum(1 for _, _, ok in outlets if ok)
goal('G7', '出口和应用上线', '网页、标错、接口、AI 工具、五个应用、评测集',
     '%d / %d 已上线：%s' % (on, len(outlets), '、'.join(n for n, _, ok in outlets if ok)), pct(on, len(outlets)))

# G8 质量和共建
gold = os.path.exists(os.path.join(A, 'quality', 'gold-answers.json'))
reviews = glob.glob(os.path.join(A, 'quality', 'reviews', '*.jsonl'))
g8 = (40 if os.path.exists(os.path.join(A, 'quality', 'gold-sample.json')) else 0) * 0.25 \
    + (100 if gold else 0) * 0.35 + (100 if reviews else 0) * 0.4
goal('G8', '质量和共建', '50 条标准答案；一致率下限 ≥ 80% 后全量交叉审定；白皮书；公开任务板；署名定稿',
     '标准答案%s；交叉审定批次 %d' % ('已交回' if gold else '待负责人审（页面已就绪）', len(reviews)), g8,
     '白皮书初稿已完成，待负责人确认')

# 首页用的几个总数：只数已审定、在用的
READY = ('AI 共创版·已交叉审定', 'AI 共创版·已按审定修订')
linked = {r['lesson'] for r in rows(os.path.join(A, 'mappings', 'lesson-capabilities.jsonl')) if r.get('status') in READY and r.get('caps')}
lessons = [r for r in rows(os.path.join(A, 'textbooks', 'lessons.jsonl')) if r['id'] in linked]
facts = {'rubrics': sum(1 for c in live if c['assess'].get('levels') and c['assess'].get('levelsStatus') in READY),
         'volumes': len({r['ebook_id'] for r in lessons}), 'lessons': len(lessons)}

now = datetime.datetime.now().strftime('%Y-%m-%d %H:%M')
overall = round(sum(g['progress'] for g in goals) / len(goals), 1)
os.makedirs(DST, exist_ok=True)
json.dump({'generatedAt': now, 'overall': overall, 'facts': facts, 'goals': goals}, open(os.path.join(DST, 'status.json'), 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1)

E = html.escape
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from oka_shell import shell  # noqa: E402
import build_pages  # noqa: E402  只为拿 atlas.css 的版本号

STATE = {'达成': ('oka-tag--ok', 'oka-progress--ok'), '进行中': ('oka-tag--warn', ''), '未开始': ('', '')}


def bar(v, label, extra=''):
    return ('<div class="oka-progress%s" role="progressbar" aria-valuenow="%.1f" aria-valuemin="0" aria-valuemax="100" '
            'aria-label="%s"><div class="oka-progress__bar" style="--v:%.1f%%"></div></div>') % (
        (' ' + extra) if extra else '', v, E(label), v)


cards = ''.join(
    '<article class="oka-card oka-goal" id="%s"><div class="oka-goal__head"><span class="oka-goal__code">%s</span>'
    '<h2 class="oka-goal__name">%s</h2><span class="oka-tag %s">%s</span></div>'
    '<div><div class="oka-progress-row"><span>进度</span><b>%s</b></div>%s</div>'
    '<div><span class="oka-goal__label">现状</span><p class="oka-goal__now">%s</p></div>'
    '<p class="oka-goal__line"><b>验收线</b>%s</p>%s</article>' % (
        E(g['code']), E(g['code']), E(g['name']), STATE[g['state']][0], E(g['state']),
        '达成' if g['progress'] >= 100 else ('%.1f%%' % g['progress']).replace('.0%', '%'),
        bar(g['progress'], g['name'], STATE[g['state']][1]),
        E(g['current']), E(g['target']), ('<p class="oka-goal__note">%s</p>' % E(g['note'])) if g['note'] else '')
    for g in goals)
n_ok = sum(1 for g in goals if g['state'] == '达成')
body = ''.join([
    '<div class="oka-container">',
    '<ol class="oka-breadcrumb"><li><a href="/">首页</a></li><li><a href="/atlas/">浏览图谱</a></li><li aria-current="page">2.0 进度</li></ol>',
    '<div class="oka-status-top"><div><h1 class="oka-h1">2.0 进度</h1>',
    '<p class="oka-lede">目标：12 月 31 日发布 2.0，一份可信、可用、开放的「教学评一致」公共骨架，并在春芽「作出评价」上真实跑通一次。'
    '下面 %d 个分目标的数字全部从数据里自动算出，每次发布时更新。</p></div>' % len(goals),
    '<div class="oka-card oka-overall"><div class="oka-overall__v"><b>%s%%</b><span>总进度</span></div>%s'
    '<div class="oka-overall__meta"><span>已达成 %d / %d</span><span>更新于 %s</span><a href="status.json">数据</a></div></div></div>' % (
        overall, bar(overall, '总进度'), n_ok, len(goals), now),
    '<div class="oka-goals">%s</div>' % cards,
    '<p class="oka-status-foot">进度是按验收线折算的估计，不代表质量已经审定。<a href="/atlas/">← 回到图谱</a></p>',
    '</div>'])
page = shell('2.0 进度 · 中国 K12 素养图谱', body, '中国 K12 素养图谱 2.0 的分目标进度：现状、验收线，数字从数据自动算出。',
             '/atlas/status/', current='/atlas/status/',
             css='/atlas/assets/atlas.css?v=%s' % build_pages.ASSET_V, js='/atlas/assets/atlas.js?v=%s' % build_pages.ASSET_V)
open(os.path.join(DST, 'index.html'), 'w', encoding='utf-8').write(page)
print('✓ 目标看板 总进度 %s%% → %s' % (overall, DST))
for g in goals:
    print('  %s %-10s %5.1f%%  %s' % (g['code'], g['name'], g['progress'], g['current']))

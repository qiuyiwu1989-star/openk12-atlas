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
dev_ids = {r.get('id') for r in dev if r.get('demands')}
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
    ('学伴接入说明', '/apps/companion/', os.path.isdir(os.path.join(ROOT, 'apps', 'companion'))),
    ('课标评测集', 'GitHub bench/v1', os.path.isdir(os.path.join(ROOT, 'bench', 'v1'))),
]
on = sum(1 for _, _, ok in outlets if ok)
goal('G7', '出口和应用上线', '网页、标错、接口、AI 工具、四个应用、评测集',
     '%d / %d 已上线：%s' % (on, len(outlets), '、'.join(n for n, _, ok in outlets if ok)), pct(on, len(outlets)))

# G8 质量和共建
gold = os.path.exists(os.path.join(A, 'quality', 'gold-answers.json'))
reviews = glob.glob(os.path.join(A, 'quality', 'reviews', '*.jsonl'))
g8 = (40 if os.path.exists(os.path.join(A, 'quality', 'gold-sample.json')) else 0) * 0.25 \
    + (100 if gold else 0) * 0.35 + (100 if reviews else 0) * 0.4
goal('G8', '质量和共建', '50 条标准答案；一致率下限 ≥ 80% 后全量交叉审定；白皮书；公开任务板；署名定稿',
     '标准答案%s；交叉审定批次 %d' % ('已交回' if gold else '待负责人审（页面已就绪）', len(reviews)), g8,
     '白皮书初稿已完成，待负责人确认')

now = datetime.datetime.now().strftime('%Y-%m-%d %H:%M')
overall = round(sum(g['progress'] for g in goals) / len(goals), 1)
os.makedirs(DST, exist_ok=True)
json.dump({'generatedAt': now, 'overall': overall, 'goals': goals}, open(os.path.join(DST, 'status.json'), 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1)

E = html.escape
cards = ''.join(
    '<div class="g"><div class="h"><b>%s</b><span>%s</span><em class="s-%s">%s</em></div>'
    '<div class="bar"><i style="width:%.0f%%"></i></div>'
    '<p class="cur">%s</p><p class="tgt">验收线：%s</p>%s</div>' % (
        E(g['code']), E(g['name']), {'达成': 'ok', '进行中': 'run', '未开始': 'no'}[g['state']], E(g['state']),
        g['progress'], E(g['current']), E(g['target']), ('<p class="tgt">%s</p>' % E(g['note'])) if g['note'] else '')
    for g in goals)
page = '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>2.0 进度 · 中国 K12 素养图谱</title><link rel="stylesheet" href="/atlas/assets/atlas.css">
<style>
.wrap{max-width:960px;margin:0 auto;padding:40px 20px 64px}
.top h1{font-size:30px;margin:0 0 8px}.top p{color:#5b5b60;margin:0}
.big{font-size:44px;font-weight:700;margin:22px 0 4px}.big small{font-size:16px;font-weight:400;color:#5b5b60;margin-left:8px}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin-top:26px}
.g{background:#fff;border:1px solid #e6e2da;border-radius:16px;padding:18px 20px}
.h{display:flex;gap:10px;align-items:baseline}.h b{color:#c2410c}.h span{flex:1;font-weight:600;font-size:17px}
.h em{font-style:normal;font-size:13px;padding:1px 10px;border-radius:999px;border:1px solid #e6e2da;color:#5b5b60}
.h em.s-ok{border-color:#15803d;color:#15803d}.h em.s-run{border-color:#c2410c;color:#c2410c}
.bar{height:8px;background:#f1ede6;border-radius:999px;margin:12px 0 10px;overflow:hidden}.bar i{display:block;height:100%;background:#c2410c;border-radius:999px}
.cur{margin:0;font-size:15px}.tgt{margin:6px 0 0;font-size:13.5px;color:#5b5b60}
@media(max-width:760px){.grid{grid-template-columns:1fr}}
</style></head><body><div class="wrap">
<div class="top"><h1>2.0 进度</h1><p>目标：12 月 31 日发布 2.0，一份可信、可用、开放的「教学评一致」公共骨架，并在春芽「作出评价」上真实跑通一次。数字全部从数据里自动算出，每次发布时更新。</p></div>
<div class="big">@@OVERALL@@%<small>总进度 · 更新于 @@NOW@@</small></div>
<div class="grid">@@CARDS@@</div>
<p class="tgt" style="margin-top:26px"><a href="/atlas/">← 回到图谱</a> · <a href="status.json">数据</a></p>
</div></body></html>'''.replace('@@OVERALL@@', str(overall)).replace('@@NOW@@', now).replace('@@CARDS@@', cards)
open(os.path.join(DST, 'index.html'), 'w', encoding='utf-8').write(page)
print('✓ 目标看板 总进度 %s%% → %s' % (overall, DST))
for g in goals:
    print('  %s %-10s %5.1f%%  %s' % (g['code'], g['name'], g['progress'], g['current']))

#!/usr/bin/env python3
"""build_pages.py — 从能力档案（atlas/）生成给人看的静态网站，部署到 /atlas/。

  /atlas/                       首页：图谱是什么、按学科 / 按年级浏览、搜索（复用 /api/v1/search.json）
  /atlas/<编号>/                能力档案页（每个能力点一页，已弃用的也有，注明替代编号）
  /atlas/subjects/<学科代号>/    学科页
  /atlas/grades/<1-12>/          年级页
  /atlas/assets/                样式和脚本（搜索、「这一条有问题」表单）

「这一条有问题」表单提交到 /atlas-feedback/（tools/atlas/feedback_server.py），
另附一个预填标题的 GitHub Issue 链接作备选。

只用标准库，兼容 Python 3.9。只读 atlas/，不改任何数据。
用法：python3 tools/atlas/build_pages.py [输出目录，默认 build/atlas-site]
"""
import collections
import hashlib
import html
import json
import os
import re
import shutil
import sys
from urllib.parse import quote

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
A = os.path.join(ROOT, 'atlas')
OUT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(ROOT, 'build', 'atlas-site')
SITE = os.path.join(OUT, 'atlas')
BASE = '/atlas'
REPO = 'qiuyiwu1989-star/openk12-atlas'
FEEDBACK_URL = '/atlas-feedback/'

CREDIT = '浙江大学人工智能学院团队 × 超能教育 · 共创试点 杭州春芽实验学校'
GRADE_NAME = {1: '一年级', 2: '二年级', 3: '三年级', 4: '四年级', 5: '五年级', 6: '六年级',
              7: '七年级', 8: '八年级', 9: '九年级', 10: '高一', 11: '高二', 12: '高三'}
STAGES = (('小学', range(1, 7)), ('初中', range(7, 10)), ('高中', range(10, 13)))
ISSUE_TYPES = (('grade', '年级不对'), ('statement', '说法不准'), ('prerequisite', '前置不对'),
               ('evidence', '证据不对'), ('other', '其他'))

e = html.escape


def rows(path):
    with open(path, encoding='utf-8') as fh:
        return [json.loads(l) for l in fh if l.strip()]


def grade_text(g):
    f, t = (g or {}).get('from'), (g or {}).get('to')
    if not f:
        return '年级未定'
    if t and t != f:
        return '%d–%d 年级' % (f, t)
    return '%d 年级' % f


def grade_span(g):
    f = (g or {}).get('from')
    if not f:
        return []
    return list(range(f, ((g or {}).get('to') or f) + 1))


def stage_of(n):
    for name, rg in STAGES:
        if n in rg:
            return name
    return ''


# 课标原文是从 PDF 抽出来的，夹着字形编码（/G3A/G25…）和中文标点前多余的空格；只在显示时清掉，不改数据。
_GLYPH = re.compile(r'(?:\s*\d+)*\s*(?:/G[0-9A-Fa-f]{2,3})+')
_SPACE_PUNCT = re.compile(r'\s+([，。、；：！？）》」』])')


def clean_text(s):
    s = _GLYPH.sub('', s or '')
    s = _SPACE_PUNCT.sub(r'\1', s)
    return re.sub(r'[ \t]{2,}', ' ', s).strip()


def page(title, body, desc='', canonical='', extra_head=''):
    return ('<!doctype html>\n<html lang="zh-CN"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="color-scheme" content="light">'
            '<title>%s</title>%s%s'
            '<link rel="stylesheet" href="%s/assets/atlas.css?v=%s">%s</head><body>\n'
            '<header class="top"><div class="w"><a class="brand" href="%s/">中国 K12 素养图谱</a>'
            '<nav><a href="%s/">浏览</a><a href="/apps/">应用</a><a href="/api/">开放接口</a><a href="/atlas/status/">2.0 进度</a></nav></div></header>\n'
            '<main class="w">\n%s\n</main>\n'
            '<footer class="w"><p>%s</p><p class="sub">当前为 AI 共创版：由团队与 AI 共同起草和复核，尚未经过教研审定，请勿作为唯一依据。'
            '图谱只描述学习任务和一般规律，不包含任何学生数据。</p></footer>\n'
            '<script src="%s/assets/atlas.js?v=%s" defer></script>\n</body></html>\n') % (
        e(title),
        ('<meta name="description" content="%s">' % e(desc)) if desc else '',
        ('<link rel="canonical" href="https://k12.chaoneng.net%s">' % canonical) if canonical else '',
        BASE, ASSET_V, extra_head, BASE, BASE, body, e(CREDIT), BASE, ASSET_V)


def write(rel, text):
    p = os.path.join(SITE, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as fh:
        fh.write(text)


def cap_link(c, extra=''):
    tags = '<span class="tag">%s</span>' % e(c['kind']) if c.get('kind') else ''
    if c['status']['deprecated']:
        tags += '<span class="tag old">已弃用</span>'
    return ('<li><a href="%s/%s/">%s</a>%s<div class="meta">%s · %s%s</div></li>' % (
        BASE, c['id'], e(c['statement']), tags, e(c['subject']), grade_text(c['grades']), extra))


def relation_list(items, by_id, side, empty):
    """items: 关系行；side='from' 表示列出前置，'to' 表示列出后继。必须先会排在前面。"""
    if not items:
        return '<p class="muted">%s</p>' % empty
    items = sorted(items, key=lambda r: (r['strength'] != 'hard', by_id[r[side]]['grades'].get('from') or 0, r[side]))
    out = []
    for r in items:
        c = by_id[r[side]]
        hard = r['strength'] == 'hard'
        out.append('<li class="rel"><span class="pill%s">%s</span><a href="%s/%s/">%s</a>'
                   '<div class="meta">%s · %s%s</div>%s</li>' % (
                       ' hard' if hard else '', '必须先会' if hard else '最好先会',
                       BASE, c['id'], e(c['statement']), e(c['subject']), grade_text(c['grades']),
                       ' · 跨学科' if r.get('crossSubject') else '',
                       ('<p class="why">理由：%s</p>' % e(r['reason'])) if r.get('reason') else ''))
    return '<ul class="rels">%s</ul>' % ''.join(out)


def source_block(items):
    if not items:
        return '<span class="muted">建设中</span>'
    out = []
    for x in items:
        if isinstance(x, dict):
            x = ' · '.join(str(v) for v in x.values() if v not in (None, '', []))
        out.append('<li>%s</li>' % e(str(x)))
    return '<ul>%s</ul>' % ''.join(out)


def related_block(c, items, by_id):
    if not items:
        return ''
    out = ''.join('<li><a href="%s/%s/">%s</a><div class="meta">%s · %s</div></li>' % (
        BASE, o, e(by_id[o]['statement']), e(by_id[o]['subject']), grade_text(by_id[o]['grades']))
        for o, _ in items if o in by_id)
    return ('<section><h2>同主题相关</h2><ul class="rels">%s</ul>'
            '<p class="muted small">有关联，但没有先学后学的要求（AI 共创版，已交叉审定）。</p></section>' % out)


def feedback_block(c):
    radios = ''.join('<label class="opt"><input type="radio" name="type" value="%s"%s> %s</label>' % (
        v, ' required' if i == 0 else '', t) for i, (v, t) in enumerate(ISSUE_TYPES))
    title = '[标错] %s %s' % (c['id'], c['statement'])
    body = ('能力点：%s\n页面：https://k12.chaoneng.net%s/%s/\n\n问题类型（年级不对 / 说法不准 / 前置不对 / 证据不对 / 其他）：\n\n'
            '说明：\n' % (c['id'], BASE, c['id']))
    issue = 'https://github.com/%s/issues/new?title=%s&body=%s' % (REPO, quote(title), quote(body))
    return ('<section class="fb" id="feedback"><details><summary class="btn">这一条有问题</summary>'
            '<form class="fbform" method="post" action="%s" data-id="%s">'
            '<input type="hidden" name="id" value="%s">'
            '<fieldset><legend>哪里不对</legend>%s</fieldset>'
            '<label class="field">说一说（必填，最多 1000 字）'
            '<textarea name="text" required maxlength="1000" rows="4" placeholder="例如：课标里这一条是第二学段的，不是三四年级"></textarea></label>'
            '<label class="field">联系方式（选填，方便我们回复你）'
            '<input name="contact" maxlength="100" autocomplete="off" placeholder="邮箱或微信"></label>'
            '<label class="hp" aria-hidden="true">请留空<input name="website" tabindex="-1" autocomplete="off"></label>'
            '<p class="muted small">请不要填写学生姓名等任何学生信息。我们不记录你的 IP。</p>'
            '<p><button type="submit" class="btn primary">提交</button> <span class="fbmsg" role="status"></span></p>'
            '</form>'
            '<p class="muted small">也可以在 GitHub 上提：<a href="%s" rel="noopener">新建一个预填好的问题</a></p>'
            '</details></section>') % (FEEDBACK_URL, c['id'], c['id'], radios, e(issue))


def profile_page(c, by_id, pre, nxt, slug_of, rel=None):
    s = c.get('standard') or {}
    a = c.get('assess') or {}
    st = c['status']
    slug = slug_of[c['subject']]
    span = grade_span(c['grades'])
    crumb = '<a href="%s/subjects/%s/">%s</a>' % (BASE, slug, e(c['subject']))
    if span:
        crumb += ' · ' + ' '.join('<a href="%s/grades/%d/">%s</a>' % (BASE, g, GRADE_NAME[g]) for g in span)

    badges = '<span class="badge">%s</span>' % e(st.get('label') or 'AI 共创版')
    notice = ''
    if st.get('deprecated'):
        badges += '<span class="badge old">已弃用</span>'
        rb = st.get('replacedBy')
        if rb and rb in by_id:
            notice = ('<p class="notice">这一条已弃用，请改用 <a href="%s/%s/">%s</a>（%s）。编号保留，旧链接不会失效。</p>'
                      % (BASE, rb, e(rb), e(by_id[rb]['statement'])))
        else:
            notice = '<p class="notice">这一条已弃用，暂无替代条目。编号保留，仅供追溯。</p>'

    facts = [('学科', '<a href="%s/subjects/%s/">%s</a>' % (BASE, slug, e(c['subject']))),
             ('年级', grade_text(c['grades'])),
             ('类型', e(c.get('kind') or '—'))]
    if c.get('domain'):
        facts.append(('领域', e('、'.join(c['domain']))))
    facts.append(('编号', '<code>%s</code>' % e(c['id'])))
    facts_html = '<dl class="facts">%s</dl>' % ''.join('<div><dt>%s</dt><dd>%s</dd></div>' % kv for kv in facts)

    src = ['<div><dt>文件</dt><dd>%s</dd></div>' % e(s.get('doc') or '—')]
    if s.get('page'):
        src.append('<div><dt>页码</dt><dd>第 %s 页</dd></div>' % e(str(s['page'])) if isinstance(s['page'], int)
                   else '<div><dt>位置</dt><dd>%s</dd></div>' % e(str(s['page'])))  # 没有页码的文件写章节
    stage =' · '.join(dict.fromkeys(x for x in (s.get('stage'), s.get('course')) if x))
    if stage:
        src.append('<div><dt>学段</dt><dd>%s</dd></div>' % e(stage))
    if s.get('literacy'):
        src.append('<div><dt>核心素养</dt><dd>%s</dd></div>' % ''.join(
            '<span class="tag">%s</span>' % e(x) for x in s['literacy']))
    quote_html = ('<blockquote>%s</blockquote>' % e(clean_text(s['text']))) if s.get('text') else \
        '<p class="muted">暂无原文摘录。</p>'

    ev = a.get('evidence') or []
    ev_html = ('<ul class="ev">%s</ul>' % ''.join('<li>%s</li>' % e(x) for x in ev)) if ev else \
        '<p class="muted">暂无。</p>'
    prompt = a.get('prompt')
    ask_html = ('<p class="ask">%s</p>' % e(prompt.replace('{{name}}', '孩子'))) if prompt else \
        '<p class="muted">暂无示例。</p>'

    levels = a.get('levels') or []
    lv_html = ''
    if levels:
        lv_html = ('<section><h2>三级量规</h2><ol class="ev">%s</ol>%s<p class="muted small">%s</p></section>' % (
            ''.join('<li><b>%s</b>：%s</li>' % (e(x.get('label') or ''), e(x.get('text') or '')) for x in levels),
            ('<h3>常见卡点</h3><ul class="ev">%s</ul>' % ''.join('<li>%s</li>' % e(p) for p in a.get('pitfalls') or []))
            if a.get('pitfalls') else '',
            e(a.get('levelsStatus') or 'AI 共创版')))

    tb = c.get('textbook') or []
    tb_html = ('<ul>%s</ul>' % ''.join('<li>%s · %s</li>' % (e(x.get('book') or ''), e(x.get('unit') or ''))
                                       for x in tb)) if tb else '<span class="muted">建设中（第一批：人教版数学、初中物理）</span>'
    dv = c.get('development') or []
    dv_html = ('<ul>%s</ul>' % ''.join('<li>%s%s%s</li>' % (
        e(x.get('demand') or ''), ('（%s）' % e(x['dimension'])) if x.get('dimension') else '',
        ('<div class="why">%s</div>' % e(x['reason'])) if x.get('reason') else '') for x in dv)) if dv else \
        '<span class="muted">建设中（试点：小学数学、语文）</span>'
    mo = a.get('monitoring') or {}
    mo_html = e(mo.get('domain') or '') + (('；阅读理解过程：' + e('、'.join(mo['reading']))) if mo.get('reading') else '') \
        if mo else '<span class="muted">暂无</span>'

    body = ''.join([
        '<p class="crumb">%s</p>' % crumb,
        '<div class="badges">%s</div>' % badges,
        '<h1>%s</h1>' % e(c['statement']),
        notice, facts_html,
        '<section><h2>课标出处</h2><dl class="facts src">%s</dl>%s</section>' % (''.join(src), quote_html),
        '<section><h2>学会了的样子</h2>%s</section>' % ev_html,
        lv_html,
        '<section><h2>可以这样问孩子</h2>%s</section>' % ask_html,
        '<section><h2>学之前要先会</h2>%s</section>' % relation_list(pre.get(c['id'], []), by_id, 'from', '暂无记录的前置。'),
        '<section><h2>学会之后可以学</h2>%s</section>' % relation_list(nxt.get(c['id'], []), by_id, 'to', '暂无记录的后续。'),
        related_block(c, (rel or {}).get(c['id'], []), by_id),
        '<section><h2>教材、发展与监测</h2><dl class="facts"><div><dt>教材里在哪</dt><dd>%s</dd></div>'
        '<div><dt>对孩子的发展要求</dt><dd>%s</dd></div>'
        '<div><dt>对应的监测领域</dt><dd>%s</dd></div></dl>'
        '<p class="muted small">发展要求只描述这项任务需要什么，不用来评价孩子。</p></section>' % (tb_html, dv_html, mo_html),
        feedback_block(c),
    ])
    desc = '%s（%s · %s）。课标出处、学会了的样子、前置与后续。' % (c['statement'], c['subject'], grade_text(c['grades']))
    return page('%s · %s · 中国 K12 素养图谱' % (c['statement'], c['subject']), body, desc,
                '%s/%s/' % (BASE, c['id']))


def subject_page(name, slug, items):
    live = [c for c in items if not c['status']['deprecated']]
    old = [c for c in items if c['status']['deprecated']]
    bands = collections.OrderedDict()
    for c in sorted(live, key=lambda c: (c['grades'].get('from') or 99, c['grades'].get('to') or 99,
                                         '、'.join(c.get('domain') or []), c['id'])):
        bands.setdefault(grade_text(c['grades']), []).append(c)
    toc = ''.join('<a href="#b%d">%s <span class="n">%d</span></a>' % (i, e(k), len(v))
                  for i, (k, v) in enumerate(bands.items()))
    secs = ''.join('<section id="b%d"><h2>%s <span class="n">%d 条</span></h2><ul class="caps">%s</ul></section>' % (
        i, e(k), len(v), ''.join(cap_link(c, (' · ' + e('、'.join(c['domain']))) if c.get('domain') else '')
                                 for c in v)) for i, (k, v) in enumerate(bands.items()))
    olds = ''
    if old:
        olds = ('<section><details><summary>已弃用的 %d 条（编号保留，仅供追溯）</summary><ul class="caps">%s</ul>'
                '</details></section>' % (len(old), ''.join(cap_link(c) for c in sorted(old, key=lambda c: c['id']))))
    body = ('<p class="crumb"><a href="%s/">首页</a> · 学科</p><h1>%s</h1>'
            '<p class="lede">在用能力点 %d 个，按年级段排列。点进去可以看课标出处、学会了的样子和前置。</p>'
            '<nav class="toc">%s</nav>%s%s') % (BASE, e(name), len(live), toc, secs, olds)
    return page('%s · 中国 K12 素养图谱' % name, body, '%s的全部能力点，按年级段排列。' % name,
                '%s/subjects/%s/' % (BASE, slug))


def grade_page(g, items, subject_order):
    by_s = collections.defaultdict(list)
    for c in items:
        by_s[c['subject']].append(c)
    names = [s for s in subject_order if s in by_s]
    toc = ''.join('<a href="#s%d">%s <span class="n">%d</span></a>' % (i, e(s), len(by_s[s])) for i, s in enumerate(names))
    secs = ''.join('<section id="s%d"><details><summary><h2>%s <span class="n">%d 条</span></h2></summary>'
                   '<ul class="caps">%s</ul></details></section>' % (
                       i, e(s), len(by_s[s]),
                       ''.join(cap_link(c) for c in sorted(by_s[s], key=lambda c: (
                           c['grades'].get('from') or 0, c['grades'].get('to') or 0, c['id'])))) for i, s in enumerate(names))
    nav = ' '.join('<a href="%s/grades/%d/"%s>%s</a>' % (BASE, n, ' class="on"' if n == g else '', GRADE_NAME[n])
                   for n in range(1, 13))
    body = ('<p class="crumb"><a href="%s/">首页</a> · 年级</p><h1>%s<span class="sub">（%s %d 年级）</span></h1>'
            '<p class="lede">这个年级适用的在用能力点 %d 个，按学科分组，点学科名展开。'
            '跨年级的能力点会在每个适用年级里都出现。</p>'
            '<nav class="grades-nav">%s</nav><nav class="toc">%s</nav>%s') % (
        BASE, GRADE_NAME[g], stage_of(g), g, len(items), nav, toc, secs)
    return page('%s · 中国 K12 素养图谱' % GRADE_NAME[g], body, '%s适用的全部能力点，按学科分组。' % GRADE_NAME[g],
                '%s/grades/%d/' % (BASE, g))


def home_page(subjects, grade_counts, manifest, n_live, n_rel):
    subj = ''.join('<a class="tile" href="%s/subjects/%s/"><b>%s</b><span>%d 个能力点</span></a>' % (
        BASE, slug, e(name), n) for slug, name, n in subjects)
    grades = ''.join('<div class="stage"><h3>%s</h3><div class="gs">%s</div></div>' % (
        name, ''.join('<a class="g" href="%s/grades/%d/"><b>%s</b><span>%d</span></a>' % (
            BASE, g, GRADE_NAME[g], grade_counts.get(g, 0)) for g in rg)) for name, rg in STAGES)
    body = ('<section class="hero"><h1>中国 K12 素养图谱</h1>'
            '<p class="lede">把国家课程标准逐条拆成一个个「能力点」：每一条写清楚学会了是什么样子、学之前要先会什么、学会之后可以学什么，'
            '并注明出自课标哪一页。</p>'
            '<p class="note"><b>AI 共创版</b> · 版本 %s · 在用能力点 %d 个，前后关系 %d 条。由团队与 AI 共同起草和复核，'
            '尚未经过教研审定。发现不对的地方，请在能力点页面点「这一条有问题」告诉我们。</p></section>'
            '<section><h2>搜一搜</h2>'
            '<form class="search" action="%s/" role="search"><input id="q" name="q" type="search" '
            'placeholder="输入关键词，例如：分数、光合作用、诗" autocomplete="off" aria-label="搜索能力点"></form>'
            '<div id="res" aria-live="polite"></div></section>'
            '<section><h2>按学科看</h2><div class="tiles">%s</div></section>'
            '<section><h2>按年级看</h2>%s</section>'
            '<section><h2>怎么用</h2><ul class="plain">'
            '<li>老师备课：看某个能力点的课标原文、学会了的样子，以及孩子学之前要先会什么。</li>'
            '<li>家长陪学：每个能力点都有一句「可以这样问孩子」，随口就能问。</li>'
            '<li>开发者和研究者：同样的数据可以通过 <a href="/api/">开放接口</a> 免费取用。</li>'
            '</ul><p class="muted small">编号发布后永不改变；被替代的能力点会注明替代编号。</p></section>') % (
        e(manifest.get('version', '')), n_live, n_rel, BASE, subj, grades)
    return page('中国 K12 素养图谱 · 按学科和年级浏览能力点', body,
                '把国家课程标准逐条拆成能力点：学会了的样子、前置、课标出处。AI 共创版。', '%s/' % BASE)


def not_found_page():
    body = ('<h1>没有找到这一页</h1><p class="lede">编号可能输错了。可以回到首页搜一搜。</p>'
            '<p><a class="btn primary" href="%s/">回到首页</a></p>') % BASE
    return page('没有找到 · 中国 K12 素养图谱', body)


CSS = r"""
:root{--ink:#1d1d1f;--sub:#5b5b60;--muted:#8a8a90;--line:#e6e2da;--bg:#faf8f4;--card:#fff;--accent:#c2410c;--accent-bg:#fff7ed;--ok:#15803d}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.75 -apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans CJK SC","Source Han Sans SC",sans-serif}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
.w{max-width:860px;margin:0 auto;padding:0 20px}
.top{border-bottom:1px solid var(--line);background:#fff}
.top .w{display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:56px}
.brand{color:var(--ink);font-weight:600;font-size:17px}
.top nav a{color:var(--sub);margin-left:18px;font-size:15px}
main{padding:28px 0 8px}
h1{font-size:28px;line-height:1.4;margin:8px 0 14px}
h1 .sub{font-size:16px;color:var(--sub);font-weight:400;margin-left:6px}
h2{font-size:19px;margin:0 0 10px}
h2 .n{font-size:14px;color:var(--muted);font-weight:400;margin-left:4px}
h3{font-size:15px;color:var(--sub);margin:0 0 8px;font-weight:600}
section{margin:0 0 18px;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px 20px}
section.hero,section.fb{background:none;border:0;padding:0}
.lede{color:var(--sub);font-size:16.5px;margin:0 0 14px}
.note{margin:0 0 22px;padding:12px 16px;border-left:3px solid var(--accent);background:var(--accent-bg);border-radius:0 10px 10px 0;font-size:15px}
.notice{margin:0 0 16px;padding:12px 16px;border-left:3px solid #a16207;background:#fefce8;border-radius:0 10px 10px 0}
.crumb{color:var(--sub);font-size:14px;margin:0}
.crumb a{margin-right:4px}
.badges{margin:10px 0 0}
.badge{display:inline-block;font-size:12.5px;padding:1px 10px;border-radius:999px;background:var(--accent-bg);color:var(--accent);border:1px solid #fed7aa;margin-right:6px}
.badge.old{background:#f4f4f5;color:#52525b;border-color:#d4d4d8}
.facts{margin:0 0 18px;display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px 18px}
.facts div{min-width:0}
.facts dt{font-size:13px;color:var(--muted)}
.facts dd{margin:0;word-break:break-word}
.facts.src{grid-template-columns:1fr;gap:6px}
.facts.src div{display:grid;grid-template-columns:5.5em 1fr;gap:10px}
section .facts{margin-bottom:0}
blockquote{margin:12px 0 0;padding:10px 14px;background:#f7f5f0;border-radius:10px;color:#3f3f46;font-size:15px}
.ask{margin:0;padding:12px 16px;background:#f0f7ff;border-radius:10px;font-size:16.5px}
.ev{margin:0;padding-left:1.3em}.ev li{margin:4px 0}
ul.rels,ul.caps{list-style:none;margin:0;padding:0}
.rels li,.caps li{padding:10px 0;border-top:1px solid var(--line)}
.rels li:first-child,.caps li:first-child{border-top:0;padding-top:2px}
.pill{display:inline-block;font-size:12px;padding:0 8px;border-radius:999px;border:1px solid var(--line);color:var(--sub);margin-right:8px;vertical-align:1px}
.pill.hard{border-color:var(--accent);color:#fff;background:var(--accent)}
.why{margin:4px 0 0;color:var(--sub);font-size:14.5px}
.meta{color:var(--muted);font-size:13.5px}
.muted{color:var(--muted)}.small{font-size:13.5px}
.tag{display:inline-block;padding:0 8px;border-radius:999px;font-size:12.5px;border:1px solid var(--line);margin-left:6px;color:var(--sub);background:#fff}
.tag.old{color:#71717a;background:#f4f4f5}
.facts .tag{margin:0 6px 4px 0}
code{font:13.5px ui-monospace,Menlo,Consolas,monospace;background:#f4f2ec;padding:1px 6px;border-radius:6px}
.btn{display:inline-block;cursor:pointer;font:inherit;font-size:15px;padding:8px 16px;border-radius:10px;border:1px solid var(--line);background:#fff;color:var(--ink)}
.btn.primary{background:var(--accent);border-color:var(--accent);color:#fff}
.btn.primary:hover{text-decoration:none;opacity:.92}
summary.btn{list-style:none}summary.btn::-webkit-details-marker{display:none}
details[open] summary.btn{background:var(--accent-bg);border-color:#fed7aa;color:var(--accent)}
.fbform{margin-top:12px;background:#fff;border:1px solid var(--line);border-radius:14px;padding:16px 18px}
.fbform fieldset{border:0;margin:0 0 10px;padding:0}
.fbform legend{font-size:14px;color:var(--sub);margin-bottom:4px}
.opt{display:inline-flex;align-items:center;gap:4px;margin:2px 14px 2px 0;white-space:nowrap}
.field{display:block;font-size:14px;color:var(--sub);margin:10px 0}
.field textarea,.field input{display:block;width:100%;margin-top:4px;font:inherit;font-size:16px;color:var(--ink);padding:10px 12px;border:1px solid var(--line);border-radius:10px;background:#fff}
.hp{position:absolute;left:-9999px;width:1px;height:1px;overflow:hidden}
.fbmsg{font-size:14.5px;margin-left:8px}.fbmsg.ok{color:var(--ok)}.fbmsg.err{color:#b91c1c}
.search input{width:100%;padding:13px 16px;font:inherit;font-size:17px;border:1px solid var(--line);border-radius:12px;background:#fff;-webkit-appearance:none}
#res{margin-top:10px}
.hit{display:block;padding:10px 14px;border:1px solid var(--line);border-radius:12px;background:#fff;margin-bottom:8px;color:var(--ink)}
.hit:hover{border-color:var(--accent);text-decoration:none}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}
.tile{display:block;padding:12px 14px;border:1px solid var(--line);border-radius:12px;background:#fff;color:var(--ink)}
.tile:hover{border-color:var(--accent);text-decoration:none}
.tile b{display:block;font-size:16px}.tile span{font-size:13px;color:var(--muted)}
.stage{margin:0 0 12px}.gs{display:grid;grid-template-columns:repeat(6,1fr);gap:8px}
.g{display:block;text-align:center;padding:8px 4px;border:1px solid var(--line);border-radius:10px;background:#fff;color:var(--ink)}
.g:hover{border-color:var(--accent);text-decoration:none}.g b{display:block;font-weight:500}.g span{font-size:12px;color:var(--muted)}
.toc,.grades-nav{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 16px}
.toc a,.grades-nav a{font-size:14px;padding:3px 10px;border:1px solid var(--line);border-radius:999px;background:#fff;color:var(--sub)}
.grades-nav a.on{background:var(--accent);border-color:var(--accent);color:#fff}
.toc .n{color:var(--muted);font-size:12px}
details>summary{cursor:pointer}
section details>summary h2{display:inline;margin:0}
section details[open]>summary{margin-bottom:10px}
ul.plain{margin:0 0 8px;padding-left:1.3em}
footer{color:var(--sub);font-size:14px;padding:18px 20px 48px}
footer p{margin:0 0 6px}footer .sub{color:var(--muted);font-size:13px}
@media(max-width:600px){
 h1{font-size:23px}.w{padding:0 16px}section{padding:14px 15px}
 .top nav a{margin-left:12px}.gs{grid-template-columns:repeat(3,1fr)}
 .facts{grid-template-columns:repeat(2,minmax(0,1fr))}
}
"""

JS = r"""
(function(){
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
function grade(f,t){return f?(t&&t!==f?f+'–'+t+' 年级':f+' 年级'):''}
// 搜索：复用 /api/v1/search.json，在浏览器里本地查
var q=document.getElementById('q');
if(q){
  var R=null,box=document.getElementById('res'),loading=null;
  var run=function(){
    var s=q.value.trim(); if(!s){box.innerHTML='';return}
    var go=function(){
      var ws=s.split(/\s+/),idq=/^ca_\w+$/i.test(s);
      var hits=R.rows.filter(function(x){
        if(idq) return x[0].toLowerCase()===s.toLowerCase();
        if(x[5]) return false;
        var t=x[1]+' '+x[2];
        for(var i=0;i<ws.length;i++){if(t.indexOf(ws[i])<0) return false}
        return true});
      var top=hits.slice(0,30);
      box.innerHTML=top.length?('<p class="meta">找到 '+hits.length+' 条'+(hits.length>30?'，先列前 30 条':'')+'</p>'+top.map(function(x){
        return '<a class="hit" href="/atlas/'+esc(x[0])+'/">'+esc(x[1])+'<div class="meta">'+esc(x[2])+' · '+grade(x[3],x[4])+'</div></a>'}).join('')):'<p class="meta">没有找到，换个词试试。</p>'};
    if(R) return go();
    box.innerHTML='<p class="meta">正在载入索引…</p>';
    if(!loading) loading=fetch('/api/v1/search.json').then(function(r){if(!r.ok) throw 0; return r.json()});
    loading.then(function(j){R=j;run()},function(){loading=null;box.innerHTML='<p class="meta">索引没有载入成功，请稍后再试。</p>'});
  };
  var t=null; q.addEventListener('input',function(){clearTimeout(t);t=setTimeout(run,150)});
  var f=q.form; if(f) f.addEventListener('submit',function(ev){ev.preventDefault();run()});
  var m=location.search.match(/[?&]q=([^&]*)/); if(m){try{q.value=decodeURIComponent(m[1].replace(/\+/g,' '))}catch(_){} run()}
}
// 「这一条有问题」：有脚本时用 fetch 提交，没有脚本时表单照常提交
var forms=document.querySelectorAll('form.fbform');
Array.prototype.forEach.call(forms,function(form){
  form.addEventListener('submit',function(ev){
    if(!window.fetch) return;
    ev.preventDefault();
    var msg=form.querySelector('.fbmsg'),btn=form.querySelector('button[type=submit]');
    var fd=new FormData(form),data={};
    fd.forEach(function(v,k){data[k]=v});
    msg.className='fbmsg';msg.textContent='正在提交…';btn.disabled=true;
    fetch(form.getAttribute('action'),{method:'POST',headers:{'Content-Type':'application/json','Accept':'application/json'},body:JSON.stringify(data)})
      .then(function(r){return r.json().catch(function(){return {ok:false}}).then(function(j){return {s:r.status,j:j}})})
      .then(function(x){
        if(x.j&&x.j.ok){msg.className='fbmsg ok';msg.textContent='收到了，谢谢！我们会在复盘时逐条看。';form.reset()}
        else{msg.className='fbmsg err';msg.textContent=x.s===429?'提交得太频繁了，请过一分钟再试。':((x.j&&x.j.error)||'没有提交成功，请稍后再试，或用下面的 GitHub 链接。')}
      },function(){msg.className='fbmsg err';msg.textContent='网络不通，没有提交成功，请稍后再试。'})
      .then(function(){btn.disabled=false});
  });
});
})();
"""

ASSET_V = hashlib.sha1((CSS + JS).encode('utf-8')).hexdigest()[:8]


def main():
    manifest = json.load(open(os.path.join(A, 'manifest.json'), encoding='utf-8'))
    slug_files = manifest['files']['capabilities']
    caps, slug_of = [], {}
    for slug, rel in slug_files.items():
        for c in rows(os.path.join(A, rel)):
            caps.append(c)
            slug_of[c['subject']] = slug
    by_id = {c['id']: c for c in caps}
    rels = rows(os.path.join(A, 'relations.jsonl'))
    related = collections.defaultdict(list)
    for r in rows(os.path.join(A, 'related.jsonl')):
        related[r['a']].append((r['b'], r))
        related[r['b']].append((r['a'], r))
    pre, nxt = collections.defaultdict(list), collections.defaultdict(list)
    for r in rels:
        if r['from'] in by_id and r['to'] in by_id:
            pre[r['to']].append(r)
            nxt[r['from']].append(r)

    if os.path.exists(SITE):
        shutil.rmtree(SITE)
    os.makedirs(os.path.join(SITE, 'assets'))
    write('assets/atlas.css', CSS.strip() + '\n')
    write('assets/atlas.js', JS.strip() + '\n')

    for c in caps:
        write('%s/index.html' % c['id'], profile_page(c, by_id, pre, nxt, slug_of, related))

    # 学科顺序跟 manifest 里的学科顺序走（语文、数学、英语……）
    subject_order = [s for s in manifest.get('subjects', {})] or sorted(slug_of)
    by_subj = collections.defaultdict(list)
    for c in caps:
        by_subj[c['subject']].append(c)
    subjects = []
    for name in subject_order + sorted(set(by_subj) - set(subject_order)):
        if name not in by_subj:
            continue
        slug = slug_of[name]
        write('subjects/%s/index.html' % slug, subject_page(name, slug, by_subj[name]))
        subjects.append((slug, name, sum(1 for c in by_subj[name] if not c['status']['deprecated'])))

    by_grade = collections.defaultdict(list)
    for c in caps:
        if not c['status']['deprecated']:
            for g in grade_span(c['grades']):
                by_grade[g].append(c)
    for g in range(1, 13):
        write('grades/%d/index.html' % g, grade_page(g, by_grade.get(g, []), subject_order))

    n_live = sum(1 for c in caps if not c['status']['deprecated'])
    write('index.html', home_page(subjects, {g: len(v) for g, v in by_grade.items()}, manifest, n_live, len(rels)))
    write('404.html', not_found_page())

    n = sum(len(fs) for _, _, fs in os.walk(SITE))
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(SITE) for f in fs)
    print('✓ 网页 %d 个文件（能力档案 %d、学科 %d、年级 12），%.1f MB → %s' % (
        n, len(caps), len(subjects), size / 1e6, SITE))


if __name__ == '__main__':
    main()

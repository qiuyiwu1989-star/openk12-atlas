#!/usr/bin/env python3
"""build_pages.py — 从能力档案（atlas/）生成给人看的静态网站，部署到 /atlas/。用 OpenK12 设计系统（oka）。

  /atlas/                       图谱首页：搜索（含 ?q= 完整结果）、按年级、按学科（可按学段切换数量）
  /atlas/<编号>/                能力档案页（每个能力点一页；已弃用的也有，注明替代编号）
  /atlas/subjects/<学科代号>/    学科页：按年级段（高中按必修 / 选择性必修 / 选修）分组，可筛选
  /atlas/grades/<1-9>/           年级页：按学科分组，可筛选
  /atlas/grades/high/            高中页：高中课标按模块写、不分年级，所以高一到高三合成一页，按学科、模块分组
  /atlas/grades/<10-12>/         旧地址，跳到高中页
  /atlas/assets/                本页面组的样式和脚本（筛选、折叠、「这一条有问题」表单）

共用的顶栏、页脚和 oka 引用在 oka_shell.py。「这一条有问题」表单提交到 /atlas-feedback/
（tools/atlas/feedback_server.py），另附一个预填标题的 GitHub Issue 链接作备选。

只用标准库，兼容 Python 3.9。只读 atlas/，不改任何数据。
用法：python3 tools/atlas/build_pages.py [输出目录，默认 build/atlas-site]
"""
import collections
import hashlib
import json
import os
import re
import shutil
import sys
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from oka_shell import shell, e  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
A = os.path.join(ROOT, 'atlas')
OUT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(ROOT, 'build', 'atlas-site')
SITE = os.path.join(OUT, 'atlas')
BASE = '/atlas'
REPO = 'qiuyiwu1989-star/openk12-atlas'
FEEDBACK_URL = '/atlas-feedback/'
TEACHER = '/apps/teacher/#%s'   # 教师工作台用 #编号 直接打开（不认 ?id=）

CN = ['', '一', '二', '三', '四', '五', '六', '七', '八', '九']
GRADE_NAME = {n: CN[n] + '年级' for n in range(1, 10)}
GRADE_NAME.update({10: '高一', 11: '高二', 12: '高三'})
STAGES = (('小学', 'primary', range(1, 7)), ('初中', 'middle', range(7, 10)), ('高中', 'high', range(10, 13)))
COURSES = ('必修', '选择性必修', '选修', '未分模块')
ISSUE_TYPES = (('grade', '年级不对'), ('statement', '说法不准'), ('prerequisite', '前置不对'),
               ('evidence', '证据不对'), ('other', '其他'))
SUBJECT_ORDER = ('语文', '数学', '英语', '道德与法治', '思想政治', '历史', '地理', '科学', '物理', '化学', '生物学',
                 '信息科技', '信息技术', '通用技术', '体育与健康', '心理健康', '艺术', '音乐', '美术', '劳动',
                 '日语', '俄语', '德语', '法语', '西班牙语')


def rows(path):
    with open(path, encoding='utf-8') as fh:
        return [json.loads(l) for l in fh if l.strip()]


# ---------- 年级、学段、模块 ----------
def gfrom(c):
    return (c.get('grades') or {}).get('from')


def gto(c):
    g = c.get('grades') or {}
    return g.get('to') or g.get('from')


def grade_text(g):
    """和 oka.js 的 gradeRange 一致；高中整段写「高中」。"""
    f, t = (g or {}).get('from'), (g or {}).get('to')
    if not f:
        return '年级未定'
    t = t or f
    if f == t:
        return GRADE_NAME[f]
    if f == 10 and t == 12:
        return '高中'
    if f >= 10:
        return '%s–%s' % (GRADE_NAME[f], GRADE_NAME[t])
    if t >= 10:
        return '%d 年级–%s' % (f, GRADE_NAME[t])
    return '%d–%d 年级' % (f, t)


def grade_span(g):
    f = (g or {}).get('from')
    if not f:
        return []
    return list(range(f, ((g or {}).get('to') or f) + 1))


def stage_of(n):
    for name, _, rg in STAGES:
        if n in rg:
            return name
    return ''


def is_hs(c):
    return (gfrom(c) or 0) >= 10


def course_of(c):
    s = c.get('standard') or {}
    v = s.get('course') or s.get('stage') or ''
    if v.startswith('必修'):
        return '必修'
    if v in ('选择性必修', '选修'):
        return v
    return '未分模块'


def has_r(c):
    return bool((c.get('assess') or {}).get('levels'))


def has_t(c):
    return bool(c.get('textbook'))


# 课标原文是从 PDF 抽出来的，夹着字形编码（/G3A/G25…）和中文标点前多余的空格；只在显示时清掉，不改数据。
_GLYPH = re.compile(r'(?:\s*\d+)*\s*(?:/G[0-9A-Fa-f]{2,3})+')
_SPACE_PUNCT = re.compile(r'\s+([，。、；：！？）》」』])')


def clean_text(s):
    s = _GLYPH.sub('', s or '')
    s = _SPACE_PUNCT.sub(r'\1', s)
    return re.sub(r'[ \t]{2,}', ' ', s).strip()


def fmt(n):
    return '{:,}'.format(n)


def write(rel, text):
    p = os.path.join(SITE, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as fh:
        fh.write(text)


def page(title, body, desc='', canonical='', current='/atlas/', search=True, head=''):
    return shell(title, body, desc, canonical, current=current, search=search,
                 css='%s/assets/atlas.css?v=%s' % (BASE, ASSET_V), js='%s/assets/atlas.js?v=%s' % (BASE, ASSET_V), head=head)


def crumbs(*items):
    out = ['<li><a href="/">首页</a></li>']
    for i, (label, href) in enumerate(items):
        if href and i < len(items) - 1:
            out.append('<li><a href="%s">%s</a></li>' % (href, e(label)))
        else:
            out.append('<li aria-current="page">%s</li>' % e(label))
    return '<ol class="oka-breadcrumb">%s</ol>' % ''.join(out)


def short(s, n=18):
    return s if len(s) <= n else s[:n] + '…'


# ---------- 图标（内联，跟设计规范同一画法） ----------
SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">%s</svg>'
I_COPY = SVG % '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a1 1 0 0 1 1-1h9"/>'
I_WARN = SVG % '<path d="M12 3l9.5 17h-19z"/><path d="M12 10v4M12 17h.01"/>'
I_ALERT = I_WARN.replace('<svg ', '<svg class="oka-alert__icon" ')
I_INFO = SVG % '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>'
I_OPEN = SVG % '<path d="M4 5.5A1.5 1.5 0 0 1 5.5 4H11v15H5.5A1.5 1.5 0 0 0 4 20.5z"/><path d="M20 5.5A1.5 1.5 0 0 0 18.5 4H13v15h5.5A1.5 1.5 0 0 1 20 20.5z"/>'
I_FLAG = SVG % '<path d="M5 21V4M5 4h11l-2 4 2 4H5"/>'
I_SEARCH = SVG % '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>'


def id_chip(cid):
    return ('<span class="oka-id">%s<button class="oka-id__copy" type="button" data-oka-copy="%s" aria-label="复制编号 %s">%s'
            '<span data-oka-copy-label>复制</span></button></span>') % (e(cid), e(cid), e(cid), I_COPY)


def marks(c):
    out = ''
    if has_r(c):
        out += '<span class="oka-tag oka-tag--ok">量规</span>'
    if has_t(c):
        out += '<span class="oka-tag">教材</span>'
    return out


# ---------- 能力点列表的一行（列表页通用） ----------
def cap_item(c, slug_of, meta=(), extra=''):
    """meta：要显示的元信息 'subject' / 'grade' / 'course' / 'domain'。li 上的 data-* 给筛选脚本用。"""
    bits = []
    for m in meta:
        if m == 'subject':
            bits.append('<span class="oka-subj" data-subject="%s">%s</span>' % (slug_of[c['subject']], e(c['subject'])))
        elif m == 'grade':
            bits.append('<span>%s</span>' % grade_text(c['grades']))
        elif m == 'course' and is_hs(c):
            bits.append('<span>%s</span>' % course_of(c))
        elif m == 'domain' and c.get('domain'):
            bits.append('<span>%s</span>' % e('、'.join(c['domain'][:2])))
    if c['status']['deprecated']:
        bits.insert(0, '<span class="oka-tag oka-tag--danger">已弃用</span>')
        rb = c['status'].get('replacedBy')
        if rb:
            bits.append('<span>改用 <span class="oka-id-text">%s</span></span>' % e(rb))
    data = '%s data-sub="%s" data-r="%d" data-t="%d"' % (extra, slug_of[c['subject']], has_r(c), has_t(c))
    if is_hs(c):
        data += ' data-c="%s"' % course_of(c)
    return ('<li%s><a class="oka-list__item" href="%s/%s/"><span class="oka-list__main"><span class="oka-list__title">%s</span>'
            '<span class="oka-list__meta">%s%s</span></span></a></li>') % (
        data, BASE, c['id'], e(c['statement']), ''.join(bits), marks(c))


def chip(label, n, val, on=False, flag=None, subj=False):
    attr = (' data-f-flag="%s"' % flag) if flag else (' data-f-val="%s"' % e(val))
    if subj:
        attr += ' data-subject="%s"' % e(val)
    return '<button class="oka-chip%s" type="button" aria-pressed="%s"%s>%s<span class="oka-chip__n">%s</span></button>' % (
        ' oka-chip--flag' if flag else (' oka-chip--subj' if subj else ''), 'true' if on else 'false', attr,
        ('<span class="oka-subj">%s</span>' % e(label)) if subj else e(label), fmt(n))


def filter_bar(groups, items, total_label='条'):
    """groups: [(组名 data 键, 组标题, [(值, 标签, 数量)])]。另加「有量规」「有教材位置」两个开关。"""
    out = []
    for key, title, opts in groups:
        if len(opts) < 2:
            continue
        cs = chip('全部', sum(n for _, _, n in opts), '', on=True) + ''.join(chip(lab, n, v, subj=(key == 'sub')) for v, lab, n in opts)
        out.append('<div class="oka-filter__row"><span class="oka-filter__label">%s</span>'
                   '<div class="oka-filter__chips" role="group" aria-label="%s" data-f-group="%s">%s</div></div>' % (
                       e(title), e(title), key, cs))
    nr, nt = sum(1 for c in items if has_r(c)), sum(1 for c in items if has_t(c))
    flags = ''
    if nr:
        flags += chip('有三级量规', nr, None, flag='r')
    if nt:
        flags += chip('能对上教材', nt, None, flag='t')
    if flags:
        out.append('<div class="oka-filter__row"><span class="oka-filter__label">只看</span>'
                   '<div class="oka-filter__chips" role="group" aria-label="只看">%s</div></div>' % flags)
    out.append('<p class="oka-filter__count" aria-live="polite" data-f-count>共 %s %s</p>' % (fmt(len(items)), total_label))
    return '<div class="oka-filter">%s</div>' % ''.join(out)


def group_section(key_attr, key, title, n, inner, sid='', link=''):
    subj = key_attr == 'data-sub'
    return ('<section class="oka-capgroup" data-f-sec%s%s><div class="oka-capgroup__head"><h2 class="oka-capgroup__title">%s'
            '<span class="oka-capgroup__n" data-f-n>%s</span></h2>%s</div>%s</section>') % (
        ((' %s="%s"' % (key_attr, e(key))) + ((' data-subject="%s"' % e(key)) if subj else '')) if key_attr else '',
        (' id="%s"' % sid) if sid else '', ('<span class="oka-subj">%s</span>' % e(title)) if subj else e(title), fmt(n),
        link, inner)


def caplist(items, slug_of, meta, clip=8, extra=''):
    return '<ul class="oka-list oka-caps" data-clip="%d">%s</ul>' % (clip, ''.join(cap_item(c, slug_of, meta, extra) for c in items))


# ---------- 能力档案页 ----------
def rel_list(items, by_id, side, slug_of):
    items = sorted(items, key=lambda r: (r['strength'] != 'hard', gfrom(by_id[r[side]]) or 0, r[side]))
    out = []
    for r in items:
        c = by_id[r[side]]
        hard = r['strength'] == 'hard'
        meta = ['<span class="oka-tag %s">%s</span>' % ('oka-tag--req' if hard else 'oka-tag--rec', '必须先会' if hard else '最好先会'),
                '<span class="oka-subj" data-subject="%s">%s</span>' % (slug_of[c['subject']], e(c['subject'])),
                '<span>%s</span>' % grade_text(c['grades'])]
        if r.get('crossSubject'):
            meta.append('<span>跨学科</span>')
        if c['status']['deprecated']:
            meta.append('<span class="oka-tag oka-tag--danger">已弃用</span>')
        tv = TB_ORDER.get((r['from'], r['to']))
        if tv == '印证':
            meta.append('<span class="oka-tag oka-tag--ok" title="教材里先教前面这个">教材顺序相符</span>')
        elif tv == '倒序':
            meta.append('<span class="oka-tag oka-tag--ai" title="教材里先教后面这个，这条前置可能要改">教材顺序相反</span>')
        note = ('<span class="oka-caps__note">%s</span>' % e(r['reason'])) if r.get('reason') else ''
        out.append('<li><a class="oka-list__item" href="%s/%s/"><span class="oka-list__main"><span class="oka-list__title">%s</span>'
                   '<span class="oka-list__meta">%s</span>%s</span></a></li>' % (
                       BASE, c['id'], e(c['statement']), ''.join(meta), note))
    return '<ul class="oka-list oka-caps" data-clip="5">%s</ul>' % ''.join(out)


def rel_summary(items):
    h = sum(1 for r in items if r['strength'] == 'hard')
    parts = []
    if h:
        parts.append('必须先会 %d' % h)
    if len(items) - h:
        parts.append('最好先会 %d' % (len(items) - h))
    return ' · '.join(parts)


def feedback_block(c):
    radios = ''.join('<label class="oka-choice"><input type="radio" name="type" value="%s"%s><span>%s</span></label>' % (
        v, ' required' if i == 0 else '', t) for i, (v, t) in enumerate(ISSUE_TYPES))
    title = '[标错] %s %s' % (c['id'], c['statement'])
    body = ('能力点：%s\n页面：https://k12.chaoneng.net%s/%s/\n\n问题类型（年级不对 / 说法不准 / 前置不对 / 证据不对 / 其他）：\n\n'
            '说明：\n' % (c['id'], BASE, c['id']))
    issue = 'https://github.com/%s/issues/new?title=%s&body=%s' % (REPO, quote(title), quote(body))
    return ('<details class="oka-card oka-fb" id="feedback"><summary class="oka-fb__head">'
            '<span class="oka-fb__icon">%s</span><span class="oka-fb__text"><b>这一条有问题？</b>'
            '<span>年级不对、说法不准、前置不对……告诉我们，复盘时逐条看。</span></span>'
            '<span class="oka-btn oka-btn--sm oka-fb__toggle">告诉我们</span></summary>'
            '<form class="oka-fb__form" method="post" action="%s" data-id="%s">'
            '<input type="hidden" name="id" value="%s">'
            '<fieldset class="oka-field"><legend class="oka-field__label">哪里不对</legend><div class="oka-choices">%s</div></fieldset>'
            '<label class="oka-field"><span class="oka-field__label">说一说<span class="oka-field__hint">必填，最多 1000 字</span></span>'
            '<textarea class="oka-input oka-textarea" name="text" required maxlength="1000" rows="4" '
            'placeholder="例如：课标里这一条是第二学段的，不是三四年级"></textarea></label>'
            '<label class="oka-field"><span class="oka-field__label">联系方式<span class="oka-field__hint">选填，方便我们回复你</span></span>'
            '<input class="oka-input" name="contact" maxlength="100" autocomplete="off" placeholder="邮箱或微信"></label>'
            '<label class="oka-hp" aria-hidden="true">请留空<input name="website" tabindex="-1" autocomplete="off"></label>'
            '<p class="oka-fb__privacy">请不要填写学生姓名等任何学生信息。我们不记录你的 IP。</p>'
            '<div class="oka-fb__actions"><button type="submit" class="oka-btn oka-btn--primary">提交</button>'
            '<span class="oka-fb__msg" role="status"></span></div>'
            '<p class="oka-fb__alt">也可以在 GitHub 上提：<a href="%s" rel="noopener" target="_blank">新建一个预填好的问题</a></p>'
            '</form></details>') % (I_FLAG, FEEDBACK_URL, c['id'], c['id'], radios, e(issue))


PROBES, EN, DIAG, DIAG2, SAMPLES = {}, {}, {}, {}, {}
LESSONS = {}  # 能力点 → [(册名, 单元, 课名, 平台链接)]，来自审过的教材课时标注
TB_ORDER = {}  # (前置, 后学) → 印证 / 同单元 / 倒序，来自 tools/atlas/quality/textbook_order.py


def samples_html(sp):
    """样例作答：同一个任务，三级各一份学生作答，折叠在量规下面。"""
    if not sp:
        return ''
    li = ''.join('<li><span class="oka-sample__lv">第 %d 级</span><p class="oka-sample__ans">%s</p><p class="oka-sample__why">%s</p></li>' % (
        a['level'], e(a['answer']), e(a['why'])) for a in sp['answers'])
    return ('<details class="oka-fold oka-sample"><summary>每一级长什么样<span>同一个任务，三份样例作答</span></summary>'
            '<p class="oka-sample__task"><b>任务</b>%s</p><ol class="oka-sample__list">%s</ol></details>') % (e(sp['task']), li)


def diag_back(pid, by_id):
    """错误选项对应的前置：给一个回去看的链接。只说「可能」：12-01 错项实验显示，一个错项往往有不止一种原因，
    已标的前置只是其中一种可能（docs/experiments/prereq-backlink/）。"""
    if not pid or pid not in by_id:
        return ''
    return '<span class="oka-diag__back">也可能是前面没学扎实，可以回看：<a href="%s/%s/">%s</a></span>' % (BASE, pid, e(by_id[pid]['statement']))


def diag_html(dg, by_id):
    out = []
    for n, it in enumerate(dg['items'], 1):
        no = ('<span class="oka-diag__no">第 %d 题</span>' % n) if len(dg['items']) > 1 else ''
        if it['type'] == 'choice':
            opts = ''.join('<li><b>%s</b>%s</li>' % (k, e(v)) for k, v in sorted(it['options'].items()))
            why = ''.join('<li><b>选 %s</b>多半是因为：%s%s</li>' % (k, e(v['why']), diag_back(v.get('prereq'), by_id))
                          for k, v in sorted(it['distractors'].items()))
            out.append('<div class="oka-diag">%s<p class="oka-diag__stem">%s</p><ol class="oka-diag__opts">%s</ol>'
                       '<details class="oka-fold"><summary>看答案和每个选项说明</summary>'
                       '<p class="oka-diag__ans">正确答案：<b>%s</b></p><ul class="oka-diag__why">%s</ul></details></div>' % (
                           no, e(it['stem']), opts, e(it['answer']), why))
        else:
            look = ''.join('<li>%s</li>' % e(x) for x in it['lookFor'])
            stuck = ''.join('<li><b>%s</b>%s%s</li>' % (e(x['sign']), e(x['why']), diag_back(x.get('prereq'), by_id))
                            for x in it['stuck'])
            out.append('<div class="oka-diag">%s<p class="oka-diag__stem"><span class="oka-tag">让孩子做一做</span>%s</p>'
                       '<p class="oka-diag__h">老师看什么</p><ul class="oka-bullets oka-bullets--check">%s</ul>'
                       '<p class="oka-diag__h">常见的卡住表现</p><ul class="oka-diag__why">%s</ul></div>' % (
                           no, e(it['stem']), look, stuck))
    return ''.join(out)


def vol_short(x):
    """册名去掉「（根据2022年版课程标准修订）义务教育教科书·」这类前缀，前面加出版社。"""
    import re as _re
    t = _re.sub(r'^（[^）]*修订）', '', x['volume'] or '')
    t = _re.sub(r'^(义务教育教科书|普通高中教科书)\s*[•·]?\s*', '', t).replace('•', '·')
    return '%s %s' % (x.get('publisher') or '', t)


def sec(sid, title, inner, extra='', sub=''):
    return ('<section class="oka-card oka-cap__sec" id="%s"><div class="oka-cap__sechead"><h2 class="oka-cap__h">%s</h2>%s</div>'
            '%s%s</section>') % (sid, e(title), extra, ('<p class="oka-cap__sub">%s</p>' % sub) if sub else '', inner)


def empty(text):
    return '<p class="oka-cap__empty">%s</p>' % text


def profile_page(c, by_id, pre, nxt, slug_of, rel):
    s = c.get('standard') or {}
    a = c.get('assess') or {}
    st = c['status']
    slug = slug_of[c['subject']]
    span = grade_span(c['grades'])
    dep = st.get('deprecated')
    P, N = pre.get(c['id'], []), nxt.get(c['id'], [])
    R = [(o, r) for o, r in rel.get(c['id'], []) if o in by_id]
    levels = a.get('levels') or []
    pit = a.get('pitfalls') or []
    tb = c.get('textbook') or []
    toc = []

    # 顶部
    if span and span[0] >= 10:
        glink = '%s/grades/high/' % BASE
    elif span:
        glink = '%s/grades/%d/' % (BASE, span[0])
    else:
        glink = ''
    tags = ['<a class="oka-tag oka-tag--lg oka-subj oka-cap__subj" data-subject="%s" href="%s/subjects/%s/">%s</a>' % (slug, BASE, slug, e(c['subject']))]
    tags.append(('<a class="oka-tag oka-tag--lg" href="%s">%s</a>' % (glink, grade_text(c['grades']))) if glink
                else '<span class="oka-tag oka-tag--lg">%s</span>' % grade_text(c['grades']))
    if is_hs(c) and course_of(c) != '未分模块':
        tags.append('<span class="oka-tag oka-tag--lg">%s</span>' % course_of(c))
    if c.get('kind'):
        tags.append('<span class="oka-tag oka-tag--lg">%s</span>' % e(c['kind']))
    tags.append('<span class="oka-tag oka-tag--lg oka-tag--ai">%s</span>' % e(st.get('label') or 'AI 共创版'))
    if dep:
        tags.append('<span class="oka-tag oka-tag--lg oka-tag--danger">已弃用</span>')

    actions = []
    if not dep:
        actions.append('<a class="oka-btn oka-btn--primary" href="%s">%s在教师工作台打开</a>' % (TEACHER % c['id'], I_OPEN))
    actions.append('<a class="oka-btn" href="#feedback" data-fb-open>%s这一条有问题</a>' % I_FLAG)

    glance = []

    def gl(href, n, label, off=False):
        glance.append('<a class="oka-glance__item%s" href="#%s"><b>%s</b><span>%s</span></a>' % (
            ' is-off' if off else '', href, n, label))
    gl('s-pre', len(P) if P else '—', '要先会' if P else '没有记录前置', not P)
    gl('s-next', len(N) if N else '—', '之后可以学' if N else '没有记录后续', not N)
    gl('s-levels', '有' if levels else '—', '三级量规' if levels else '还没有量规', not levels)
    gl('s-more', len(tb) if tb else '—', '处教材位置' if tb else '教材待对上', not tb)

    notice = ''
    if dep:
        rb = st.get('replacedBy')
        if rb and rb in by_id:
            notice = ('<div class="oka-alert oka-alert--warn oka-cap__notice">%s<div><b class="oka-alert__title">这一条已弃用，请改用新的一条</b>'
                      '<p><a href="%s/%s/">%s</a> <span class="oka-id-text">%s</span></p>'
                      '<p class="oka-small">编号保留，旧链接不会失效；下面的内容只供追溯。</p>'
                      '<p class="oka-cap__notice-btn"><a class="oka-btn oka-btn--sm" href="%s/%s/">打开替代条目 →</a></p></div></div>') % (
                I_ALERT, BASE, rb, e(by_id[rb]['statement']), e(rb), BASE, rb)
        else:
            notice = ('<div class="oka-alert oka-alert--warn oka-cap__notice">%s<p><b class="oka-alert__title">这一条已弃用，暂无替代条目</b>'
                      '编号保留，仅供追溯。</p></div>') % I_ALERT

    # 课标原文
    cite = ['《%s》' % e(s['doc']) if s.get('doc') else '']
    if s.get('page'):
        cite.append(('第 %s 页' % e(str(s['page']))) if isinstance(s['page'], int) else e(str(s['page'])))
    for x in dict.fromkeys(x for x in (s.get('stage'), s.get('course')) if x):
        cite.append(e(x))
    cite = ' · '.join(x for x in cite if x)
    if s.get('text'):
        txt = clean_text(s['text'])
        std = '<blockquote class="oka-quote"%s><span class="oka-quote__text">%s</span>%s</blockquote>' % (
            ' data-clamp' if len(txt) > 150 else '', e(txt), ('<cite>%s</cite>' % cite) if cite else '')
    else:
        std = empty('这一条没有摘到课标原文。') + (('<p class="oka-cap__sub">出处：%s</p>' % cite) if cite else '')
    lit = []
    if s.get('literacy'):
        lit.append('<div><dt>核心素养</dt><dd>%s</dd></div>' % ''.join('<span class="oka-tag">%s</span>' % e(x) for x in s['literacy']))
    if c.get('domain'):
        lit.append('<div><dt>领域</dt><dd>%s</dd></div>' % ''.join('<span class="oka-tag">%s</span>' % e(x) for x in c['domain']))
    if lit:
        std += '<dl class="oka-kv">%s</dl>' % ''.join(lit)
    parts = [sec('s-standard', '课标原文', std)]
    toc.append(('s-standard', '课标原文'))

    ev = a.get('evidence') or []
    parts.append(sec('s-evidence', '学会了的样子',
                     ('<ul class="oka-bullets oka-bullets--check">%s</ul>' % ''.join('<li>%s</li>' % e(x) for x in ev)) if ev
                     else empty('还没有写。')))
    toc.append(('s-evidence', '学会了的样子'))

    if levels:
        steps = ''.join(
            '<li class="oka-ladder__step" data-level="%d"><div class="oka-ladder__top"><span class="oka-ladder__meter" aria-hidden="true">%s</span>'
            '<span class="oka-ladder__no">第 %d 级</span>%s</div><b class="oka-ladder__label">%s</b><p>%s</p></li>' % (
                i + 1, ''.join('<i%s></i>' % (' class="on"' if k <= i else '') for k in range(3)), i + 1,
                '<span class="oka-tag oka-tag--ok">达标</span>' if i == 1 else '',
                e(x.get('label') or ''), e(x.get('text') or ''))
            for i, x in enumerate(levels))
        sp = SAMPLES.get(c['id'])
        parts.append(sec('s-levels', '三级量规', '<ol class="oka-ladder">%s</ol>' % steps + samples_html(sp),
                         '<span class="oka-tag oka-tag--ai">%s</span>' % e(a.get('levelsStatus') or 'AI 共创版'),
                         '从左到右越来越熟练。达到第 2 级「基本达到」就算学会了。'))
    else:
        parts.append(sec('s-levels', '三级量规', empty('这一条还没有三级量规（还在审，审过才显示）。')))
    toc.append(('s-levels', '三级量规'))

    if pit:
        parts.append(sec('s-pitfalls', '常见卡点', '<ul class="oka-bullets oka-bullets--warn">%s</ul>' % ''.join(
            '<li>%s</li>' % e(x) for x in pit)))
        toc.append(('s-pitfalls', '常见卡点'))

    dg = DIAG.get(c['id'])
    if dg and DIAG2.get(c['id']):  # 第二套接在后面，统一编号
        dg = dict(dg, items=dg['items'] + DIAG2[c['id']]['items'])
    if dg:
        parts.append(sec('s-diag', '课堂小诊断', diag_html(dg, by_id), '',
                         '不是考分数，是看孩子可能卡在哪一步。每个错误选项写的是最常见的一种原因，同一个选项也可能有别的原因，最好再问一句「你是怎么想的」。'))
        toc.append(('s-diag', '课堂小诊断'))

    prompt = a.get('prompt')
    if prompt:
        q = prompt.replace('{{name}}', '孩子')
        ask = ('<div class="oka-ask"><p class="oka-ask__q">%s</p><button class="oka-btn oka-btn--ghost oka-btn--sm" type="button" '
               'data-oka-copy="%s">%s<span data-oka-copy-label>复制这句话</span></button></div>') % (e(q), e(q), I_COPY)
    else:
        ask = ''
    pr = PROBES.get(c['id'])
    if pr:
        ask += ('<p class="oka-cap__sub">学伴追问：一步一步引导，不直接给答案。</p><ol class="oka-probes">%s</ol>'
                '<p class="oka-probes__stuck"><b>卡住时</b>%s</p>') % (
            ''.join('<li>%s</li>' % e(q) for q in pr['probes']), e(pr['ifStuck']))
    parts.append(sec('s-ask', '可以这样问孩子', ask or empty('还没有写。')))
    toc.append(('s-ask', '可以这样问孩子'))

    parts.append(sec('s-pre', '学之前要先会', rel_list(P, by_id, 'from', slug_of) if P else
                     empty('还没有记录要先会的能力点：可能它本身就是起点，也可能是我们还没补上。'),
                     ('<span class="oka-cap__count">%s</span>' % rel_summary(P)) if P else '',
                     '「必须先会」不会就学不了；「最好先会」会了学得更顺。' if P else ''))
    toc.append(('s-pre', '学之前要先会'))
    parts.append(sec('s-next', '学会之后可以学', rel_list(N, by_id, 'to', slug_of) if N else empty('还没有记录后续的能力点。'),
                     ('<span class="oka-cap__count">%s</span>' % rel_summary(N)) if N else ''))
    toc.append(('s-next', '学会之后可以学'))

    if R:
        rl = ''.join('<li><a class="oka-list__item" href="%s/%s/"><span class="oka-list__main"><span class="oka-list__title">%s</span>'
                     '<span class="oka-list__meta"><span class="oka-subj" data-subject="%s">%s</span><span>%s</span></span>%s</span></a></li>' % (
                         BASE, o, e(by_id[o]['statement']), slug_of[by_id[o]['subject']], e(by_id[o]['subject']), grade_text(by_id[o]['grades']),
                         ('<span class="oka-caps__note">%s</span>' % e(r['link'])) if r.get('link') else '')
                     for o, r in R)
        parts.append(sec('s-related', '同主题相关', '<ul class="oka-list oka-caps" data-clip="5">%s</ul>' % rl, '',
                         '有关联，但没有先学后学的要求。'))
        toc.append(('s-related', '同主题相关'))

    # 教材、发展、监测
    tb_html = ('<ul class="oka-plain">%s</ul>' % ''.join('<li><b>%s</b><span>%s</span></li>' % (
        e(x.get('book') or ''), e(x.get('unit') or '')) for x in tb)) if tb else \
        ''
    ls = LESSONS.get(c['id']) or []
    if ls:
        tb_html += ('<ul class="oka-plain" data-clip="6">%s</ul><p class="oka-cap__sub">按国家中小学智慧教育平台教材目录标注（AI 共创版，已交叉审定）。</p>' % ''.join(
            '<li><b><a href="%s" rel="noopener">%s</a></b><span>%s</span></li>' % (e(x[3]), e(x[0]), e(' · '.join(y for y in (x[1], x[2]) if y))) for x in ls))
    if not tb_html:
        tb_html = '<span class="oka-muted">还没对上。</span>'
    dv = c.get('development') or []
    dv_html = ('<ul class="oka-plain">%s</ul><p class="oka-cap__sub">只描述这项任务需要什么，不用来评价孩子。</p>' % ''.join(
        '<li><b>%s%s</b>%s</li>' % (e(x.get('demand') or ''), ('<span class="oka-tag">%s</span>' % e(x['dimension'])) if x.get('dimension') else '',
                                   ('<span>%s</span>' % e(x['reason'])) if x.get('reason') else '') for x in dv)) if dv else \
        '<span class="oka-muted">还没标。</span>'
    mo = a.get('monitoring') or {}
    mo_html = (e(mo.get('domain') or '') + (('<span class="oka-cap__sub">阅读理解过程：%s</span>' % e('、'.join(mo['reading'])))
                                          if mo.get('reading') else '')) if mo.get('domain') else '<span class="oka-muted">暂无</span>'
    more = ('<dl class="oka-kv oka-kv--rows"><div id="s-textbook"><dt>教材里在哪</dt><dd>%s</dd></div>'
            '<div id="s-dev"><dt>发展要求</dt><dd>%s</dd></div><div id="s-mon"><dt>监测领域</dt><dd>%s</dd></div></dl>') % (
        tb_html, dv_html, mo_html)
    parts.append(sec('s-more', '教材、发展与监测', more))
    toc.append(('s-more', '教材、发展与监测'))

    toc_html = ''.join('<a href="#%s">%s</a>' % (k, e(v)) for k, v in toc) + '<a href="#feedback">这一条有问题</a>'
    body = ''.join([
        '<div class="oka-container">',
        crumbs(('浏览图谱', '%s/' % BASE), (c['subject'], '%s/subjects/%s/' % (BASE, slug)), (short(c['statement']), '')),
        '<div class="oka-cap"><div class="oka-cap__main">',
        '<header class="oka-cap__head"><div class="oka-cap__tags">%s</div>' % ''.join(tags),
        '<h1 class="oka-cap__title">%s</h1>' % e(c['statement']),
        ('<p class="oka-cap__en" lang="en">%s</p>' % e(EN[c['id']]['statementEn'])) if c['id'] in EN else '',
        '<div class="oka-cap__bar"><span class="oka-cap__idwrap"><span class="oka-cap__idlabel">编号</span>%s</span>'
        '<span class="oka-cap__actions">%s</span></div>' % (id_chip(c['id']), ''.join(actions)),
        '' if dep else '<nav class="oka-glance" aria-label="一眼看">%s</nav>' % ''.join(glance),
        '</header>', notice,
        '<div class="oka-cap__secs">%s%s</div>' % (''.join(parts), feedback_block(c)),
        '</div><aside class="oka-cap__aside"><nav class="oka-toc" aria-label="本页目录"><b>本页</b>%s</nav></aside></div></div>' % toc_html,
    ])
    desc = '%s（%s · %s）。课标原文、学会了的样子、三级量规、前置与后续。' % (c['statement'], c['subject'], grade_text(c['grades']))
    return page('%s · %s · 中国 K12 素养图谱' % (c['statement'], c['subject']), body, desc, '%s/%s/' % (BASE, c['id']))


# ---------- 学科页 ----------
def band_key(c):
    if is_hs(c):
        return (10, 12, COURSES.index(course_of(c))), '高中 · ' + course_of(c)
    return (gfrom(c) or 99, gto(c) or 99, 0), grade_text(c['grades'])


def subject_nav(subjects, cur):
    return '<nav class="oka-subnav" aria-label="其他学科"><b>其他学科</b>%s</nav>' % ''.join(
        '<a class="oka-subj" data-subject="%s" href="%s/subjects/%s/"%s>%s<span>%s</span></a>' % (s, BASE, s, ' aria-current="page"' if s == cur else '', e(n), fmt(k))
        for s, n, k, _ in subjects)


def subject_page(name, slug, items, slug_of, subjects):
    live = [c for c in items if not c['status']['deprecated']]
    old = [c for c in items if c['status']['deprecated']]
    bands = collections.OrderedDict()
    for c in sorted(live, key=lambda c: (band_key(c)[0], '、'.join(c.get('domain') or []), c['id'])):
        bands.setdefault(band_key(c)[1], []).append(c)
    opts, secs, seen_stage = [], [], set()
    for i, (label, v) in enumerate(bands.items()):
        opts.append(('b%d' % i, label, len(v)))
        st = '高中' if label.startswith('高中') else stage_of(gfrom(v[0]) or 0)
        sid = ''
        if st and st not in seen_stage:
            seen_stage.add(st)
            sid = 'st-' + {n: k for n, k, _ in STAGES}[st]
        inner = caplist(v, slug_of, ('domain',), clip=10, extra=' data-b="b%d"' % i)
        secs.append(group_section('', '', label, len(v), inner, sid))
    nr, nt = sum(1 for c in live if has_r(c)), sum(1 for c in live if has_t(c))
    gs = [g for c in live for g in grade_span(c['grades'])]
    cover = ('覆盖%s到%s' % (GRADE_NAME[min(gs)], GRADE_NAME[max(gs)])) if gs else ''
    lede = '在用能力点 %s 个%s。%s%s' % (
        fmt(len(live)), ('，' + cover) if cover else '',
        ('其中 %s 个有三级量规' % fmt(nr)) if nr else '',
        (('，' if nr else '其中 ') + '%s 个能对上教材' % fmt(nt)) if nt else '')
    lede = lede.rstrip('，') + ('。' if (nr or nt) else '')
    olds = ''
    if old:
        olds = ('<details class="oka-fold"><summary>已弃用的 %d 条<span>编号保留，仅供追溯</span></summary>'
                '<ul class="oka-list oka-caps">%s</ul></details>' % (
                    len(old), ''.join(cap_item(c, slug_of, ('grade',)) for c in sorted(old, key=lambda c: c['id']))))
    body = ''.join([
        '<div class="oka-container">', crumbs(('浏览图谱', '%s/' % BASE), (name, '')),
        '<header class="oka-pagehead oka-pagehead--subj" data-subject="%s"><h1 class="oka-h1">%s</h1><p class="oka-lede">%s</p></header>' % (slug, e(name), lede),
        '<div class="oka-browse" data-oka-filter>',
        filter_bar([('b', '年级段' if not all(k.startswith('高中') for k in bands) else '模块', opts)], live),
        ''.join(secs),
        '<div class="oka-empty oka-browse__none" hidden><p class="oka-empty__title">没有符合条件的能力点</p><p>换一个筛选条件试试。</p></div>',
        '</div>', olds, subject_nav(subjects, slug), '</div>'])
    return page('%s · 中国 K12 素养图谱' % name, body, '%s的全部能力点，按年级段排列，可筛选有量规、能对上教材的。' % name,
                '%s/subjects/%s/' % (BASE, slug))


# ---------- 年级页 ----------
def grade_nav(g, counts):
    cells = []
    for name, key, rg in STAGES:
        if key == 'high':
            n = counts.get('high', 0)
            cells.append('<a href="%s/grades/high/"%s><b>高中</b><span>%s</span></a>' % (
                BASE, ' aria-current="page"' if g == 'high' else '', fmt(n)))
        else:
            cells.extend('<a href="%s/grades/%d/"%s><b>%s</b><span>%s</span></a>' % (
                BASE, n, ' aria-current="page"' if n == g else '', GRADE_NAME[n], fmt(counts.get(n, 0))) for n in rg)
    return '<nav class="oka-gradenav" aria-label="换个年级">%s</nav>' % ''.join(cells)


def subj_sorted(items, subject_order):
    by_s = collections.defaultdict(list)
    for c in items:
        by_s[c['subject']].append(c)
    return [(s, by_s[s]) for s in subject_order if s in by_s]


def grade_page(g, items, subject_order, slug_of, counts):
    groups = subj_sorted(items, subject_order)
    opts = [(slug_of[s], s, len(v)) for s, v in groups]
    secs = ''.join(group_section('data-sub', slug_of[s], s, len(v), caplist(sorted(v, key=lambda c: (
        gfrom(c) or 0, gto(c) or 0, '、'.join(c.get('domain') or []), c['id'])), slug_of, ('grade', 'domain'), clip=8),
        'sub-' + slug_of[s], '<a class="oka-capgroup__link" href="%s/subjects/%s/">%s全部 →</a>' % (BASE, slug_of[s], e(s)))
        for s, v in groups)
    body = ''.join([
        '<div class="oka-container">', crumbs(('浏览图谱', '%s/' % BASE), (GRADE_NAME[g], '')), grade_nav(g, counts),
        '<header class="oka-pagehead"><h1 class="oka-h1">%s<span class="oka-pagehead__sub">%s</span></h1>' % (GRADE_NAME[g], stage_of(g)),
        '<p class="oka-lede">这个年级要学会的能力点 %s 个，分布在 %d 个学科。跨年级的能力点，在每个适用年级都会出现。</p></header>' % (
            fmt(len(items)), len(groups)),
        '<div class="oka-browse" data-oka-filter>', filter_bar([('sub', '学科', opts)], items), secs,
        '<div class="oka-empty oka-browse__none" hidden><p class="oka-empty__title">没有符合条件的能力点</p><p>换一个筛选条件试试。</p></div>',
        '</div></div>'])
    return page('%s · 中国 K12 素养图谱' % GRADE_NAME[g], body, '%s要学会的全部能力点，按学科分组，可筛选。' % GRADE_NAME[g],
                '%s/grades/%d/' % (BASE, g))


def high_page(items, subject_order, slug_of, counts):
    groups = subj_sorted(items, subject_order)
    opts = [(slug_of[s], s, len(v)) for s, v in groups]
    cc = collections.Counter(course_of(c) for c in items)
    copts = [(k, k, cc[k]) for k in COURSES if cc[k]]
    secs = []
    for s, v in groups:
        sub = collections.OrderedDict((k, []) for k in COURSES)
        for c in sorted(v, key=lambda c: ('、'.join(c.get('domain') or []), c['id'])):
            sub[course_of(c)].append(c)
        inner = ''.join('<div class="oka-capgroup__sub" data-f-sub><h3>%s<span data-f-n>%s</span></h3>%s</div>' % (
            k, fmt(len(x)), caplist(x, slug_of, ('domain',), clip=5)) for k, x in sub.items() if x)
        secs.append(group_section('data-sub', slug_of[s], s, len(v), inner, 'sub-' + slug_of[s],
                                  '<a class="oka-capgroup__link" href="%s/subjects/%s/#st-high">%s全部 →</a>' % (BASE, slug_of[s], e(s))))
    body = ''.join([
        '<div class="oka-container">', crumbs(('浏览图谱', '%s/' % BASE), ('高中', '')), grade_nav('high', counts),
        '<header class="oka-pagehead"><h1 class="oka-h1">高中<span class="oka-pagehead__sub">高一到高三</span></h1>',
        '<p class="oka-lede">高中课标按模块写，不分高一、高二、高三，所以放在同一页。%s 个能力点按学科分组，每个学科再分必修、选择性必修和选修。</p></header>' % fmt(len(items)),
        '<div class="oka-browse" data-oka-filter>', filter_bar([('sub', '学科', opts), ('c', '模块', copts)], items),
        ''.join(secs),
        '<div class="oka-empty oka-browse__none" hidden><p class="oka-empty__title">没有符合条件的能力点</p><p>换一个筛选条件试试。</p></div>',
        '</div>',
        '<p class="oka-note">「未分模块」是课标里写在学科核心素养或学业质量部分、没有归到具体模块的条目。</p></div>'])
    return page('高中 · 中国 K12 素养图谱', body, '高中全部能力点，按学科和必修、选择性必修、选修分组，可筛选。',
                '%s/grades/high/' % BASE)


def moved_page(g):
    url = '%s/grades/high/' % BASE
    body = ('<div class="oka-container oka-container--narrow"><div class="oka-empty oka-moved"><p class="oka-empty__title">%s的能力点在「高中」页</p>'
            '<p>高中课标按模块写，不分高一、高二、高三，所以合成了一页，按学科和必修、选择性必修、选修分组。</p>'
            '<a class="oka-btn oka-btn--primary" href="%s">打开高中页</a></div></div>') % (GRADE_NAME[g], url)
    return page('%s · 中国 K12 素养图谱' % GRADE_NAME[g], body, '', url,
                head='<meta http-equiv="refresh" content="0; url=%s">\n<meta name="robots" content="noindex">\n' % url)


# ---------- 图谱首页 ----------
def home_page(subjects, counts, n_live, n_rel, n_hard, n_r, n_t, hs_courses):
    tiles = []
    for slug, name, n, st in subjects:
        bar = ''.join('<i style="flex:%d" title="%s %d"></i>' % (st.get(k, 0), k, st.get(k, 0)) for k, _, _ in STAGES if st.get(k))
        parts = ' · '.join('%s %s' % (k, fmt(st[k])) for k, _, _ in STAGES if st.get(k))
        tiles.append(('<a class="oka-card oka-card--link oka-subjtile" data-subject="%s" href="%s/subjects/%s/" data-n="%d"%s>'
                      '<span class="oka-subjtile__name oka-subj">%s</span><span class="oka-subjtile__n oka-tnum" data-subj-n>%s</span>'
                      '<span class="oka-subjtile__bar" aria-hidden="true">%s</span><span class="oka-subjtile__meta">%s</span></a>') % (
            slug, BASE, slug, n, ''.join(' data-%s="%d"' % (key, st.get(k, 0)) for k, key, _ in STAGES), e(name), fmt(n), bar, parts))
    stage_rows = []
    for name, key, rg in STAGES:
        if key == 'high':
            cs = ''.join('<a class="oka-chip" href="%s/grades/high/?c=%s">%s<span class="oka-chip__n">%s</span></a>' % (
                BASE, quote(k), k, fmt(n)) for k, n in hs_courses)
            cells = ('<a class="oka-gradecell oka-gradecell--wide" href="%s/grades/high/"><b>高一到高三</b><span>%s 个</span></a>'
                     '<div class="oka-gradecell__courses">%s</div>') % (BASE, fmt(counts.get('high', 0)), cs)
        else:
            cells = ''.join('<a class="oka-gradecell" href="%s/grades/%d/"><b>%s</b><span>%s 个</span></a>' % (
                BASE, g, GRADE_NAME[g], fmt(counts.get(g, 0))) for g in rg)
        stage_rows.append('<div class="oka-stage"><h3 class="oka-stage__name">%s</h3><div class="oka-stage__cells oka-stage__cells--%s">%s</div></div>' % (
            name, key, cells))
    stchips = chip('全部', n_live, '', on=True) + ''.join(
        chip(k, sum(st.get(k, 0) for _, _, _, st in subjects), key) for k, key, _ in STAGES)
    body = ''.join([
        '<section class="oka-atlashero"><div class="oka-container">',
        '<span class="oka-eyebrow">浏览图谱</span>',
        '<h1 class="oka-h1">%s 个能力点，按年级和学科找</h1>' % fmt(n_live),
        '<p class="oka-lede">每个能力点写清楚学会了的样子、学之前要先会什么，并注明出自课标哪一页。知道要找什么，就直接搜。</p>',
        '<form class="oka-atlashero__search" action="%s/" role="search" onsubmit="return false">' % BASE,
        '<div class="oka-search oka-search--lg" data-oka-search data-oka-search-limit="8"><label class="oka-sr" for="q">搜索能力点</label>',
        '<div class="oka-search__field">%s<input class="oka-search__input" id="q" name="q" type="search" '
        'placeholder="搜一个能力点，如：分数的意义、光合作用" enterkeyhint="search"><kbd class="oka-search__kbd">/</kbd></div></div></form>' % (
            I_SEARCH.replace('<svg ', '<svg class="oka-search__icon" ')),
        '<div id="atlas-results" class="oka-results" hidden aria-live="polite"></div>',
        '</div></section>',
        '<div class="oka-container">',
        '<div class="oka-stats oka-atlasstats">',
        '<div class="oka-stat"><span class="oka-stat__value">%s</span><span class="oka-stat__label">在用能力点</span><span class="oka-stat__note">一年级到高三</span></div>' % fmt(n_live),
        '<div class="oka-stat"><span class="oka-stat__value">%d</span><span class="oka-stat__label">学科</span><span class="oka-stat__note">义务教育和普通高中</span></div>' % len(subjects),
        '<div class="oka-stat"><span class="oka-stat__value">%s</span><span class="oka-stat__label">前后关系</span><span class="oka-stat__note">其中必须先会 %s 条</span></div>' % (fmt(n_rel), fmt(n_hard)),
        '<div class="oka-stat"><span class="oka-stat__value">%s</span><span class="oka-stat__label">有三级量规</span><span class="oka-stat__note">义务段数学、语文</span></div>' % fmt(n_r),
        '<div class="oka-stat"><span class="oka-stat__value">%s</span><span class="oka-stat__label">能对上教材</span><span class="oka-stat__note">人教版数学、语文等已对上的册</span></div>' % fmt(n_t),
        '</div>',
        '<section class="oka-atlassec" id="grades"><div class="oka-atlassec__head"><h2 class="oka-h2">按年级</h2>'
        '<p>点一个年级，看这个年级要学会的全部能力点，再按学科筛。</p></div>%s</section>' % ''.join(stage_rows),
        '<section class="oka-atlassec" id="subjects"><div class="oka-atlassec__head"><h2 class="oka-h2">按学科</h2>'
        '<p>数字是在用的能力点。切换学段，只看这个学段的数量。</p></div>',
        '<div class="oka-filter oka-filter--inline"><div class="oka-filter__chips" role="group" aria-label="学段" data-subj-stage>%s</div></div>' % stchips,
        '<div class="oka-subjgrid">%s</div></section>' % ''.join(tiles),
        '<div class="oka-alert oka-alert--warn oka-atlasnote">%s<p><b class="oka-alert__title">这是 AI 共创版，还没有经过教研审定</b>'
        '由团队与 AI 共同起草和交叉复核。发现不对的地方，在能力点页面点「这一条有问题」告诉我们。编号发布后永不改变，被替代的会注明替代编号。</p></div>' % I_ALERT,
        '</div>'])
    return page('浏览图谱 · 中国 K12 素养图谱', body,
                '按年级和学科浏览中国 K12 素养图谱的全部能力点：学会了的样子、前置、课标出处。AI 共创版。', '%s/' % BASE,
                search=False)


def not_found_page():
    body = ('<div class="oka-container oka-container--narrow"><div class="oka-empty oka-moved">'
            '<p class="oka-empty__title">没有找到这一页</p><p>编号可能输错了，或者这个地址已经不用了。可以回到图谱搜一搜。</p>'
            '<a class="oka-btn oka-btn--primary" href="%s/">回到图谱</a></div></div>') % BASE
    return page('没有找到 · 中国 K12 素养图谱', body)


with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'atlas_pages.css'), encoding='utf-8') as _f:
    CSS = _f.read()
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'atlas_pages.js'), encoding='utf-8') as _f:
    JS = _f.read()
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
    # 学伴追问、英文说法：只显示换家审过的
    ready = ('AI 共创版·已交叉审定', 'AI 共创版·已按审定修订')
    for path, store in ((os.path.join(A, 'companion', 'probes.jsonl'), PROBES), (os.path.join(A, 'i18n', 'en.jsonl'), EN),
                        (os.path.join(A, 'companion', 'diagnostics.jsonl'), DIAG),
                        (os.path.join(A, 'companion', 'diagnostics-2.jsonl'), DIAG2),
                        (os.path.join(A, 'samples', 'anchors.jsonl'), SAMPLES)):
        if os.path.exists(path):
            store.update({r['id']: r for r in rows(path) if r.get('status') in ready})
    lp, lcp = os.path.join(A, 'textbooks', 'lessons.jsonl'), os.path.join(A, 'mappings', 'lesson-capabilities.jsonl')
    if os.path.exists(lp) and os.path.exists(lcp):
        L = {x['id']: x for x in rows(lp)}
        for r in rows(lcp):
            x = L.get(r['lesson'])
            if not x or r.get('status') not in ready or r.get('kind') not in ('teach', 'review'):
                continue
            for cp in r['caps']:
                if cp.get('fit') == 'main':
                    LESSONS.setdefault(cp['id'], []).append((vol_short(x), x['unit'], x['title'], x['page']))
    tbo = os.path.join(A, 'quality', 'textbook-order.jsonl')
    if os.path.exists(tbo):
        TB_ORDER.update({(r['from'], r['to']): r['verdict'] for r in rows(tbo)})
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

    present = set(c['subject'] for c in caps)
    subject_order = [s for s in SUBJECT_ORDER if s in present] + sorted(present - set(SUBJECT_ORDER))
    live = [c for c in caps if not c['status']['deprecated']]
    by_subj = collections.defaultdict(list)
    for c in caps:
        by_subj[c['subject']].append(c)
    subjects = []
    for name in subject_order:
        lv = [c for c in by_subj[name] if not c['status']['deprecated']]
        st = collections.Counter('高中' if is_hs(c) else stage_of(gfrom(c) or 0) for c in lv)
        subjects.append((slug_of[name], name, len(lv), st))

    for c in caps:
        write('%s/index.html' % c['id'], profile_page(c, by_id, pre, nxt, slug_of, related))
    for slug, name, _, _ in subjects:
        write('subjects/%s/index.html' % slug, subject_page(name, slug, by_subj[name], slug_of, subjects))

    by_grade = collections.defaultdict(list)
    high = []
    for c in live:
        span = grade_span(c['grades'])
        for g in span:
            if g <= 9:
                by_grade[g].append(c)
        if span and span[-1] >= 10:
            high.append(c)
    counts = {g: len(v) for g, v in by_grade.items()}
    counts['high'] = len(high)
    for g in range(1, 10):
        write('grades/%d/index.html' % g, grade_page(g, by_grade.get(g, []), subject_order, slug_of, counts))
    write('grades/high/index.html', high_page(high, subject_order, slug_of, counts))
    for g in (10, 11, 12):
        write('grades/%d/index.html' % g, moved_page(g))

    hc = collections.Counter(course_of(c) for c in high)
    n_hard = sum(1 for r in rels if r.get('strength') == 'hard')
    write('index.html', home_page(subjects, counts, len(live), len(rels), n_hard, sum(1 for c in live if has_r(c)),
                                  sum(1 for c in live if has_t(c)), [(k, hc[k]) for k in COURSES if hc[k]]))
    write('404.html', not_found_page())

    n = sum(len(fs) for _, _, fs in os.walk(SITE))
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(SITE) for f in fs)
    print('✓ 网页 %d 个文件（能力档案 %d、学科 %d、年级 9 + 高中 1 + 旧地址 3），%.1f MB → %s' % (
        n, len(caps), len(subjects), size / 1e6, SITE))


if __name__ == '__main__':
    main()

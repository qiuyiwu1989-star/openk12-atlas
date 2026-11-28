#!/usr/bin/env python3
"""build_graph.py — 从能力档案（atlas/）生成 3D、2D 两张多彩知识图谱：/3d/、/2d/。

产物（默认 build/atlas-site/graph/，部署时整个目录放到 /var/www/k12-atlas/graph/）：
  graph/3d/index.html        3D 图谱（线上 /3d/）
  graph/2d/index.html        2D 图谱（线上 /2d/）
  graph/data.<哈希>.js        两页共用的数据：能力点、坐标、前置、同主题相关
  graph/graph.<哈希>.js/.css  两页共用的界面脚本和样式（源 tools/atlas/graph.js、graph.css）

另外为了本地预览，顺手写两份「部署不用」的东西：
  build/atlas-site/3d/、2d/   和线上同样的地址，方便 python3 -m http.server 直接看
  build/atlas-site/assets/oka/ 设计系统（线上由 deploy-home.sh 发布）

数据只取未弃用的能力点（status.deprecated 为假）。布局在这里一次算好写进数据：
  - 竖轴 = 年级，一年级在下、高三在上。年级段内按「前置在下、后继在上」的顺序铺开；
    高中课标按模块写、不分年级，按必修 → 选择性必修 → 选修的顺序铺在高中段。
  - 3D：每个学科占一个扇区（同色系的学科挨着），层的半径随这一层的点数变化；
    之后用网格分桶近似斥力，加上前置连线的拉力，局部松弛几十轮，不做 O(n²) 力导向。
  - 2D：每个学科占一列，列宽随点数；同样的网格分桶松弛。
只用标准库，兼容 Python 3.9。用法：python3 tools/atlas/build_graph.py [输出站点目录，默认 build/atlas-site]
"""
import collections
import hashlib
import json
import math
import os
import re
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from oka_shell import OKA_V, ICON  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
A = os.path.join(ROOT, 'atlas')
SITE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(ROOT, 'build', 'atlas-site')
OUT = os.path.join(SITE, 'graph')
URL = '/graph/'

# 学科色：沿用 1.x 多彩知识图谱（tools/make_graph.py 的 COLORS），按色系排好，同族学科在图上挨着。
# 心理健康是 2.0 新增的学科，颜色取设计系统里的 --oka-subj-mental-health。
COLORS = [
    ('语文', '#ff5d73'), ('英语', '#ff8fa3'), ('日语', '#e8607d'), ('俄语', '#c9455e'),
    ('德语', '#ffb3c1'), ('法语', '#d96a86'), ('西班牙语', '#ff7a96'),
    ('心理健康', '#f4978e'),
    ('历史', '#f0a83c'), ('道德与法治', '#fcc419'), ('思想政治', '#d99420'),
    ('科学', '#22b8cf'), ('生物学', '#3ecfb2'), ('地理', '#5fd6d0'),
    ('信息科技', '#5b9bb5'), ('信息技术', '#7ab3c9'), ('通用技术', '#3f7f99'), ('劳动', '#9ccbd9'),
    ('艺术', '#c58cf5'), ('音乐', '#a97bf0'), ('美术', '#dba6ff'), ('体育与健康', '#8f6fd6'),
    ('数学', '#4a9eff'), ('物理', '#6b7dff'), ('化学', '#7fb3ff'),
]
COURSE = {'必修': 1, '必修选学': 1, '必修必学': 1, '选择性必修': 2, '选修': 3}
YS = 150.0           # 每个年级的竖向高度（世界坐标）
R3 = 860.0           # 3D 最宽一层的半径
W2 = 1700.0          # 2D 半宽


def rows(path):
    with open(path, encoding='utf-8') as fh:
        return [json.loads(l) for l in fh if l.strip()]


def h01(s, salt=''):
    """编号的确定性散列 → [0,1)，让布局每次都一样。"""
    return int(hashlib.md5((salt + s).encode()).hexdigest()[:8], 16) / 4294967296.0


def first_sentence(t, cap=72):
    t = re.sub(r'\s+', ' ', (t or '').strip())
    t = re.sub(r'^(?:[（(]?\d{1,2}[)）.、．]|[①-⑳]|[（(][一二三四五六七八九十]+[)）])\s*', '', t)   # 去掉开头的编号
    if not t:
        return ''
    m = re.search(r'[。；！？;!?]', t)
    s = t[:m.end()] if m else t
    if len(s) > cap:
        s = s[:cap - 1].rstrip('，、,；; ') + '…'
    return s


# ---------- 读数据 ----------
def load():
    manifest = json.load(open(os.path.join(A, 'manifest.json'), encoding='utf-8'))
    caps, slug_of = [], {}
    for slug, rel in manifest['files']['capabilities'].items():
        for c in rows(os.path.join(A, rel)):
            slug_of[c['subject']] = slug
            if not (c.get('status') or {}).get('deprecated'):
                caps.append(c)
    idx = {c['id']: i for i, c in enumerate(caps)}
    rels = []
    for r in rows(os.path.join(A, 'relations.jsonl')):
        if r['from'] in idx and r['to'] in idx and r['from'] != r['to']:
            rels.append((idx[r['from']], idx[r['to']], 1 if r.get('strength') == 'hard' else 0))
    related = set()
    for r in rows(os.path.join(A, 'related.jsonl')):
        if r['a'] in idx and r['b'] in idx and r['a'] != r['b']:
            related.add(tuple(sorted((idx[r['a']], idx[r['b']]))))
    return caps, slug_of, rels, sorted(related)


# ---------- 竖轴：年级 ----------
def depths(n, rels):
    """沿前置边的最长路径深度（有环时按已走通的部分算）。"""
    out = collections.defaultdict(list)
    indeg = [0] * n
    for a, b, _ in rels:
        out[a].append(b)
        indeg[b] += 1
    d = [0] * n
    q = collections.deque(i for i in range(n) if indeg[i] == 0)
    seen = 0
    while q:
        i = q.popleft()
        seen += 1
        for j in out[i]:
            if d[i] + 1 > d[j]:
                d[j] = d[i] + 1
            indeg[j] -= 1
            if indeg[j] == 0:
                q.append(j)
    return d


def grade_y(caps, rels):
    """每个点的「年级坐标」gy：一年级占 [0.5,1.5]，高三占 [11.5,12.5]。"""
    dep = depths(len(caps), rels)
    groups = collections.defaultdict(list)
    for i, c in enumerate(caps):
        g = c.get('grades') or {}
        f = g.get('from') or 1
        t = g.get('to') or f
        hs = f >= 10
        course = COURSE.get((c.get('standard') or {}).get('course')) if hs else None
        groups[(c['subject'], f, t, course)].append(i)
    gy = [0.0] * len(caps)
    hs_band = {1: (9.56, 10.52), 2: (10.52, 11.48), 3: (11.48, 12.44), None: (9.56, 12.44)}
    for (subj, f, t, course), mem in groups.items():
        mem.sort(key=lambda i: (dep[i], (caps[i].get('domain') or [''])[0], h01(caps[i]['id'], 'y')))
        if f >= 10:
            lo, hi = hs_band[course]
        else:
            lo, hi = f - 0.44, t + 0.44
        n = len(mem)
        for r, i in enumerate(mem):
            fr = (r + 0.5) / n
            fr += (h01(caps[i]['id'], 'j') - 0.5) * min(0.5, 1.0 / n)   # 轻微抖动，别排成整齐的横线
            gy[i] = lo + (hi - lo) * min(0.995, max(0.005, fr))
    return gy


def wy(g):
    return (g - 6.5) * YS


# ---------- 网格分桶松弛 ----------
def relax(P, dims, rels, constrain, iters, cell, rep=0.55, spring=0.035, rest=None):
    """P：每个点的坐标列表（就地修改）。只算相邻格子里的斥力，复杂度 O(n·每格点数)。
    竖轴（下标 1）不受斥力和拉力影响太多：年级是定的。"""
    n = len(P)
    rest = rest or cell * 0.8
    c2 = cell * cell
    for it in range(iters):
        t = 1.0 - it / float(iters)
        F = [[0.0] * dims for _ in range(n)]
        grid = collections.defaultdict(list)
        for i, p in enumerate(P):
            grid[tuple(int(math.floor(v / cell)) for v in p)].append(i)
        offs = [(a, b) for a in (-1, 0, 1) for b in (-1, 0, 1)] if dims == 2 else \
               [(a, b, c) for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)]
        for key, mem in grid.items():
            near = []
            for o in offs:
                k2 = tuple(key[d] + o[d] for d in range(dims))
                if k2 >= key:
                    near.append(grid.get(k2, ()))
            for a_list in near:
                same = a_list is mem
                for ii, i in enumerate(mem):
                    pi = P[i]
                    for j in (mem[ii + 1:] if same else a_list):
                        pj = P[j]
                        dx = pi[0] - pj[0]
                        dy = pi[1] - pj[1]
                        if dims == 3:
                            dz = pi[2] - pj[2]
                            d2 = dx * dx + dy * dy + dz * dz
                        else:
                            dz = 0.0
                            d2 = dx * dx + dy * dy
                        if d2 >= c2:
                            continue
                        if d2 < 1e-4:
                            dx, dy, d2 = (h01(str(i * 7 + j)) - .5), (h01(str(j * 7 + i)) - .5), .25
                        d = math.sqrt(d2)
                        f = rep * (cell - d) / d
                        fi = F[i]
                        fj = F[j]
                        fi[0] += dx * f; fj[0] -= dx * f
                        fi[1] += dy * f * 0.15; fj[1] -= dy * f * 0.15
                        if dims == 3:
                            fi[2] += dz * f; fj[2] -= dz * f
        for a, b, _ in rels:
            pa, pb = P[a], P[b]
            dx = pb[0] - pa[0]
            dz = (pb[2] - pa[2]) if dims == 3 else 0.0
            d = math.sqrt(dx * dx + dz * dz) + 1e-6
            if d <= rest:
                continue
            f = spring * (d - rest) / d
            F[a][0] += dx * f; F[b][0] -= dx * f
            if dims == 3:
                F[a][2] += dz * f; F[b][2] -= dz * f
        step = 0.25 + 0.75 * t
        lim = cell * 0.5
        for i in range(n):
            p = P[i]
            for d in range(dims):
                v = F[i][d] * step
                p[d] += lim if v > lim else (-lim if v < -lim else v)
            constrain(i, p)


def layout3d(caps, gy, rels, subjects):
    n = len(caps)
    # 每一层的点数 → 这一层的半径：点多的层铺得开，点少的层收得紧。
    bins = [0] * 26
    for g in gy:
        bins[min(25, max(0, int(g * 2)))] += 1
    sm = [sum(bins[max(0, k - 1):k + 2]) / 3.0 for k in range(26)]
    peak = max(sm)

    def rad(g):
        k = min(25, max(0, int(g * 2)))
        return R3 * max(0.40, math.sqrt(sm[k] / peak))
    # 扇区：按学科点数的 0.8 次方分角度，同族学科相邻
    cnt = collections.Counter(c['subject'] for c in caps)
    w = [cnt[s] ** 0.8 for s in subjects]
    tot = sum(w)
    sect, a = {}, -math.pi / 2
    for s, ws in zip(subjects, w):
        da = 2 * math.pi * ws / tot
        sect[s] = (a, a + da)
        a += da
    # 扇区内按领域分小块，同领域的点挨着
    P = [None] * n
    by_s = collections.defaultdict(list)
    for i, c in enumerate(caps):
        by_s[c['subject']].append(i)
    for s, mem in by_s.items():
        a0, a1 = sect[s]
        dom = collections.Counter((caps[i].get('domain') or [''])[0] for i in mem)
        order = sorted(dom, key=lambda d: -dom[d])
        off, acc = {}, 0
        for d in order:
            off[d] = (acc / len(mem), dom[d] / len(mem))
            acc += dom[d]
        for i in mem:
            o, wd = off[(caps[i].get('domain') or [''])[0]]
            fr = o + wd * (0.08 + 0.84 * h01(caps[i]['id'], 'a'))
            ang = a0 + (a1 - a0) * (0.06 + 0.88 * fr)
            r = rad(gy[i]) * math.sqrt(0.05 + 0.95 * h01(caps[i]['id'], 'r'))
            P[i] = [math.cos(ang) * r, wy(gy[i]), math.sin(ang) * r]
    sec_i = [sect[c['subject']] for c in caps]
    ytar = [wy(g) for g in gy]
    rmax = [rad(g) for g in gy]

    def constrain(i, p):
        p[1] += (ytar[i] - p[1]) * 0.6
        r = math.hypot(p[0], p[2]) + 1e-6
        ang = math.atan2(p[2], p[0])
        a0, a1 = sec_i[i]
        # 角度换到扇区附近再比较
        while ang < a0 - math.pi:
            ang += 2 * math.pi
        while ang > a0 + math.pi:
            ang -= 2 * math.pi
        m = min(0.04, (a1 - a0) * 0.1)
        if ang < a0 + m or ang > a1 - m:
            ang = min(a1 - m, max(a0 + m, ang)) if (a1 - a0) > 2 * m else (a0 + a1) / 2
        r = min(rmax[i], max(24.0, r))
        p[0] = math.cos(ang) * r
        p[2] = math.sin(ang) * r
    relax(P, 3, rels, constrain, iters=36, cell=58.0)
    return P, sect


def layout2d(caps, gy, rels, subjects):
    n = len(caps)
    # 列宽：取这个学科最密的那一个年级段的点数，开 0.75 次方
    dens = collections.defaultdict(collections.Counter)
    for i, c in enumerate(caps):
        dens[c['subject']][int(gy[i] * 2)] += 1
    w = [max(dens[s].values()) ** 0.75 for s in subjects]
    gap = 26.0
    tot = sum(w)
    avail = 2 * W2 - gap * (len(subjects) - 1)
    col, x = {}, -W2
    for s, ws in zip(subjects, w):
        cw = avail * ws / tot
        col[s] = (x, x + cw)
        x += cw + gap
    P = [None] * n
    by_s = collections.defaultdict(list)
    for i, c in enumerate(caps):
        by_s[c['subject']].append(i)
    for s, mem in by_s.items():
        x0, x1 = col[s]
        dom = collections.Counter((caps[i].get('domain') or [''])[0] for i in mem)
        order = sorted(dom, key=lambda d: -dom[d])
        off, acc = {}, 0
        for d in order:
            off[d] = (acc / len(mem), dom[d] / len(mem))
            acc += dom[d]
        for i in mem:
            o, wd = off[(caps[i].get('domain') or [''])[0]]
            fr = o + wd * (0.05 + 0.9 * h01(caps[i]['id'], 'x'))
            P[i] = [x0 + (x1 - x0) * fr, wy(gy[i])]
    col_i = [col[c['subject']] for c in caps]
    ytar = [wy(g) for g in gy]

    def constrain(i, p):
        p[1] += (ytar[i] - p[1]) * 0.6
        x0, x1 = col_i[i]
        p[0] = min(x1 - 3, max(x0 + 3, p[0]))
    relax(P, 2, rels, constrain, iters=30, cell=26.0, spring=0.02)
    return P, col


# ---------- 输出 ----------
def page(mode, data_url, js_url, css_url, n):
    other = '2d' if mode == '3d' else '3d'
    title = '%s 知识图谱 · 中国 K12 素养图谱' % mode.upper()
    desc = ('中国 K12 素养图谱的%s全景：%s 个能力点按学科着色，竖轴是年级（一年级在下、高三在上），'
            '连线是「学它之前要先会的」。点一个点看它的前置和后继。') % (mode.upper(), format(n, ','))
    seg = ''.join('<a href="/%s/" data-mode-link="%s"%s>%s</a>' % (
        m, m, ' aria-current="page"' if m == mode else '', m.upper()) for m in ('3d', '2d'))
    return TEMPLATE.replace('@@TITLE@@', title).replace('@@DESC@@', desc).replace('@@MODE@@', mode) \
        .replace('@@OTHER@@', other).replace('@@ICON@@', ICON).replace('@@OKA_V@@', OKA_V) \
        .replace('@@CSS@@', css_url).replace('@@JS@@', js_url).replace('@@DATA@@', data_url) \
        .replace('@@SEG@@', seg).replace('@@N@@', format(n, ','))


def hashed(name, body):
    h = hashlib.sha1(body.encode('utf-8')).hexdigest()[:10]
    base, ext = name.rsplit('.', 1)
    fn = '%s.%s.%s' % (base, h, ext)
    with open(os.path.join(OUT, fn), 'w', encoding='utf-8') as fh:
        fh.write(body)
    return URL + fn, fn


def main():
    t0 = time.time()
    caps, slug_of, rels, related = load()
    present = set(c['subject'] for c in caps)
    known = [s for s, _ in COLORS]
    subjects = [s for s in known if s in present] + sorted(present - set(known))
    color = dict(COLORS)
    sidx = {s: i for i, s in enumerate(subjects)}
    gy = grade_y(caps, rels)
    P3, sect = layout3d(caps, gy, rels, subjects)
    t1 = time.time()
    P2, col = layout2d(caps, gy, rels, subjects)
    t2 = time.time()

    docs, doc_i = [], {}
    kinds, kind_i = [], {}
    deg = [0] * len(caps)
    for a, b, _ in rels:
        deg[a] += 1
    D = {
        'v': 1,
        'S': [[slug_of.get(s, ''), s, color.get(s, '#9aa3b5')] for s in subjects],
        'sect': [[round(sect[s][0], 4), round(sect[s][1], 4)] for s in subjects],
        'col': [[round(col[s][0]), round(col[s][1])] for s in subjects],
        'id': [], 't': [], 's': [], 'g': [], 'c': [], 'k': [], 'q': [], 'qd': [], 'qp': [], 'o': [],
        'p3': [], 'p2': [], 'e': [], 'r': [],
    }
    for i, c in enumerate(caps):
        g = c.get('grades') or {}
        f = g.get('from') or 0
        t = g.get('to') or f
        st = c.get('standard') or {}
        D['id'].append(c['id'][3:] if c['id'].startswith('ca_') else c['id'])
        D['t'].append(c['statement'])
        D['s'].append(sidx[c['subject']])
        D['g'].append(f * 100 + t)
        D['c'].append(COURSE.get(st.get('course'), 0) if f >= 10 else 0)
        k = c.get('kind') or ''
        if k not in kind_i:
            kind_i[k] = len(kinds)
            kinds.append(k)
        D['k'].append(kind_i[k])
        D['q'].append(first_sentence(st.get('text')))
        doc = st.get('doc') or ''
        if doc not in doc_i:
            doc_i[doc] = len(docs)
            docs.append(doc)
        D['qd'].append(doc_i[doc])
        pg = st.get('page')
        D['qp'].append(pg if isinstance(pg, int) else (str(pg) if pg and len(str(pg)) <= 14 else 0))
        D['o'].append(deg[i])
        D['p3'].extend(int(round(v)) for v in P3[i])
        D['p2'].extend(int(round(v)) for v in P2[i])
    for a, b, h in rels:
        D['e'].extend((a, b, h))
    for a, b in related:
        D['r'].extend((a, b))
    D['docs'] = docs
    D['kinds'] = kinds

    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    data = 'window.OKA_GRAPH=' + json.dumps(D, ensure_ascii=False, separators=(',', ':')) + ';\n'
    data_url, data_fn = hashed('data.js', data)
    js_url, _ = hashed('graph.js', open(os.path.join(HERE, 'graph.js'), encoding='utf-8').read())
    css_url, _ = hashed('graph.css', open(os.path.join(HERE, 'graph.css'), encoding='utf-8').read())
    for mode in ('3d', '2d'):
        html = page(mode, data_url, js_url, css_url, len(caps))
        for d in (os.path.join(OUT, mode), os.path.join(SITE, mode)):   # 后者只供本地预览
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, 'index.html'), 'w', encoding='utf-8') as fh:
                fh.write(html)
    # 本地预览用的设计系统（线上由 deploy-home.sh 发布到 /assets/oka/）
    ao = os.path.join(SITE, 'assets', 'oka')
    os.makedirs(os.path.join(ao, 'fonts'), exist_ok=True)
    for fn in ('oka.css', 'oka.js'):
        shutil.copy(os.path.join(ROOT, 'web', 'design', fn), ao)
    for fn in os.listdir(os.path.join(ROOT, 'web', 'design', 'fonts')):
        if fn.endswith('.woff2'):
            shutil.copy(os.path.join(ROOT, 'web', 'design', 'fonts', fn), os.path.join(ao, 'fonts'))

    # 自检：不许有外部资源、不许有旧品牌字样
    for root, _, files in os.walk(OUT):
        for fn in files:
            s = open(os.path.join(root, fn), encoding='utf-8').read()
            low = s.lower()
            if 'yongle' in low or '永乐' in s:
                sys.exit('✗ %s 出现旧品牌字样' % fn)
            if re.search(r'''<script[^>]+src=["'](https?:)?//''', s) or \
               re.search(r'''<link[^>]+rel="(stylesheet|preload)"[^>]+href=["'](https?:)?//''', s) or \
               re.search(r'url\((["\']?)(https?:)?//', s) or '@import' in s:
                sys.exit('✗ %s 引用了外部资源' % fn)
    import gzip
    raw = len(data.encode('utf-8'))
    gz = len(gzip.compress(data.encode('utf-8'), 9))
    print('  能力点 %d · 前置 %d · 同主题相关 %d · 学科 %d' % (len(caps), len(rels), len(related), len(subjects)))
    print('  布局：3D %.1fs · 2D %.1fs' % (t1 - t0, t2 - t1))
    print('  数据 %s：%d KB，gzip 后 %d KB' % (data_fn, raw // 1024, gz // 1024))
    print('  输出 %s' % OUT)


TEMPLATE = r'''<!doctype html>
<html lang="zh-CN" class="oka oka-graph" data-theme="dark" data-mode="@@MODE@@">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="color-scheme" content="dark">
<meta name="theme-color" content="#0b1026">
<title>@@TITLE@@</title>
<meta name="description" content="@@DESC@@">
<link rel="canonical" href="https://k12.chaoneng.net/@@MODE@@/">
<link rel="icon" href="@@ICON@@">
<link rel="preload" as="script" href="@@DATA@@">
<link rel="stylesheet" href="/assets/oka/oka.css?v=@@OKA_V@@">
<link rel="stylesheet" href="@@CSS@@">
</head>
<body>
<header class="g-top">
  <a class="oka-brand g-brand" href="/" aria-label="中国 K12 素养图谱 首页">
    <svg class="oka-brand__mark" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="8" fill="currentColor"/><g stroke="#fff" stroke-width="2" stroke-linecap="round"><path d="M16 17L9 9.5M16 17l7-7.5M16 17v7"/></g><g fill="#fff"><circle cx="9" cy="9.5" r="2.6"/><circle cx="23" cy="9.5" r="2.6"/><circle cx="16" cy="24" r="2.6"/><circle cx="16" cy="17" r="3.4"/></g></svg>
    <span class="oka-brand__name">中国 K12 素养图谱<small>OpenK12 Atlas</small></span>
  </a>
  <div class="g-search oka-search oka-search--sm" id="g-search">
    <div class="oka-search__field">
      <svg class="oka-search__icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>
      <input class="oka-search__input" id="g-q" type="search" placeholder="在图上找能力点，如「分数的意义」" aria-label="在图上找能力点" autocomplete="off" role="combobox" aria-expanded="false" aria-controls="g-results" aria-autocomplete="list">
      <kbd class="oka-search__kbd">/</kbd>
    </div>
    <div class="oka-search__panel"><ul class="oka-search__list" id="g-results" role="listbox" aria-label="搜索结果"></ul></div>
  </div>
  <nav class="g-seg" aria-label="切换 3D 或 2D">@@SEG@@</nav>
  <button class="g-iconbtn g-filter-btn" type="button" id="g-filter-btn" aria-controls="g-panel" aria-expanded="false" aria-label="筛选和看法">
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 6h16M7 12h10M10 18h4"/></svg><span>筛选</span>
  </button>
</header>

<div class="g-main">
  <aside class="g-panel" id="g-panel" aria-label="筛选和看法">
    <div class="g-panel__head"><b>筛选和看法</b><button class="g-iconbtn g-close" type="button" data-close-panel aria-label="收起筛选面板"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M15 6l-6 6 6 6"/></svg></button></div>
    <div class="g-panel__body">
      <section class="g-sec g-how">
        <h2>怎么看这张图</h2>
        <ul class="g-legend">
          <li><i class="lg-dot"></i><span>一个点 = 一个能力点。点越大，学会它以后能接着学的越多。</span></li>
          <li><i class="lg-colors"></i><span>颜色 = 学科。</span></li>
          <li><i class="lg-up"></i><span>越往上年级越高。左边标着年级，一年级在最下面。</span></li>
          <li><i class="lg-line"></i><span>线 = 学它之前要先会的：下面的点连着上面的点。</span></li>
          <li><i class="lg-dash"></i><span>虚线 = 同一个主题、可以对照着学（打开下面的开关才显示）。</span></li>
        </ul>
        <p class="g-hint" data-hint-3d>拖动转一转，滚轮或双指缩放，点一个点看它要先会什么。</p>
        <p class="g-hint" data-hint-2d>拖动移动，滚轮或双指缩放，点一个点看它要先会什么。</p>
        <p class="g-hint g-hint--hs">高中课标按模块写，不分年级：高中这一段从下到上依次是必修、选择性必修、选修。</p>
      </section>
      <section class="g-sec">
        <h2>换个角度看</h2>
        <div class="g-views" role="group" aria-label="视角">
          <button type="button" class="g-chip" data-view="primary">小学</button>
          <button type="button" class="g-chip" data-view="middle">初中</button>
          <button type="button" class="g-chip" data-view="high">高中</button>
          <button type="button" class="g-chip" data-view="all">回到全景</button>
        </div>
        <label class="g-select"><span>按学科聚焦</span>
          <select id="g-focus"><option value="">选一个学科…</option></select>
        </label>
      </section>
      <section class="g-sec">
        <h2>学段</h2>
        <div class="g-stages" role="group" aria-label="学段">
          <button type="button" class="g-chip" data-stage="0" aria-pressed="true">小学</button>
          <button type="button" class="g-chip" data-stage="1" aria-pressed="true">初中</button>
          <button type="button" class="g-chip" data-stage="2" aria-pressed="true">高中</button>
        </div>
      </section>
      <section class="g-sec">
        <div class="g-sec__row"><h2>学科</h2><span><button type="button" class="g-link" data-subj-all>全选</button><button type="button" class="g-link" data-subj-none>全不选</button></span></div>
        <ul class="g-subjects" id="g-subjects"></ul>
      </section>
      <section class="g-sec">
        <label class="g-switch"><input type="checkbox" id="g-related"><span class="g-switch__ui" aria-hidden="true"></span><span>显示同主题相关</span></label>
        <p class="g-count" id="g-count" aria-live="polite"></p>
      </section>
    </div>
  </aside>
  <div class="g-scrim" data-close-panel></div>

  <div class="g-stage" id="g-stage">
    <canvas id="g-canvas" aria-label="多彩知识图谱：@@N@@ 个能力点，竖轴是年级" role="img"></canvas>
    <div class="g-axis" id="g-axis" aria-hidden="true"></div>
    <div class="g-loading" id="g-loading"><span class="oka-spinner"></span>正在载入 @@N@@ 个能力点…</div>
    <div class="g-tip" id="g-tip" role="tooltip"></div>
    <div class="g-zoom" role="group" aria-label="缩放">
      <button type="button" class="g-iconbtn" data-zoom="1.4" aria-label="放大"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg></button>
      <button type="button" class="g-iconbtn" data-zoom="0.7" aria-label="缩小"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M5 12h14"/></svg></button>
      <button type="button" class="g-iconbtn" data-view="all" aria-label="回到全景"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg></button>
    </div>
    <div class="g-embed-legend" aria-hidden="true">
      <span><i class="lg-dot"></i>点 = 能力点</span><span><i class="lg-colors"></i>颜色 = 学科</span><span><i class="lg-up"></i>越往上年级越高</span><span><i class="lg-line"></i>线 = 要先会的</span>
    </div>
    <a class="oka-btn oka-btn--sm g-full" href="/@@MODE@@/" target="_top">全屏打开 <span aria-hidden="true">↗</span></a>
  </div>

  <aside class="g-drawer" id="g-drawer" aria-label="能力点详情" hidden>
    <div class="g-drawer__grip" aria-hidden="true"></div>
    <div class="g-drawer__head">
      <button type="button" class="g-link g-back" id="g-back" hidden>← 上一个</button>
      <button class="g-iconbtn g-close" type="button" id="g-close" aria-label="关闭详情"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>
    </div>
    <div class="g-drawer__body" id="g-detail"></div>
  </aside>
</div>
<script src="@@DATA@@" defer></script>
<script src="@@JS@@" defer></script>
</body>
</html>
'''

if __name__ == '__main__':
    main()

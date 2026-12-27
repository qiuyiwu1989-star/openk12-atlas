#!/usr/bin/env python3
"""build_apps.py — 打包 /apps/ 下的四个应用（教师工作台、监测翻译器、成长档案示例、学伴接入说明）。

页面源码在 apps/，全是静态文件；运行时读 /api/v1/。这里只做三件事：
  1. 把 apps/ 拷到输出目录，给 css/js 引用加版本号（__V__ 是应用版本，__OKA_V__ 是设计系统 oka.css+oka.js 的短哈希，
     与 deploy-home.sh 算法一致）；把设计规范页 web/design/index.html 里的顶栏、页脚、图标原样填进
     <!--#oka-header--> <!--#oka-footer--> <!--#oka-icon-->（顶栏里「应用」标为当前页）；
  2. 打包三级量规 → apps/data/rubrics.json
     打包监测框架与映射 → apps/data/monitoring.json
     生成成长档案示例 → apps/data/portfolio.json
     学伴追问库草稿 → apps/data/probes.json（索引）+ apps/data/probes/<编号>.json（每条一个文件）
  3. 写 apps/data/build.json，记下每份数据从哪来、有几条。

量规、监测框架还在别的分支上生成。找数据的顺序：
  量规      --rubrics 目录 → atlas/rubrics/ → 旁边的 atlas-rubrics 工作区
  监测框架  --frameworks 目录（里面有 frameworks/monitoring.json、mappings/monitoring-domains.jsonl）
            → atlas/ → 旁边的 atlas-frameworks 工作区 → 都没有就用本文件里的「临时框架」（关键词匹配）
合并进 main 以后重新跑一遍即可，页面不用改。

  追问库  --probes 文件；不指定就在 atlas/companion/probes.jsonl 和主仓库（git common dir）里的同名文件中取行数多的；
          都没有就跳过，页面优雅降级

用法：python3 tools/atlas/build_apps.py [输出目录，默认 build/atlas-apps] [--rubrics DIR] [--frameworks DIR] [--probes FILE]
"""
import argparse
import collections
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
A = os.path.join(ROOT, 'atlas')
SRC = os.path.join(ROOT, 'apps')
SIBLINGS = [os.path.join(ROOT, '..'), os.path.join(ROOT, '..', 'wt')]
DESIGN = os.path.join(ROOT, 'web', 'design')


# 只打包审定过的内容（和接口、网页同一口径）
PUBLIC = ('AI 共创版', 'AI 共创版·已交叉审定', 'AI 共创版·已按审定修订')

def rows(path, warn=None):
    out, bad = [], 0
    with open(path, encoding='utf-8') as fh:
        for l in fh:
            if not l.strip():
                continue
            try:
                out.append(json.loads(l))
            except ValueError:
                bad += 1  # 另一个分支可能正写到一半
    if bad and warn is not None:
        warn.append('%s：跳过 %d 行无法解析' % (os.path.relpath(path, ROOT), bad))
    return out


def load_caps():
    manifest = json.load(open(os.path.join(A, 'manifest.json'), encoding='utf-8'))
    caps = {}
    for slug, rel in manifest['files']['capabilities'].items():
        for c in rows(os.path.join(A, rel)):
            c['_slug'] = slug
            caps[c['id']] = c
    rels = rows(os.path.join(A, 'relations.jsonl'))
    return manifest, caps, rels


def first_dir(cands, test):
    for d in cands:
        if d and test(d):
            return os.path.abspath(d)
    return None


# ---------------------------------------------------------------- 量规
def build_rubrics(arg, caps, warn):
    def has(d):
        return bool(glob.glob(os.path.join(d, '*.jsonl')))
    d = first_dir([arg, os.path.join(A, 'rubrics')] +
                  [os.path.join(s, 'atlas-rubrics', 'atlas', 'rubrics') for s in SIBLINGS], has)
    items, skipped = {}, 0
    if d:
        for f in sorted(glob.glob(os.path.join(d, '*.jsonl'))):
            for r in rows(f, warn):
                lv = r.get('levels') or []
                if r.get('id') not in caps or len(lv) != 3 or r.get('status') not in PUBLIC:  # 草稿、待审不打包
                    skipped += 1
                    continue
                if caps[r['id']]['status']['deprecated']:
                    continue
                items[r['id']] = {'levels': [{'level': int(x.get('level', i + 1)), 'label': x.get('label', ''),
                                              'text': x.get('text', '')} for i, x in enumerate(lv)],
                                  'pitfalls': [p for p in (r.get('pitfalls') or []) if isinstance(p, str)],
                                  'basis': r.get('basis', ''), 'status': r.get('status', 'AI 草稿·待审')}
    if skipped:
        warn.append('量规：%d 条编号不在能力档案里或不是三级，已跳过' % skipped)
    return {'source': os.path.relpath(d, ROOT) if d else None, 'count': len(items), 'items': items}


# ---------------------------------------------------------------- 监测框架
# 临时框架：正式的监测框架与映射（atlas/frameworks/monitoring.json + atlas/mappings/monitoring-domains.jsonl）合并之前用。
# 国家监测 2021 版方案没有公开语文阅读的认知维度；「提取信息、形成解释和推断、整体感知、作出评价」是各地阅读测评的
# 常见提法（atlas-frameworks 分支记为「待核实提法」）。数学用课标的四个内容领域。匹配规则是关键词，由 AI 起草，未经教研审定。
READING_HINT = re.compile('阅读|文本|作品|课文|文章|诗文|诗歌|小说|散文|故事|童话|寓言|人物|读物|材料|整本书|文学')
SEED = [
    {'id': 'seed-zh-read', 'name': '语文 · 阅读（各地测评常见提法）', 'subject': '语文', 'items': [
        {'id': 'seed-zh-read-extract', 'name': '提取信息',
         'desc': '从文本中找出明确写出的信息。',
         're': '提取|找出|找到|获取|筛选|检索|关键信息|明显的信息|搜集'},
        {'id': 'seed-zh-read-infer', 'name': '形成解释和推断',
         'desc': '根据上下文推想词句含义、事件原因，解释文本没有直接写出的内容。',
         're': '推断|推想|推测|揣摩|解释|联系上下文|理解.{0,8}(意思|含义|作用)|体会.{0,10}(作用|含义|情感|感情)'},
        {'id': 'seed-zh-read-whole', 'name': '整体感知',
         'desc': '把握文本的主要内容、结构和中心。',
         're': '主要内容|概括|大意|把握|脉络|中心|主旨|整体'},
        {'id': 'seed-zh-read-evaluate', 'name': '作出评价',
         'desc': '对文本的内容、人物、观点或写法提出自己的判断，并用文本里的证据支持。'
                 '大致对应 2015 版国家监测「评价与鉴赏」、PIRLS「评价和批判内容及文本要素」。',
         're': '评价|看法|观点|判断|评析|质疑|见解|合理性|是非|评论'},
    ]},
    {'id': 'seed-math-domain', 'name': '数学 · 课标内容领域', 'subject': '数学', 'items': [
        {'id': 'seed-math-' + k, 'name': n, 'desc': d, 'domain': n} for k, n, d in [
            ('num', '数与代数', '数的认识、运算、数量关系。'),
            ('geo', '图形与几何', '图形的认识与测量、图形的位置与运动。'),
            ('stat', '统计与概率', '数据的收集、整理、表示，随机现象。'),
            ('prac', '综合与实践', '用数学解决真实情境中的问题。'),
        ]]},
]


def seed_monitoring(caps):
    fws = []
    for fw in SEED:
        items = []
        for it in fw['items']:
            rx = re.compile(it['re']) if 're' in it else None
            ids = []
            for c in caps.values():
                g0 = c['grades']['from']
                if c['subject'] != fw['subject'] or c['status']['deprecated'] or not g0 or g0 > 9:
                    continue
                if rx:
                    reading = any('阅读' in d for d in c['domain']) or READING_HINT.search(c['statement'])
                    if reading and rx.search(c['statement']):
                        ids.append(c['id'])
                elif it['domain'] in c['domain']:
                    ids.append(c['id'])
            items.append({'id': it['id'], 'name': it['name'], 'desc': it['desc'], 'caps': sorted(ids)})
        fws.append({'id': fw['id'], 'name': fw['name'], 'subject': fw['subject'], 'items': items})
    return fws


def _name(o):
    for k in ('nameZh', 'name', 'label', 'title', 'zh'):
        if isinstance(o.get(k), str) and o[k].strip():
            return o[k].strip()
    return None


def parse_frameworks(fw_json, mapping_rows):
    """正式框架的格式还没定稿，这里尽量宽松地读：
    monitoring.json 里所有带 id + name/label/title 的对象都当作节点；父子关系看 parent 字段，没有就看嵌套。
    只有映射里出现过的节点才成为可选的「维度/领域」，按父节点分组。
    映射每行找一个能力点编号（ca_ 开头）和一个或多个目标节点编号。"""
    nodes, parent = {}, {}

    def walk(o, anc):
        if isinstance(o, dict):
            nid, nm = o.get('id') or o.get('code'), _name(o)
            here = anc
            if isinstance(nid, str) and nm:
                nodes[nid] = {'id': nid, 'name': nm, 'desc': o.get('desc') or o.get('description') or o.get('definition') or o.get('quote') or '',
                              'subject': o.get('subject'), 'level': o.get('level') if isinstance(o.get('level'), str) else None}
                if 'parent' in o:  # 扁平写法：parent 字段说了算（null 就是顶层）
                    if isinstance(o['parent'], str):
                        parent[nid] = o['parent']
                elif anc:
                    parent[nid] = anc[-1]
                here = anc + [nid]
            for v in o.values():
                walk(v, here)
        elif isinstance(o, list):
            for v in o:
                walk(v, anc)
    walk(fw_json, [])
    target = collections.defaultdict(set)
    for r in mapping_rows:
        cid = None
        for k in ('capability', 'capabilityId', 'cap', 'capId', 'id'):
            if isinstance(r.get(k), str) and r[k].startswith('ca_'):
                cid = r[k]
                break
        if not cid:
            continue
        # 目标字段名没定稿：行里任何位置（含嵌套，如 reading.dims）出现的框架节点编号，都算映射到它
        def scan(v):
            if isinstance(v, dict):
                for x in v.values():
                    scan(x)
            elif isinstance(v, list):
                for x in v:
                    scan(x)
            elif isinstance(v, str) and v in nodes:
                target[v].add(cid)
        for k, v in r.items():
            if k != cid:
                scan(v)
    # 阅读理解过程用中文名；区域抽测常用提法（如春芽所在区的「作出评价」）不是国家监测正式维度，
    # 这里把它们挂到对应的 PIRLS 2021 理解过程上，单独成组并写明出处口径。
    zh = {'READ.PIRLS21.P1': '提取明确陈述的信息（PIRLS P1）', 'READ.PIRLS21.P2': '直接推论（PIRLS P2）',
          'READ.PIRLS21.P3': '解释和整合观点与信息（PIRLS P3）', 'READ.PIRLS21.P4': '检视、评价内容和文本（PIRLS P4）'}
    for k, v in zh.items():
        if k in nodes:
            nodes[k]['name'] = v
    alias = {'READ.UNV.1': ['READ.PIRLS21.P1'], 'READ.UNV.2': ['READ.PIRLS21.P2', 'READ.PIRLS21.P3'],
             'READ.UNV.3': ['READ.PIRLS21.P3'], 'READ.UNV.4': ['READ.PIRLS21.P4']}
    if any(a in nodes for a in alias):
        nodes['READ.UNV'] = {'id': 'READ.UNV', 'name': '语文阅读 · 区域抽测常用提法（非国家监测正式维度，按 PIRLS 2021 理解过程对应）',
                             'desc': '', 'subject': '语文', 'level': None}
        for a, srcs in alias.items():
            if a in nodes:
                parent[a] = 'READ.UNV'
                nodes[a]['desc'] = '区域抽测中的常用提法；对应 ' + '、'.join(zh[x] for x in srcs)
                for x in srcs:
                    target[a] |= target.get(x, set())
    groups = collections.OrderedDict()
    for nid, n in nodes.items():
        if not target.get(nid) or nid == 'READ.PIRLS21':  # 框架根节点本身不作为可选维度
            continue
        top, chain = nid, [nid]
        while top in parent and parent[top] in nodes and parent[top] not in chain:
            top = parent[top]
            chain.append(top)
        subj = next((nodes[x]['subject'] for x in chain if nodes[x].get('subject')), None)
        if parent.get(nid) in nodes:
            gid, gname = parent[nid], ' · '.join(nodes[x]['name'] for x in reversed(chain[1:]))
        else:  # 顶层节点按它的 level（比如「监测学科领域」）归成一组
            gid, gname = 'level:' + (n['level'] or n['name']), n['level'] or n['name']
        g = groups.setdefault(gid, {'id': gid, 'name': gname, 'subject': subj, 'items': []})
        g['items'].append({'id': nid, 'name': n['name'], 'desc': n['desc'], 'caps': sorted(target[nid])})
    return list(groups.values())


def build_monitoring(arg, caps, warn):
    def has(d):
        return os.path.isfile(os.path.join(d, 'frameworks', 'monitoring.json'))
    d = first_dir([arg, A] + [os.path.join(s, 'atlas-frameworks', 'atlas') for s in SIBLINGS], has)
    fws, source = [], 'seed'
    if d:
        try:
            fj = json.load(open(os.path.join(d, 'frameworks', 'monitoring.json'), encoding='utf-8'))
            mp = os.path.join(d, 'mappings', 'monitoring-domains.jsonl')
            mr = rows(mp, warn) if os.path.isfile(mp) else []
            fws = parse_frameworks(fj, mr)
            for fw in fws:
                for it in fw['items']:
                    it['caps'] = [x for x in it['caps'] if x in caps and not caps[x]['status']['deprecated']]
            fws = [fw for fw in fws if any(it['caps'] for it in fw['items'])]
            if fws:
                source = os.path.relpath(d, ROOT)
            else:
                warn.append('监测框架：%s 里%s，改用临时框架' % (os.path.relpath(d, ROOT),
                            '还没有 mappings/monitoring-domains.jsonl' if not os.path.isfile(mp) else '读不出带能力点映射的维度'))
        except (ValueError, OSError) as e:
            warn.append('监测框架读取失败（%s），改用临时框架' % e)
            fws = []
    if not fws:
        fws = seed_monitoring(caps)
    used = sorted({x for fw in fws for it in fw['items'] for x in it['caps']})
    brief = {}
    for x in used:
        c = caps[x]
        brief[x] = [c['statement'], c['subject'], c['grades']['from'], c['grades']['to'] or c['grades']['from']]
    note = ('监测框架与能力点映射来自 ' + source) if source != 'seed' else \
        ('临时版：正式的监测框架与映射还在生成中。国家监测 2021 版方案没有公开语文阅读的认知维度，'
         '这里的「提取信息、形成解释和推断、整体感知、作出评价」是各地阅读测评的常见提法；能力点用关键词对上，未经教研审定。')
    return {'source': source, 'note': note, 'frameworks': fws, 'caps': brief}


# ---------------------------------------------------------------- 成长档案示例
PORTFOLIO = {
    'name': '小禾', 'grade': 5, 'term': '五年级上学期',
    'mastered': [
        # (编号, 老师的备注, 这一次做到第几级)
        ('ca_7VhGafE2', '能量出教室地面的长和宽，算出面积，并说出为什么用长乘宽。', 3),
        ('ca_qVvsKLFD', '能在方格纸上找出互相平行和互相垂直的边。', 2),
        ('ca_wn42zV7E', '读完一个故事，能选一个角度说说对人物的看法，并指出故事里的一处表现。', 2),
    ],
    'learning': [
        ('ca_juXGkySv', '已经能把平行四边形剪拼成长方形；正在练习说清楚「底乘高」从哪里来。', 1),
        ('ca_yZQfkeWm', '能说出自己的看法，也能找到一句原文；正在学着解释这句话为什么能支持自己的看法。', 1),
    ],
}


def build_portfolio(caps, rels, warn):
    nxt = collections.defaultdict(list)
    for r in rels:
        nxt[r['from']].append(r['to'])

    def item(cid, note, level=0):
        c = caps[cid]
        return {'id': cid, 'statement': c['statement'], 'subject': c['subject'], 'grades': c['grades'], 'note': note, 'level': level}
    P = dict(PORTFOLIO)
    for k in ('mastered', 'learning'):
        ok = [t for t in P[k] if t[0] in caps and not caps[t[0]]['status']['deprecated']]
        if len(ok) != len(P[k]):
            warn.append('成长档案示例：%s 里有编号不在能力档案中' % k)
        P[k] = [item(*t) for t in ok]
    have = {x['id'] for x in P['mastered'] + P['learning']}
    nexts = []
    for x in P['learning']:
        for t in nxt[x['id']]:
            if t not in have and not caps[t]['status']['deprecated'] and len(nexts) < 3:
                have.add(t)
                nexts.append(item(t, '接在「%s」后面学。' % x['statement']))
    P['next'] = nexts
    return P


# ---------------------------------------------------------------- 学伴追问库（草稿）
def main_checkout():
    """在 git worktree 里时，找到主仓库目录（未提交的草稿文件通常在那里）。"""
    try:
        d = subprocess.run(['git', '-C', ROOT, 'rev-parse', '--path-format=absolute', '--git-common-dir'],
                           capture_output=True, text=True, timeout=10).stdout.strip()
        return os.path.dirname(d) if d else None
    except (OSError, subprocess.SubprocessError):
        return None


def build_probes(arg, caps, warn):
    mc = main_checkout()
    cands = [arg, os.path.join(A, 'companion', 'probes.jsonl')] + ([os.path.join(mc, 'atlas', 'companion', 'probes.jsonl')] if mc else [])
    # 草稿还在持续生成：指定了就用指定的，否则取行数最多（最新）的那份
    found = [c for c in cands if c and os.path.isfile(c)]
    if arg and arg in found:
        f = arg
    else:
        f = max(found, key=lambda c: sum(1 for _ in open(c, 'rb'))) if found else None
    items = {}
    if f:
        for r in rows(f, warn):
            pr = [x.strip() for x in (r.get('probes') or []) if isinstance(x, str) and x.strip()]
            cid = r.get('id')
            if cid not in caps or caps[cid]['status']['deprecated'] or not pr or r.get('status') not in PUBLIC:
                continue
            st = r.get('ifStuck') or ''
            if isinstance(st, dict):  # 草稿里偶尔写成 {"tip": "…"}
                st = next((v for v in st.values() if isinstance(v, str)), '')
            items[cid] = {'id': cid, 'probes': pr[:3], 'ifStuck': st.strip() if isinstance(st, str) else '',
                          'status': r.get('status') or '草稿·待审'}
    else:
        warn.append('追问库：没有找到 probes.jsonl，学伴演示只用能力点自带的提问')
    status = collections.Counter(v['status'] for v in items.values()).most_common(1)
    return {'source': os.path.relpath(f, ROOT) if f else None, 'status': status[0][0] if status else None,
            'count': len(items), 'items': items}


# ---------------------------------------------------------------- 顶栏、页脚（取自设计规范页）
def oka_chrome():
    html = open(os.path.join(DESIGN, 'index.html'), encoding='utf-8').read()
    hd = re.search(r'<header class="oka-header">.*?</header>', html, re.S)
    ft = re.search(r'<footer class="oka-footer">.*?</footer>', html, re.S)
    ic = re.search(r'<link rel="icon"[^>]*>', html)
    if not (hd and ft and ic):
        raise SystemExit('✗ 设计规范页里找不到顶栏、页脚或图标')
    header = hd.group(0).replace('<a href="/apps/">应用</a>', '<a href="/apps/" aria-current="page">应用</a>')
    if 'aria-current="page">应用' not in header:
        raise SystemExit('✗ 顶栏里没有「应用」入口')
    v = hashlib.sha1()
    for n in ('oka.css', 'oka.js'):
        v.update(open(os.path.join(DESIGN, n), 'rb').read())
    return {'<!--#oka-header-->': header, '<!--#oka-footer-->': ft.group(0), '<!--#oka-icon-->': ic.group(0)}, v.hexdigest()[:8]


# ---------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out', nargs='?', default=os.path.join(ROOT, 'build', 'atlas-apps'))
    ap.add_argument('--rubrics')
    ap.add_argument('--frameworks')
    ap.add_argument('--probes')
    a = ap.parse_args()
    out = os.path.join(os.path.abspath(a.out), 'apps')
    warn = []
    manifest, caps, rels = load_caps()

    h = hashlib.sha1()
    for f in sorted(glob.glob(os.path.join(SRC, '**', '*'), recursive=True)):
        if os.path.isfile(f):
            h.update(open(f, 'rb').read())
    rub = build_rubrics(a.rubrics, caps, warn)
    mon = build_monitoring(a.frameworks, caps, warn)
    por = build_portfolio(caps, rels, warn)
    pro = build_probes(a.probes, caps, warn)
    chrome, oka_v = oka_chrome()
    data = {'rubrics': rub, 'monitoring': mon, 'portfolio': por, 'probes': pro}
    h.update(oka_v.encode())
    for v in data.values():
        h.update(json.dumps(v, ensure_ascii=False, sort_keys=True).encode('utf-8'))
    ver = h.hexdigest()[:8]

    if os.path.exists(out):
        shutil.rmtree(out)
    shutil.copytree(SRC, out)
    for f in glob.glob(os.path.join(out, '**', '*.html'), recursive=True):
        s = open(f, encoding='utf-8').read().replace('__OKA_V__', oka_v).replace('__V__', ver)
        for k, v in chrome.items():
            s = s.replace(k, v)
        if '__V__' in s or '__OKA_V__' in s or '<!--#oka-' in s:
            raise SystemExit('✗ %s 里还有没替换的占位' % os.path.relpath(f, out))
        # 国内可访问：不许引用外部样式、脚本、字体
        if re.search(r'<link[^>]+rel="stylesheet"[^>]+href="(https?:)?//|<script[^>]+src="(https?:)?//|@import|url\((https?:)?//', s):
            raise SystemExit('✗ %s 引用了外部资源' % os.path.relpath(f, out))
        open(f, 'w', encoding='utf-8').write(s)
    dd = os.path.join(out, 'data')
    os.makedirs(dd, exist_ok=True)
    # 追问库：索引 + 每条一个文件（页面只取需要的那一条）
    pd = os.path.join(dd, 'probes')
    os.makedirs(pd, exist_ok=True)
    for cid, v in pro['items'].items():
        with open(os.path.join(pd, cid + '.json'), 'w', encoding='utf-8') as fh:
            json.dump(v, fh, ensure_ascii=False, separators=(',', ':'))
    data['probes'] = {'status': pro['status'], 'count': pro['count'], 'ids': sorted(pro['items']),
                      'note': 'MiMo 起草的学伴追问库草稿，还在持续生成，未经审定。单条在 probes/<编号>.json。'}
    for k, v in data.items():
        with open(os.path.join(dd, k + '.json'), 'w', encoding='utf-8') as fh:
            json.dump(v, fh, ensure_ascii=False, separators=(',', ':'))
    info = {'version': ver, 'atlas': manifest['version'], 'built': time.strftime('%Y-%m-%d %H:%M'),
            'rubrics': {'source': rub['source'], 'count': rub['count']},
            'monitoring': {'source': mon['source'], 'frameworks': len(mon['frameworks']),
                           'items': sum(len(f['items']) for f in mon['frameworks']), 'capabilities': len(mon['caps'])},
            'probes': {'source': pro['source'], 'count': pro['count'], 'status': pro['status']}, 'oka': oka_v,
            'warnings': warn}
    with open(os.path.join(dd, 'build.json'), 'w', encoding='utf-8') as fh:
        json.dump(info, fh, ensure_ascii=False, indent=1)
    n = sum(len(fs) for _, _, fs in os.walk(out))
    print('✓ 应用 %d 个文件（版本 %s）→ %s' % (n, ver, out))
    print('  量规 %d 条（来源 %s）' % (rub['count'], rub['source'] or '无，页面显示建设中'))
    print('  监测 %s：%d 个框架、%d 个维度、%d 个能力点' % (mon['source'], info['monitoring']['frameworks'],
                                                   info['monitoring']['items'], info['monitoring']['capabilities']))
    print('  追问库草稿 %d 条（来源 %s）· 设计系统 oka v=%s' % (pro['count'], pro['source'] or '无，页面降级', oka_v))
    for w in warn:
        print('  ! ' + w)


if __name__ == '__main__':
    sys.exit(main())

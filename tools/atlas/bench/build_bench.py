#!/usr/bin/env python3
"""从图谱自动出 K12-CurriculumBench 第一版题目。

    python3 tools/atlas/bench/build_bench.py            # 写 bench/v1/items.jsonl
    python3 tools/atlas/bench/build_bench.py --stats    # 只打印候选池大小，不写文件

四类题（每类 150 题，种子固定为 20261127，重跑结果逐字节相同）：
  stage    学段定位      给能力点说法，问属于哪个学段（四选一）
  source   课标出处      给一段课标原文，问出自哪个学科、哪个学段（四选一）
  prereq   前置判断      给 A、B，问学 B 之前是否必须先会 A（是/否）
                         只用 hard 关系（是）、hard 关系反向（否）、图上明显无关的对照组（否）
  literacy 核心素养归属  给能力点，问主要对应该学科哪一项核心素养（四选一）

只用“有课标原文支撑”的能力点：未弃用、有 standard.text，且能力点说法和原文的字面重合够高。
只读 atlas/，不改任何数据文件。
"""
import argparse
import collections
import glob
import json
import os
import random
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
OUT = os.path.join(ROOT, 'bench', 'v1', 'items.jsonl')
SEED = 20261127
PER_TYPE = 150
VERSION = 'K12-CurriculumBench v1'

# ---------------------------------------------------------------- 学段
BANDS = ['1-2', '3-4', '5-6', '7-9', '10-12']
BAND_LABEL = {
    '1-2': '小学1–2年级（第一学段）',
    '3-4': '小学3–4年级（第二学段）',
    '5-6': '小学5–6年级（第三学段）',
    '7-9': '初中7–9年级（第四学段）',
    '10-12': '高中10–12年级',
}
SHORT_BAND = {'1-2': '1–2年级', '3-4': '3–4年级', '5-6': '5–6年级', '7-9': '初中', '10-12': '高中'}
STAGE_BAND = {'第一学段': '1-2', '第二学段': '3-4', '第三学段': '5-6', '第四学段': '7-9'}
BAND_RANGE = {'1-2': (1, 2), '3-4': (3, 4), '5-6': (5, 6), '7-9': (7, 9), '10-12': (10, 12)}
# 义务教育阶段只在初中开设的学科：课标文件本身就决定了学段
JUNIOR_ONLY = {'物理', '化学', '生物学', '地理', '历史'}

# ---------------------------------------------------------------- 核心素养（课标文件里的官方列表）
LIT_COMPULSORY = {
    '语文': ['文化自信', '语言运用', '思维能力', '审美创造'],
    '英语': ['语言能力', '文化意识', '思维品质', '学习能力'],
    '道德与法治': ['政治认同', '道德修养', '法治观念', '健全人格', '责任意识'],
    '科学': ['科学观念', '科学思维', '探究实践', '态度责任'],
    '物理': ['物理观念', '科学思维', '科学探究', '科学态度与责任'],
    '化学': ['化学观念', '科学思维', '科学探究与实践', '科学态度与责任'],
    '生物学': ['生命观念', '科学思维', '探究实践', '态度责任'],
    '地理': ['人地协调观', '综合思维', '区域认知', '地理实践力'],
    '历史': ['唯物史观', '时空观念', '史料实证', '历史解释', '家国情怀'],
    '信息科技': ['信息意识', '计算思维', '数字化学习与创新', '信息社会责任'],
    '艺术': ['审美感知', '艺术表现', '创意实践', '文化理解'],
    '劳动': ['劳动观念', '劳动能力', '劳动习惯和品质', '劳动精神'],
}
LIT_MATH_PRIMARY = ['数感', '量感', '符号意识', '运算能力', '几何直观', '空间观念',
                    '推理意识', '数据意识', '模型意识', '应用意识', '创新意识']
LIT_MATH_JUNIOR = ['抽象能力', '运算能力', '几何直观', '空间观念', '推理能力',
                   '数据观念', '模型观念', '应用意识', '创新意识']
FOREIGN = ['语言能力', '文化意识', '思维品质', '学习能力']
LIT_SENIOR = {
    '语文': ['语言建构与运用', '思维发展与提升', '审美鉴赏与创造', '文化传承与理解'],
    '数学': ['数学抽象', '逻辑推理', '数学建模', '直观想象', '数学运算', '数据分析'],
    '英语': FOREIGN, '日语': FOREIGN, '俄语': FOREIGN, '德语': FOREIGN, '法语': FOREIGN, '西班牙语': FOREIGN,
    '思想政治': ['政治认同', '科学精神', '法治意识', '公共参与'],
    '物理': ['物理观念', '科学思维', '科学探究', '科学态度与责任'],
    '化学': ['宏观辨识与微观探析', '变化观念与平衡思想', '证据推理与模型认知',
           '科学探究与创新意识', '科学态度与社会责任'],
    '生物学': ['生命观念', '科学思维', '科学探究', '社会责任'],
    '地理': ['人地协调观', '综合思维', '区域认知', '地理实践力'],
    '历史': ['唯物史观', '时空观念', '史料实证', '历史解释', '家国情怀'],
    '信息技术': ['信息意识', '计算思维', '数字化学习与创新', '信息社会责任'],
    '通用技术': ['技术意识', '工程思维', '创新设计', '图样表达', '物化能力'],
    '艺术': ['艺术感知', '创意表达', '审美情趣', '文化理解'],
    '美术': ['图像识读', '美术表现', '审美判断', '创意实践', '文化理解'],
    # 体育与健康、音乐（高中）只有三项素养，凑不成四选一，不出这类题
}

# ---------------------------------------------------------------- 课标出处：相近学科（干扰项来源）
RELATED = {
    '数学': ['物理', '信息科技', '信息技术', '科学', '通用技术'],
    '物理': ['科学', '化学', '数学', '通用技术'],
    '化学': ['科学', '生物学', '物理'],
    '生物学': ['科学', '化学', '地理', '体育与健康'],
    '科学': ['物理', '化学', '生物学', '地理', '劳动'],
    '地理': ['科学', '历史', '生物学'],
    '历史': ['道德与法治', '思想政治', '语文', '地理'],
    '语文': ['历史', '英语', '道德与法治', '艺术'],
    '英语': ['语文'],
    '道德与法治': ['思想政治', '历史', '语文', '劳动'],
    '思想政治': ['道德与法治', '历史', '地理'],
    '信息科技': ['信息技术', '数学', '科学', '通用技术'],
    '信息技术': ['信息科技', '通用技术', '数学'],
    '通用技术': ['劳动', '信息技术', '物理'],
    '劳动': ['通用技术', '科学', '道德与法治'],
    '艺术': ['音乐', '美术', '语文'],
    '音乐': ['艺术', '美术'],
    '美术': ['艺术', '音乐', '通用技术'],
    '体育与健康': ['生物学', '劳动', '科学'],
}
# 内容本就重叠、同学段互作干扰项会让答案不唯一的成对文件
NO_SAME_BAND_PAIRS = {frozenset(p) for p in [('艺术', '音乐'), ('艺术', '美术'), ('音乐', '美术')]}
SUBJECT_TOKENS = {
    '数学': ['数学'], '物理': ['物理'], '化学': ['化学'], '生物学': ['生物'], '科学': ['科学课', '科学课程'],
    '地理': ['地理'], '历史': ['历史课', '历史课程', '历史学科'], '语文': ['语文'], '英语': ['英语'],
    '道德与法治': ['道德与法治'], '思想政治': ['思想政治', '思政'], '信息科技': ['信息科技'],
    '信息技术': ['信息技术'], '通用技术': ['通用技术'], '劳动': ['劳动课', '劳动课程'],
    '艺术': ['艺术课', '艺术课程'], '音乐': ['音乐课', '音乐课程', '音乐鉴赏'], '美术': ['美术'],
    '体育与健康': ['体育与健康', '体育课'],
}
ALL_LIT = ({x for v in LIT_COMPULSORY.values() for x in v} | {x for v in LIT_SENIOR.values() for x in v}
           | set(LIT_MATH_PRIMARY) | set(LIT_MATH_JUNIOR) | {'运动能力', '健康行为', '体育品德'})
STAGE_LEAK = re.compile(r'高中|初中|小学|年级|学段|义务教育|必修|选修|模块|学期|中学')


# ---------------------------------------------------------------- 工具
def bigrams(s):
    s = re.sub(r'[\s，。；、：！？“”‘’（）()《》〈〉,.;:!?\-—…·①-⑳\d]', '', s or '')
    return {s[i:i + 2] for i in range(len(s) - 1)}


def recall(a, b):
    """a 的二元组有多少落在 b 里。"""
    A = bigrams(a)
    return len(A & bigrams(b)) / len(A) if A else 0.0


def jaccard(a, b):
    A, B = bigrams(a), bigrams(b)
    return len(A & B) / len(A | B) if A and B else 0.0


def clean_text(t):
    t = re.sub(r'(\s*\d+\s*)?(/G[0-9A-F]{2,3})+', '', t or '')
    t = re.sub(r'\s+([，。；、：！？）])', r'\1', t)
    t = re.sub(r'([（])\s+', r'\1', t)
    t = re.sub(r'\s{2,}', ' ', t)
    return t.strip()


def show(st):
    """题面里的能力点说法：去掉“（例39）”“（参见案例1）”这类课标内部引用。"""
    st = re.sub(r'\s*[（(](例|参见|参考|见)[^）)]{0,20}[）)]', '', st or '')
    return st.strip()


def strip_neng(s):
    return s[1:] if s.startswith('能') else s


def load():
    caps = {}
    for f in sorted(glob.glob(os.path.join(ROOT, 'atlas', 'capabilities', '*.jsonl'))):
        with open(f, encoding='utf-8') as fh:
            for line in fh:
                c = json.loads(line)
                caps[c['id']] = c
    rels = []
    with open(os.path.join(ROOT, 'atlas', 'relations.jsonl'), encoding='utf-8') as fh:
        for line in fh:
            rels.append(json.loads(line))
    return caps, rels


def doc_level(c):
    doc = (c.get('standard') or {}).get('doc') or ''
    if doc.startswith('义务教育'):
        return 'compulsory'
    if doc.startswith('普通高中'):
        return 'senior'
    return None


def supported(c, min_recall=0.6):
    """未弃用 + 有课标原文 + 说法基本能在原文里找到。"""
    if c['status'].get('deprecated'):
        return False
    if len(show(c['statement'])) < 10:      # 被截断的残句（如“能说出中华人民共和国”）不出题
        return False
    s = c.get('standard') or {}
    if not s.get('text') or not s.get('doc'):
        return False
    return recall(strip_neng(c['statement']), clean_text(s['text'])) >= min_recall


def band_of(c):
    """由课标文件和学段字段决定的学段；与 grades 不一致就返回 None（不出题）。"""
    s = c.get('standard') or {}
    g = c['grades']
    lvl = doc_level(c)
    if lvl == 'senior':
        return '10-12' if (g['from'], g['to']) == (10, 12) else None
    if lvl != 'compulsory':
        return None
    stage = s.get('stage')
    band = STAGE_BAND.get(stage)
    if band is None and c['subject'] in JUNIOR_ONLY:
        band = '7-9'
    if band is None:
        return None
    lo, hi = BAND_RANGE[band]
    if band == '7-9':
        ok = lo <= g['from'] and g['to'] <= hi
    else:
        ok = (g['from'], g['to']) == (lo, hi)
    return band if ok else None


def grade_band(c):
    g = c['grades']
    for b in BANDS:
        lo, hi = BAND_RANGE[b]
        if lo <= g['from'] and g['to'] <= hi:
            return b
    return None


def basis(c):
    s = c['standard']
    return {'doc': s.get('doc'), 'page': s.get('page'), 'stage': s.get('stage'),
            'course': s.get('course'), 'text': clean_text(s.get('text'))}


def shuffle_options(rng, correct, distractors):
    opts = [correct] + list(distractors)
    rng.shuffle(opts)
    letters = 'ABCD'[:len(opts)]
    return dict(zip(letters, opts)), letters[opts.index(correct)]


def round_robin(rng, groups, n):
    """groups: {key: [items]}；轮流从各组取，保证学科/学段分布不被大组吞掉。"""
    keys = sorted(groups)
    for k in keys:
        rng.shuffle(groups[k])
    out, i = [], 0
    while len(out) < n and any(groups[k] for k in keys):
        k = keys[i % len(keys)]
        if groups[k]:
            out.append(groups[k].pop())
        i += 1
    return out


# ---------------------------------------------------------------- 题型一：学段定位
def make_stage(caps, rng):
    pool = collections.defaultdict(list)
    seen = set()
    for c in caps.values():
        if not supported(c):
            continue
        b = band_of(c)
        if not b:
            continue
        key = (c['subject'], c['statement'])
        if key in seen:
            continue
        seen.add(key)
        # 同学科同说法（近似）出现在别的学段 → 答案不唯一，跳过
        pool[b].append(c)
    # 同学科不同学段近似重复的说法剔除
    by_subj = collections.defaultdict(list)
    for b, cs in pool.items():
        for c in cs:
            by_subj[c['subject']].append((b, c))
    bad = set()
    for subj, lst in by_subj.items():
        for i, (b1, c1) in enumerate(lst):
            for b2, c2 in lst[i + 1:]:
                if b1 != b2 and jaccard(c1['statement'], c2['statement']) >= 0.6:
                    bad.add(c1['id'])
                    bad.add(c2['id'])
    # 只在一个学段有课标的学科（音乐、美术、通用技术、信息技术、思想政治、小语种……）
    # 题面写了学科名就等于给了答案，不出这类题
    subj_bands = collections.defaultdict(set)
    for c in caps.values():
        if grade_band(c):
            subj_bands[c['subject']].add(grade_band(c))
    for cs in pool.values():
        for c in cs:
            if len(subj_bands[c['subject']]) < 2:
                bad.add(c['id'])
    stats = {b: len([c for c in cs if c['id'] not in bad]) for b, cs in pool.items()}
    per_band = PER_TYPE // len(BANDS)
    items = []
    for b in BANDS:
        groups = collections.defaultdict(list)
        for c in pool[b]:
            if c['id'] not in bad:
                groups[c['subject']].append(c)
        for c in round_robin(rng, groups, per_band):
            idx = BANDS.index(b)
            others = sorted([x for x in BANDS if x != b], key=lambda x: (abs(BANDS.index(x) - idx), rng.random()))
            opts, ans = shuffle_options(rng, BAND_LABEL[b], [BAND_LABEL[x] for x in others[:3]])
            items.append({
                'type': 'stage', 'type_zh': '学段定位', 'subject': c['subject'], 'band': b,
                'question': '下面是{}课程标准里的一条能力要求：\n「{}」\n它属于哪个学段？'.format(c['subject'], show(c['statement'])),
                'options': opts, 'answer': ans,
                'capability_ids': [c['id']],
                'basis': dict(basis(c), rule='课标文件为{}，学段字段为「{}」，年级 {}–{}'.format(
                    c['standard']['doc'], c['standard'].get('stage') or '（初中专设学科）',
                    c['grades']['from'], c['grades']['to'])),
            })
    return items, stats


# ---------------------------------------------------------------- 题型二：课标出处
def best_excerpt(c):
    text = clean_text(c['standard']['text'])
    parts = [p.strip() for p in re.split(r'(?<=[。；;！？])', text) if p.strip()]
    if not parts:
        return None
    best = max(parts, key=lambda p: recall(strip_neng(c['statement']), p))
    best = re.sub(r'^[①-⑳\d]+[.、．]?\s*', '', best).strip()
    # 课标在句尾括注的核心素养名（如“（政治认同、法治观念）”）等于告诉了学科，删掉
    best = re.sub(r'\s*[（(]([^（）()]*)[）)]',
                  lambda m: '' if all(x.strip() in ALL_LIT for x in re.split(r'[、，,]', m.group(1))) else m.group(0),
                  best).strip()
    return best


def make_source(caps, rng):
    banded = []
    for c in caps.values():
        if not supported(c):
            continue
        b = band_of(c)
        if b and c['subject'] in RELATED:
            banded.append((c, b))
    combos = collections.Counter((c['subject'], b) for c, b in banded)
    combos = {k for k, v in combos.items() if v >= 5}
    texts = collections.defaultdict(list)          # (subject, band) -> 原文片段
    for c, b in banded:
        texts[(c['subject'], b)].append(clean_text(c['standard']['text']))

    cands, seen = collections.defaultdict(list), set()
    for c, b in banded:
        ex = best_excerpt(c)
        if not ex or not (18 <= len(ex) <= 160) or ex in seen:
            continue
        if re.match(r'^[的地得和与及并或而、，。；：）)」”]', ex) or STAGE_LEAK.search(ex):
            continue
        if any(tok in ex for toks in SUBJECT_TOKENS.values() for tok in toks):
            continue
        seen.add(ex)
        subj = c['subject']
        idx = BANDS.index(b)
        same_subj = sorted([(subj, x) for x in BANDS if x != b and (subj, x) in combos],
                           key=lambda k: (abs(BANDS.index(k[1]) - idx), rng.random()))
        rel_same = [(r, b) for r in RELATED[subj] if (r, b) in combos
                    and frozenset((r, subj)) not in NO_SAME_BAND_PAIRS]
        rel_adj = sorted([(r, x) for r in RELATED[subj] for x in BANDS if x != b and (r, x) in combos],
                         key=lambda k: (abs(BANDS.index(k[1]) - idx), rng.random()))
        rng.shuffle(rel_same)
        picks = []
        for k in same_subj[:1] + rel_same[:2] + rel_adj[:2] + same_subj[1:2]:
            if k not in picks and len(picks) < 3:
                picks.append(k)
        if len(picks) < 3:
            continue
        # 原文在干扰项学科学段里也能找到几乎相同的话 → 答案不唯一
        if any(jaccard(ex, t) >= 0.5 for k in picks for t in texts[k]):
            continue
        cands[subj].append((c, b, ex, picks))
    stats = {k: len(v) for k, v in cands.items()}
    chosen = round_robin(rng, cands, PER_TYPE)
    items = []
    for c, b, ex, picks in chosen:
        lab = lambda k: '{} · {}'.format(k[0], SHORT_BAND[k[1]])
        opts, ans = shuffle_options(rng, lab((c['subject'], b)), [lab(k) for k in picks])
        items.append({
            'type': 'source', 'type_zh': '课标出处', 'subject': c['subject'], 'band': b,
            'question': '下面这段话摘自我国某一学科课程标准的「课程内容 / 学业要求」部分：\n「{}」\n它出自哪个学科、哪个学段？'.format(ex),
            'options': opts, 'answer': ans,
            'capability_ids': [c['id']],
            'basis': dict(basis(c), excerpt=ex,
                          rule='原文所在课标文件 {}，学段 {}'.format(c['standard']['doc'], SHORT_BAND[b])),
        })
    return items, stats


# ---------------------------------------------------------------- 题型三：前置判断
def make_prereq(caps, rels, rng):
    ok = {cid for cid, c in caps.items() if supported(c, 0.5)}
    succ = collections.defaultdict(set)
    und = collections.defaultdict(set)
    for r in rels:
        if r['from'] in caps and r['to'] in caps:
            succ[r['from']].add(r['to'])
            und[r['from']].add(r['to'])
            und[r['to']].add(r['from'])

    def reach(a, b):
        stack, vis = [a], {a}
        while stack:
            x = stack.pop()
            if x == b:
                return True
            for y in succ[x]:
                if y not in vis:
                    vis.add(y)
                    stack.append(y)
        return False

    def near(a, b, k=3):
        frontier, vis = {a}, {a}
        for _ in range(k):
            frontier = {y for x in frontier for y in und[x]} - vis
            if b in frontier:
                return True
            vis |= frontier
        return False

    hard = [r for r in rels if r['strength'] == 'hard' and r['from'] in ok and r['to'] in ok
            and caps[r['from']]['subject'] == caps[r['to']]['subject']]
    rng.shuffle(hard)

    def gband(c):
        g = c['grades']
        for b in BANDS:
            lo, hi = BAND_RANGE[b]
            if lo <= g['from'] and g['to'] <= hi:
                return b
        return None

    def q(a, b):
        return ('在{}学习中，有两条能力要求：\nA：「{}」\nB：「{}」\n'
                '学 B 之前，是否必须先会 A？').format(caps[a]['subject'], show(caps[a]['statement']), show(caps[b]['statement']))

    def item(a, b, yes, sub, rule, rel=None):
        opts = {'A': '是，必须先会 A', 'B': '否，不是必须先会 A'}
        bs = {'A': dict(basis(caps[a]), id=a), 'B': dict(basis(caps[b]), id=b), 'rule': rule}
        if rel:
            bs['relation'] = {k: rel.get(k) for k in ('from', 'to', 'strength', 'kind', 'reason')}
        return {'type': 'prereq', 'type_zh': '前置判断', 'subtype': sub,
                'subject': caps[b]['subject'], 'band': gband(caps[b]),
                'question': q(a, b), 'options': opts, 'answer': 'A' if yes else 'B',
                'capability_ids': [a, b], 'basis': bs}

    n_pos, n_rev = 75, 30
    n_ctrl = PER_TYPE - n_pos - n_rev
    pos_groups = collections.defaultdict(list)
    for r in hard:
        pos_groups[(caps[r['to']]['subject'], gband(caps[r['to']]))].append(r)
    pos = round_robin(rng, pos_groups, n_pos)
    used = {(r['from'], r['to']) for r in pos}
    items = [item(r['from'], r['to'], True, 'hard', '图谱 hard 关系：A 是 B 的必需前置', r) for r in pos]

    rev_pool = [r for r in hard if (r['from'], r['to']) not in used and not reach(r['to'], r['from'])]
    rev_groups = collections.defaultdict(list)
    for r in rev_pool:
        rev_groups[(caps[r['to']]['subject'], gband(caps[r['to']]))].append(r)
    for r in round_robin(rng, rev_groups, n_rev):
        items.append(item(r['to'], r['from'], False, 'reversed',
                          '图谱 hard 关系方向相反（B 是 A 的前置），图中无 A→B 路径', r))

    # 对照组：同学科、同学段、图上 2 步内不相连、互不可达、字面几乎不重合
    subj_caps = collections.defaultdict(list)
    for cid in ok:
        c = caps[cid]
        if c['subject'] in ('数学', '物理') and gband(c):
            subj_caps[(c['subject'], gband(c))].append(cid)
    ctrl_groups = collections.defaultdict(list)
    seen_pairs = set()
    for key in sorted(subj_caps):
        lst = sorted(subj_caps[key])
        tries = 0
        while len(ctrl_groups[key]) < 15 and tries < 20000:
            tries += 1
            a, b = rng.sample(lst, 2)
            ca, cb = caps[a], caps[b]
            if ca['domain'] and cb['domain'] and set(ca['domain']) & set(cb['domain']) - {'学科内容'}:
                continue
            if (a, b) in seen_pairs or jaccard(ca['statement'], cb['statement']) > 0.08:
                continue
            if jaccard(ca['standard']['text'], cb['standard']['text']) > 0.15:
                continue
            if reach(a, b) or reach(b, a) or near(a, b, 2):
                continue
            seen_pairs.add((a, b))
            ctrl_groups[key].append((a, b))
    for a, b in round_robin(rng, ctrl_groups, n_ctrl):
        items.append(item(a, b, False, 'control', '对照组：同学科同学段、图中互不可达且 2 步内不相连、内容无字面重合'))
    stats = {'hard_edges_usable': len(hard), 'reverse_pool': len(rev_pool),
             'control_pool': sum(len(v) for v in ctrl_groups.values())}
    return items, stats


# ---------------------------------------------------------------- 题型四：核心素养归属
def lit_list(c):
    lvl = doc_level(c)
    subj = c['subject']
    g = c['grades']
    if lvl == 'compulsory':
        if subj == '数学':
            if g['to'] <= 6:
                return LIT_MATH_PRIMARY, '义务教育数学（小学）'
            if g['from'] >= 7:
                return LIT_MATH_JUNIOR, '义务教育数学（初中）'
            return None, None
        return LIT_COMPULSORY.get(subj), '义务教育' + subj
    if lvl == 'senior':
        return LIT_SENIOR.get(subj), '普通高中' + subj
    return None, None


def make_literacy(caps, rng):
    groups = collections.defaultdict(list)
    for c in caps.values():
        if not supported(c):
            continue
        lit = (c['standard'] or {}).get('literacy') or []
        if len(lit) != 1:
            continue
        lst, scope = lit_list(c)
        if not lst or len(lst) < 4 or lit[0] not in lst:
            continue
        if lit[0] in c['statement']:
            continue
        groups[(scope, lit[0])].append(c)
    stats = {'{}:{}'.format(*k): len(v) for k, v in groups.items()}
    # 先按“课标文件”轮转，再在文件内按素养轮转，避免语文“语言运用”一家独大
    by_scope = collections.defaultdict(dict)
    for (scope, l), cs in groups.items():
        by_scope[scope][l] = cs
    scope_lists = {}
    for scope, d in by_scope.items():
        scope_lists[scope] = round_robin(rng, {k: list(v) for k, v in d.items()}, 10 ** 6)
    chosen = round_robin(rng, scope_lists, PER_TYPE)
    items = []
    for c in chosen:
        lst, scope = lit_list(c)
        ans = c['standard']['literacy'][0]
        others = [x for x in lst if x != ans]
        rng.shuffle(others)
        opts, letter = shuffle_options(rng, ans, others[:3])
        b = band_of(c) or grade_band(c)
        items.append({
            'type': 'literacy', 'type_zh': '核心素养归属', 'subject': c['subject'], 'band': b,
            'question': '依据《{}》，下面这条能力要求主要对应该学科的哪一项核心素养？\n「{}」'.format(
                c['standard']['doc'], show(c['statement'])),
            'options': opts, 'answer': letter,
            'capability_ids': [c['id']],
            'basis': dict(basis(c), literacy=ans, literacy_list=lst, scope=scope,
                          rule='图谱 standard.literacy 只标了一项，且属于该课标的官方素养列表'),
        })
    return items, stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--stats', action='store_true')
    args = ap.parse_args()
    caps, rels = load()
    rng = random.Random(SEED)
    out, allstats = [], {}
    for name, fn in [('stage', lambda: make_stage(caps, rng)),
                     ('source', lambda: make_source(caps, rng)),
                     ('prereq', lambda: make_prereq(caps, rels, rng)),
                     ('literacy', lambda: make_literacy(caps, rng))]:
        items, stats = fn()
        allstats[name] = stats
        for i, it in enumerate(items, 1):
            it['id'] = '{}-{:03d}'.format(name, i)
            it['version'] = VERSION
            out.append(it)
    print(json.dumps(allstats, ensure_ascii=False, indent=1))
    cnt = collections.Counter(it['type'] for it in out)
    print('题量', dict(cnt), '合计', len(out))
    if args.stats:
        return
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    keys = ['id', 'version', 'type', 'type_zh', 'subtype', 'subject', 'band', 'question', 'options',
            'answer', 'capability_ids', 'basis']
    with open(OUT, 'w', encoding='utf-8') as fh:
        for it in out:
            fh.write(json.dumps({k: it[k] for k in keys if k in it}, ensure_ascii=False) + '\n')
    print('写入', os.path.relpath(OUT, ROOT))


if __name__ == '__main__':
    sys.exit(main())

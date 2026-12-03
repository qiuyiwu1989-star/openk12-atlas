#!/usr/bin/env python3
"""draft.py — 让小米 MiMo 批量起草（起草者 = mimo，之后必须由别家审：Claude 或通义）。

五种任务：
  rubric   义务段量规（三级 + 卡点），写到 atlas/rubrics/<学科代号>.jsonl，status「MiMo 草稿·待审」
  probes   学伴追问库：3 个循序渐进的追问 + 卡住时往回退的提示，写到 atlas/companion/probes.jsonl
  en       英文版说法，写到 atlas/i18n/en.jsonl
  samples  样例作答：同一个任务，三个学生分别答到量规第 1、2、3 级的样子，写到 atlas/samples/anchors.jsonl
           （只给已经审定过三级量规的能力点写）
  diag     诊断题：1–2 道，每个错误选项对应一个卡点或一个缺失的前置，写到 atlas/companion/diagnostics.jsonl
  diag2    第二套诊断题：已审定第一套的义务段能力点再出 1 道考法不同的题，写到 atlas/companion/diagnostics-2.jsonl
  dev      发展维度标注：从 atlas/frameworks/task-demands.json 的任务要求词表里选 0–3 项，写到 atlas/mappings/development-mimo.jsonl
  search   搜索说法：老师、家长、学生找这个能力点时会输入的 5 种说法，写到 atlas/i18n/search-terms.jsonl（站内搜索用）

用法：
  . ~/.config/openk12/review.env
  python3 tools/atlas/mimo/draft.py rubric --subjects 物理,化学 [--limit 3] [--concurrency 6]
  python3 tools/atlas/mimo/draft.py probes [--limit 3]
  python3 tools/atlas/mimo/draft.py en [--limit 3]
  python3 tools/atlas/mimo/draft.py diag [--limit 3]
支持断点续跑：已经写过的编号会跳过。只用标准库。
"""
import argparse
import collections
import glob
import hashlib
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'quality'))
import cross_review as xr  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
A = os.path.join(ROOT, 'atlas')
SLUG = json.load(open(os.path.join(A, 'manifest.json'), encoding='utf-8'))['files']['capabilities']
SUBJ2SLUG = {}
for slug, rel in SLUG.items():
    for line in open(os.path.join(A, rel), encoding='utf-8'):
        if line.strip():
            SUBJ2SLUG[json.loads(line)['subject']] = slug
            break


def rows(p):
    return [json.loads(l) for l in open(p, encoding='utf-8') if l.strip()] if os.path.exists(p) else []


CAPS = {c['id']: c for f in glob.glob(os.path.join(A, 'capabilities', '*.jsonl')) for c in rows(f)}
PRE = collections.defaultdict(list)
for r in rows(os.path.join(A, 'relations.jsonl')):
    if r['from'] in CAPS:
        PRE[r['to']].append(CAPS[r['from']])

# 审定过的量规卡点：诊断题的错误选项优先对应这些卡点
READY = ('AI 共创版·已交叉审定', 'AI 共创版·已按审定修订')
PITFALLS, RUBRIC = {}, {}
for f in glob.glob(os.path.join(A, 'rubrics', '*.jsonl')):
    for r in rows(f):
        if r.get('status') in READY:
            PITFALLS[r['id']] = r.get('pitfalls') or []
            RUBRIC[r['id']] = r


DIAG1 = {r['id']: r for r in rows(os.path.join(A, 'companion', 'diagnostics.jsonl')) if r.get('status') in READY}
TD = {x['id']: x for x in json.load(open(os.path.join(A, 'frameworks', 'task-demands.json'), encoding='utf-8'))['items']
      if x['level'] == '任务要求'}


def show_items(items):
    out = []
    for it in items:
        if it.get('type') == 'choice':
            out.append('选择题：%s %s（答案 %s）' % (it['stem'], ' '.join('%s.%s' % kv for kv in sorted(it['options'].items())), it['answer']))
        else:
            out.append('观察任务：%s' % it['stem'])
    return '；'.join(out)


def gtext(c):
    g = c['grades']
    return '%s–%s 年级' % (g['from'], g['to']) if g['to'] and g['to'] != g['from'] else '%s 年级' % g['from']


def head(c):
    st = c['standard']
    src = ('\n【出处】%s%s' % (st.get('doc') or '', ' · ' + st['course'] if st.get('course') else '')) if (c['grades']['from'] or 0) >= 10 else ''
    return '【能力点】%s · %s：%s\n【课标原文】%s%s' % (c['subject'], gtext(c), c['statement'], st.get('text') or '（无）', src)


SYSTEM_HIGH = ('你是中国普通高中一线教研专家，熟悉普通高中各学科课程标准（2017 年版 2020 年修订）和学业质量水平。'
               '写给老师和学生看的内容要具体、准确、符合高中要求，不给学生贴标签，不评价人格。只输出一个 JSON 对象。')
SYSTEM = ('你是中国中小学一线教研专家，熟悉 2022 年版义务教育课程标准。写给老师和孩子看的内容要具体、准确、'
          '符合年级，不给孩子贴标签，不评价人格。只输出一个 JSON 对象。')

TASKS = {
    'rubric': lambda c: '\n'.join([
        head(c), '',
        '为这个能力点写三级量规和常见卡点：',
        '  第 1 级「正在形成」：已经开始做，但还缺关键一步。',
        '  第 2 级「基本达到」：正好达到课标原文的要求——不高也不低，这一级最重要。'
        + ('高中按「出处」里的模块要求写：必修对应学业质量合格水平，选择性必修、选修不要拔高到竞赛或大学内容。' if (c['grades']['from'] or 0) >= 10 else ''),
        '  第 3 级「熟练运用」：能讲清理由，或迁移到新情境。',
        '  每级一句话，写老师在课堂上能观察到的行为，可以带一个本年级的具体例子；例子不能超出本年级。',
        '  卡点 1–2 条：学生最常卡在哪一步、表现成什么样。',
        '  长度：每级不超过 80 字，每条卡点不超过 60 字。写一个最典型的例子就够，不要罗列。',
        '只输出 JSON：{"levels":[{"level":1,"label":"正在形成","text":"…"},{"level":2,"label":"基本达到","text":"…"},'
        '{"level":3,"label":"熟练运用","text":"…"}],"pitfalls":["…"],"basis":"第 2 级对应的课标要点，一句"}']),
    'probes': lambda c: '\n'.join([
        head(c),
        '【图谱里记录的前置】' + ('；'.join(p['statement'] for p in PRE.get(c['id'], [])[:4]) or '（无）'), '',
        '这是给 AI 学伴用的追问库。孩子正在学这个能力点时，学伴用对话引导，不直接给答案。',
        '写 3 个由浅入深的追问（用孩子听得懂的口语，适合本年级，第 3 个要让孩子说出理由），',
        '再写一句「卡住时」的提示：如果孩子答不上来，先退回到哪一个更基础的点、用什么问题问。',
        '只输出 JSON：{"probes":["…","…","…"],"ifStuck":"…"}']),
    'en': lambda c: '\n'.join([
        head(c), '',
        '把这个能力点的「说法」译成简洁、准确的英文，供国际研究者和开发者使用：',
        '用 "Can …" 开头；学科术语用国际通行的教育术语；不要意译成别的意思，也不要增加原文没有的内容。',
        '只输出 JSON：{"statementEn":"Can …","subjectEn":"…"}']),
    'samples': lambda c: '\n'.join([
        head(c),
        '【三级量规】' + '；'.join('第 %d 级「%s」：%s' % (x['level'], x['label'], x['text']) for x in RUBRIC[c['id']]['levels']),
        '【常见卡点】' + ('；'.join(RUBRIC[c['id']].get('pitfalls') or []) or '（无）'), '',
        '为老师写一组「样例作答」：同一个任务，三个学生分别答到第 1、2、3 级的样子，让老师一眼看出每一级长什么样。',
        'task：本年级课堂上会布置的一个具体小任务（一道题、一个问题、一个写作或口语要求），不超过 80 字；三级都答这同一个任务。',
        'answer：像这个年级的学生真会写、真会说的样子，可以有错，不超过 120 字；口头任务写成学生说的原话。',
        '  数学要写出过程；英语的听说读写任务用英文作答，用词和句子符合本年级水平（学习策略、文化理解类可以用中文说明）；不要写成标准答案的腔调。',
        '  第 1 级要体现量规第 1 级「还缺关键一步」，最好正好是一个常见卡点；第 2 级正好达到课标要求；第 3 级能讲理由或迁移。',
        'why：一句话说为什么是这一级，对着量规的说法讲，不超过 50 字。',
        '不出现学生姓名、真实学校和家庭情况，不评价人格。数字和事实必须正确（第 1 级里故意写错的地方除外，why 里要点明）。',
        '只输出 JSON：{"task":"…","answers":[{"level":1,"answer":"…","why":"…"},{"level":2,"answer":"…","why":"…"},'
        '{"level":3,"answer":"…","why":"…"}]}']),
    'diag': lambda c: '\n'.join([
        head(c),
        '【常见卡点】' + ('；'.join(PITFALLS.get(c['id'], [])) or '（无）'),
        '【图谱里记录的前置】' + ('；'.join('%s（编号 %s）' % (p['statement'], p['id']) for p in PRE.get(c['id'], [])[:5]) or '（无）'), '',
        '为这个能力点出诊断题，给老师在课堂上用：不是考分数，而是看出孩子卡在哪一步。',
        '通常只出 1 道；只有这个能力点明显包含两个不同部分、一道题看不全时，才出第 2 道。',
        '能用选择题看出来的，出单选题（type "choice"）：4 个选项，只有一个正确；',
        '  每个错误选项都要对应一个具体的卡点或前置缺失——「选这个，多半是因为……」，要像孩子真会犯的错，不要明显荒谬。',
        '  4 个选项长短相近，正确选项不能明显最长、最完整；不要出「以上都对」「以上都不对」这类选项（选项顺序之后会打乱）。',
        '  错误选项如果是因为没掌握上面某个前置，在 prereq 里填那个前置的编号；否则填 null。不要编造编号。',
        '选择题看不出来的（动作技能、实验操作、表演创作、口头表达、劳动实践等），出观察任务（type "task"）：',
        '  让孩子做一件具体的小事，写老师要看什么（lookFor，2–3 条），以及常见的卡住表现和原因（stuck，1–3 条）。',
        '长度：题干不超过 80 字（观察任务不超过 120 字）；每个选项不超过 30 字；why、sign、lookFor 每条不超过 50 字。',
        '要求：题目必须严格在本年级、本能力点范围内；用本年级孩子读得懂的话；数字和事实必须正确；',
        '  不出偏题怪题；不涉及孩子隐私和家庭情况；不给孩子贴标签。',
        '只输出 JSON：{"items":[',
        '  {"type":"choice","stem":"…","options":{"A":"…","B":"…","C":"…","D":"…"},"answer":"B",',
        '   "distractors":{"A":{"why":"…","prereq":null},"C":{"why":"…","prereq":"ca_xxx"},"D":{"why":"…","prereq":null}}},',
        '  {"type":"task","stem":"…","lookFor":["…"],"stuck":[{"sign":"…","why":"…","prereq":null}]}',
        ']}（items 里 1–2 道，类型按需选）']),
    'diag2': lambda c: TASKS['diag'](c).replace('通常只出 1 道；只有这个能力点明显包含两个不同部分、一道题看不全时，才出第 2 道。',
        '【已经有的诊断题】' + show_items(DIAG1[c['id']]['items']) + '\n'
        '再出 1 道新题，给老师换着用或做前后测：换一个情境，最好对准已有题没覆盖的卡点；考法和已有的题不能雷同，'
        '只换数字、人名、一首诗、一个句子或物体但考法不变，算雷同。确保考到能力点的核心动作，例如背诵应考全文背诵及衔接，不可只考单字读音。已有题是观察任务、而这个能力点其实能用选择题看出来的，就出选择题。').replace(
        '（items 里 1–2 道，类型按需选）', '（items 里只出 1 道）'),
    'dev': lambda c: '\n'.join([
        head(c), '',
        '这是「发展维度」标注：只描述这项学习任务本身对孩子提出了哪些认知、执行功能、社会情感、创造实践或身体方面的要求，'
        '帮老师预判难点。绝不描述、评定或给孩子贴标签。',
        '【任务要求词表】（只能从这里选编号）',
        '\n'.join('  %s %s：%s' % (k, v['name'], v['describes']) for k, v in TD.items()), '',
        '选出这个能力点最突出的 1–3 项（按突出程度排序）；只是背诵、说出事实这类简单回忆、没有明显额外要求的，可以一项不选。',
        '每项写 reason：这项任务里具体是哪一步提出了这个要求，不超过 40 字，要对着这个能力点说，不要泛泛而谈。',
        '只输出 JSON：{"demands":[{"id":"TD.COG.WM","reason":"…"}]}']),
    'search': lambda c: '\n'.join([
        head(c), '',
        '老师、家长或学生想在能力图谱里找到这个能力点，会在搜索框里输入什么？写 5 种不同的说法：',
        '  ① 老师备课时的叫法（教材单元、课题、知识点名称）；② 关键词式短语；③ 家长或学生的口语问法；',
        '  ④ 常见的别称、旧称或简称；⑤ 和这个能力点最相关的具体内容（如某个公式、某篇课文、某个实验）。',
        '每种 2–16 个字，不要照抄能力点原话，不要编造教材里没有的名称；外语学科可以有一个外语说法。',
        '只输出 JSON：{"terms":["…","…","…","…","…"]}']),
}
LANGS = ('英语', '日语', '俄语', '德语', '法语', '西班牙语')
HS_NOTE = {
    'diag': '【高中补充】题目按「出处」里的模块要求出：必修不出选择性必修的内容，不出竞赛题、大学内容；'
            '外语学科的题干和选项用该外语写（说明性的话可以用中文），选项按单词数长短相近，每个选项不超过 12 个词。'
            '没有配图和录音：不要写「如图」「听录音」，需要的数据、短文、对话直接写进题干。',
    'probes': '【高中补充】追问面向高中生，可以更有思辨性，按「出处」里的模块要求，不超出本模块；'
              '不要写「如图」；每个追问不超过 50 字（外语不超过 30 个词），外语学科的追问可以用该外语，'
              'ifStuck 是给老师和学伴看的提示，一律用中文写，不超过 80 字。',
    'samples': '【高中补充】作答像这个模块的高中生真会写的样子；外语学科（英、日、俄、德、法、西）的语言技能任务用该外语作答，'
               '每条不超过 60 个词；数学、物理、化学写出关键步骤。'
               '没有配图：任务里不要写「如图」，需要的数据、图形条件、短文直接用文字写进任务。',
}


def user_prompt(task, c):
    t = TASKS[task](c)
    if (c['grades']['from'] or 0) >= 10 and task in HS_NOTE:
        t = t.replace('孩子', '学生').replace('本年级', '本模块') + '\n' + HS_NOTE[task]
    return t


OUT = {
    'rubric': lambda c: os.path.join(A, 'rubrics', SUBJ2SLUG[c['subject']] + '.jsonl'),
    'probes': lambda c: os.path.join(A, 'companion', 'probes.jsonl'),
    'en': lambda c: os.path.join(A, 'i18n', 'en.jsonl'),
    'diag': lambda c: os.path.join(A, 'companion', 'diagnostics.jsonl'),
    'samples': lambda c: os.path.join(A, 'samples', 'anchors.jsonl'),
    'search': lambda c: os.path.join(A, 'i18n', 'search-terms.jsonl'),
    'diag2': lambda c: os.path.join(A, 'companion', 'diagnostics-2.jsonl'),
    'dev': lambda c: os.path.join(A, 'mappings', 'development-mimo.jsonl'),
}


def shuffle(cid, i, it):
    """选择题选项按编号确定地打乱，避免正确答案总在同一个位置（同一编号每次结果相同）。"""
    if it.get('type') != 'choice':
        return it
    keys = sorted(it['options'])
    order = sorted(keys, key=lambda k: hashlib.sha1(('%s|%d|%s' % (cid, i, it['options'][k])).encode()).hexdigest())
    new = dict(zip(order, 'ABCD'))  # 旧字母 → 新字母
    return dict(it, options={new[k]: it['options'][k] for k in order},
                answer=new[it['answer']],
                distractors={new[k]: v for k, v in sorted(it['distractors'].items(), key=lambda kv: new[kv[0]])})


def valid_diag(c, d):
    items = d.get('items')
    if not isinstance(items, list) or not 1 <= len(items) <= 2:
        return False
    pre = {p['id'] for p in PRE.get(c['id'], [])}
    for it in items:
        if not isinstance(it, dict) or not str(it.get('stem', '')).strip():
            return False
        if it.get('type') == 'choice':
            op, ans, ds = it.get('options') or {}, it.get('answer'), it.get('distractors') or {}
            if sorted(op) != ['A', 'B', 'C', 'D'] or ans not in op or not all(str(v).strip() for v in op.values()):
                return False
            if sorted(ds) != sorted(k for k in op if k != ans):
                return False
            for v in ds.values():
                if not isinstance(v, dict) or not str(v.get('why', '')).strip() or v.get('prereq') not in pre | {None}:
                    return False
        elif it.get('type') == 'task':
            st = it.get('stuck') or []
            if not 1 <= len(it.get('lookFor') or []) <= 3 or not 1 <= len(st) <= 3:
                return False
            for v in st:
                if not isinstance(v, dict) or not v.get('sign') or not v.get('why') or v.get('prereq') not in pre | {None}:
                    return False
        else:
            return False
    return True


def valid(task, d, c=None):
    if task == 'diag':
        return valid_diag(c, d)
    if task == 'diag2':
        return valid_diag(c, d) and len(d['items']) == 1
    if task == 'dev':
        dm = d.get('demands')
        return (isinstance(dm, list) and len(dm) <= 3 and len({x.get('id') for x in dm}) == len(dm)
                and all(isinstance(x, dict) and x.get('id') in TD and str(x.get('reason', '')).strip() for x in dm))
    if task == 'samples':
        an = d.get('answers') or []
        return (bool(str(d.get('task', '')).strip()) and len(an) == 3
                and [x.get('level') for x in an if isinstance(x, dict)] == [1, 2, 3]
                and all(str(x.get('answer', '')).strip() and str(x.get('why', '')).strip() for x in an))
    if task == 'rubric':
        lv = d.get('levels') or []
        return len(lv) == 3 and all(isinstance(x, dict) and x.get('text') for x in lv) and 1 <= len(d.get('pitfalls') or []) <= 2
    if task == 'probes':
        return len(d.get('probes') or []) == 3 and bool(d.get('ifStuck'))
    if task == 'search':
        t = d.get('terms') or []
        return 3 <= len(t) <= 6 and all(isinstance(x, str) and 1 < len(x.strip()) <= 30 for x in t)
    return str(d.get('statementEn', '')).startswith('Can ')


def record(task, c, d, model):
    if task == 'rubric':
        labels = ['正在形成', '基本达到', '熟练运用']
        return {'id': c['id'], 'levels': [{'level': i + 1, 'label': labels[i], 'text': x['text'].strip()} for i, x in enumerate(d['levels'])],
                'pitfalls': [p.strip() for p in d['pitfalls']], 'basis': d.get('basis', ''), 'status': 'MiMo 草稿·待审',
                'draftedBy': model}
    if task == 'search':
        seen, terms = set(), []
        for x in d['terms']:
            x = x.strip()
            if x and x not in seen and x != c['statement']:
                seen.add(x)
                terms.append(x)
        return {'id': c['id'], 'terms': terms, 'status': 'MiMo 草稿·待审', 'draftedBy': model}
    if task == 'probes':
        return {'id': c['id'], 'probes': d['probes'], 'ifStuck': d['ifStuck'], 'status': 'MiMo 草稿·待审', 'draftedBy': model}
    if task == 'samples':
        return {'id': c['id'], 'task': d['task'].strip(),
                'answers': [{'level': x['level'], 'answer': x['answer'].strip(), 'why': x['why'].strip()} for x in d['answers']],
                'status': 'MiMo 草稿·待审', 'draftedBy': model}
    if task == 'dev':
        return {'id': c['id'], 'demands': [{'demand': x['id'], 'dimension': TD[x['id']]['parent'], 'refs': TD[x['id']].get('anchors', []),
                                            'reason': x['reason'].strip()} for x in d['demands']],
                'status': 'MiMo 草稿·待审', 'draftedBy': model}
    if task in ('diag', 'diag2'):
        return {'id': c['id'], 'items': [shuffle(c['id'], i, it) for i, it in enumerate(d['items'])],
                'status': 'MiMo 草稿·待审', 'draftedBy': model}
    return {'id': c['id'], 'statementEn': d['statementEn'].strip(), 'subjectEn': d.get('subjectEn', ''),
            'status': 'MiMo 草稿·待审', 'draftedBy': model}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('task', choices=sorted(TASKS))
    ap.add_argument('--subjects', help='逗号分隔；不给则按任务默认范围')
    ap.add_argument('--stage', choices=('compulsory', 'high'), default='compulsory',
                    help='rubric/probes/diag 的范围：compulsory 义务段（默认），high 高中')
    ap.add_argument('--limit', type=int)
    ap.add_argument('--concurrency', type=int, default=6)
    ap.add_argument('--max-tokens', type=int, default=4000)
    ap.add_argument('--timeout', type=int, default=180)
    ap.add_argument('--retries', type=int, default=3)
    args = ap.parse_args()
    args.temperature, args.json_mode = 0.3, False
    env = [os.environ.get(k, '').strip() for k in xr.ENV]
    if not all(env):
        sys.exit('没有找到接口配置，请先载入 ~/.config/openk12/review.env')

    subjects = set(args.subjects.split(',')) if args.subjects else None
    scope = [c for c in CAPS.values() if not c['status']['deprecated']]
    if args.task == 'samples':
        scope = [c for c in scope if c['id'] in RUBRIC]
    if args.task == 'diag2':
        scope = [c for c in scope if c['id'] in DIAG1]
    if args.task in ('rubric', 'probes', 'diag', 'samples', 'diag2', 'dev'):
        if args.stage == 'high':
            scope = [c for c in scope if (c['grades']['from'] or 0) >= 10]
        else:
            scope = [c for c in scope if (c['grades']['from'] or 99) <= 9]
    if subjects:
        scope = [c for c in scope if c['subject'] in subjects]
    have = set()
    if args.task == 'rubric':
        for f in glob.glob(os.path.join(A, 'rubrics', '*.jsonl')):
            have |= {r['id'] for r in rows(f)}
    else:
        have = {r['id'] for r in rows(OUT[args.task](scope[0]))} if scope else set()
    todo = sorted((c for c in scope if c['id'] not in have), key=lambda c: c['id'])
    already = len(scope) - len(todo)
    if args.limit:
        todo = todo[:args.limit]
    print('%s：范围 %d，已有 %d，这次起草 %d，并发 %d' % (args.task, len(scope), already, len(todo), args.concurrency), flush=True)
    lock = threading.Lock()
    stat = collections.Counter()

    def one(c):
        msgs = [{'role': 'system', 'content': SYSTEM_HIGH if (c['grades']['from'] or 0) >= 10 else SYSTEM}, {'role': 'user', 'content': user_prompt(args.task, c)}]
        errs = []
        for attempt in range(1, args.retries + 2):
            try:
                content, usage, finish = xr.call_once(env[0], env[1], env[2], msgs, args)
                if not content.strip():
                    raise xr.Failed('正文为空（%s）' % finish)
                d = xr.parse_json(content)
                if not valid(args.task, d, c):
                    raise xr.Failed('格式不合要求')
                return c, record(args.task, c, d, env[2]), usage.get('total_tokens') or 0
            except xr.Failed as e:
                errs.append(str(e))
                time.sleep(min(30, 2 ** attempt))
        raise xr.Failed('%s：%s' % (c['id'], ' | '.join(errs)))

    with ThreadPoolExecutor(max(1, min(16, args.concurrency))) as pool:
        futs = [pool.submit(one, c) for c in todo]
        for f in as_completed(futs):
            try:
                c, rec, tok = f.result()
            except xr.Failed as e:
                stat['failed'] += 1
                print('  失败 %s' % e, file=sys.stderr, flush=True)
                continue
            path = OUT[args.task](c)
            with lock:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, 'a', encoding='utf-8') as fh:
                    fh.write(json.dumps(rec, ensure_ascii=False) + '\n')
                stat['ok'] += 1
                stat['tokens'] += tok
                if stat['ok'] % 50 == 0:
                    print('  已完成 %d' % stat['ok'], flush=True)
    print('完成 %d，失败 %d，token 约 %d' % (stat['ok'], stat['failed'], stat['tokens']), flush=True)


if __name__ == '__main__':
    main()

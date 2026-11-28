#!/usr/bin/env python3
"""draft.py — 让小米 MiMo 批量起草（起草者 = mimo，之后必须由别家审：Claude 或通义）。

三种任务：
  rubric   义务段量规（三级 + 卡点），写到 atlas/rubrics/<学科代号>.jsonl，status「MiMo 草稿·待审」
  probes   学伴追问库：3 个循序渐进的追问 + 卡住时往回退的提示，写到 atlas/companion/probes.jsonl
  en       英文版说法，写到 atlas/i18n/en.jsonl

用法：
  . ~/.config/openk12/review.env
  python3 tools/atlas/mimo/draft.py rubric --subjects 物理,化学 [--limit 3] [--concurrency 6]
  python3 tools/atlas/mimo/draft.py probes [--limit 3]
  python3 tools/atlas/mimo/draft.py en [--limit 3]
支持断点续跑：已经写过的编号会跳过。只用标准库。
"""
import argparse
import collections
import glob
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


def gtext(c):
    g = c['grades']
    return '%s–%s 年级' % (g['from'], g['to']) if g['to'] and g['to'] != g['from'] else '%s 年级' % g['from']


def head(c):
    return '【能力点】%s · %s：%s\n【课标原文】%s' % (c['subject'], gtext(c), c['statement'], c['standard'].get('text') or '（无）')


SYSTEM = ('你是中国中小学一线教研专家，熟悉 2022 年版义务教育课程标准。写给老师和孩子看的内容要具体、准确、'
          '符合年级，不给孩子贴标签，不评价人格。只输出一个 JSON 对象。')

TASKS = {
    'rubric': lambda c: '\n'.join([
        head(c), '',
        '为这个能力点写三级量规和常见卡点：',
        '  第 1 级「正在形成」：已经开始做，但还缺关键一步。',
        '  第 2 级「基本达到」：正好达到课标原文的要求——不高也不低，这一级最重要。',
        '  第 3 级「熟练运用」：能讲清理由，或迁移到新情境。',
        '  每级一句话，写老师在课堂上能观察到的行为，可以带一个本年级的具体例子；例子不能超出本年级。',
        '  卡点 1–2 条：学生最常卡在哪一步、表现成什么样。',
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
}
OUT = {
    'rubric': lambda c: os.path.join(A, 'rubrics', SUBJ2SLUG[c['subject']] + '.jsonl'),
    'probes': lambda c: os.path.join(A, 'companion', 'probes.jsonl'),
    'en': lambda c: os.path.join(A, 'i18n', 'en.jsonl'),
}


def valid(task, d):
    if task == 'rubric':
        lv = d.get('levels') or []
        return len(lv) == 3 and all(isinstance(x, dict) and x.get('text') for x in lv) and 1 <= len(d.get('pitfalls') or []) <= 2
    if task == 'probes':
        return len(d.get('probes') or []) == 3 and bool(d.get('ifStuck'))
    return str(d.get('statementEn', '')).startswith('Can ')


def record(task, c, d, model):
    if task == 'rubric':
        labels = ['正在形成', '基本达到', '熟练运用']
        return {'id': c['id'], 'levels': [{'level': i + 1, 'label': labels[i], 'text': x['text'].strip()} for i, x in enumerate(d['levels'])],
                'pitfalls': [p.strip() for p in d['pitfalls']], 'basis': d.get('basis', ''), 'status': 'MiMo 草稿·待审',
                'draftedBy': model}
    if task == 'probes':
        return {'id': c['id'], 'probes': d['probes'], 'ifStuck': d['ifStuck'], 'status': 'MiMo 草稿·待审', 'draftedBy': model}
    return {'id': c['id'], 'statementEn': d['statementEn'].strip(), 'subjectEn': d.get('subjectEn', ''),
            'status': 'MiMo 草稿·待审', 'draftedBy': model}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('task', choices=sorted(TASKS))
    ap.add_argument('--subjects', help='逗号分隔；不给则按任务默认范围')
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
    if args.task in ('rubric', 'probes'):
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
        msgs = [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': TASKS[args.task](c)}]
        errs = []
        for attempt in range(1, args.retries + 2):
            try:
                content, usage, finish = xr.call_once(env[0], env[1], env[2], msgs, args)
                if not content.strip():
                    raise xr.Failed('正文为空（%s）' % finish)
                d = xr.parse_json(content)
                if not valid(args.task, d):
                    raise xr.Failed('格式不合要求')
                return c, record(args.task, c, d, env[2]), usage.get('total_tokens') or 0
            except xr.Failed as e:
                errs.append(str(e))
                time.sleep(min(30, 2 ** attempt))
        raise xr.Failed('%s：%s' % (c['id'], ' | '.join(errs)))

    with ThreadPoolExecutor(max(1, min(12, args.concurrency))) as pool:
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

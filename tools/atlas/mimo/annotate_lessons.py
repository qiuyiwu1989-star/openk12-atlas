#!/usr/bin/env python3
"""annotate_lessons.py — 让小米 MiMo 给教材每一课做标注（起草者 = mimo，之后必须由 Claude 审）。

输入 atlas/textbooks/lessons.jsonl（smartedu_all.py 生成，一课一行），每课标三样：
  kind       teach 正课 / review 复习整理 / activity 活动、综合实践、拓展阅读 / other 其他
  knowledge  这一课的知识点：教材和老师常用的叫法，2–5 个词（如「勾股定理」「通分」）
  caps       这一课主要在教哪些能力点（只能从候选里选，最多 5 个）：fit = main 核心内容 / part 涉及一部分
输出 atlas/mappings/lesson-capabilities.jsonl，status「MiMo 草稿·待审」。

候选怎么来：同学科、同学段、年级范围覆盖本册年级（没有就放宽一个年级；高中按必修 / 选择性必修分开）的在用能力点；
超过 90 个时按与课名、单元名的字面相近程度取前 90 个。

用法：
  . ~/.config/openk12/review.env
  python3 tools/atlas/mimo/annotate_lessons.py [--limit 5] [--concurrency 6] [--subjects 数学,物理]
支持断点续跑。只用标准库。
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
IN = os.path.join(A, 'textbooks', 'lessons.jsonl')
OUT = os.path.join(A, 'mappings', 'lesson-capabilities.jsonl')
MAXC = 90


def rows(p):
    return [json.loads(l) for l in open(p, encoding='utf-8') if l.strip()] if os.path.exists(p) else []


CAPS = [c for f in glob.glob(os.path.join(A, 'capabilities', '*.jsonl')) for c in rows(f) if not c['status']['deprecated']]
BY_SUBJ = collections.defaultdict(list)
for c in CAPS:
    BY_SUBJ[c['subject']].append(c)


def bigrams(s):
    s = ''.join(ch for ch in s if ch.isalnum())
    return {s[i:i + 2] for i in range(len(s) - 1)}


def candidates(L):
    pool = BY_SUBJ.get(L['subject'], [])
    if L['stage'] == '高中':
        pool = [c for c in pool if (c['grades']['from'] or 0) >= 10]
        term = L.get('term') or ''
        want = '选择性必修' if term.startswith('选择性必修') else '必修' if term.startswith('必修') else None
        if want:
            same = [c for c in pool if (c['standard'].get('course') or '').startswith(want)
                    and not (want == '必修' and (c['standard'].get('course') or '').startswith('选择性'))]
            pool = same or pool
    else:
        g = L['grade']
        comp = [c for c in pool if c['grades']['from'] and c['grades']['from'] <= 9]
        exact = [c for c in comp if g is None or c['grades']['from'] <= g <= (c['grades']['to'] or c['grades']['from'])]
        pool = exact or [c for c in comp if c['grades']['from'] - 1 <= g <= (c['grades']['to'] or c['grades']['from']) + 1]
    if len(pool) > MAXC:
        q = bigrams(L['unit'] + L['title'])
        pool = sorted(pool, key=lambda c: -len(q & (bigrams(c['statement']) | bigrams(c['standard'].get('text') or ''))))[:MAXC]
    return pool


SYSTEM = ('你是中国中小学一线教研员，熟悉现行国家课程标准和统编、人教等教材。只输出一个 JSON 对象。')


def prompt(L, pool):
    g = ('%d 年级%s' % (L['grade'], L['term'] or '')) if L['grade'] else (L['term'] or '')
    return '\n'.join([
        '【教材】%s（%s · %s）' % (L['volume'], L['publisher'] or '', g),
        '【单元】%s' % (L['unit'] or '（无）'),
        '【这一课】%s' % L['title'], '',
        '【候选能力点】（编号：说法）',
        '\n'.join('%s：%s' % (c['id'], c['statement']) for c in pool), '',
        '请标注这一课：',
        '1. kind：teach 正课；review 复习、整理、全章复习；activity 活动、综合与实践、拓展阅读、科技进展之类；other 其他。',
        '2. knowledge：这一课的知识点，用教材和老师常用的叫法，2–5 个词或短语，每个不超过 12 字（如「勾股定理」「通分」「光合作用的原理」）。',
        '   语文、英语的课文类：写这课要学的语文要素或语言点，不要只抄课文题目。',
        '3. caps：这一课主要在教候选里的哪些能力点，最多 5 个，宁少勿多；fit 写 main（这一课的核心内容）或 part（涉及一部分）。',
        '   候选里没有合适的就给空数组，不要硬凑；只能用上面列出的编号。复习课可以标它复习的能力点，fit 写 part。',
        '只输出 JSON：{"kind":"teach","knowledge":["…"],"caps":[{"id":"ca_…","fit":"main"}]}'])


def valid(d, ids):
    if d.get('kind') not in ('teach', 'review', 'activity', 'other'):
        return False
    kn = d.get('knowledge')
    if not isinstance(kn, list) or not 1 <= len(kn) <= 6 or not all(isinstance(x, str) and 0 < len(x.strip()) <= 20 for x in kn):
        return False
    cs = d.get('caps')
    if not isinstance(cs, list) or len(cs) > 5:
        return False
    return all(isinstance(x, dict) and x.get('id') in ids and x.get('fit') in ('main', 'part') for x in cs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--subjects')
    ap.add_argument('--limit', type=int)
    ap.add_argument('--concurrency', type=int, default=6)
    ap.add_argument('--max-tokens', type=int, default=6000)
    ap.add_argument('--timeout', type=int, default=180)
    ap.add_argument('--retries', type=int, default=3)
    args = ap.parse_args()
    args.temperature, args.json_mode = 0.2, False
    env = [os.environ.get(k, '').strip() for k in xr.ENV]
    if not all(env):
        sys.exit('没有找到接口配置，请先载入 ~/.config/openk12/review.env')
    lessons = rows(IN)
    if args.subjects:
        keep = set(args.subjects.split(','))
        lessons = [L for L in lessons if L['subject'] in keep]
    have = {r['lesson'] for r in rows(OUT)}
    todo = [L for L in lessons if L['id'] not in have]
    if args.limit:
        todo = todo[:args.limit]
    print('教材标注：范围 %d 课，已有 %d，这次 %d，并发 %d' % (len(lessons), len(lessons) - len([L for L in lessons if L['id'] not in have]),
                                                 len(todo), args.concurrency), flush=True)
    lock, stat = threading.Lock(), collections.Counter()

    def one(L):
        pool = candidates(L)
        ids = {c['id'] for c in pool}
        msgs = [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': prompt(L, pool)}]
        errs = []
        for attempt in range(1, args.retries + 2):
            try:
                content, usage, finish = xr.call_once(env[0], env[1], env[2], msgs, args)
                if not content.strip():
                    raise xr.Failed('正文为空（%s）' % finish)
                d = xr.parse_json(content)
                if not valid(d, ids):
                    raise xr.Failed('格式不合要求')
                rec = {'lesson': L['id'], 'subject': L['subject'], 'stage': L['stage'], 'kind': d['kind'],
                       'knowledge': [x.strip() for x in d['knowledge']], 'caps': d['caps'],
                       'candidates': len(pool), 'status': 'MiMo 草稿·待审', 'draftedBy': env[2]}
                return rec, usage.get('total_tokens') or 0
            except xr.Failed as e:
                errs.append(str(e))
                time.sleep(min(30, 2 ** attempt))
        raise xr.Failed('%s：%s' % (L['id'], ' | '.join(errs)))

    with ThreadPoolExecutor(max(1, min(16, args.concurrency))) as pool:
        futs = [pool.submit(one, L) for L in todo]
        for f in as_completed(futs):
            try:
                rec, tok = f.result()
            except xr.Failed as e:
                stat['failed'] += 1
                print('  失败 %s' % e, file=sys.stderr, flush=True)
                continue
            with lock:
                os.makedirs(os.path.dirname(OUT), exist_ok=True)
                with open(OUT, 'a', encoding='utf-8') as fh:
                    fh.write(json.dumps(rec, ensure_ascii=False) + '\n')
                stat['ok'] += 1
                stat['tokens'] += tok
                if stat['ok'] % 100 == 0:
                    print('  已完成 %d' % stat['ok'], flush=True)
    print('完成 %d，失败 %d，token 约 %d' % (stat['ok'], stat['failed'], stat['tokens']), flush=True)


if __name__ == '__main__':
    main()

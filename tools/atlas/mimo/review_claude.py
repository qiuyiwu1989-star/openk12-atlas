#!/usr/bin/env python3
"""review_claude.py — Claude 写的内容交给 MiMo 审（换一家审）。

范围：量规、课堂小诊断、学伴追问、样例作答、英文说法里 status 为「AI 共创版·待审」且 draftedBy = claude 的条目
（已弃用的能力点跳过）。MiMo 只给结论，不直接改：
  pass   → 加 --apply 时改成「AI 共创版·已交叉审定」，reviewedBy 记 MiMo 的模型名
  revise → 保持待审，由 Claude 按意见修改后改成「AI 共创版·已按审定修订」
结论写到 atlas/quality/reviews/mimo-on-claude.jsonl（同一条目再跑会覆盖旧结论）。

--scope revised：复核 Claude 改过的内容（status「已按审定修订」且 reviewedBy = claude，含教材课时标注）。
  MiMo 起草、Claude 修改，改过的部分还没有别家看过。结论写到 atlas/quality/reviews/mimo-recheck.jsonl，
  支持断点续跑；不改原文件，判 revise 的由 Claude 再看。

用法：
  . ~/.config/openk12/review.env
  python3 tools/atlas/mimo/review_claude.py [--apply] [--concurrency 6]
  python3 tools/atlas/mimo/review_claude.py --scope revised [--kinds diag,samples] [--limit 5] [--concurrency 6]
只用标准库。
"""
import argparse
import collections
import glob
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'quality'))
import cross_review as xr  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
A = os.path.join(ROOT, 'atlas')
OUT = os.path.join(A, 'quality', 'reviews', 'mimo-on-claude.jsonl')
RECHECK = os.path.join(A, 'quality', 'reviews', 'mimo-recheck.jsonl')
PENDING, PASSED, REVISED = 'AI 共创版·待审', 'AI 共创版·已交叉审定', 'AI 共创版·已按审定修订'
KINDS = {
    'rubric': ('三级量规（第 1、2、3 级各一句可观察的表现 + 常见卡点）', sorted(glob.glob(os.path.join(A, 'rubrics', '*.jsonl')))),
    'diag': ('课堂小诊断题（选择题的错误选项各对应一个卡点；任务题写清看什么、卡住的信号）', [os.path.join(A, 'companion', 'diagnostics.jsonl')]),
    'probes': ('学伴追问（3 个循序渐进的追问 + 卡住时往回退的提示）', [os.path.join(A, 'companion', 'probes.jsonl')]),
    'samples': ('样例作答（同一任务下答到第 1、2、3 级的学生作答各一份）', [os.path.join(A, 'samples', 'anchors.jsonl')]),
    'en': ('能力点说法的英文译文', [os.path.join(A, 'i18n', 'en.jsonl')]),
    'lessons': ('教材课时与能力点的对应标注（main = 这一课的核心内容，part = 部分涉及）', [os.path.join(A, 'mappings', 'lesson-capabilities.jsonl')]),
}
LESSONS = {x['id']: x for x in (json.loads(l) for l in open(os.path.join(A, 'textbooks', 'lessons.jsonl'), encoding='utf-8') if l.strip())}
SKIP = ('status', 'draftedBy', 'reviewedBy', 'reviewNote', 'id', 'candidates', 'basis')
LEVELS = ('三级的写法是图谱统一规定的，不算问题：第 1 级「正在形成」= 已经开始做、还缺关键一步；'
          '第 2 级「基本达到」= 正好达到课标原文要求；第 3 级「熟练运用」= 能讲清理由，或迁移到新情境——'
          '第 3 级要求说理由或迁移不算「超出能力点」。')
RULES = {
    'rubric': LEVELS + '每级写老师能观察到的一句话、带一个例子即可，例子不必覆盖能力点的所有方面。',
    'samples': LEVELS + '第 1 级作答故意有错或不完整是设计要求；作答是学生口吻，不必规范。',
    'diag': '选择题只需一个正确选项，错误选项各对应一个常见卡点；任务题写老师看什么、卡住的信号即可。',
    'probes': '3 个追问由浅入深，第 3 个让学生说理由是设计要求；ifStuck 写往回退到哪个更基础的点。',
    'en': '只看译文是否忠实准确完整，用 Can 开头是规定。',
    'lessons': '',
}


def key(r):
    return r.get('id') or r.get('lesson')


def rows(p):
    return [json.loads(l) for l in open(p, encoding='utf-8') if l.strip()] if os.path.exists(p) else []


def dump(p, rs):
    with open(p, 'w', encoding='utf-8') as fh:
        for r in rs:
            fh.write(json.dumps(r, ensure_ascii=False) + '\n')


CAPS = {c['id']: c for f in glob.glob(os.path.join(A, 'capabilities', '*.jsonl')) for c in rows(f)}


def todo(scope='pending', kinds=None):
    for kind, (_, files) in KINDS.items():
        if kinds and kind not in kinds or (scope == 'pending' and kind == 'lessons'):
            continue
        for f in files:
            for r in rows(f):
                if kind == 'lessons':
                    if r.get('status') == REVISED and r.get('reviewedBy') == 'claude' and r['lesson'] in LESSONS:
                        yield kind, f, r
                    continue
                c = CAPS.get(r['id'])
                if not c or c['status']['deprecated']:
                    continue
                if scope == 'pending' and r.get('status') == PENDING and r.get('draftedBy') == 'claude':
                    yield kind, f, r
                if scope == 'revised' and r.get('status') == REVISED and r.get('reviewedBy') == 'claude':
                    yield kind, f, r


def lesson_prompt(r):
    x = LESSONS[r['lesson']]
    caps = '\n'.join('  %s [%s] %s（%s %s–%s 年级）' % (cp['id'], cp.get('fit'), CAPS[cp['id']]['statement'], CAPS[cp['id']]['subject'],
                                               CAPS[cp['id']]['grades']['from'], CAPS[cp['id']]['grades']['to'])
                     for cp in r['caps'] if cp['id'] in CAPS)
    return '\n'.join([
        '下面是另一个 AI 给一节教材课标注的对应能力点，请你作为审稿人把关。',
        '【教材】%s %s　【单元】%s　【课】%s' % (x.get('publisher', ''), x.get('volume', ''), x.get('unit', ''), x.get('title', '')),
        '【这一课的类型】%s（teach 新授、review 复习、other 其他）　【知识点】%s' % (r.get('kind'), '、'.join(r.get('knowledge') or [])),
        '【对应能力点】（main = 这一课的核心内容，part = 部分涉及）', caps or '  （没有）', '',
        '请先尽力找问题：知识点和课题对不上、main 标的能力点其实不是这一课教的、年级明显不符、漏了这一课最核心的内容。'
        '没有实质问题就判 pass。',
        '只输出 JSON：{"verdict":"pass 或 revise","problems":["每条不超过 40 字"],"suggest":"怎么改，不超过 80 字"}'])


def prompt(kind, r):
    if kind == 'lessons':
        return lesson_prompt(r)
    c = CAPS[r['id']]
    g = c['grades']
    body = {k: v for k, v in r.items() if k not in SKIP}
    return '\n'.join([
        '下面是另一个 AI 写的%s，请你作为审稿人把关。' % KINDS[kind][0],
        '【能力点】%s' % c['statement'],
        '【学科】%s　【年级】%s–%s' % (c['subject'], g['from'], g['to'] or g['from']),
        '【课标原文】%s' % (c['standard'].get('text') or '')[:400], '',
        '【待审内容】', json.dumps(body, ensure_ascii=False, indent=1), '',
        '【写法规定】' + RULES[kind], '',
        '请先尽力找实质问题：事实或知识错误、明显超出这个年级、和能力点说的不是一回事、看不出怎么观察、选择题答案不唯一、'
        '出现真实人名、要配图或录音却没有、译文漏译错译。没有实质问题就判 pass；措辞偏好、例子不够全面、'
        '可以写得更好的地方都不算问题，不要判 revise。',
        '只输出 JSON：{"verdict":"pass 或 revise","problems":["每条不超过 40 字"],"suggest":"怎么改，不超过 80 字"}'])


def ask(t, env, args):
    kind, f, r = t
    msgs = [{'role': 'system', 'content': '你是严格的中国中小学教研审稿人。只输出一个 JSON 对象。'},
            {'role': 'user', 'content': prompt(kind, r)}]
    tok = 0
    for _ in range(4):
        try:
            content, usage, _ = xr.call_once(env[0], env[1], env[2], msgs, args)
            tok += usage.get('total_tokens') or 0
            d = xr.parse_json(content)
            if d.get('verdict') in ('pass', 'revise'):
                return {'kind': kind, 'id': key(r), 'verdict': d['verdict'], 'problems': d.get('problems') or [],
                        'suggest': (d.get('suggest') or '').strip(), 'reviewedBy': env[2], 'tokens': tok}
        except xr.Failed:
            time.sleep(5)
    return {'kind': kind, 'id': key(r), 'verdict': 'error', 'problems': [], 'suggest': '', 'reviewedBy': env[2], 'tokens': tok}


def recheck(args, env, kinds):
    have = {(x['kind'], x['id']) for x in rows(RECHECK) if x['verdict'] != 'error'}
    items = [t for t in todo('revised', kinds) if (t[0], key(t[2])) not in have]
    if args.limit:
        items = items[:args.limit]
    print('复核 Claude 改过的内容：已有 %d，这次 %d，并发 %d' % (len(have), len(items), args.concurrency), flush=True)
    os.makedirs(os.path.dirname(RECHECK), exist_ok=True)
    stat = collections.Counter()
    lock = threading.Lock()
    with ThreadPoolExecutor(max(1, min(16, args.concurrency))) as pool:
        for x in pool.map(lambda t: ask(t, env, args), items):
            with lock:
                with open(RECHECK, 'a', encoding='utf-8') as fh:
                    fh.write(json.dumps(x, ensure_ascii=False) + '\n')
                stat[x['verdict']] += 1
                stat['tokens'] += x['tokens']
                n = stat['pass'] + stat['revise'] + stat['error']
                if n % 200 == 0:
                    print('  已完成 %d，要改 %d' % (n, stat['revise']), flush=True)
    print('完成：通过 %d，要改 %d，出错 %d，token 约 %d' % (stat['pass'], stat['revise'], stat['error'], stat['tokens']), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--scope', choices=('pending', 'revised'), default='pending')
    ap.add_argument('--kinds', help='逗号分隔：rubric,diag,probes,samples,en,lessons')
    ap.add_argument('--limit', type=int)
    ap.add_argument('--concurrency', type=int, default=6)
    ap.add_argument('--max-tokens', type=int, default=6000)
    ap.add_argument('--timeout', type=int, default=180)
    args = ap.parse_args()
    args.temperature, args.json_mode = 0.0, False
    env = [os.environ.get(k, '').strip() for k in xr.ENV]
    if not all(env):
        sys.exit('没有找到接口配置，请先载入 ~/.config/openk12/review.env')
    kinds = set(args.kinds.split(',')) if args.kinds else None
    if args.scope == 'revised':
        return recheck(args, env, kinds)
    items = list(todo('pending', kinds))
    print('待 MiMo 审 %d 条' % len(items), flush=True)
    with ThreadPoolExecutor(max(1, min(16, args.concurrency))) as pool:
        res = list(pool.map(lambda t: ask(t, env, args), items))
    old = {(x['kind'], x['id']): x for x in rows(OUT)}
    old.update({(x['kind'], x['id']): x for x in res})
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    dump(OUT, old.values())
    for x in res:
        print('%-7s %s %-6s %s %s' % (x['kind'], x['id'], x['verdict'], '；'.join(x['problems']), x['suggest']))
    if args.apply:
        ok = {(x['kind'], x['id']): x['reviewedBy'] for x in res if x['verdict'] == 'pass'}
        for kind, (_, files) in KINDS.items():
            for f in files:
                rs, ch = rows(f), False
                for r in rs:
                    if (kind, key(r)) in ok and r.get('status') == PENDING:
                        r['status'], r['reviewedBy'] = PASSED, ok[(kind, key(r))]
                        ch = True
                if ch:
                    dump(f, rs)
    print('通过 %d，要改 %d，出错 %d' % tuple(sum(x['verdict'] == v for x in res) for v in ('pass', 'revise', 'error')))


if __name__ == '__main__':
    main()

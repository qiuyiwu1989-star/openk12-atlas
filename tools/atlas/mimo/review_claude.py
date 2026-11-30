#!/usr/bin/env python3
"""review_claude.py — Claude 写的内容交给 MiMo 审（换一家审）。

范围：量规、课堂小诊断、学伴追问、样例作答、英文说法里 status 为「AI 共创版·待审」且 draftedBy = claude 的条目
（已弃用的能力点跳过）。MiMo 只给结论，不直接改：
  pass   → 加 --apply 时改成「AI 共创版·已交叉审定」，reviewedBy 记 MiMo 的模型名
  revise → 保持待审，由 Claude 按意见修改后改成「AI 共创版·已按审定修订」
结论写到 atlas/quality/reviews/mimo-on-claude.jsonl（同一条目再跑会覆盖旧结论）。

用法：
  . ~/.config/openk12/review.env
  python3 tools/atlas/mimo/review_claude.py [--apply] [--concurrency 6]
只用标准库。
"""
import argparse
import glob
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'quality'))
import cross_review as xr  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
A = os.path.join(ROOT, 'atlas')
OUT = os.path.join(A, 'quality', 'reviews', 'mimo-on-claude.jsonl')
PENDING, PASSED = 'AI 共创版·待审', 'AI 共创版·已交叉审定'
KINDS = {
    'rubric': ('三级量规（第 1、2、3 级各一句可观察的表现 + 常见卡点）', sorted(glob.glob(os.path.join(A, 'rubrics', '*.jsonl')))),
    'diag': ('课堂小诊断题（选择题的错误选项各对应一个卡点；任务题写清看什么、卡住的信号）', [os.path.join(A, 'companion', 'diagnostics.jsonl')]),
    'probes': ('学伴追问（3 个循序渐进的追问 + 卡住时往回退的提示）', [os.path.join(A, 'companion', 'probes.jsonl')]),
    'samples': ('样例作答（同一任务下答到第 1、2、3 级的学生作答各一份）', [os.path.join(A, 'samples', 'anchors.jsonl')]),
    'en': ('能力点说法的英文译文', [os.path.join(A, 'i18n', 'en.jsonl')]),
}
SKIP = ('status', 'draftedBy', 'reviewedBy', 'reviewNote', 'id')


def rows(p):
    return [json.loads(l) for l in open(p, encoding='utf-8') if l.strip()] if os.path.exists(p) else []


def dump(p, rs):
    with open(p, 'w', encoding='utf-8') as fh:
        for r in rs:
            fh.write(json.dumps(r, ensure_ascii=False) + '\n')


CAPS = {c['id']: c for f in glob.glob(os.path.join(A, 'capabilities', '*.jsonl')) for c in rows(f)}


def todo():
    for kind, (_, files) in KINDS.items():
        for f in files:
            for r in rows(f):
                c = CAPS.get(r['id'])
                if r.get('status') == PENDING and r.get('draftedBy') == 'claude' and c and not c['status']['deprecated']:
                    yield kind, f, r


def prompt(kind, r):
    c = CAPS[r['id']]
    g = c['grades']
    body = {k: v for k, v in r.items() if k not in SKIP}
    return '\n'.join([
        '下面是另一个 AI 写的%s，请你作为审稿人把关。' % KINDS[kind][0],
        '【能力点】%s' % c['statement'],
        '【学科】%s　【年级】%s–%s' % (c['subject'], g['from'], g['to'] or g['from']),
        '【课标原文】%s' % (c['standard'].get('text') or '')[:400], '',
        '【待审内容】', json.dumps(body, ensure_ascii=False, indent=1), '',
        '请先尽力找问题：事实或知识错误、超出这个年级或能力点、说法含糊看不出来、选择题答案不唯一、出现真实人名、'
        '要配图或录音却没有、译文漏译错译。没有实质问题就判 pass，小的措辞偏好不算问题。',
        '只输出 JSON：{"verdict":"pass 或 revise","problems":["每条不超过 40 字"],"suggest":"怎么改，不超过 80 字"}'])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--concurrency', type=int, default=6)
    ap.add_argument('--max-tokens', type=int, default=6000)
    ap.add_argument('--timeout', type=int, default=180)
    args = ap.parse_args()
    args.temperature, args.json_mode = 0.0, False
    env = [os.environ.get(k, '').strip() for k in xr.ENV]
    if not all(env):
        sys.exit('没有找到接口配置，请先载入 ~/.config/openk12/review.env')
    items = list(todo())
    print('待 MiMo 审 %d 条' % len(items), flush=True)

    def one(t):
        kind, f, r = t
        msgs = [{'role': 'system', 'content': '你是严格的中国中小学教研审稿人。只输出一个 JSON 对象。'},
                {'role': 'user', 'content': prompt(kind, r)}]
        for _ in range(4):
            try:
                content, usage, _ = xr.call_once(env[0], env[1], env[2], msgs, args)
                d = xr.parse_json(content)
                if d.get('verdict') in ('pass', 'revise'):
                    return {'kind': kind, 'id': r['id'], 'verdict': d['verdict'], 'problems': d.get('problems') or [],
                            'suggest': (d.get('suggest') or '').strip(), 'reviewedBy': env[2]}
            except xr.Failed:
                pass
        return {'kind': kind, 'id': r['id'], 'verdict': 'error', 'problems': [], 'suggest': '', 'reviewedBy': env[2]}

    with ThreadPoolExecutor(max(1, min(16, args.concurrency))) as pool:
        res = list(pool.map(one, items))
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
                    if (kind, r['id']) in ok and r.get('status') == PENDING:
                        r['status'], r['reviewedBy'] = PASSED, ok[(kind, r['id'])]
                        ch = True
                if ch:
                    dump(f, rs)
    print('通过 %d，要改 %d，出错 %d' % tuple(sum(x['verdict'] == v for x in res) for v in ('pass', 'revise', 'error')))


if __name__ == '__main__':
    main()

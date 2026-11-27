#!/usr/bin/env python3
"""review_rubrics.py — 用另一家模型审 Claude 起草的三级量规（atlas/rubrics/*.jsonl）。

量规由 Claude 起草，所以审稿人不能是 Claude；MiMo 没参与量规起草，可以审。
四个方面逐一判断：年级合适、可以观察、层层递进（第二级对应课标要求）、卡点合理；有问题给出修改建议。
结果写到 atlas/quality/reviews/<批次>.jsonl，支持断点续跑。不修改量规文件。

用法：
  . ~/.config/openk12/review.env
  python3 tools/atlas/quality/review_rubrics.py --batch rubrics-mimo [--subject 语文] [--limit 20] [--concurrency 8]
"""
import argparse
import datetime
import glob
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cross_review as xr  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
ASPECTS = (('grade', '年级'), ('observable', '可观察'), ('progression', '递进'), ('pitfalls', '卡点'))
SYSTEM = ('你是中国中小学课程与教学专家，这次的身份是「挑错的审稿人」。你审的量规由别的 AI 起草，可能有错。'
          '先尽力找问题，找不到站得住的问题再认可。只输出一个 JSON 对象，不要输出别的文字。')


def grade_text(g):
    a, b = g.get('from'), g.get('to') or g.get('from')
    return '%s 年级' % a if a == b else '%s–%s 年级' % (a, b)


def prompt(cap, rub):
    lv = '\n'.join('  %d. %s：%s' % (i + 1, x['label'], x['text']) for i, x in enumerate(rub['levels']))
    pf = '\n'.join('  - %s' % x for x in rub.get('pitfalls') or [])
    return '\n'.join([
        '要审的是一条能力点的三级量规和常见卡点。',
        '【能力点】%s · %s：%s' % (cap['subject'], grade_text(cap['grades']), cap['statement']),
        '【课标原文】%s' % (cap['standard'].get('text') or '（无）'),
        '【三级量规】', lv, '【常见卡点】', pf or '  （无）', '',
        '逐一判断四个方面（ok 为 true 表示没问题）：',
        '  grade：例子和材料是否都在这个年级学生会接触的范围内（有没有用到更高年级的课文、概念、术语）？',
        '  observable：每一级是不是老师能在课堂上观察到的具体行为，而不是空泛的评价？',
        '  progression：三级是否层层递进？第二级「基本达到」是否正好对应课标原文的要求，不高也不低？',
        '  pitfalls：卡点是不是学生真实常见的，描述了具体表现？',
        '任何一处有问题，在 fix 里给出具体的修改建议；没问题 fix 留空。',
        '只输出 JSON：{"grade":{"ok":true,"why":"一句"},"observable":{"ok":true,"why":"一句"},'
        '"progression":{"ok":true,"why":"一句"},"pitfalls":{"ok":true,"why":"一句"},"fix":""}',
    ])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--batch', default='rubrics-mimo')
    ap.add_argument('--subject')
    ap.add_argument('--limit', type=int)
    ap.add_argument('--status', help='只审这个状态的量规，如「AI 共创版·待审」')
    ap.add_argument('--concurrency', type=int, default=8)
    ap.add_argument('--max-tokens', type=int, default=4000)
    ap.add_argument('--timeout', type=int, default=180)
    ap.add_argument('--retries', type=int, default=3)
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    args.temperature, args.json_mode = 0.2, False

    caps = {}
    for f in glob.glob(os.path.join(ROOT, 'atlas', 'capabilities', '*.jsonl')):
        for line in open(f, encoding='utf-8'):
            if line.strip():
                c = json.loads(line)
                caps[c['id']] = c
    rubs = [json.loads(l) for f in sorted(glob.glob(os.path.join(ROOT, 'atlas', 'rubrics', '*.jsonl')))
            for l in open(f, encoding='utf-8') if l.strip()]
    rubs = [r for r in rubs if r['id'] in caps and (not args.subject or caps[r['id']]['subject'] == args.subject)
            and (not args.status or r.get('status') == args.status)]
    if args.limit:
        rubs = rubs[:args.limit]
    out = os.path.join(ROOT, 'atlas', 'quality', 'reviews', args.batch + '.jsonl')
    done = set()
    if os.path.exists(out):
        done = {json.loads(l)['id'] for l in open(out, encoding='utf-8') if l.strip()}
    todo = [r for r in rubs if r['id'] not in done]
    env = [os.environ.get(k, '').strip() for k in xr.ENV]
    print('批次 %s：量规 %d 条，已审 %d，这次 %d，并发 %d' % (args.batch, len(rubs), len(rubs) - len(todo), len(todo), args.concurrency))
    if args.dry_run:
        if todo:
            print(prompt(caps[todo[0]['id']], todo[0]))
        return
    if not all(env):
        sys.exit('没有找到接口配置，请先载入 ~/.config/openk12/review.env')
    why = xr.blocked_reason(env[2], env[0], {'claude'})
    if why:
        sys.exit('不能用这个模型审 Claude 写的量规：%s' % why)

    os.makedirs(os.path.dirname(out), exist_ok=True)
    lock = threading.Lock()
    stats = {'ok': 0, 'failed': 0, 'issues': 0, 'tokens': 0}

    def one(r):
        msgs = [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': prompt(caps[r['id']], r)}]
        errs = []
        for attempt in range(1, args.retries + 2):
            try:
                content, usage, finish = xr.call_once(env[0], env[1], env[2], msgs, args)
                if not content.strip():
                    raise xr.Failed('正文为空（%s）' % finish)
                d = xr.parse_json(content)
                bad = [name for key, name in ASPECTS if not (isinstance(d.get(key), dict) and d[key].get('ok') is True)]
                return {'id': r['id'], 'verdict': '有问题' if bad else '没问题', 'aspects': bad, 'detail': d,
                        'model': env[2], 'tokens': usage.get('total_tokens') or 0,
                        'at': datetime.datetime.now().isoformat(timespec='seconds')}
            except xr.Failed as e:
                errs.append(str(e))
                time.sleep(min(30, 2 ** attempt))
        raise xr.Failed('%s 失败：%s' % (r['id'], ' | '.join(errs)))

    with open(out, 'a', encoding='utf-8') as fh, ThreadPoolExecutor(max(1, min(16, args.concurrency))) as pool:
        futs = {pool.submit(one, r): r for r in todo}
        for n, f in enumerate(as_completed(futs), 1):
            try:
                rec = f.result()
            except xr.Failed as e:
                stats['failed'] += 1
                print('  [%d/%d] %s' % (n, len(todo), e), file=sys.stderr, flush=True)
                continue
            with lock:
                fh.write(json.dumps(rec, ensure_ascii=False) + '\n')
                fh.flush()
                stats['ok'] += 1
                stats['issues'] += rec['verdict'] == '有问题'
                stats['tokens'] += rec['tokens']
            print('  [%d/%d] %s %s %s' % (n, len(todo), rec['id'], rec['verdict'], '、'.join(rec['aspects'])), flush=True)
    print('完成 %d，失败 %d，其中有问题 %d；token 约 %d' % (stats['ok'], stats['failed'], stats['issues'], stats['tokens']))


if __name__ == '__main__':
    main()

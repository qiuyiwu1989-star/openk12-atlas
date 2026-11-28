#!/usr/bin/env python3
"""review_related.py — 用另一家模型审「同主题相关」建议（不问先后，只问关联是否成立）。

用前置的问法审「相关」会把「没有先后」误判成「不成立」，所以单独一个问法：
给出 A、B 和提出者写的关联点，判断「有关联 / 牵强 / 无关」。只有「有关联」的才采纳。

用法：
  . ~/.config/openk12/review.env
  python3 tools/atlas/quality/review_related.py <建议文件> --batch <批次> [--concurrency 8]
建议文件每行：{a, b, reason, link, proposedBy}。起草者是 Claude 时，审稿人不能是 Claude。
"""
import argparse
import datetime
import glob
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cross_review as xr  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
SYSTEM = ('你是中国中小学课程与教学专家，这次的身份是「挑错的审稿人」。你审的「相关」由别的 AI 提出，'
          '有一部分是牵强附会。只输出一个 JSON 对象，不要输出别的文字。')
VERDICTS = ('有关联', '牵强', '无关')


def brief(c):
    g = c['grades']
    gt = '%s–%s 年级' % (g['from'], g['to']) if g['to'] and g['to'] != g['from'] else '%s 年级' % g['from']
    return '%s · %s：%s' % (c['subject'], gt, c['statement'])


def prompt(a, b, r):
    return '\n'.join([
        '要审的说法：下面两个能力点「同主题相关」——不是说谁要先学，而是说老师备课或孩子学习时值得把它们放在一起看。',
        '【A】' + brief(a), '【B】' + brief(b),
        '【提出者写的关联点】' + (r.get('link') or r.get('reason') or '（无）'), '',
        '结论三选一：',
        '  有关联：关联点具体、属实，放在一起对教或学确实有帮助。',
        '  牵强：只是同一学科或同一大主题，关联点泛泛，放在一起没有实际帮助。',
        '  无关：关联点不成立或事实有误。',
        '只输出 JSON：{"verdict":"有关联|牵强|无关","reason":"一句"}',
    ])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('file')
    ap.add_argument('--batch', required=True)
    ap.add_argument('--concurrency', type=int, default=8)
    ap.add_argument('--max-tokens', type=int, default=3000)
    ap.add_argument('--timeout', type=int, default=180)
    ap.add_argument('--retries', type=int, default=3)
    args = ap.parse_args()
    args.temperature, args.json_mode = 0.2, False
    caps = {}
    for f in glob.glob(os.path.join(ROOT, 'atlas', 'capabilities', '*.jsonl')):
        for line in open(f, encoding='utf-8'):
            if line.strip():
                c = json.loads(line)
                caps[c['id']] = c
    props = [json.loads(l) for l in open(args.file, encoding='utf-8') if l.strip()]
    out = os.path.join(ROOT, 'atlas', 'quality', 'reviews', args.batch + '.jsonl')
    done = {json.loads(l)['qid'] for l in open(out, encoding='utf-8')} if os.path.exists(out) else set()
    todo = [p for p in props if p['a'] in caps and p['b'] in caps and '%s~%s' % (p['a'], p['b']) not in done]
    env = [os.environ.get(k, '').strip() for k in xr.ENV]
    if not all(env):
        sys.exit('没有找到接口配置')
    gen = {p.get('proposedBy') for p in props if p.get('proposedBy')}
    why = xr.blocked_reason(env[2], env[0], gen)
    if why:
        sys.exit('不能用这个模型审：%s' % why)
    print('批次 %s：%d 条，已审 %d，这次 %d' % (args.batch, len(props), len(done), len(todo)), flush=True)
    stat = {'ok': 0, 'failed': 0}

    def one(p):
        msgs = [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': prompt(caps[p['a']], caps[p['b']], p)}]
        errs = []
        for attempt in range(1, args.retries + 2):
            try:
                content, usage, finish = xr.call_once(env[0], env[1], env[2], msgs, args)
                if not content.strip():
                    raise xr.Failed('正文为空（%s）' % finish)
                d = xr.parse_json(content)
                v = str(d.get('verdict', '')).strip()
                if v not in VERDICTS:
                    raise xr.Failed('结论不在三选一里：%r' % v)
                return {'qid': '%s~%s' % (p['a'], p['b']), 'verdict': v, 'detail': d, 'model': env[2],
                        'at': datetime.datetime.now().isoformat(timespec='seconds')}
            except xr.Failed as e:
                errs.append(str(e))
                time.sleep(min(30, 2 ** attempt))
        raise xr.Failed(' | '.join(errs))

    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'a', encoding='utf-8') as fh, ThreadPoolExecutor(max(1, min(16, args.concurrency))) as pool:
        futs = {pool.submit(one, p): p for p in todo}
        for f in as_completed(futs):
            try:
                rec = f.result()
            except xr.Failed:
                stat['failed'] += 1
                continue
            fh.write(json.dumps(rec, ensure_ascii=False) + '\n')
            fh.flush()
            stat['ok'] += 1
    print('完成 %d，失败 %d' % (stat['ok'], stat['failed']), flush=True)


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""blind_diag.py — 诊断选择题「盲答」检查：把题干和四个选项给 MiMo，不给答案，看它选什么。

它选的和标准答案不一样、或者它说还有别的选项也对、或者说题目看不懂（缺材料、说法含糊），这题就标成疑点，
Claude 审诊断题时优先看。只是给审题的人提示，本身不改题、不发布。

输出 atlas/companion/diag-blind.jsonl：{id, item, key, blind, alsoOk, unclear, note, flag}
用法：
  . ~/.config/openk12/review.env
  python3 tools/atlas/mimo/blind_diag.py [--limit 5] [--concurrency 6] [--set 2]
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
IN = os.path.join(A, 'companion', 'diagnostics.jsonl')
OUT = os.path.join(A, 'companion', 'diag-blind.jsonl')


def rows(p):
    return [json.loads(l) for l in open(p, encoding='utf-8') if l.strip()] if os.path.exists(p) else []


CAPS = {c['id']: c for f in glob.glob(os.path.join(A, 'capabilities', '*.jsonl')) for c in rows(f)}
SYSTEM = '你是认真做题的中国中小学老师。只输出一个 JSON 对象。'


def prompt(c, it):
    g = c['grades']
    return '\n'.join([
        '【学科】%s　【年级】%s–%s' % (c['subject'], g['from'], g['to'] or g['from']),
        '【这题想看学生会不会】%s' % c['statement'], '',
        '【题目】%s' % it['stem'],
        '\n'.join('%s. %s' % (k, v) for k, v in sorted(it['options'].items())), '',
        '请你自己做这道题，选出最对的一项。',
        '再判断：除了你选的，还有没有别的选项也说得通（alsoOk，写字母；没有就空数组）；',
        '题目是不是看不懂、缺材料（比如要读过某篇课文才能答）或说法含糊（unclear，true/false），简单说原因（note，不超过 40 字）。',
        '只输出 JSON：{"answer":"B","alsoOk":[],"unclear":false,"note":""}'])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int)
    ap.add_argument('--concurrency', type=int, default=6)
    ap.add_argument('--max-tokens', type=int, default=6000)
    ap.add_argument('--timeout', type=int, default=180)
    ap.add_argument('--retries', type=int, default=3)
    ap.add_argument('--set', type=int, default=1, help='1 = 第一套（diagnostics.jsonl），2 = 第二套（diagnostics-2.jsonl）')
    args = ap.parse_args()
    global IN, OUT
    if args.set == 2:
        IN, OUT = (os.path.join(A, 'companion', 'diagnostics-2.jsonl'), os.path.join(A, 'companion', 'diag-blind-2.jsonl'))
    args.temperature, args.json_mode = 0.0, False
    env = [os.environ.get(k, '').strip() for k in xr.ENV]
    if not all(env):
        sys.exit('没有找到接口配置，请先载入 ~/.config/openk12/review.env')
    have = {(r['id'], r['item']) for r in rows(OUT)}
    todo = [(r['id'], i, it) for r in rows(IN) for i, it in enumerate(r['items'])
            if it.get('type') == 'choice' and r['id'] in CAPS and (r['id'], i) not in have]
    if args.limit:
        todo = todo[:args.limit]
    print('盲答：已有 %d，这次 %d，并发 %d' % (len(have), len(todo), args.concurrency), flush=True)
    lock, stat = threading.Lock(), collections.Counter()

    def one(t):
        cid, i, it = t
        msgs = [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': prompt(CAPS[cid], it)}]
        errs = []
        for attempt in range(1, args.retries + 2):
            try:
                content, usage, finish = xr.call_once(env[0], env[1], env[2], msgs, args)
                if not content.strip():
                    raise xr.Failed('正文为空（%s）' % finish)
                d = xr.parse_json(content)
                if d.get('answer') not in it['options']:
                    raise xr.Failed('答案不是选项')
                also = [x for x in (d.get('alsoOk') or []) if x in it['options'] and x != d['answer']]
                unclear = bool(d.get('unclear'))
                flag = d['answer'] != it['answer'] or bool(also) or unclear
                return {'id': cid, 'item': i, 'key': it['answer'], 'blind': d['answer'], 'alsoOk': also,
                        'unclear': unclear, 'note': (d.get('note') or '').strip()[:80], 'flag': flag,
                        'checkedBy': env[2]}, usage.get('total_tokens') or 0
            except xr.Failed as e:
                errs.append(str(e))
                time.sleep(min(30, 2 ** attempt))
        raise xr.Failed('%s#%d：%s' % (cid, i, ' | '.join(errs)))

    with ThreadPoolExecutor(max(1, min(16, args.concurrency))) as pool:
        futs = [pool.submit(one, t) for t in todo]
        for f in as_completed(futs):
            try:
                rec, tok = f.result()
            except xr.Failed as e:
                stat['failed'] += 1
                print('  失败 %s' % e, file=sys.stderr, flush=True)
                continue
            with lock:
                with open(OUT, 'a', encoding='utf-8') as fh:
                    fh.write(json.dumps(rec, ensure_ascii=False) + '\n')
                stat['ok'] += 1
                stat['flag'] += rec['flag']
                stat['tokens'] += tok
                if stat['ok'] % 200 == 0:
                    print('  已完成 %d，疑点 %d' % (stat['ok'], stat['flag']), flush=True)
    print('完成 %d，疑点 %d，失败 %d，token 约 %d' % (stat['ok'], stat['flag'], stat['failed'], stat['tokens']), flush=True)


if __name__ == '__main__':
    main()

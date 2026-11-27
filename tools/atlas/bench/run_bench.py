#!/usr/bin/env python3
"""对 OpenAI 兼容接口的模型跑 K12-CurriculumBench，支持断点续跑。

    . ~/.config/openk12/review.env          # 或自己 export BENCH_BASE_URL / BENCH_API_KEY
    python3 tools/atlas/bench/run_bench.py --model mimo-v2.6-flash
    python3 tools/atlas/bench/run_bench.py --model mimo-v2.6-pro --workers 6
    python3 tools/atlas/bench/run_bench.py --report-only           # 只根据已有结果重算成绩

接口地址和密钥只从环境变量读：BENCH_BASE_URL / BENCH_API_KEY，
没有时退回 ATLAS_REVIEW_BASE_URL / ATLAS_REVIEW_API_KEY。密钥不写进任何输出文件。

结果逐题追加到 bench/v1/results/<model>.jsonl；再跑一次会跳过已有有效答案的题（断点续跑）。
成绩写到 bench/v1/results/<model>.summary.json 和 bench/v1/RESULTS.md。
"""
import argparse
import collections
import concurrent.futures as cf
import glob
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
BENCH = os.path.join(ROOT, 'bench', 'v1')
ITEMS = os.path.join(BENCH, 'items.jsonl')
RESDIR = os.path.join(BENCH, 'results')

SYSTEM = ('你是熟悉中国义务教育和普通高中课程标准（2022 年版义务教育课标、2017 年版 2020 年修订高中课标）的教研专家。'
          '回答单项选择题。最后只按下面格式输出三行，不要输出别的内容：\n'
          '答案：<选项字母>\n把握：<0 到 100 的整数，表示你认为自己答对的概率>\n理由：<一句话>\n'
          '思考要简洁，不必反复验证，想清楚就作答。')
TYPE_ZH = {'stage': '学段定位', 'source': '课标出处', 'prereq': '前置判断', 'literacy': '核心素养归属'}
BAND_ZH = {'1-2': '1–2年级', '3-4': '3–4年级', '5-6': '5–6年级', '7-9': '初中', '10-12': '高中', None: '未定'}
# 前置判断题的标准答案（hard 关系）本身是 MiMo 生成的，不计入主成绩
MAIN_TYPES = ('stage', 'source', 'literacy')

lock = threading.Lock()


def env(*names):
    for n in names:
        if os.environ.get(n):
            return os.environ[n]
    return None


def qhash(it):
    """题面 + 选项 + 答案的指纹：重出题后旧结果自动作废，不会张冠李戴。"""
    key = json.dumps([it['question'], it['options'], it['answer']], ensure_ascii=False)
    return hashlib.sha1(key.encode('utf-8')).hexdigest()[:12]


def prompt(it):
    opts = '\n'.join('{}. {}'.format(k, v) for k, v in it['options'].items())
    return '{}\n\n{}'.format(it['question'], opts)


def parse(text, letters):
    if not text:
        return None, None, None
    m = re.findall(r'答案\s*[:：]\s*\**\s*([A-D])', text)
    ans = m[-1] if m else None
    if ans is None:
        m = re.findall(r'\b([A-D])\b', text.strip()[-20:])
        ans = m[-1] if m else None
    if ans not in letters:
        ans = None
    c = re.findall(r'把握\s*[:：]\s*\**\s*(\d{1,3})', text)
    conf = min(100, int(c[-1])) if c else None
    r = re.findall(r'理由\s*[:：]\s*(.+)', text)
    return ans, conf, (r[-1].strip()[:200] if r else None)


def call(base, key, model, it, max_tokens, temperature, tries=5):
    url = base.rstrip('/') + '/chat/completions'
    msgs = [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': prompt(it)}]
    usage = collections.Counter()
    last_err = None
    for attempt in range(tries):
        # 推理型模型：思考写满 max_tokens 时正文为空，重试时放宽上限
        mt = min(16000, int(max_tokens * (1.5 ** attempt)))
        body = json.dumps({'model': model, 'temperature': temperature, 'max_tokens': mt,
                           'messages': msgs}).encode('utf-8')
        req = urllib.request.Request(url, data=body, headers={
            'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key})
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                data = json.loads(resp.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            last_err = 'HTTP {}'.format(e.code)
            time.sleep(min(60, 3 * 2 ** attempt))
            continue
        except Exception as e:  # 网络抖动
            last_err = type(e).__name__
            time.sleep(min(60, 3 * 2 ** attempt))
            continue
        u = data.get('usage') or {}
        usage['prompt_tokens'] += u.get('prompt_tokens') or 0
        usage['completion_tokens'] += u.get('completion_tokens') or 0
        det = u.get('completion_tokens_details') or {}
        usage['reasoning_tokens'] += det.get('reasoning_tokens') or 0
        usage['calls'] += 1
        msg = (data.get('choices') or [{}])[0].get('message') or {}
        text = (msg.get('content') or '').strip()
        ans, conf, why = parse(text, list(it['options']))
        if ans:
            return {'raw': text[-600:], 'pred': ans, 'confidence': conf, 'reason': why,
                    'usage': dict(usage), 'attempts': attempt + 1}
        last_err = 'empty' if not text else 'unparsable'
        time.sleep(1)
    return {'raw': None, 'pred': None, 'confidence': None, 'reason': None,
            'usage': dict(usage), 'attempts': tries, 'error': last_err}


def load_items():
    with open(ITEMS, encoding='utf-8') as fh:
        return [json.loads(l) for l in fh]


def load_results(path):
    done = {}
    if os.path.exists(path):
        with open(path, encoding='utf-8') as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get('pred') or r['id'] not in done:
                    done[r['id']] = r     # 后写的有效结果覆盖先前失败的
    return done


def acc(rows):
    n = len(rows)
    k = sum(1 for r in rows if r['correct'])
    return {'n': n, 'correct': k, 'acc': round(k / n, 4) if n else None}


def summarize(model, items, res):
    byid = {it['id']: it for it in items}
    rows = []
    usage = collections.Counter()
    for iid, r in res.items():
        if iid not in byid:
            continue
        it = byid[iid]
        if r.get('qhash') != qhash(it):
            continue
        for k, v in (r.get('usage') or {}).items():
            usage[k] += v
        rows.append({'type': it['type'], 'subject': it['subject'], 'band': it.get('band'),
                     'subtype': it.get('subtype'), 'correct': r.get('pred') == it['answer'],
                     'answered': bool(r.get('pred'))})
    group = lambda key: {k: acc([r for r in rows if key(r) == k])
                         for k in sorted({key(r) for r in rows}, key=lambda x: str(x))}
    main = [r for r in rows if r['type'] in MAIN_TYPES]
    return {
        'model': model, 'items': len(items), 'answered': sum(r['answered'] for r in rows),
        'overall_main': acc(main),
        'overall_all': acc(rows),
        'by_type': group(lambda r: r['type']),
        'prereq_by_subtype': {k: acc([r for r in rows if r['type'] == 'prereq' and r['subtype'] == k])
                              for k in ('hard', 'reversed', 'control')},
        'by_subject_main': {k: acc([r for r in main if r['subject'] == k])
                            for k in sorted({r['subject'] for r in main})},
        'by_band_main': {BAND_ZH.get(k, k): acc([r for r in main if r['band'] == k])
                         for k in ['1-2', '3-4', '5-6', '7-9', '10-12', None]
                         if any(r['band'] == k for r in main)},
        'usage': dict(usage),
    }


def pct(a):
    return '—' if not a or a['acc'] is None else '{:.1f}%（{}/{}）'.format(100 * a['acc'], a['correct'], a['n'])


def write_md(summaries):
    L = ['# K12-CurriculumBench v1 成绩', '',
         '由 `tools/atlas/bench/run_bench.py` 自动生成。**主成绩只算学段定位、课标出处、核心素养归属三类题**；',
         '前置判断题的标准答案来自 MiMo 生成的 hard 关系，MiMo 在该题型上的成绩**仅供参考**，单列。', '']
    ms = sorted(summaries, key=lambda s: s['model'])
    L += ['## 总体', '', '| 模型 | 主成绩（三类 450 题） | 学段定位 | 课标出处 | 核心素养归属 | 前置判断（仅供参考） | 输入 tokens | 输出 tokens |',
          '|---|---|---|---|---|---|---:|---:|']
    for s in ms:
        bt = s['by_type']
        L.append('| {} | {} | {} | {} | {} | {} | {:,} | {:,} |'.format(
            s['model'], pct(s['overall_main']), pct(bt.get('stage')), pct(bt.get('source')),
            pct(bt.get('literacy')), pct(bt.get('prereq')),
            s['usage'].get('prompt_tokens', 0), s['usage'].get('completion_tokens', 0)))
    L += ['', '## 前置判断分项（仅供参考）', '', '| 模型 | hard 关系（答“是”） | 反向（答“否”） | 无关对照（答“否”） |', '|---|---|---|---|']
    for s in ms:
        p = s['prereq_by_subtype']
        L.append('| {} | {} | {} | {} |'.format(s['model'], pct(p['hard']), pct(p['reversed']), pct(p['control'])))
    L += ['', '## 按学段（主成绩三类）', '', '| 学段 | ' + ' | '.join(s['model'] for s in ms) + ' |',
          '|---|' + '---|' * len(ms)]
    bands = list(ms[0]['by_band_main']) if ms else []
    for b in bands:
        L.append('| {} | '.format(b) + ' | '.join(pct(s['by_band_main'].get(b)) for s in ms) + ' |')
    L += ['', '## 按学科（主成绩三类）', '', '| 学科 | ' + ' | '.join(s['model'] for s in ms) + ' |',
          '|---|' + '---|' * len(ms)]
    subs = sorted({k for s in ms for k in s['by_subject_main']})
    for k in subs:
        L.append('| {} | '.format(k) + ' | '.join(pct(s['by_subject_main'].get(k)) for s in ms) + ' |')
    with open(os.path.join(BENCH, 'RESULTS.md'), 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(L) + '\n')


def safe(model):
    return re.sub(r'[^A-Za-z0-9._-]', '_', model)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model', default=env('BENCH_MODEL', 'ATLAS_REVIEW_MODEL'))
    ap.add_argument('--workers', type=int, default=6)
    ap.add_argument('--max-tokens', type=int, default=8000)
    ap.add_argument('--temperature', type=float, default=0.0)
    ap.add_argument('--limit', type=int, default=0, help='只跑前 N 题（试跑用）')
    ap.add_argument('--report-only', action='store_true')
    args = ap.parse_args()

    items = load_items()
    os.makedirs(RESDIR, exist_ok=True)
    if not args.report_only:
        base = env('BENCH_BASE_URL', 'ATLAS_REVIEW_BASE_URL')
        key = env('BENCH_API_KEY', 'ATLAS_REVIEW_API_KEY')
        if not (base and key and args.model):
            sys.exit('缺少接口配置：BENCH_BASE_URL / BENCH_API_KEY / --model')
        path = os.path.join(RESDIR, safe(args.model) + '.jsonl')
        done = load_results(path)
        todo = [it for it in items if not ((done.get(it['id']) or {}).get('pred')
                                           and done[it['id']].get('qhash') == qhash(it))]
        if args.limit:
            todo = todo[:args.limit]
        print('{}：共 {} 题，已完成 {}，本次要跑 {}'.format(args.model, len(items), len(items) - len(todo), len(todo)))
        t0 = time.time()
        with open(path, 'a', encoding='utf-8') as out, cf.ThreadPoolExecutor(args.workers) as ex:
            futs = {ex.submit(call, base, key, args.model, it, args.max_tokens, args.temperature): it for it in todo}
            for i, f in enumerate(cf.as_completed(futs), 1):
                it = futs[f]
                r = f.result()
                rec = dict(id=it['id'], qhash=qhash(it), model=args.model, gold=it['answer'], correct=r['pred'] == it['answer'], **r)
                with lock:
                    out.write(json.dumps(rec, ensure_ascii=False) + '\n')
                    out.flush()
                if i % 25 == 0 or i == len(todo):
                    print('  {}/{}  {:.0f}s'.format(i, len(todo), time.time() - t0), flush=True)

    summaries = []
    for path in sorted(glob.glob(os.path.join(RESDIR, '*.jsonl'))):
        res = load_results(path)
        if not res:
            continue
        model = next(iter(res.values())).get('model') or os.path.basename(path)[:-6]
        s = summarize(model, items, res)
        with open(path[:-6] + '.summary.json', 'w', encoding='utf-8') as fh:
            json.dump(s, fh, ensure_ascii=False, indent=1)
        summaries.append(s)
        print('{}: 主成绩 {}；分题型 {}'.format(model, pct(s['overall_main']),
                                         {TYPE_ZH[k]: pct(v) for k, v in s['by_type'].items()}))
    write_md(summaries)


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""cross_review.py — 换一家模型，盲审前置关系和能力点。

规矩（负责人定的）：
  · 审的模型必须和生成模型不是同一家。图谱的关系、证据由小米 MiMo 起草，DeepSeek、豆包参与过起草和复审，
    所以这三家和 Claude 一律不能当审稿人（脚本会拦，见 BLOCKED）。
  · 盲审：不给模型看原来的生成理由、失败表现、降级记录，只给两端能力点和课标原文。
  · 提示词要求先尽力找反例，再下结论。
  · 先在 50 条亲审样本上跑，用 agreement.py 和负责人的答案比，95% 置信下限到 80% 才往下推。

接口只从环境变量读：
    ATLAS_REVIEW_BASE_URL   OpenAI 兼容接口地址，例如 https://example.com/v1
    ATLAS_REVIEW_API_KEY    密钥（只放在环境变量里，脚本不打印、不落盘）
    ATLAS_REVIEW_MODEL      模型名

    python3 tools/atlas/quality/cross_review.py --dry-run                     # 不联网，看请求条数、费用估算、样例提示词
    python3 tools/atlas/quality/cross_review.py --batch gold-qwen-1128        # 审 50 条样本
    python3 tools/atlas/quality/cross_review.py --source relations --strength hard --batch hard-all
    同一个 --batch 再跑一次就是断点续跑：已经有结论的条目跳过，只补没做完的。
"""
import argparse
import glob
import datetime
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import QDIR, cap_brief, load_caps, load_relations, stage  # noqa: E402

PROMPT_VERSION = 'xr-2026-11-27'
REVIEW_DIR = os.path.join(QDIR, 'reviews')
ENV = ('ATLAS_REVIEW_BASE_URL', 'ATLAS_REVIEW_API_KEY', 'ATLAS_REVIEW_MODEL')
# 不能当审稿人的：Claude（要求非 Claude），以及参与过生成/复审的三家
BLOCKED = [
    (re.compile(r'claude|anthropic', re.I), 'Claude（本轮要求用非 Claude 模型）'),
    (re.compile(r'mimo|xiaomi', re.I), '小米 MiMo（关系和证据的起草模型，tools/gen_edges.py、retag_edges.py、draft_evidence.py）'),
    (re.compile(r'deepseek', re.I), 'DeepSeek（起草和复审都用过，见 CHANGELOG v1.5–v1.10）'),
    (re.compile(r'doubao|seed-', re.I), '豆包（复审用过，tools/cross_review.py）'),
]
REL_VERDICTS = ('成立', '过强', '不成立')
ASPECTS = (('grade', '年级'), ('statement', '说法'), ('evidence', '证据'))

SYSTEM = ('你是中国中小学课程与教学专家，这次的身份是「挑错的审稿人」。'
          '你审的内容由别的 AI 起草，其中有相当一部分是错的。你的价值在于找出错处，而不是附和。'
          '先尽力找反例，找不到站得住的反例再认可。只输出一个 JSON 对象，不要输出别的文字。')


# ---------------------------------------------------------------- 提示词
def _cap_block(tag, c):
    s = c['standard']
    return '\n'.join([
        '【%s】%s · %s' % (tag, c['subject'], c['gradeText']),
        '  说法：%s' % c['statement'],
        '  课标原文：%s' % (s.get('text') or '（无）'),
    ])


def relation_prompt(it):
    must = it['strength'] == 'hard'
    claim = '必须先会' if must else '最好先会'
    weaker = ('有帮助，但不先会 A 也能学会 B，只算「最好先会」' if must
              else '两者有点关联，但谈不上谁先谁后（可以并行，或只是同一主题）')
    return '\n'.join([
        '要审的说法：学 B 之前，%s A。' % claim,
        '',
        _cap_block('A', it['A']),
        _cap_block('B', it['B']),
        '',
        '结论只能三选一：',
        '  成立：这个说法对，强度也对。',
        '  过强：A 和 B 有关系，但没到「%s」这么强 —— %s。' % (claim, weaker),
        '  不成立：没有这种先后依赖；或方向反了（B 其实更早学、更基础）；'
        '或 A、B 是同一句课标拆出来的并列碎片 / A 只是 B 的一部分换了说法。',
        '',
        '请按顺序做：',
        '  1. 反例：设想一个完全没掌握 A 的学生，他能不能照样学会 B？尽力构造最有力的反例'
        '（具体的学生、具体的教材顺序或学习路径）。',
        '  2. 方向：按中国现行课标和主流教材，A 和 B 各在什么时候学？是不是 B 更早，或同时学？',
        '  3. 碎片：A、B 是不是只是同一句课标里并列的几件事？',
        '  4. 下结论：第 1 步的反例站得住，就不能判「成立」。',
        '',
        '只输出 JSON：',
        '{"counterexample": "最有力的反例，一两句", "counterexample_holds": true 或 false, '
        '"order": "A、B 各在何时学，一句", "verdict": "成立|过强|不成立", "confidence": 0 到 1 的小数, '
        '"reason": "一两句"}',
    ])


def capability_prompt(it):
    c = it['cap']
    ev = c['assess']['evidence'] or []
    lines = [
        '要审的能力点：',
        '  学科、年级：%s · %s' % (c['subject'], c['gradeText']),
        '  说法：%s' % c['statement'],
        '  课标出处：%s %s' % (c['standard'].get('doc') or '', c['standard'].get('stage') or ''),
        '  课标原文：%s' % (c['standard'].get('text') or '（无）'),
        '  表现证据（怎么看出孩子会了）：',
    ] + ['    - %s' % e for e in ev] + (['    （没有）'] if not ev else []) + [
        '  家长提问：%s' % (c['assess'].get('prompt') or '（无）').replace('{{name}}', '孩子'),
        '',
        '分三方面挑错。每一方面都先尽力找问题，找不到站得住的问题才算没问题：',
        '  年级：说法和证据里出现的课文、术语、知识点，按中国现行课标和主流教材，是不是在这个年级范围内学？'
        '有没有明显超前（例如小学证据用了初中课文）或明显滞后？标注的年级和课标学段对不对得上？',
        '  说法：是否忠于课标原文，没有添加原文没有的事实；是不是一个完整、能判断会不会的能力'
        '（不是截断的半句、不是表格标题或编号、不是把好几件事硬塞成一句）。',
        '  证据：能不能真正看出孩子会了；是不是只是把说法换成问句（如「问：……是什么？能答出即为会」属于空证据）；'
        '举的例子是否超出年级。',
        '',
        '只输出 JSON（ok 为 false 时 problem 必须写清楚具体问题）：',
        '{"grade": {"ok": true 或 false, "problem": ""}, "statement": {"ok": true 或 false, "problem": ""}, '
        '"evidence": {"ok": true 或 false, "problem": ""}, "verdict": "没问题|有问题", "confidence": 0 到 1 的小数}',
    ]
    return '\n'.join(lines)


def build_messages(it):
    user = relation_prompt(it) if it['type'] == 'relation' else capability_prompt(it)
    return [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': user}]


# ---------------------------------------------------------------- 取样本
def load_items(args):
    if args.source == 'gold':
        with open(args.sample, encoding='utf-8') as fh:
            items = json.load(fh)['items']
    elif args.source == 'proposals':
        # 这次新写的关系建议（atlas/proposals/*.jsonl，proposedBy 标明起草模型）
        caps = load_caps()
        items = []
        with open(args.file, encoding='utf-8') as fh:
            for line in fh:
                if not line.strip():
                    continue
                r = json.loads(line)
                if r['from'] in caps and r['to'] in caps and (not args.subject or caps[r['to']]['subject'] == args.subject):
                    items.append({'qid': '%s>%s' % (r['from'], r['to']), 'type': 'relation', 'strength': r['strength'],
                                  'claim': '必须先会' if r['strength'] == 'hard' else '最好先会',
                                  'A': cap_brief(caps[r['from']]), 'B': cap_brief(caps[r['to']]),
                                  'generatedBy': r.get('proposedBy', '')})
    elif args.source == 'relations':
        caps = load_caps()
        items = []
        for r in load_relations():
            if r['from'] in caps and r['to'] in caps and (not args.strength or r['strength'] == args.strength) \
                    and (not args.subject or caps[r['to']]['subject'] == args.subject):
                items.append({'qid': '%s>%s' % (r['from'], r['to']), 'type': 'relation', 'strength': r['strength'],
                              'claim': '必须先会' if r['strength'] == 'hard' else '最好先会',
                              'A': cap_brief(caps[r['from']]), 'B': cap_brief(caps[r['to']])})
    else:
        caps = load_caps()
        # 2026-11 由 Claude 从课标原件誊录补抽的能力点（过程记录里有 gapfill 字段），起草者记为 claude
        claude_ids = set()
        for pf in glob.glob(os.path.join(os.path.dirname(QDIR), 'process', '*.jsonl')):
            with open(pf, encoding='utf-8') as fh:
                for line in fh:
                    if '"gapfill"' in line:
                        claude_ids.add(json.loads(line)['id'])
        if args.claude_only:
            caps = {k: v for k, v in caps.items() if k in claude_ids}
        items = [{'qid': cid, 'type': 'capability', 'cap': cap_brief(c),
                  'generatedBy': 'claude' if cid in claude_ids else 'legacy'} for cid, c in sorted(caps.items())
                 if (not args.subject or c['subject'] == args.subject) and (not args.stage or stage(c['grades']) == args.stage)]
    if args.only:
        want = set(args.only.split(','))
        items = [i for i in items if i['qid'] in want]
    if args.limit:
        items = items[:args.limit]
    return items


def item_id(it):
    return it['A']['id'] + '→' + it['B']['id'] if it['type'] == 'relation' else it['cap']['id']


# ---------------------------------------------------------------- 费用
def est_tokens(text):
    """粗估：汉字约 1 token/字，其余约 4 字符/token。真实用量以接口返回的 usage 为准。"""
    cjk = len(re.findall(r'[　-鿿＀-￯]', text))
    return int(cjk + (len(text) - cjk) / 4) + 8


def money(tokens_in, tokens_out, args):
    if args.price_in is None or args.price_out is None:
        return None
    return tokens_in / 1e6 * args.price_in + tokens_out / 1e6 * args.price_out


# ---------------------------------------------------------------- 调接口
class Failed(Exception):
    pass


def parse_json(text):
    t = re.sub(r'<think>.*?</think>', '', text or '', flags=re.S).strip()
    t = re.sub(r'^```(?:json)?\s*|\s*```$', '', t, flags=re.S).strip()
    if not t:
        raise Failed('正文为空')
    m = re.search(r'\{.*\}', t, flags=re.S)
    if not m:
        raise Failed('正文里没有 JSON')
    try:
        return json.loads(m.group(0))
    except ValueError as e:
        raise Failed('JSON 解析失败：%s' % e)


def normalise(it, d):
    if it['type'] == 'relation':
        v = str(d.get('verdict', '')).strip()
        if v not in REL_VERDICTS:
            raise Failed('关系结论不在三选一里：%r' % v)
        return v, []
    aspects = []
    for key, name in ASPECTS:
        x = d.get(key)
        if not isinstance(x, dict) or not isinstance(x.get('ok'), bool):
            raise Failed('能力点缺少「%s」判断' % name)
        if not x['ok']:
            aspects.append(name)
    return ('有问题' if aspects else '没问题'), aspects   # 以三方面为准，不信模型自己写的 verdict


def call_once(base, key, model, messages, args):
    body = {'model': model, 'messages': messages, 'max_tokens': args.max_tokens, 'temperature': args.temperature}
    if args.json_mode:
        body['response_format'] = {'type': 'json_object'}
    req = urllib.request.Request(base.rstrip('/') + '/chat/completions', data=json.dumps(body).encode('utf-8'),
                                 headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key})
    try:
        with urllib.request.urlopen(req, timeout=args.timeout) as resp:
            data = json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        raise Failed('HTTP %s：%s' % (e.code, e.read().decode('utf-8', 'replace')[:200]))
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise Failed('网络或响应错误：%s' % e)
    ch = (data.get('choices') or [{}])[0]
    return (ch.get('message') or {}).get('content') or '', data.get('usage') or {}, ch.get('finish_reason')


def review(it, env, args, stats, lock):
    base, key, model = env
    messages = build_messages(it)
    usage_sum = {'prompt_tokens': 0, 'completion_tokens': 0, 'reasoning_tokens': 0}
    errors = []
    t0 = time.time()
    for attempt in range(1, args.retries + 2):
        with lock:
            stats['calls'] += 1
            if attempt > 1:
                stats['retries'] += 1
        try:
            content, usage, finish = call_once(base, key, model, messages, args)
            usage_sum['prompt_tokens'] += usage.get('prompt_tokens') or 0
            usage_sum['completion_tokens'] += usage.get('completion_tokens') or 0
            usage_sum['reasoning_tokens'] += ((usage.get('completion_tokens_details') or {}).get('reasoning_tokens') or 0)
            if not content.strip() and finish == 'length':
                raise Failed('正文为空（思考用完了 max_tokens）')
            d = parse_json(content)
            verdict, aspects = normalise(it, d)
            return {'qid': it['qid'], 'type': it['type'], 'id': item_id(it), 'verdict': verdict, 'aspects': aspects,
                    'detail': d, 'model': model, 'promptVersion': PROMPT_VERSION, 'attempts': attempt,
                    'usage': usage_sum, 'seconds': round(time.time() - t0, 1),
                    'at': datetime.datetime.now().isoformat(timespec='seconds')}
        except Failed as e:
            errors.append(str(e))
            time.sleep(min(30, 2 ** attempt))
    raise Failed('%s 重试 %d 次仍失败：%s' % (it['qid'], args.retries, ' | '.join(errors)))


# ---------------------------------------------------------------- 主流程
def blocked_reason(model, base, generated_by=None):
    """审稿人不能和起草模型同一家。审这次 Claude 新写的建议时，只拦 Claude（MiMo 等没参与起草）；
    审 1.x 旧数据时，起草和复审过的四家都拦。"""
    if generated_by and set(generated_by) <= {'claude'}:
        rx, why = BLOCKED[0]
        return why if (rx.search(model or '') or rx.search(base or '')) else None
    for rx, why in BLOCKED:
        if rx.search(model or '') or rx.search(base or ''):
            return why
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--source', choices=('gold', 'relations', 'capabilities', 'proposals'), default='gold')
    ap.add_argument('--claude-only', action='store_true', help='--source capabilities 时：只审 Claude 补抽的能力点')
    ap.add_argument('--file', help='--source proposals 时：建议文件路径（如 atlas/proposals/relations-isolated.jsonl）')
    ap.add_argument('--sample', default=os.path.join(QDIR, 'gold-sample.json'))
    ap.add_argument('--strength', choices=('hard', 'soft'))
    ap.add_argument('--subject')
    ap.add_argument('--stage', choices=('小学', '初中', '高中'))
    ap.add_argument('--only', help='只审这些 qid，逗号分隔')
    ap.add_argument('--limit', type=int)
    ap.add_argument('--batch', help='批次名，结果写到 atlas/quality/reviews/<批次>.jsonl（默认按来源起名）')
    ap.add_argument('--concurrency', type=int, default=4, help='并发上限（默认 4，最多 16）')
    ap.add_argument('--max-tokens', type=int, default=4000, help='推理型模型思考也占 token，别设太小')
    ap.add_argument('--temperature', type=float, default=0.2)
    ap.add_argument('--timeout', type=int, default=180)
    ap.add_argument('--retries', type=int, default=3)
    ap.add_argument('--json-mode', action='store_true', help='请求里加 response_format=json_object（接口支持时）')
    ap.add_argument('--price-in', type=float, default=_env_float('ATLAS_REVIEW_PRICE_IN'), help='输入单价，元/百万 token')
    ap.add_argument('--price-out', type=float, default=_env_float('ATLAS_REVIEW_PRICE_OUT'), help='输出单价，元/百万 token')
    ap.add_argument('--est-out', type=int, default=1500, help='估算用：每次输出（含思考）多少 token')
    ap.add_argument('--budget', type=float, help='估算费用超过这个数（元）就不跑')
    ap.add_argument('--dry-run', action='store_true', help='不联网：打印请求条数、费用估算和样例提示词')
    args = ap.parse_args()
    args.concurrency = max(1, min(16, args.concurrency))
    if not args.batch:
        args.batch = 'gold-sample' if args.source == 'gold' else '-'.join(
            x for x in (args.source, args.strength, args.subject, args.stage) if x)

    items = load_items(args)
    gen = {i.get('generatedBy') for i in items if i.get('generatedBy')} if args.source in ('proposals', 'capabilities') else None
    out_path = os.path.join(REVIEW_DIR, args.batch + '.jsonl')
    done = set()
    if os.path.exists(out_path):
        with open(out_path, encoding='utf-8') as fh:
            done = {json.loads(l)['qid'] for l in fh if l.strip()}
    todo = [i for i in items if i['qid'] not in done]

    tin = sum(est_tokens(m['content']) for it in todo for m in build_messages(it))
    tout = args.est_out * len(todo)
    cost = money(tin, tout, args)
    env = [os.environ.get(k, '').strip() for k in ENV]

    print('批次 %s：共 %d 条，已完成 %d 条，这次要发 %d 个请求（关系 %d、能力点 %d），并发上限 %d' % (
        args.batch, len(items), len(items) - len(todo), len(todo),
        sum(i['type'] == 'relation' for i in todo), sum(i['type'] == 'capability' for i in todo), args.concurrency))
    print('估算 token：输入约 %d，输出约 %d（每次按 %d 估，含思考）；%s' % (
        tin, tout, args.est_out, '费用约 %.2f 元' % cost if cost is not None else '没给单价（--price-in/--price-out），不估费用'))

    if args.dry_run:
        print('\n—— 不联网，以下是会发出的请求样例 ——')
        print('接口：%s/chat/completions  模型：%s  max_tokens=%d  temperature=%s%s' % (
            (env[0] or '<ATLAS_REVIEW_BASE_URL 未设置>').rstrip('/'), env[2] or '<ATLAS_REVIEW_MODEL 未设置>',
            args.max_tokens, args.temperature, '  response_format=json_object' if args.json_mode else ''))
        why = blocked_reason(env[2], env[0], gen)
        if why:
            print('注意：当前模型属于 %s，正式运行会被拦下。' % why)
        for t in ('relation', 'capability'):
            ex = next((i for i in todo if i['type'] == t), None)
            if ex:
                ms = build_messages(ex)
                print('\n## 样例：%s %s（约 %d token）\n[system]\n%s\n\n[user]\n%s' % (
                    ex['qid'], '关系' if t == 'relation' else '能力点',
                    sum(est_tokens(m['content']) for m in ms), ms[0]['content'], ms[1]['content']))
        return

    missing = [k for k, v in zip(ENV, env) if not v]
    if missing:
        sys.exit('没有找到接口配置：%s 没有设置。\n'
                 '请先在终端里设置这三个环境变量再运行（密钥只放环境变量，不要写进仓库）：\n'
                 '  ATLAS_REVIEW_BASE_URL  OpenAI 兼容接口地址\n'
                 '  ATLAS_REVIEW_API_KEY   密钥\n'
                 '  ATLAS_REVIEW_MODEL     模型名（不能是 Claude，也不能是 MiMo、DeepSeek、豆包）\n'
                 '只想看会发什么，加 --dry-run。' % '、'.join(missing))
    why = blocked_reason(env[2], env[0], gen)
    if why:
        sys.exit('不能用这个模型审：%s。\n规矩是「换一家模型来审，和生成模型不是同一家」，请换一家再跑。' % why)
    if args.budget is not None and cost is not None and cost > args.budget:
        sys.exit('估算费用 %.2f 元超过预算 %.2f 元，没有运行。' % (cost, args.budget))
    if not todo:
        print('没有要做的了。')
        return

    os.makedirs(REVIEW_DIR, exist_ok=True)
    lock = threading.Lock()
    stats = {'calls': 0, 'retries': 0, 'ok': 0, 'failed': 0, 'prompt_tokens': 0, 'completion_tokens': 0, 'reasoning_tokens': 0}
    failures = []
    t0 = time.time()
    with open(out_path, 'a', encoding='utf-8') as fh, ThreadPoolExecutor(args.concurrency) as pool:
        futs = {pool.submit(review, it, env, args, stats, lock): it for it in todo}
        for n, f in enumerate(as_completed(futs), 1):
            it = futs[f]
            try:
                rec = f.result()
            except Failed as e:
                with lock:
                    stats['failed'] += 1
                failures.append(str(e))
                print('  [%d/%d] %s 失败：%s' % (n, len(todo), it['qid'], e), file=sys.stderr)
                continue
            with lock:
                fh.write(json.dumps(rec, ensure_ascii=False) + '\n')
                fh.flush()
                stats['ok'] += 1
                for k in ('prompt_tokens', 'completion_tokens', 'reasoning_tokens'):
                    stats[k] += rec['usage'][k]
            print('  [%d/%d] %s %s%s' % (n, len(todo), it['qid'], rec['verdict'],
                                         ('（%s）' % '、'.join(rec['aspects'])) if rec['aspects'] else ''))
    stats['seconds'] = round(time.time() - t0)
    stats['cost'] = money(stats['prompt_tokens'], stats['completion_tokens'], args)
    meta = {'batch': args.batch, 'model': env[2], 'promptVersion': PROMPT_VERSION, 'source': args.source,
            'at': datetime.datetime.now().isoformat(timespec='seconds'), 'stats': stats, 'failures': failures,
            'maxTokens': args.max_tokens, 'temperature': args.temperature}
    with open(os.path.join(REVIEW_DIR, args.batch + '.meta.json'), 'w', encoding='utf-8') as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    print('完成 %d 条，失败 %d 条（同一批次再跑一次会只补失败的）；实际调用 %d 次，其中重试 %d 次；'
          'token 输入 %d、输出 %d（思考 %d）；用时 %d 秒%s' % (
              stats['ok'], stats['failed'], stats['calls'], stats['retries'], stats['prompt_tokens'],
              stats['completion_tokens'], stats['reasoning_tokens'], stats['seconds'],
              '；费用约 %.2f 元' % stats['cost'] if stats['cost'] is not None else ''))
    print('结果：' + os.path.relpath(out_path))


def _env_float(k):
    v = os.environ.get(k)
    try:
        return float(v) if v else None
    except ValueError:
        return None


if __name__ == '__main__':
    main()

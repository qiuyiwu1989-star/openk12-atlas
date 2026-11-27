#!/usr/bin/env python3
"""check.py —— 走真 HTTP、真 JSON-RPC 核验 MCP 服务（只用标准库，Python 3.9+）。

  python3 mcp-atlas/check.py                                   # 核验 https://k12.chaoneng.net/mcp
  python3 mcp-atlas/check.py --url http://127.0.0.1:18700/mcp  # 核验本机
  python3 mcp-atlas/check.py --ratelimit                       # 另外连发请求，确认会被限流（429）

依次：initialize → notifications/initialized → tools/list → 六个工具各调一次（另加两个出错用例）。
"""
import argparse
import json
import sys
import urllib.error
import urllib.request

LIMIT = 64 * 1024
SAMPLE = 'ca_26TqD3kA'      # 数学 · 能计算两位数乘三位数和三位数除以两位数


def post(url, msg, pv=None):
    h = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream',
         'User-Agent': 'openk12-atlas-check'}
    if pv:
        h['MCP-Protocol-Version'] = pv
    req = urllib.request.Request(url, json.dumps(msg).encode(), h, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', default='https://k12.chaoneng.net/mcp')
    ap.add_argument('--ratelimit', action='store_true')
    a = ap.parse_args()
    fails = []
    n = [0]

    def rpc(method, params=None, pv=None):
        n[0] += 1
        code, body = post(a.url, {'jsonrpc': '2.0', 'id': n[0], 'method': method, 'params': params or {}}, pv)
        if code != 200:
            raise SystemExit('✗ %s → HTTP %s %s' % (method, code, body[:200]))
        if len(body) > LIMIT:
            fails.append('%s 返回 %d 字节，超过 64KB' % (method, len(body)))
        j = json.loads(body)
        if 'error' in j:
            raise SystemExit('✗ %s → %s' % (method, j['error']))
        return j['result'], len(body)

    def ok(cond, what):
        print('  %s %s' % ('✓' if cond else '✗', what))
        if not cond:
            fails.append(what)

    init, _ = rpc('initialize', {'protocolVersion': '2025-06-18', 'capabilities': {},
                                 'clientInfo': {'name': 'check', 'version': '1'}})
    pv = init['protocolVersion']
    ok(init['serverInfo']['name'] == 'openk12-atlas', 'initialize · 协议 %s · 版本 %s' % (pv, init['serverInfo']['version']))
    code, _ = post(a.url, {'jsonrpc': '2.0', 'method': 'notifications/initialized'}, pv)
    ok(code == 202, 'notifications/initialized → %s' % code)
    tl, _ = rpc('tools/list', pv=pv)
    names = [t['name'] for t in tl['tools']]
    ok(sorted(names) == sorted(['get_capability', 'search_capabilities', 'list_capabilities', 'get_prerequisites',
                                'get_standard_source', 'list_subjects']), 'tools/list · %s' % ' '.join(names))

    def call(name, args, expect_error=False):
        res, size = rpc('tools/call', {'name': name, 'arguments': args}, pv)
        d = json.loads(res['content'][0]['text'])
        good = bool(res.get('isError')) == expect_error and d.get('status') == 'AI 共创版，尚未教研审定' \
            and d.get('version') == init['serverInfo']['version']
        return d, size, good

    d, s, g = call('list_subjects', {})
    ok(g and len(d['subjects']) >= 20, 'list_subjects · %d 个学科 · %d 字节' % (len(d['subjects']), s))
    d, s, g = call('search_capabilities', {'query': '分数', 'subject': '数学', 'grade': 5, 'limit': 5})
    ok(g and bool(d['items']) and '分数' in d['items'][0]['statement'],
       'search_capabilities(分数, 数学, 5) · 命中 %d · 首条 %s %s · %d 字节'
       % (d['total'], d['items'][0]['id'] if d['items'] else '-', d['items'][0]['statement'] if d['items'] else '', s))
    d, s, g = call('list_capabilities', {'subject': 'math', 'grade': 3, 'limit': 100})
    ok(g and d['subject'] == '数学' and 0 < len(d['items']) <= 100,
       'list_capabilities(math, 3) · 共 %d · 本页 %d · %d 字节' % (d['total'], len(d['items']), s))
    d, s, g = call('get_capability', {'id': SAMPLE})
    ok(g and d['capability']['id'] == SAMPLE and 'prerequisites' in d and 'next' in d,
       'get_capability(%s) · %s · 前置 %d · 后继 %d · %d 字节' % (SAMPLE, d['capability']['statement'], len(d['prerequisites']), len(d['next']), s))
    d, s, g = call('get_prerequisites', {'id': SAMPLE, 'depth': 3})
    ok(g and d['target']['id'] == SAMPLE and d['depth'] == 3,
       'get_prerequisites(%s, 3) · 必须先会 %d · 最好先会 %d · %d 字节'
       % (SAMPLE, d['counts']['mustKnowFirst'], d['counts']['betterKnowFirst'], s))
    d, s, g = call('get_standard_source', {'id': SAMPLE})
    st = d.get('standard') or {}
    ok(g and st.get('doc') and st.get('text'),
       'get_standard_source(%s) · %s 第 %s 页 ·「%s」' % (SAMPLE, st.get('doc'), st.get('page'), st.get('text')))
    d, s, g = call('get_capability', {'id': 'ca_nope'}, expect_error=True)
    ok(g and 'error' in d, '错误用例 get_capability(ca_nope) → isError')
    d, s, g = call('get_capability', {'id': 'ca_H76eUtzw'})
    ok(g and s <= LIMIT, '后继最多的 ca_H76eUtzw · 后继 %d · %d 字节（≤64KB）' % (len(d['next']), s))

    if a.ratelimit:
        codes = []
        for i in range(90):
            c, _ = post(a.url, {'jsonrpc': '2.0', 'id': 1000 + i, 'method': 'ping'})
            codes.append(c)
        first = codes.index(429) + 1 if 429 in codes else None
        ok(first is not None, '连发 90 次 ping：200×%d，429×%d，第 %s 次起被限流'
           % (codes.count(200), codes.count(429), first))

    if fails:
        print('✗ %d 项失败：%s' % (len(fails), '；'.join(fails)))
        sys.exit(1)
    print('✓ 全部通过')


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""export_feedback.py — 把「这一条有问题」收到的反馈按能力点归类，导出给复盘用。

  python3 tools/atlas/export_feedback.py feedback.jsonl                 Markdown 打到屏幕
  python3 tools/atlas/export_feedback.py feedback.jsonl -o 复盘.md      写成 Markdown
  python3 tools/atlas/export_feedback.py feedback.jsonl -o 复盘.json    写成 JSON（按扩展名判断）
  python3 tools/atlas/export_feedback.py feedback.jsonl -o 复盘.csv     写成 CSV（每条反馈一行，可用表格软件打开）

线上数据在 150 服务器 /var/lib/k12-atlas/feedback.jsonl，先取回本机：
  ssh ubuntu@150.158.186.157 'sudo cat /var/lib/k12-atlas/feedback.jsonl' > feedback.jsonl

可选 --since 2026-12-01 只导出某天以后的。只用标准库，兼容 Python 3.9。
"""
import argparse
import collections
import csv
import glob
import io
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
TYPES = {'grade': '年级不对', 'statement': '说法不准', 'prerequisite': '前置不对',
         'evidence': '证据不对', 'other': '其他'}


def load_atlas():
    caps = {}
    for f in glob.glob(os.path.join(ROOT, 'atlas', 'capabilities', '*.jsonl')):
        with open(f, encoding='utf-8') as fh:
            for l in fh:
                if l.strip():
                    c = json.loads(l)
                    caps[c['id']] = c
    return caps


def grade_text(g):
    f, t = (g or {}).get('from'), (g or {}).get('to')
    if not f:
        return ''
    return '%d–%d 年级' % (f, t) if t and t != f else '%d 年级' % f


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('feedback', help='feedback.jsonl')
    ap.add_argument('-o', '--out', help='输出文件（.md / .json / .csv），不给就打到屏幕')
    ap.add_argument('--since', help='只要这一天（含）以后的，格式 2026-12-01')
    a = ap.parse_args()

    caps = load_atlas()
    items, bad = [], 0
    with open(a.feedback, encoding='utf-8') as fh:
        for l in fh:
            if not l.strip():
                continue
            try:
                r = json.loads(l)
            except ValueError:
                bad += 1
                continue
            if a.since and r.get('ts', '') < a.since:
                continue
            items.append(r)

    groups = collections.OrderedDict()
    for r in sorted(items, key=lambda r: r.get('ts', '')):
        groups.setdefault(r.get('id', '?'), []).append(r)
    order = sorted(groups, key=lambda k: (-len(groups[k]), k))

    out = []
    for cid in order:
        c = caps.get(cid) or {}
        rs = groups[cid]
        out.append({
            'id': cid,
            'statement': c.get('statement', '（图谱里找不到这个编号）'),
            'subject': c.get('subject', ''),
            'grades': grade_text(c.get('grades')),
            'deprecated': bool((c.get('status') or {}).get('deprecated')),
            'url': 'https://k12.chaoneng.net/atlas/%s/' % cid,
            'count': len(rs),
            'types': dict(collections.Counter(TYPES.get(r.get('type'), r.get('type')) for r in rs)),
            'feedback': [{'fid': r.get('fid'), 'ts': r.get('ts'), 'type': TYPES.get(r.get('type'), r.get('type')),
                          'text': r.get('text', ''), 'contact': r.get('contact', '')} for r in rs],
        })

    ext = os.path.splitext(a.out or '')[1].lower()
    if ext == '.json':
        text = json.dumps({'total': len(items), 'capabilities': len(out), 'items': out}, ensure_ascii=False, indent=1)
    elif ext == '.csv':
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(['能力点编号', '说法', '学科', '年级', '该条反馈数', '时间', '问题类型', '说明', '联系方式', '反馈编号', '页面'])
        for g in out:
            for f in g['feedback']:
                w.writerow([g['id'], g['statement'], g['subject'], g['grades'], g['count'],
                            f['ts'], f['type'], f['text'], f['contact'], f['fid'], g['url']])
        text = '﻿' + buf.getvalue()  # 带 BOM，Excel 打开不乱码
    else:
        tc = collections.Counter(TYPES.get(r.get('type'), r.get('type')) for r in items)
        lines = ['# 「这一条有问题」反馈复盘', '',
                 '共 %d 条反馈，涉及 %d 个能力点。' % (len(items), len(out)) +
                 ('按类型：' + '、'.join('%s %d' % kv for kv in tc.most_common()) + '。' if tc else ''), '']
        for g in out:
            lines.append('## %s（%d 条）' % (g['statement'], g['count']))
            lines.append('')
            lines.append('%s · %s · `%s`%s · %s' % (g['subject'], g['grades'], g['id'],
                                                    ' · 已弃用' if g['deprecated'] else '', g['url']))
            lines.append('')
            for f in g['feedback']:
                lines.append('- **%s** %s：%s%s' % (f['type'], (f['ts'] or '')[:10], f['text'].replace('\n', ' '),
                                                    '（联系：%s）' % f['contact'] if f['contact'] else ''))
            lines.append('')
        text = '\n'.join(lines)

    if a.out:
        with open(a.out, 'w', encoding='utf-8', newline='') as fh:
            fh.write(text)
        print('✓ %d 条反馈，%d 个能力点 → %s' % (len(items), len(out), a.out), file=sys.stderr)
    else:
        sys.stdout.write(text + '\n')
    if bad:
        print('（跳过 %d 行坏数据）' % bad, file=sys.stderr)


if __name__ == '__main__':
    main()

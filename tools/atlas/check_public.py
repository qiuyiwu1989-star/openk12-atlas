#!/usr/bin/env python3
"""check_public.py — 发布前检查：公开产物里不许出现草稿、待审内容；审定过的内容不能丢。

扫描给定目录（接口 build/atlas-api、网页 build/atlas-site、应用 build/atlas-apps 等）里所有 .json .jsonl .html .csv .js 文件：
  1. 不许出现状态值为「…草稿…」或「…待审」的字段（status / levelsStatus 等），网页里不许出现这些状态字样；
  2. 回归样本（自动从 atlas/ 选）：
     - 一个审定过、有发展标注的能力点：接口里要有它的标注原文；
     - 一个审定为「不标」的能力点：接口里 development 必须是空列表；
     - 一条只存在于草稿里的发展标注原文：任何公开文件里都不能出现。
有命中就退出码 1，部署脚本据此中止。原始审阅材料（atlas/ 里的草稿、审阅记录）不受影响。

用法：python3 tools/atlas/check_public.py 目录 [目录 …]
"""
import glob
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
A = os.path.join(ROOT, 'atlas')
READY = ('AI 共创版·已交叉审定', 'AI 共创版·已按审定修订')
FIELD = re.compile(r'"(?:status|levelsStatus|[a-zA-Z]*Status)"\s*:\s*"([^"]*(?:草稿|待审)[^"]*)"')
TEXT = re.compile(r'(?:AI|MiMo|Codex) 草稿·待审|AI 共创版·待审')
EXT = ('.json', '.jsonl', '.html', '.csv', '.js')


def rows(p):
    return [json.loads(l) for l in open(p, encoding='utf-8') if l.strip()] if os.path.exists(p) else []


def main():
    dirs = [os.path.abspath(d) for d in sys.argv[1:]]
    if not dirs:
        sys.exit(__doc__)
    hits, files = [], 0
    for d in dirs:
        for f in glob.glob(os.path.join(d, '**', '*'), recursive=True):
            if not f.endswith(EXT) or not os.path.isfile(f):
                continue
            files += 1
            s = open(f, encoding='utf-8', errors='replace').read()
            for m in list(FIELD.finditer(s))[:3] + list(TEXT.finditer(s))[:3]:
                hits.append('%s：%s' % (os.path.relpath(f, ROOT), m.group(0)[:60]))
    # 回归样本
    api = next((d for d in dirs if os.path.isdir(os.path.join(d, 'v1', 'capabilities'))), None)
    dm = rows(os.path.join(A, 'mappings', 'development-mimo.jsonl'))
    ready_dev = {r['id']: r for r in dm if r.get('status') in READY}
    reg = []
    if api:
        def cap(i):
            p = os.path.join(api, 'v1', 'capabilities', i + '.json')
            return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else None
        full = next((r for r in ready_dev.values() if r.get('demands')), None)
        if full:
            c = cap(full['id'])
            ok = c and full['demands'][0]['reason'] in json.dumps(c.get('development'), ensure_ascii=False)
            reg.append(('审定过的发展标注还在 %s' % full['id'], ok))
        empty = next((r for r in ready_dev.values() if not r.get('demands')), None)
        if empty:
            c = cap(empty['id'])
            reg.append(('审定为「不标」的 %s 接口里为空' % empty['id'], bool(c) and c.get('development') == []))
    pilot = [r for r in rows(os.path.join(A, 'mappings', 'development-pilot.jsonl'))
             if r.get('demands') and r.get('status') not in READY and r['id'] not in ready_dev]
    if pilot:
        txt = pilot[0]['demands'][0]['reason']
        leak = [f for d in dirs for f in glob.glob(os.path.join(d, '**', '*' + pilot[0]['id'] + '*'), recursive=True)
                if os.path.isfile(f) and txt in open(f, encoding='utf-8', errors='replace').read()]
        reg.append(('草稿标注原文没有公开（%s）' % pilot[0]['id'], not leak))
    print('发布检查：扫描 %d 个文件，草稿或待审标记命中 %d 处' % (files, len(hits)))
    for h in hits[:20]:
        print('  ✗ ' + h)
    for name, ok in reg:
        print('  %s %s' % ('✓' if ok else '✗', name))
    if hits or not all(ok for _, ok in reg):
        print('✗ 发布检查不通过')
        sys.exit(1)
    print('✓ 发布检查通过')


if __name__ == '__main__':
    main()

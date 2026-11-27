#!/usr/bin/env python3
"""教材章节 → 能力点 对照建议。

两步：
  1) 召回候选：  python3 tools/atlas/textbook/map_chapters.py candidates [--out 文件]
     用章名、节名里的关键词，加上 synonyms.json 的「教材用词 ↔ 课标用词」扩展，
     在能力点 statement 与 standard.text 里查找；只看年级范围覆盖本册年级、且未废弃的能力点。
  2) 应用人工复核：python3 tools/atlas/textbook/map_chapters.py apply
     读取 review.json（逐章人工复核结果：保留哪些候选、置信度、补充哪些关键词没召回的能力点），
     写 atlas/mappings/textbook-chapters.jsonl，并打印覆盖情况。

一行一个「章节」（小学的单元/主题活动，初中的章/综合与实践）。
置信度：high = 本章的核心教学内容就是该能力点；medium = 本章明确涉及但只是一部分或是同类的上位/下位说法；
low = 有关联但主要在别处教。
"""
import argparse
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
HERE = os.path.dirname(os.path.abspath(__file__))
TEXTBOOKS = [('数学', 'math', 'atlas/textbooks/pep-math.json'), ('物理', 'physics', 'atlas/textbooks/pep-physics.json')]
OUT = os.path.join(ROOT, 'atlas', 'mappings', 'textbook-chapters.jsonl')
REVIEW = os.path.join(HERE, 'review.json')
# 泛化的主题活动能力点：可以挂，但不计入覆盖统计
GENERIC = {'ca_qgb8gyYh', 'ca_WgCehUEC', 'ca_GhgVOL6i'}

STOP = set('认识 解决问题 整理和复习 整理与复习 复习与关联 问题 实际问题 简单 应用 意义 性质 概念 及其 关系 计算 '
           '读法 写法 读法和写法 方法 简单应用 小讲堂 总复习 数学活动 小结 选学 设计 制作 探索 生活 我的 '
           '数与运算 数量关系 数学 的 和 与 及 有关 实践 跨学科实践 整理 复习 运算 图形 以内 以内数 含义 故事'.split())


def load_caps(code):
    rows = []
    for line in open(os.path.join(ROOT, 'atlas', 'capabilities', '%s.jsonl' % code)):
        r = json.loads(line)
        if r['status'].get('deprecated'):
            continue
        rows.append(r)
    return rows


def tokens(text):
    text = re.sub(r'^(第[一二三四五六七八九十]+章|[一二三四五六七八九十]+[、 ]|\d+(\.\d+)*|第\d+节)\s*', '', text)
    text = re.sub(r'[（(][^）)]*[）)]', ' ', text)
    parts = re.split(r'[\s、，,：:——\-·*★]+|的|和|与|及|中|里|在|上', text)
    return [p for p in parts if len(p) >= 2 and p not in STOP]


def chapter_terms(unit, synonyms):
    texts = [unit['title']] + [s['title'] for s in unit.get('sections', [])] + \
            [ss['title'] for s in unit.get('sections', []) for ss in s.get('subsections', [])]
    terms = {}
    for t in texts:
        for tok in tokens(t):
            terms.setdefault(tok, 'keyword')
    blob = ' '.join(texts)
    for e in synonyms:
        if e['textbook'] in blob:
            for s in e['standard']:
                terms.setdefault(s, 'synonym:' + e['textbook'])
    return terms


def candidates_for(unit, grade, caps, synonyms, limit=15):
    terms = chapter_terms(unit, synonyms)
    scored = []
    for c in caps:
        if not (c['grades']['from'] <= grade <= c['grades']['to']):
            continue
        hay = c['statement'] + ' ' + (c['standard'].get('text') or '')
        hits = [t for t in terms if t in hay]
        if not hits:
            continue
        score = sum(2 if t in c['statement'] else 1 for t in hits)
        via = 'synonym' if all(terms[t] != 'keyword' for t in hits) else 'keyword'
        scored.append((score, c['id'], c['statement'], via, hits))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return scored[:limit]


def iter_chapters():
    for subj, code, path in TEXTBOOKS:
        doc = json.load(open(os.path.join(ROOT, path)))
        for vol in doc['volumes']:
            for u in vol['units']:
                yield subj, code, vol, u


def cmd_candidates(args):
    synonyms = json.load(open(os.path.join(HERE, 'synonyms.json')))['entries']
    caps = {code: load_caps(code) for _, code, _ in TEXTBOOKS}
    out = open(args.out, 'w') if args.out else sys.stdout
    res = {}
    for subj, code, vol, u in iter_chapters():
        cand = candidates_for(u, vol['grade'], caps[code], synonyms)
        res[u['id']] = [{'id': cid, 'score': s, 'via': via, 'hits': hits} for s, cid, _, via, hits in cand]
        print('## %s  %s %s  [%s]' % (u['id'], u['no'], u['title'], '；'.join(s['title'] for s in u['sections'])[:160]), file=out)
        for s, cid, st, via, hits in cand:
            print('   %s %2d %-7s %s  <%s>' % (cid, s, via, st, ','.join(hits)), file=out)
    if args.json:
        json.dump(res, open(args.json, 'w'), ensure_ascii=False, indent=1)


def cmd_apply(args):
    synonyms = json.load(open(os.path.join(HERE, 'synonyms.json')))['entries']
    caps = {code: load_caps(code) for _, code, _ in TEXTBOOKS}
    capidx = {c['id']: c for code in caps for c in caps[code]}
    review = json.load(open(REVIEW))['chapters']
    rows = []
    missing = []
    for subj, code, vol, u in iter_chapters():
        cand = candidates_for(u, vol['grade'], caps[code], synonyms)
        cand_via = {cid: via for _, cid, _, via, _ in cand}
        rv = review.get(u['id'])
        if rv is None:
            missing.append(u['id'])
            rv = {}
        caplist = []
        for cid, conf in rv.get('keep', {}).items():
            if cid not in capidx:
                raise SystemExit('review.json 引用了不存在或已废弃的能力点：%s（%s）' % (cid, u['id']))
            g = vol['grade']
            c = capidx[cid]
            if not (c['grades']['from'] <= g <= c['grades']['to']):
                raise SystemExit('年级不符：%s 年级 %d-%d，章节 %s 在 %d 年级' % (cid, c['grades']['from'], c['grades']['to'], u['id'], g))
            caplist.append({'id': cid, 'statement': c['statement'], 'confidence': conf,
                            'via': cand_via.get(cid, 'manual')})
        order = {'high': 0, 'medium': 1, 'low': 2}
        caplist.sort(key=lambda x: (order[x['confidence']], x['id']))
        row = {
            'chapter': u['id'], 'volume': vol['id'], 'subject': subj, 'grade': vol['grade'], 'term': vol['term'],
            'no': u['no'], 'title': u['title'], 'kind': u['kind'],
            'capabilities': caplist,
            'candidates': len(cand),
            'reviewed': u['id'] in review,
        }
        if rv.get('note'):
            row['note'] = rv['note']
        if rv.get('gap'):
            row['gap'] = rv['gap']
        rows.append(row)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    report(rows)
    if missing:
        print('\n未复核的章节 %d 个：%s' % (len(missing), ' '.join(missing)))


def specific(r):
    return [c for c in r['capabilities'] if c['id'] not in GENERIC]


def report(rows):
    print('写入 %s，共 %d 个章节' % (os.path.relpath(OUT, ROOT), len(rows)))
    print('（统计时不计泛化能力点 %s）' % '、'.join(sorted(GENERIC)))
    for subj in ('数学', '物理'):
        rs = [r for r in rows if r['subject'] == subj]
        core = [r for r in rs if r['kind'] in ('unit', 'intro')]
        for label, group in (('全部章节', rs), ('知识单元/章（不含主题活动、综合与实践、复习单元）', core)):
            n = len(group)
            ge3 = sum(1 for r in group if len(specific(r)) >= 3)
            zero = sum(1 for r in group if not specific(r))
            links = sum(len(specific(r)) for r in group)
            print('%s %s：%d 个，≥3 个能力点 %d（%.0f%%），0 个 %d（%.0f%%），对应关系 %d 条'
                  % (subj, label, n, ge3, 100.0 * ge3 / n if n else 0, zero, 100.0 * zero / n if n else 0, links))
    print('\n完全对不上的章节：')
    for r in rows:
        if not specific(r):
            print('  %s  %s%d年级 %s %s%s' % (r['chapter'], r['subject'], r['grade'], r['no'], r['title'],
                                         ('  —— ' + r['gap']) if r.get('gap') else ''))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd')
    c = sub.add_parser('candidates')
    c.add_argument('--out')
    c.add_argument('--json')
    sub.add_parser('apply')
    sub.add_parser('report')
    a = ap.parse_args()
    if a.cmd == 'candidates':
        cmd_candidates(a)
    elif a.cmd == 'apply':
        cmd_apply(a)
    elif a.cmd == 'report':
        report([json.loads(l) for l in open(OUT)])
    else:
        ap.print_help()


if __name__ == '__main__':
    main()

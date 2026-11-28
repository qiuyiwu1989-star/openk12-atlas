#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""教材章节 → 能力点 对照建议。

两步：
  1) 召回候选：  python3 tools/atlas/textbook/map_chapters.py candidates [--out 文件]
     用章名、节名里的关键词，加上 synonyms.json 的「教材用词 ↔ 课标用词」扩展，
     在能力点 statement 与 standard.text 里查找；只看年级范围覆盖本册年级、且未废弃的能力点。
  2) 应用人工复核：python3 tools/atlas/textbook/map_chapters.py apply [--only 科学,语文]
     读取 review.json（逐章人工复核结果：保留哪些候选、置信度、补充哪些关键词没召回的能力点），
     写 atlas/mappings/textbook-chapters.jsonl，并打印覆盖情况。

一行一个「章节」（小学的单元/主题活动，初中的章/综合与实践；语文是单元，以及单元之外的课外古诗词诵读、整本书阅读）。
第二批（2026-11-27）：浙教版科学按章对照「科学」及物理、化学、生物学、地理的义务教育能力点（浙江把分科内容重排到 7–9 各年级，
分科能力点的年级范围按 7–9 学段整体看，不按单个年级卡）；语文按单元的语文要素、人文主题和课文对照语文能力点，
背诵类能力点按篇目直接对上（via = title）。复核结果分别在 review-zj-science.json、review-chinese.json。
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
# （学科，能力点池名，教材文件，能力点文件，年级规则：exact = 能力点年级范围须覆盖本册年级；phase79 = 与 7–9 学段有交集）
TEXTBOOKS = [('数学', 'math', 'atlas/textbooks/pep-math.json', ['math'], 'exact'),
             ('物理', 'physics', 'atlas/textbooks/pep-physics.json', ['physics'], 'exact'),
             ('科学', 'zj-science', 'atlas/textbooks/zj-science.json',
              ['science', 'physics', 'chemistry', 'biology', 'geography'], 'phase79'),
             ('语文', 'chinese', 'atlas/textbooks/pep-chinese.json', ['chinese'], 'exact')]
OUT = os.path.join(ROOT, 'atlas', 'mappings', 'textbook-chapters.jsonl')
REVIEWS = [os.path.join(HERE, f) for f in ('review.json', 'review-zj-science.json', 'review-chinese.json')]
# 泛化的主题活动能力点：可以挂，但不计入覆盖统计
GENERIC = {'ca_qgb8gyYh', 'ca_WgCehUEC', 'ca_GhgVOL6i'}

STOP = set('认识 解决问题 整理和复习 整理与复习 复习与关联 问题 实际问题 简单 应用 意义 性质 概念 及其 关系 计算 '
           '读法 写法 读法和写法 方法 简单应用 小讲堂 总复习 数学活动 小结 选学 设计 制作 探索 生活 我的 '
           '数与运算 数量关系 数学 的 和 与 及 有关 实践 跨学科实践 整理 复习 运算 图形 以内 以内数 含义 故事'.split())


def load_caps(codes):
    rows = []
    for code in codes:
        for line in open(os.path.join(ROOT, 'atlas', 'capabilities', '%s.jsonl' % code), encoding='utf-8'):
            r = json.loads(line)
            if r['status'].get('deprecated'):
                continue
            rows.append(r)
    return rows


def grade_ok(c, grade, mode):
    if mode == 'phase79':
        return c['grades']['from'] <= 9 and c['grades']['to'] >= 7
    return c['grades']['from'] <= grade <= c['grades']['to']


def unit_title(u):
    """语文单元没有章名：用人文主题，没有就用目录里的标记（识字、阅读……）或单元类型。"""
    if 'lessons' not in u:
        return u['title']
    return u.get('theme') or u.get('special') or u.get('label') or ''


def unit_texts(u):
    if 'lessons' not in u:
        return [u['title']] + [s['title'] for s in u.get('sections', [])] + \
               [ss['title'] for s in u.get('sections', []) for ss in s.get('subsections', [])]
    texts = [unit_title(u)] + list(u.get('yaosu') or [])
    for les in u['lessons']:
        texts.append(les['title'])
        texts += [it['title'] for it in les.get('items', [])]
    texts += [a['title'] for a in u.get('activities', [])]
    return texts


RECITE_LIST = os.path.join(ROOT, 'lists', 'recite', 'yiwu-135.jsonl')
AUTHOR_ALIAS = {'陶潜': '陶渊明'}


def recite_authors():
    """课标附录 1 背诵篇目清单里的作者（用来区分同名词牌、同题诗，如晏殊《浣溪沙》与秦观《浣溪沙》）。"""
    out = {}
    if os.path.exists(RECITE_LIST):
        for line in open(RECITE_LIST, encoding='utf-8'):
            r = json.loads(line)
            for cid in r.get('anchorIds', []):
                out.setdefault(cid, set()).add(AUTHOR_ALIAS.get(r['meta'].get('author'), r['meta'].get('author')))
    return out


_AUTH = None


def poem_key(t, keep_note=False):
    if not keep_note:
        t = re.sub(r'[（(][^）)]*[）)]', '', t)
    t = t.replace('(', '（').replace(')', '）')
    return re.sub(r'[\s·•《》]', '', t)


def recite_hits(u, caps, grade, mode):
    """语文：背诵类能力点按篇目对上。能力点带括注（如《绝句（迟日江山丽）》）的要求括注也相同；
    不带括注的比去掉括注后的题目，并且课文印了作者时要与课标清单的作者一致。
    同题而课文没印作者、无法区分的（如小学的《绝句》），不自动对上，留给人工复核。"""
    global _AUTH
    if 'lessons' not in u:
        return []
    if _AUTH is None:
        _AUTH = recite_authors()
    texts = []
    for les in u['lessons']:
        texts.append((les['title'], les.get('author')))
        texts += [(it['title'], it.get('author')) for it in les.get('items', [])]
    out = []
    for c in caps:
        m = re.match(r'^能背诵《(.+)》全文', c['statement'])
        if not (m and grade_ok(c, grade, mode)):
            continue
        want = m.group(1)
        for t, au in texts:
            if re.search(r'[（(]', want):
                ok = poem_key(t, True) == poem_key(want, True)
            else:
                ok = poem_key(want) in (poem_key(t), poem_key(re.split(r'[·•]', t)[0]))
                if ok and au and _AUTH.get(c['id']) and AUTHOR_ALIAS.get(au, au) not in _AUTH[c['id']]:
                    ok = False
                if ok and not au and len(_AUTH.get(c['id'], ())) and \
                        sum(1 for x in caps if re.match(r'^能背诵《%s[（》]' % re.escape(want), x['statement'])) > 1:
                    ok = False
            if ok:
                out.append(c['id'])
                break
    return out


def tokens(text):
    text = re.sub(r'^(第[一二三四五六七八九十]+章|[一二三四五六七八九十]+[、 ]|\d+(\.\d+)*|第\d+节)\s*', '', text)
    text = re.sub(r'[（(][^）)]*[）)]', ' ', text)
    parts = re.split(r'[\s、，,：:——\-·*★]+|的|和|与|及|中|里|在|上', text)
    return [p for p in parts if len(p) >= 2 and p not in STOP]


def chapter_terms(unit, synonyms):
    texts = unit_texts(unit)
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


def candidates_for(unit, grade, caps, synonyms, mode='exact', limit=15):
    terms = chapter_terms(unit, synonyms)
    scored = []
    for c in caps:
        if not grade_ok(c, grade, mode):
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
    for subj, key, path, _, mode in TEXTBOOKS:
        p = os.path.join(ROOT, path)
        if not os.path.exists(p):
            continue
        doc = json.load(open(p, encoding='utf-8'))
        for vol in doc['volumes']:
            for u in vol['units']:
                yield subj, key, mode, vol, u


def load_all_caps():
    return {key: load_caps(codes) for _, key, _, codes, _ in TEXTBOOKS}


def load_reviews():
    review = {}
    for p in REVIEWS:
        if os.path.exists(p):
            review.update(json.load(open(p, encoding='utf-8'))['chapters'])
    return review


def cmd_candidates(args):
    synonyms = json.load(open(os.path.join(HERE, 'synonyms.json'), encoding='utf-8'))['entries']
    caps = load_all_caps()
    out = open(args.out, 'w', encoding='utf-8') if args.out else sys.stdout
    res = {}
    for subj, key, mode, vol, u in iter_chapters():
        if args.subject and subj != args.subject:
            continue
        cand = candidates_for(u, vol['grade'], caps[key], synonyms, mode, args.limit)
        rec = recite_hits(u, caps[key], vol['grade'], mode)
        res[u['id']] = [{'id': cid, 'score': s, 'via': via, 'hits': hits} for s, cid, _, via, hits in cand]
        parts = [s['title'] for s in u.get('sections', [])] or \
                [l['title'] for l in u.get('lessons', [])] + ['要素：' + y for y in u.get('yaosu') or []]
        print('## %s  %s %s  [%s]' % (u['id'], u['no'], unit_title(u), '；'.join(parts)[:300]), file=out)
        capidx = {c['id']: c for c in caps[key]}
        for cid in rec:
            print('   %s  · title   %s' % (cid, capidx[cid]['statement']), file=out)
        for s, cid, st, via, hits in cand:
            c = capidx[cid]
            print('   %s %2d %-7s [%s %d-%d] %s  <%s>' % (cid, s, via, c['subject'], c['grades']['from'],
                                                    c['grades']['to'], st, ','.join(hits)), file=out)
    if args.json:
        json.dump(res, open(args.json, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


def cmd_apply(args):
    synonyms = json.load(open(os.path.join(HERE, 'synonyms.json'), encoding='utf-8'))['entries']
    caps = load_all_caps()
    capidx = {c['id']: c for key in caps for c in caps[key]}
    review = load_reviews()
    only = set(args.only.split(',')) if args.only else None
    rows = []
    if only and os.path.exists(OUT):  # 其他学科的行原样保留（不重算），本次学科的行追加在后面
        rows = [json.loads(l) for l in open(OUT, encoding='utf-8') if json.loads(l)['subject'] not in only]
    missing = []
    for subj, key, mode, vol, u in iter_chapters():
        if only and subj not in only:
            continue
        cand = candidates_for(u, vol['grade'], caps[key], synonyms, mode)
        cand_via = {cid: via for _, cid, _, via, _ in cand}
        for cid in recite_hits(u, caps[key], vol['grade'], mode):
            cand_via[cid] = 'title'
        rv = review.get(u['id'])
        if rv is None:
            missing.append(u['id'])
            rv = {}
        caplist = []
        for cid, conf in rv.get('keep', {}).items():
            if cid not in capidx:
                raise SystemExit('复核文件引用了不存在或已废弃的能力点：%s（%s）' % (cid, u['id']))
            g = vol['grade']
            c = capidx[cid]
            if not grade_ok(c, g, mode):
                raise SystemExit('年级不符：%s 年级 %d-%d，章节 %s 在 %d 年级' % (cid, c['grades']['from'], c['grades']['to'], u['id'], g))
            caplist.append({'id': cid, 'statement': c['statement'], 'confidence': conf,
                            'via': cand_via.get(cid, 'manual')})
        order = {'high': 0, 'medium': 1, 'low': 2}
        caplist.sort(key=lambda x: (order[x['confidence']], x['id']))
        row = {
            'chapter': u['id'], 'volume': vol['id'], 'subject': subj, 'grade': vol['grade'], 'term': vol['term'],
            'no': u['no'], 'title': unit_title(u), 'kind': u['kind'],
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
    with open(OUT, 'w', encoding='utf-8') as f:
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
    for subj in ('数学', '物理', '科学', '语文'):
        rs = [r for r in rows if r['subject'] == subj]
        if not rs:
            continue
        core = [r for r in rs if r['kind'] in ('unit', 'intro')]
        for label, group in (('全部章节', rs), ('知识单元/章（不含主题活动、综合与实践、复习单元、单元外栏目）', core)):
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
    c.add_argument('--subject', help='只列某一学科，如 科学、语文')
    c.add_argument('--limit', type=int, default=15)
    ap_apply = sub.add_parser('apply')
    ap_apply.add_argument('--only', help='只重算这些学科（逗号分隔，如 科学,语文），其他学科的行原样保留')
    sub.add_parser('report')
    a = ap.parse_args()
    if a.cmd == 'candidates':
        cmd_candidates(a)
    elif a.cmd == 'apply':
        cmd_apply(a)
    elif a.cmd == 'report':
        report([json.loads(l) for l in open(OUT, encoding='utf-8')])
    else:
        ap.print_help()


if __name__ == '__main__':
    main()

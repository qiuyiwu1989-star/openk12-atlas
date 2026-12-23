#!/usr/bin/env python3
"""build_api.py — 从能力档案（atlas/）生成公开接口：全是静态 JSON，部署到 /api/v1/。

  /api/v1/index.json                    总览：版本、数量、学科、所有地址
  /api/v1/capabilities/<编号>.json       单个能力点：档案 + 直接前置 + 直接后继
  /api/v1/subjects/<学科>.json           某学科全部能力点（精简）
  /api/v1/grades/<1-12>.json             某年级适用的全部能力点（精简）
  /api/v1/lessons/index.json             教材目录：学段、学科、出版社、册、单元、课
  /api/v1/lessons/<ebook_id>.json        分册课时及已审定的核心和部分涉及的能力点
  /api/v1/search.json                    检索索引：[编号, 说法, 学科, 起始年级, 结束年级, 是否弃用]
  /api/v1/download/...                   原始数据：能力档案、关系、清单

用法：python3 tools/atlas/build_api.py [输出目录，默认 build/atlas-api]
"""
import collections
import glob
import hashlib
import json
import os
import shutil
import sys
import zipfile

from build_apps import parse_frameworks

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
A = os.path.join(ROOT, 'atlas')
OUT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(ROOT, 'build', 'atlas-api')
V1 = os.path.join(OUT, 'v1')
BASE = '/api/v1'


def rows(path):
    with open(path, encoding='utf-8') as fh:
        return [json.loads(l) for l in fh if l.strip()]


def put(rel, obj):
    p = os.path.join(V1, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as fh:
        json.dump(obj, fh, ensure_ascii=False, separators=(',', ':'))


def write_lesson_catalog(textbook_lessons, approved):
    books = collections.defaultdict(list)
    for lesson in textbook_lessons:
        books[lesson['ebook_id']].append(lesson)

    # 保留源目录中的单元及课时顺序；同一出版社的册按年级、学期、书名排序。
    groups = {}
    stage_order = {'小学': 0, '初中': 1, '高中': 2}

    def book_order(book):
        first = book[0]
        return (stage_order.get(first['stage'], 3), first['stage'], first['subject'], first['publisher'],
                first['grade'] or 0, first['term'] or '', first['volume'])

    for book in sorted(books.values(), key=book_order):
        first = book[0]
        book_id = first['ebook_id']
        meta = {'id': book_id, 'name': first['volume'], 'grade': first['grade'], 'term': first['term']}
        units, indexed = {}, {}
        for lesson in book:
            unit = lesson['unit']
            brief = {'id': lesson['id'], 'title': lesson['title']}
            mapping = approved.get(lesson['id'])
            if mapping is not None:
                indexed.setdefault(unit, []).append(brief)
            units.setdefault(unit, []).append(dict(brief, page=lesson['page'],
                                                   kind=mapping['kind'] if mapping else None,
                                                   caps=mapping['caps'] if mapping else []))
        path = 'lessons/%s.json' % book_id
        put(path, dict(meta, units=[{'name': u, 'lessons': ls} for u, ls in units.items()]))
        publishers = groups.setdefault(first['stage'], {}).setdefault(first['subject'], {})
        publishers.setdefault(first['publisher'], []).append(dict(
            meta, url='%s/%s' % (BASE, path),
            units=[{'name': u, 'lessons': ls} for u, ls in indexed.items()]))

    stages = []
    for stage, subjects in groups.items():
        stages.append({'name': stage, 'subjects': [
            {'name': subject, 'publishers': [{'name': p, 'volumes': books} for p, books in publishers.items()]}
            for subject, publishers in subjects.items()]})
    put('lessons/index.json', {'stages': stages})

    # 压缩包保留公开接口路径；解压后可以直接在本地提供相同的接口。
    os.makedirs(os.path.join(V1, 'download'), exist_ok=True)
    with zipfile.ZipFile(os.path.join(V1, 'download', 'lessons.zip'), 'w', zipfile.ZIP_DEFLATED) as archive:
        directory = os.path.join(V1, 'lessons')
        for name in sorted(os.listdir(directory)):
            archive.write(os.path.join(directory, name), 'api/v1/lessons/' + name)


def main():
    from learning_paths import learning_path

    manifest = json.load(open(os.path.join(A, 'manifest.json'), encoding='utf-8'))
    slug_files = manifest['files']['capabilities']
    caps, slug_of = [], {}
    for slug, rel in slug_files.items():
        for c in rows(os.path.join(A, rel)):
            caps.append(c)
            slug_of[c['subject']] = slug
    by_id = {c['id']: c for c in caps}
    rels = rows(os.path.join(A, 'relations.jsonl'))
    relp = os.path.join(A, 'related.jsonl')
    rel_of = collections.defaultdict(list)
    for r in (rows(relp) if os.path.exists(relp) else []):
        rel_of[r['a']].append(r['b'])
        rel_of[r['b']].append(r['a'])
    pre, nxt = collections.defaultdict(list), collections.defaultdict(list)
    # 学伴追问、英文说法：只发布换家审过的（「待审」的不出现在接口里）
    READY = ('AI 共创版·已交叉审定', 'AI 共创版·已按审定修订')
    probp, enp = os.path.join(A, 'companion', 'probes.jsonl'), os.path.join(A, 'i18n', 'en.jsonl')
    probes = {r['id']: {'probes': r['probes'], 'ifStuck': r['ifStuck'], 'status': r['status']}
              for r in (rows(probp) if os.path.exists(probp) else []) if r.get('status') in READY}
    en = {r['id']: {'statement': r['statementEn'], 'subject': r['subjectEn'], 'status': r['status']}
          for r in (rows(enp) if os.path.exists(enp) else []) if r.get('status') in READY}
    sampp = os.path.join(A, 'samples', 'anchors.jsonl')
    samples = {r['id']: {'task': r['task'], 'answers': r['answers'], 'status': r['status']}
               for r in (rows(sampp) if os.path.exists(sampp) else []) if r.get('status') in READY}
    diagp = os.path.join(A, 'companion', 'diagnostics.jsonl')
    diag = {r['id']: {'items': r['items'], 'status': r['status']}
            for r in (rows(diagp) if os.path.exists(diagp) else []) if r.get('status') in READY}
    # 第二套诊断题（换着用、做前后测）：单独一个字段
    diag2p = os.path.join(A, 'companion', 'diagnostics-2.jsonl')
    diag2 = {r['id']: {'items': r['items'], 'status': r['status']}
             for r in (rows(diag2p) if os.path.exists(diag2p) else []) if r.get('status') in READY}
    # 课堂活动（教学建议）：每条对准一级量规、盯一个卡点，目前只有小学数学
    teachp = os.path.join(A, 'companion', 'teaching.jsonl')
    teach = {r['id']: {'activities': r['activities'], 'status': r['status']}
             for r in (rows(teachp) if os.path.exists(teachp) else []) if r.get('status') in READY}
    # 搜索说法：老师、家长常用的叫法，只进搜索索引
    termp = os.path.join(A, 'i18n', 'search-terms.jsonl')
    terms = {r['id']: r['terms'] for r in (rows(termp) if os.path.exists(termp) else []) if r.get('status') in READY}

    # 教材课时：审过的标注里「这一课的核心内容」（fit = main）
    lessons = collections.defaultdict(list)
    lp, lcp = os.path.join(A, 'textbooks', 'lessons.jsonl'), os.path.join(A, 'mappings', 'lesson-capabilities.jsonl')
    textbook_lessons = rows(lp) if os.path.exists(lp) else []
    approved = {r['lesson']: r for r in (rows(lcp) if os.path.exists(lcp) else []) if r.get('status') in READY}
    lesson_by_id = {x['id']: x for x in textbook_lessons}
    for lesson_id, r in approved.items():
        x = lesson_by_id.get(lesson_id)
        if x and r.get('kind') in ('teach', 'review'):
            for cp in r['caps']:
                if cp.get('fit') == 'main':
                    lessons[cp['id']].append({'lesson': x['id'], 'volume': x['volume'], 'publisher': x['publisher'],
                                              'unit': x['unit'], 'title': x['title'], 'kind': r['kind'], 'page': x['page']})

    def brief(c):
        return {'id': c['id'], 'statement': c['statement'], 'subject': c['subject'], 'grades': c['grades']}

    tbp = os.path.join(A, 'quality', 'textbook-order.jsonl')
    tbo = {(r['from'], r['to']): r['verdict'] for r in (rows(tbp) if os.path.exists(tbp) else [])}
    for r in rels:
        link = {'strength': r['strength'], 'kind': r['kind'], 'reason': r['reason'], 'crossSubject': r['crossSubject'],
                'textbookOrder': tbo.get((r['from'], r['to']))}
        pre[r['to']].append(dict(brief(by_id[r['from']]), **link))
        nxt[r['from']].append(dict(brief(by_id[r['to']]), **link))

    if os.path.exists(OUT):
        shutil.rmtree(OUT)

    write_lesson_catalog(textbook_lessons, approved)

    for c in caps:
        put('paths/%s.json' % c['id'], learning_path(c['id'], by_id, pre))
        put('capabilities/%s.json' % c['id'], dict(c, prerequisites=pre[c['id']], next=nxt[c['id']],
                                                    related=[brief(by_id[x]) for x in rel_of[c['id']] if x in by_id],
                                                    companion=probes.get(c['id']), diagnostics=diag.get(c['id']), diagnostics2=diag2.get(c['id']), teaching=teach.get(c['id']), searchTerms=terms.get(c['id'], []), samples=samples.get(c['id']), lessons=lessons.get(c['id'], []), en=en.get(c['id']),
                                                    version=manifest['version']))

    def light(c):
        return {'id': c['id'], 'statement': c['statement'], 'grades': c['grades'], 'kind': c['kind'],
                'domain': c['domain'], 'deprecated': c['status']['deprecated'], 'subject': c['subject']}

    by_subj = collections.defaultdict(list)
    by_grade = collections.defaultdict(list)
    for c in caps:
        by_subj[slug_of[c['subject']]].append(light(c))
        g0, g1 = c['grades']['from'], c['grades']['to'] or c['grades']['from']
        if not c['status']['deprecated'] and g0:
            for g in range(g0, g1 + 1):
                by_grade[g].append(light(c))
    subjects = []
    for slug, items in sorted(by_subj.items()):
        items.sort(key=lambda x: (x['grades']['from'] or 0, x['id']))
        put('subjects/%s.json' % slug, {'subject': items[0]['subject'], 'count': len(items), 'items': items})
        live = [x for x in items if not x['deprecated']]
        subjects.append({'slug': slug, 'name': items[0]['subject'], 'live': len(live),
                         'url': '%s/subjects/%s.json' % (BASE, slug)})
    # 对外发布仓库正式框架与在用能力点的映射，从已审条目计算材料覆盖。
    framework_file = os.path.join(A, 'frameworks', 'monitoring.json')
    mapping_file = os.path.join(A, 'mappings', 'monitoring-domains.jsonl')
    frameworks = []
    if os.path.isfile(framework_file) and os.path.isfile(mapping_file):
        with open(framework_file, encoding='utf-8') as fh:
            frameworks = parse_frameworks(json.load(fh), rows(mapping_file))
    monitoring_caps, coverage = {}, {}
    for framework in frameworks:
        for item in framework['items']:
            item['caps'] = [cid for cid in item['caps'] if cid in by_id and not by_id[cid]['status']['deprecated']]
            for cid in item['caps']:
                c = by_id[cid]
                monitoring_caps[cid] = [c['statement'], c['subject'], c['grades']['from'], c['grades']['to'] or c['grades']['from']]
                coverage[cid] = {'lessons': len(lessons.get(cid, [])),
                                 'rubric': c['assess'].get('levelsStatus') in READY and bool(c['assess'].get('levels')),
                                 'diagnostics': bool(diag.get(cid) or diag2.get(cid))}
    put('monitoring.json', {'source': 'atlas', 'note': '监测学科领域、阅读理解过程与区域阅读维度分别标注来源。',
                            'frameworks': frameworks, 'caps': monitoring_caps, 'coverage': coverage})
    for g, items in sorted(by_grade.items()):
        items.sort(key=lambda x: (x['subject'], x['id']))
        put('grades/%d.json' % g, {'grade': g, 'count': len(items), 'items': items})

    put('search.json', {'fields': ['id', 'statement', 'subject', 'from', 'to', 'deprecated', 'terms'],
                        'rows': [[c['id'], c['statement'], c['subject'], c['grades']['from'], c['grades']['to'],
                                  c['status']['deprecated'], '、'.join(terms.get(c['id'], []))] for c in caps]})

    dl = os.path.join(V1, 'download')
    os.makedirs(os.path.join(dl, 'capabilities'), exist_ok=True)
    for slug, rel in slug_files.items():
        shutil.copy(os.path.join(A, rel), os.path.join(dl, 'capabilities', slug + '.jsonl'))
    shutil.copy(os.path.join(A, 'relations.jsonl'), os.path.join(dl, 'relations.jsonl'))
    if os.path.exists(relp):
        shutil.copy(relp, os.path.join(dl, 'related.jsonl'))
    shutil.copy(os.path.join(A, 'manifest.json'), os.path.join(dl, 'manifest.json'))
    if os.path.exists(lp):
        shutil.copy(lp, os.path.join(dl, 'lessons.jsonl'))
    for src, name in ((lcp, 'lesson-capabilities.jsonl'), (probp, 'probes.jsonl'), (enp, 'en.jsonl'), (diagp, 'diagnostics.jsonl'), (diag2p, 'diagnostics-2.jsonl'), (teachp, 'teaching.jsonl'),
                      (termp, 'search-terms.jsonl'), (sampp, 'samples.jsonl')):
        if os.path.exists(src):
            with open(os.path.join(dl, name), 'w', encoding='utf-8') as fh:
                for r in rows(src):
                    if r.get('status') in READY:
                        fh.write(json.dumps(r, ensure_ascii=False) + '\n')

    from subject_tables import build_subject_tables
    put('download/tables/index.json', build_subject_tables(V1, subjects, manifest['version'], READY))

    put('index.json', {
        'name': manifest['name'], 'version': manifest['version'], 'status': manifest['status'],
        'note': '当前为 AI 共创版：由团队与 AI 共同起草和复核，尚未经过教研审定，请勿作为唯一依据。',
        'capabilities': manifest['capabilities'], 'relations': manifest['relations'],
        'subjects': subjects,
        'endpoints': {
            'monitoring': BASE + '/monitoring.json',
            'capability': BASE + '/capabilities/{id}.json',
            'tables': BASE + '/download/tables/index.json',
            'subject': BASE + '/subjects/{slug}.json',
            'grade': BASE + '/grades/{1-12}.json',
            'lessons': BASE + '/lessons/index.json',
            'lessonVolume': BASE + '/lessons/{ebook_id}.json',
            'lessonDownload': BASE + '/download/lessons.zip',
            'search': BASE + '/search.json',
            'download': BASE + '/download/',
            'path': BASE + '/paths/{id}.json',
        },
        'license': '数据 CC BY 4.0（2.0 正式发布时生效；此前沿用 ODbL 1.0 + CC BY-SA 4.0）',
    })
    # 开发者中心页：引用 /assets/oka/ 设计系统，?v= 用 oka.css + oka.js 的内容哈希（与 deploy-home.sh 相同算法）
    design = os.path.join(ROOT, 'web', 'design')
    oka_v = hashlib.sha1(b''.join(open(os.path.join(design, f), 'rb').read() for f in ('oka.css', 'oka.js'))).hexdigest()[:8]
    page = open(os.path.join(os.path.dirname(__file__), 'api-index.html'), encoding='utf-8').read().replace('__OKA_V__', oka_v)
    with open(os.path.join(OUT, 'index.html'), 'w', encoding='utf-8') as fh:
        fh.write(page)
    n = sum(len(fs) for _, _, fs in os.walk(V1))
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(V1) for f in fs)
    print('✓ 接口文件 %d 个，%.1f MB → %s' % (n, size / 1e6, OUT))


if __name__ == '__main__':
    main()

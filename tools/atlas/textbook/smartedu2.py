# -*- coding: utf-8 -*-
"""第二批教材目录：浙教版初中科学（7–9 年级）、统编版语文（1–9 年级），生成 atlas/textbooks/zj-science.json、pep-chinese.json。

用法（Python 3.9 可用，只用标准库，取数靠系统 curl）：
    python3 tools/atlas/textbook/smartedu2.py fetch --cache /tmp/smartedu2   # 取平台元数据、章节树、页面图片地址
    python3 tools/atlas/textbook/smartedu2.py build --cache /tmp/smartedu2   # 合并人工誊录，写两个 json，打印与章节树的出入

数据来源与第一批相同（国家中小学智慧教育平台公开静态文件，见 smartedu.py 文件头）。
目录以人工誊录为准：
    atlas/textbooks/toc-transcription-zj-science.json   科学目录页（章、节、页码）
    atlas/textbooks/toc-transcription-chinese.json      语文目录页（单元、课文、篇目、栏目）+ 单元导语页（人文主题、语文要素）
章节树只用来核对，不一致处写进每册 verification.discrepancies，不自动改。
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from smartedu import (VERSION_URL, DETAIL_URL, TREE_URL, TM_URL, PAGE_URL, GRADE_NO, TERM_CODE, CN_NUM,  # noqa: E402
                      tags_of, clean_title)
from smartedu import curl as _curl  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
TB_DIR = os.path.join(ROOT, 'atlas', 'textbooks')

# 选取规则：（学科，版本标签，学段）→ 系列
SERIES = {
    ('科学', '浙教版', '初中'): 'zj-science',
    ('语文', '统编版', '小学'): 'pep-chinese',
    ('语文', '统编版', '初中'): 'pep-chinese',
}
# 修订版首个使用学年（起始年份）：2024 年秋起始年级换新、此后逐年级替换；依据见每册 edition.evidence
FIRST_YEAR = {
    'pep-chinese': {1: 2024, 2: 2025, 3: 2025, 4: 2026, 5: 2026, 6: 2026, 7: 2024, 8: 2025, 9: 2026},
    'zj-science': {7: 2024, 8: 2025, 9: 2026},
}
# 版权页上看到的版次（目录页誊录时顺带核对；没写的册版权页图片未印清或未查）
COPYRIGHT = {
    'science-g7b': '版权页：2024年12月第1版',
    'science-g8a': '版权页：2025年8月第1版',
}
PUBLISHER = {'zj-science': '浙江教育出版社', 'pep-chinese': '人民教育出版社'}


def curl(url, path, tries=3):
    """平台偶尔超时（HTTP 000）：重试三次；缓存里已有的单册文件不重取。"""
    if os.path.exists(path) and os.path.getsize(path) > 0 and '/part_' not in url and 'data_version' not in url:
        return
    for i in range(tries):
        try:
            return _curl(url, path)
        except RuntimeError:
            if i == tries - 1:
                raise


def vol_key(series, grade, term):
    return '%s-g%d%s' % ('science' if series == 'zj-science' else 'chinese', GRADE_NO[grade], TERM_CODE[term])


def fetch(cache):
    os.makedirs(cache, exist_ok=True)
    vp = os.path.join(cache, 'data_version.json')
    curl(VERSION_URL, vp)
    rows = []
    for i, u in enumerate(json.load(open(vp))['urls'].split(',')):
        p = os.path.join(cache, 'part_%d.json' % i)
        curl(u, p)
        rows += json.load(open(p))
    index = []
    for x in rows:
        t = tags_of(x)
        series = SERIES.get((t.get('zxxxk'), t.get('zxxbb'), t.get('zxxxd')))
        if not series:
            continue
        rid = x['id']
        dp = os.path.join(cache, 'det_%s.json' % rid)
        curl(DETAIL_URL % rid, dp)
        det = json.load(open(dp))
        t = tags_of(det)
        rec = {'series': series, 'key': vol_key(series, t['zxxnj'], t['zxxcc']), 'resource_id': rid,
               'title': det['title'], 'subject': t['zxxxk'], 'grade': t['zxxnj'], 'term': t['zxxcc'],
               'update_time': det['update_time'], 'providers': [p['name'] for p in x.get('provider_list', [])],
               'preview': det['custom_properties'].get('preview', {})}
        em = [i for i in det.get('ti_items', []) if i.get('ti_file_flag') == 'ebook_mapping']
        if em:  # 九年级科学两册没有页码映射，也就没有章节树
            mu = em[0]['ti_storages'][0].replace('-ndr-private.', '-ndr.')
            mp = os.path.join(cache, 'em_%s.json' % rid)
            curl(mu, mp)
            m = json.load(open(mp))
            rec.update(mapping_url=mu, ebook_id=m['ebook_id'], tree_url=TREE_URL % m['ebook_id'])
            curl(rec['tree_url'], os.path.join(cache, 'tree_%s.json' % m['ebook_id']))
            tp = os.path.join(cache, 'tm_%s.json' % m['ebook_id'])
            curl(TM_URL % m['ebook_id'], tp)
            tm = json.load(open(tp))
            rec.update(tm_title=tm['title'], tm_create_time=tm['create_time'],
                       tm_new=tags_of(tm).get('zxxxjjc') == '新教材')
        index.append(rec)
        print(rec['key'], rec['title'], file=sys.stderr)
    json.dump({'retrieved': datetime.date.today().isoformat(), 'volumes': index},
              open(os.path.join(cache, 'index2.json'), 'w'), ensure_ascii=False, indent=1)


# ---------- build ----------

def cn_int(s):
    s = s.strip()
    if s.isdigit():
        return int(s)
    if s.startswith('十'):
        return 10 + (CN_NUM[s[1]] if len(s) > 1 else 0)
    if '十' in s:
        a, b = s.split('十')
        return CN_NUM[a] * 10 + (CN_NUM[b] if b else 0)
    return CN_NUM[s]


def norm(s):
    s = clean_title(s or '')
    s = re.sub(r'^(第[一二三四五六七八九十\d]+[章节单元课]|\d+(\.\d+)*)\s*', '', s)
    s = re.sub(r'^[\d*＊\s]+', '', s)
    s = s.replace('•', '·').replace('・', '·').replace('ɑ', 'a').replace('（', '(').replace('）', ')')
    s = re.sub(r'[\s　]+', '', s)
    s = s.replace('：', '').replace(':', '').replace('——', '—').rstrip('.。')
    return s


def walk(nodes):
    for n in nodes or []:
        yield n
        for c in walk(n.get('child_nodes')):
            yield c


def edition_of(series, v, key):
    g = GRADE_NO[v['grade']]
    revised = '根据2022年版课程标准修订' in v['title']
    year = FIRST_YEAR[series][g]
    tm_date = (v.get('tm_create_time') or '')[:10]
    ev = []
    if revised:
        ev.append('平台书名带“根据2022年版课程标准修订”')
        if v.get('tm_new'):
            ev.append('平台“新教材”章节树建立于 %s' % tm_date)
        elif tm_date:
            ev.append('但平台章节树是旧版（建立于 %s，无“新教材”标签），目录以目录页图片为准' % tm_date)
        else:
            ev.append('平台没有该册的章节树（详情无页码映射）')
    else:
        ev.append('平台书名无“根据2022年版课程标准修订”字样；截至 2026-11-27 平台未上线该册修订版')
        if tm_date:
            ev.append('章节树建立于 %s' % tm_date)
    if key in COPYRIGHT:
        ev.append(COPYRIGHT[key])
    return revised, year, {
        'label': '根据2022年版课程标准修订（新版）' if revised else '旧版（平台书名无“根据2022年版课程标准修订”字样）',
        'curriculum': ('义务教育%s课程标准（2022年版）' % v['subject']) if revised else
                      '2022年版课标以前的版本（具体版次未在电子书中印出，未核实）',
        'first_school_year': ('%d-%d' % (year, year + 1)) if revised else None,
        'in_use_2026_2027': True,
        'evidence': '；'.join(ev),
    }


def source_of(v, toc_slides):
    base = v['preview']['Slide1'].rsplit('/', 1)[0]
    return {
        'platform': '国家中小学智慧教育平台（basic.smartedu.cn）电子教材',
        'page_url': PAGE_URL % v['resource_id'],
        'resource_id': v['resource_id'],
        'detail_url': DETAIL_URL % v['resource_id'],
        'chapter_tree_url': v.get('tree_url'),
        'ebook_mapping_url': v.get('mapping_url'),
        'page_image_base': base,
        'toc_page_images': ['%s/%d.jpg' % (base, n) for n in toc_slides],
        'platform_updated': v['update_time'][:10],
    }


def build_science(idx, cache, toc):
    vols = []
    for key, tv in toc['volumes'].items():
        v = idx[key]
        revised, year, edition = edition_of('zj-science', v, key)
        g = GRADE_NO[v['grade']]
        vid = 'zj-science-%s-g%d%s' % (year if revised else 'legacy', g, TERM_CODE[v['term']])
        disc = []
        tree = None
        if v.get('ebook_id'):
            tree = json.load(open(os.path.join(cache, 'tree_%s.json' % v['ebook_id'])))
        units = []
        for i, e in enumerate(tv['entries']):
            n = cn_int(re.match(r'第(.+)章', e['no']).group(1))
            uid = '%s-u%d' % (vid, n)
            u = {'id': uid, 'no': e['no'], 'title': e['title'], 'kind': 'unit', 'sections': []}
            for no, title, page in e['sections']:
                sn = int(re.search(r'(\d+)', no).group(1))
                u['sections'].append({'id': '%s-s%d' % (uid, sn), 'no': no, 'title': title, 'page': page,
                                      'source': 'toc_page'})
            units.append(u)
            if tree is not None:
                node = tree[i] if i < len(tree) else None
                if node is None or norm(node['title']) != norm(e['title']):
                    disc.append('章名不同：目录页「%s %s」/ 章节树「%s」' % (e['no'], e['title'],
                                                                 clean_title(node['title']) if node else '无'))
                kids = [norm(c['title']) for c in (node.get('child_nodes') or [])] if node else []
                for no, title, _ in e['sections']:
                    if norm(title) not in kids:
                        disc.append('目录页有、章节树无：%s %s %s' % (e['no'], no, title))
                if node and len(kids) != len(e['sections']):
                    disc.append('节数不同：%s 目录页 %d 节 / 章节树 %d 节' % (e['no'], len(e['sections']), len(kids)))
        if tree is not None and len(tree) != len(tv['entries']):
            disc.append('章数不同：目录页 %d 章 / 章节树 %d 章' % (len(tv['entries']), len(tree)))
        vol = {
            'id': vid, 'key': key, 'title': v['title'], 'subject': '科学', 'grade': g, 'term': v['term'],
            'publisher': PUBLISHER['zj-science'], 'edition': edition, 'source': source_of(v, tv['toc_slides']),
            'retrieved': toc['retrieved'], 'verified': True,
            'verification': {
                'method': '目录页预览图逐张人工誊录（章、节及页码）' + ('，再与平台章节树逐条对照' if tree is not None
                                                          else '；平台没有该册章节树，无法交叉核对'),
                'toc_slides': tv['toc_slides'], 'section_granularity': 'book', 'discrepancies': disc,
            },
            'units': units,
        }
        if 'extra' in tv:
            vol['extra'] = {'title': tv['extra']['title'],
                            'items': [{'no': a, 'title': b, 'page': c} for a, b, c in tv['extra']['items']]}
        vols.append(vol)
    return vols


def unit_key(title):
    m = re.match(r'第([一二三四五六七八九十]+)单元', clean_title(title))
    return cn_int(m.group(1)) if m else None


def build_chinese(idx, cache, toc):
    vols = []
    for key, tv in toc['volumes'].items():
        v = idx[key]
        revised, year, edition = edition_of('pep-chinese', v, key)
        g = GRADE_NO[v['grade']]
        vid = 'pep-chinese-%s-g%d%s' % (year if revised else 'legacy', g, TERM_CODE[v['term']])
        tree = json.load(open(os.path.join(cache, 'tree_%s.json' % v['ebook_id']))) if v.get('ebook_id') else []
        tree_units = {}
        tree_extra = []
        for n in tree:
            k = unit_key(n['title'])
            if k:
                tree_units[k] = n
            else:
                tree_extra.append(n)
        disc = []
        units = []
        xi = 0
        prev_node = None
        base = v['preview']['Slide1'].rsplit('/', 1)[0]
        for e in tv['entries']:
            if e['kind'] == 'intro':
                uid = '%s-u0' % vid
            elif e['kind'] == 'extra':
                xi += 1
                uid = '%s-x%d' % (vid, xi)
            else:
                uid = '%s-u%d' % (vid, cn_int(re.match(r'第(.+)单元', e['no']).group(1)))
            u = {'id': uid, 'no': e['no'], 'label': e['label'], 'kind': e['kind'], 'page': e['page']}
            for m in re.finditer(r'(第[一二三四五六七八]单元)是(阅读策略单元|习作单元)', tv.get('toc_note', '')):
                if m.group(1) == e['no']:
                    u['special'] = m.group(2)  # 目录页脚注标明的单元类型
            op = e.get('opener')
            if op:
                u.update(theme=op['theme'], theme_source=op['theme_source'], yaosu=op['yaosu'],
                         opener_page_image='%s/%d.jpg' % (base, op['image']))
            lessons = []
            for k, les in enumerate(e['lessons'], 1):
                ln = les['no'] if les['no'] else str(k)
                lid = '%s-l%s' % (uid, ln)
                L = {'id': lid}
                L.update({kk: les[kk] for kk in ('no', 'title', 'author', 'self_read', 'page') if kk in les})
                if les.get('items'):
                    L['items'] = [dict({'id': '%s-p%d' % (lid, j)}, **it) for j, it in enumerate(les['items'], 1)]
                lessons.append(L)
            u['lessons'] = lessons
            u['activities'] = e['activities']
            units.append(u)
            # 与章节树核对：只核对课文与课内篇目
            if e['kind'] == 'unit':
                node = tree_units.get(cn_int(re.match(r'第(.+)单元', e['no']).group(1)))
            elif e['kind'] == 'intro':
                node = next((n for n in tree_extra if norm(n['title']) == norm(e['label'])), None)
            else:  # 课外古诗词诵读、整本书阅读：初中章节树把它们放在前一个单元里面
                head = norm(e['label'].split()[0])
                cand = [n for n in tree_extra if norm(n['title']) == head]
                node = cand[0] if cand else None
                if node:
                    tree_extra.remove(node)
                elif prev_node is not None:
                    node = next((c for c in prev_node.get('child_nodes') or [] if norm(c['title']) == head), None)
            if e['kind'] == 'unit':
                prev_node = node
            if not tree:
                continue
            if node is None:
                if e['kind'] != 'extra' or e['lessons']:
                    disc.append('目录页有、章节树无：%s' % ' '.join(x for x in (e['no'], e['label']) if x))
                continue
            if e['kind'] == 'extra' and e['lessons'] and not node.get('child_nodes'):
                disc.append('章节树的「%s」下没有列篇目（目录页列了 %d 首：%s）'
                            % (e['label'], len(e['lessons']), '、'.join(x['title'] for x in e['lessons'])))
                continue
            have = {norm(n['title']) for n in walk(node.get('child_nodes'))}
            want = set()
            for les in e['lessons']:
                want.add(norm(les['title']))
                if norm(les['title']) not in have:
                    disc.append('目录页有、章节树无：%s %s%s %s' % (e['no'] or e['label'][:8], les['no'],
                                                          '*' if les.get('self_read') else '', les['title']))
                for it in les.get('items', []):
                    want.add(norm(it['title']))
            for n in walk(node.get('child_nodes')):
                t = clean_title(n['title'])
                if re.match(r'^\d+\s*\*?\s*\S', t) and norm(t) not in want:
                    disc.append('章节树有、目录页无：%s %s' % (e['no'] or e['label'][:8], t))
        for n in tree_extra:
            t = clean_title(n['title'])
            if any(norm(t) == norm(x['label']) for x in tv['entries']):
                continue
            if t in ('识字表', '写字表', '词语表', '笔画名称表', '常用偏旁名称表'):
                continue  # 书后附表，目录页也有，按惯例不录
            if t in ('其他', '专题复习', '中考复习'):
                disc.append('章节树有、目录页无：%s（平台自建条目，不属于教材，未录）' % t)
            else:
                disc.append('章节树有、目录页无：%s（章节树列为顶层条目，未录）' % t)
        tm_ok = bool(tree)
        vol = {
            'id': vid, 'key': key, 'title': v['title'], 'subject': '语文', 'grade': g, 'term': v['term'],
            'publisher': PUBLISHER['pep-chinese'], 'edition': edition, 'source': source_of(v, tv['toc_slides']),
            'retrieved': toc['retrieved'], 'verified': True,
            'verification': {
                'method': '目录页逐张人工誊录（单元、课文、篇目、栏目及页码）' +
                          ('；单元导语页逐张人工誊录人文主题与语文要素' if g >= 3 else '；1–2 年级单元无导语页') +
                          ('；再与平台章节树逐课对照' if tm_ok else ''),
                'toc_slides': tv['toc_slides'], 'discrepancies': disc,
            },
            'units': units,
        }
        if tv.get('toc_note'):
            vol['verification']['toc_note'] = tv['toc_note']
        vols.append(vol)
    return vols


def build(cache):
    idx = {v['key']: v for v in json.load(open(os.path.join(cache, 'index2.json')))['volumes']}
    order = lambda vol: (vol['grade'], vol['term'] != '上册')
    specs = [
        ('zj-science', '科学', '义务教育 7–9 年级', 'toc-transcription-zj-science.json', build_science,
         'zj-science-<修订版首个使用学年起始年份|legacy>-g<年级><a上册|b下册>-u<章号>-s<节号>'),
        ('pep-chinese', '语文', '义务教育 1–9 年级', 'toc-transcription-chinese.json', build_chinese,
         'pep-chinese-<修订版首个使用学年起始年份|legacy>-g<年级><a上册|b下册>-u<单元号>|u0 入学教育|x<单元外栏目序号>'
         '-l<课号>-p<课内篇目序号>'),
    ]
    for series, subj, scope, tocf, fn, id_rule in specs:
        toc = json.load(open(os.path.join(TB_DIR, tocf)))
        vols = sorted(fn(idx, cache, toc), key=order)
        doc = {'series': series, 'subject': subj, 'publisher': PUBLISHER[series], 'scope': scope,
               'retrieved': toc['retrieved'], 'id_rule': id_rule, 'volumes': vols}
        p = os.path.join(TB_DIR, '%s.json' % series)
        with open(p, 'w') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
            f.write('\n')
        nu = sum(len(x['units']) for x in vols)
        print('%s: %d 册, %d 单元/章' % (os.path.relpath(p, ROOT), len(vols), nu))
        for x in vols:
            for d in x['verification']['discrepancies']:
                print('   %s  %s' % (x['key'], d))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['fetch', 'build'])
    ap.add_argument('--cache', default='/tmp/smartedu2-cache')
    a = ap.parse_args()
    fetch(a.cache) if a.cmd == 'fetch' else build(a.cache)


if __name__ == '__main__':
    main()

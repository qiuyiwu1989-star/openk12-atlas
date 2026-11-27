#!/usr/bin/env python3
"""教材目录：从国家中小学智慧教育平台取数，与人工誊录的目录页合并，生成 atlas/textbooks/pep-*.json。

用法（Python 3.9 可用，只用标准库，取数靠系统 curl）：
    python3 tools/atlas/textbook/smartedu.py fetch --cache /tmp/smartedu   # 取平台元数据、章节树、页面预览图地址
    python3 tools/atlas/textbook/smartedu.py build --cache /tmp/smartedu   # 合并 toc-transcription.json，写 pep-math.json / pep-physics.json

数据来源（均为平台公开静态文件，无需登录）：
    电子教材清单    https://s-file-2.ykt.cbern.com.cn/zxx/ndrs/resources/tch_material/version/data_version.json -> part_*.json
    单册详情        https://s-file-1.ykt.cbern.com.cn/zxx/ndrv2/resources/tch_material/details/<resource_id>.json
    电子书页码映射  详情里 ti_file_flag=ebook_mapping 的 txt（含 ebook_id）
    章节树          https://s-file-1.ykt.cbern.com.cn/zxx/ndrv2/national_lesson/trees/<ebook_id>.json
    目录页图片      详情 custom_properties.preview.SlideN（人工逐张核对，结果写在 atlas/textbooks/toc-transcription.json）

单元/章、初中的节，以目录页图片誊录为准；章节树只用来补小学的课时级条目和初中的小节（如 1.2.1），
并与目录页互相核对，不一致处写进每册的 verification.discrepancies。
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
TB_DIR = os.path.join(ROOT, 'atlas', 'textbooks')
TOC_FILE = os.path.join(TB_DIR, 'toc-transcription.json')

VERSION_URL = 'https://s-file-2.ykt.cbern.com.cn/zxx/ndrs/resources/tch_material/version/data_version.json'
DETAIL_URL = 'https://s-file-1.ykt.cbern.com.cn/zxx/ndrv2/resources/tch_material/details/%s.json'
TREE_URL = 'https://s-file-1.ykt.cbern.com.cn/zxx/ndrv2/national_lesson/trees/%s.json'
TM_URL = 'https://s-file-1.ykt.cbern.com.cn/zxx/ndrs/national_lesson/teachingmaterials/details/%s.json'
PAGE_URL = ('https://basic.smartedu.cn/tchMaterial/detail?contentType=assets_document&contentId=%s'
            '&catalogType=tchMaterial&subCatalog=dzjc')

GRADE_NO = {'一年级': 1, '二年级': 2, '三年级': 3, '四年级': 4, '五年级': 5, '六年级': 6,
            '七年级': 7, '八年级': 8, '九年级': 9}
TERM_CODE = {'上册': 'a', '下册': 'b', '全一册': ''}
SUBJECT_CODE = {'数学': 'math', '物理': 'physics'}
CN_NUM = {'一': 1, '二': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9, '十': 10}

# 修订版首个使用学年（起始年份）。依据：平台“新教材”章节树的建立日期（见每册 edition.evidence），
# 与教育部 2024 年秋季起始年级换新、此后逐年级替换的安排一致。
FIRST_YEAR = {
    'math': {1: 2024, 2: 2025, 3: 2025, 4: 2026, 5: 2026, 6: 2026, 7: 2024, 8: 2025, 9: 2026},
    'physics': {8: 2024, 9: 2025},
}


def curl(url, path):
    r = subprocess.run(['curl', '-s', '-m', '60', '-o', path, '-w', '%{http_code}', url],
                       capture_output=True, text=True)
    if r.stdout != '200':
        raise RuntimeError('HTTP %s %s' % (r.stdout, url))


def tags_of(rec):
    return {t['tag_dimension_id']: t['tag_name'] for t in rec.get('tag_list', [])}


def fetch(cache):
    os.makedirs(cache, exist_ok=True)
    vp = os.path.join(cache, 'data_version.json')
    curl(VERSION_URL, vp)
    rows = []
    for i, u in enumerate(json.load(open(vp))['urls'].split(',')):
        p = os.path.join(cache, 'part_%d.json' % i)
        curl(u, p)
        rows += json.load(open(p))
    picked = []
    for x in rows:
        t = tags_of(x)
        if t.get('zxxbb') == '人教版' and t.get('zxxxd') in ('小学', '初中') and t.get('zxxxk') in SUBJECT_CODE:
            picked.append(x)
    index = []
    for x in picked:
        rid = x['id']
        dp = os.path.join(cache, 'det_%s.json' % rid)
        curl(DETAIL_URL % rid, dp)
        det = json.load(open(dp))
        t = tags_of(det)
        rec = {'resource_id': rid, 'title': det['title'], 'subject': t['zxxxk'], 'grade': t['zxxnj'],
               'term': t['zxxcc'], 'update_time': det['update_time'],
               'providers': [p['name'] for p in x.get('provider_list', [])],
               'preview': det['custom_properties'].get('preview', {})}
        em = [i for i in det.get('ti_items', []) if i.get('ti_file_flag') == 'ebook_mapping']
        if em:
            mu = em[0]['ti_storages'][0].replace('-ndr-private.', '-ndr.')
            mp = os.path.join(cache, 'em_%s.json' % rid)
            curl(mu, mp)
            m = json.load(open(mp))
            rec.update(mapping_url=mu, ebook_id=m['ebook_id'], front_page=m.get('front_page'),
                       tree_url=TREE_URL % m['ebook_id'])
            curl(rec['tree_url'], os.path.join(cache, 'tree_%s.json' % m['ebook_id']))
            tp = os.path.join(cache, 'tm_%s.json' % m['ebook_id'])
            curl(TM_URL % m['ebook_id'], tp)
            tm = json.load(open(tp))
            rec.update(tm_title=tm['title'], tm_create_time=tm['create_time'],
                       tm_new=tags_of(tm).get('zxxxjjc') == '新教材')
        index.append(rec)
        print(rec['subject'], rec['grade'], rec['term'], rec['title'], file=sys.stderr)
    json.dump({'retrieved': datetime.date.today().isoformat(), 'volumes': index},
              open(os.path.join(cache, 'index.json'), 'w'), ensure_ascii=False, indent=1)


# ---------- build ----------

def norm(s, loose=False):
    s = (s or '').strip()
    s = re.sub(r'^(第[一二三四五六七八九十]+章|[一二三四五六七八九十]+[、.\s　]|\d+[\s　])\s*', '', s)
    s = re.sub(r'\s+', '', s)
    s = s.replace('~', '～').replace('（', '(').replace('）', ')')
    s = s.lstrip('、*★')
    if loose:  # 只用于配对：「因数与倍数」≈「因数和倍数」
        s = s.replace('与', '和')
    return s


def volume_key(subject, grade, term):
    return '%s-g%d%s' % (SUBJECT_CODE[subject], GRADE_NO[grade], TERM_CODE[term])


def unit_code(entry, theme_counter):
    no = entry.get('no', '')
    if entry.get('kind') == 'intro':
        return 'u0'
    if not no:
        theme_counter[0] += 1
        return 't%d' % theme_counter[0]
    m = re.match(r'^第(.+)章$', no)
    s = m.group(1) if m else no
    if s.isdigit():
        return 'u%s' % s
    if s.startswith('十'):
        n = 10 + (CN_NUM[s[1]] if len(s) > 1 else 0)
    elif '十' in s:
        a, b = s.split('十')
        n = CN_NUM[a] * 10 + (CN_NUM[b] if b else 0)
    else:
        n = CN_NUM[s]
    return 'u%d' % n


SKIP_SECTION = re.compile(r'^(小结|数学活动|测试|复习题|构建知识体系|（)')


def clean_title(s):
    return re.sub(r'\s+', ' ', s).strip()


def build(cache):
    idx = json.load(open(os.path.join(cache, 'index.json')))
    toc = json.load(open(TOC_FILE))
    by_rid = {v['resource_id']: v for v in idx['volumes']}
    out = {'math': [], 'physics': []}
    for key, tv in toc['volumes'].items():
        v = by_rid[tv['resource_id']]
        subj = SUBJECT_CODE[v['subject']]
        g = GRADE_NO[v['grade']]
        revised = '根据2022年版课程标准修订' in v['title'] and v.get('tm_new')
        year = str(FIRST_YEAR[subj][g]) if revised else 'legacy'
        vid = 'pep-%s-%s-g%d%s' % (subj, year, g, TERM_CODE[v['term']])
        tree = json.load(open(os.path.join(cache, 'tree_%s.json' % v['ebook_id'])))
        primary = g <= 6
        discrepancies = []

        # 章节树顶层 → 目录条目
        tops = list(tree)
        used = set()

        def find_top(entry):
            want = norm(entry['title'])
            for i, n in enumerate(tops):
                if i in used:
                    continue
                have = norm(n['title'])
                if have == want or (want and (want in have or have in want)) or \
                        norm(n['title'], True) == norm(entry['title'], True):
                    return i
                for c in n.get('child_nodes') or []:  # 绪言 → 开启科学探索之旅
                    if norm(c['title']) == want:
                        return i
            return None

        units = []
        theme_counter = [0]
        for e in tv['entries']:
            code = unit_code(e, theme_counter)
            uid = '%s-%s' % (vid, code)
            kind = e.get('kind', 'unit')
            u = {'id': uid, 'no': e.get('no', ''), 'title': e['title'], 'kind': kind, 'page': e.get('page'),
                 'sections': []}
            ti = find_top(e)
            if ti is None:
                if kind != 'theme' or not primary:
                    discrepancies.append('目录页有、章节树无：%s' % ' '.join(x for x in (e.get('no', ''), e['title']) if x))
            else:
                used.add(ti)
                if norm(tops[ti]['title']) != norm(e['title']) and tops[ti]['title'].strip() != '绪言':
                    discrepancies.append('标题用词不同（以目录页为准）：目录页「%s」/ 章节树「%s」'
                                         % (e['title'], clean_title(tops[ti]['title'])))
            node = tops[ti] if ti is not None else None
            if 'sections' in e:  # 初中：节来自目录页
                for no, title, page in e['sections']:
                    m = re.search(r'(\d+)$', no.replace('第', '').replace('节', ''))
                    sid = '%s-s%s' % (uid, m.group(1))
                    s = {'id': sid, 'no': no, 'title': title, 'page': page, 'source': 'toc_page'}
                    subs = []
                    if node is not None:
                        num = no.lstrip('*')
                        for c in node.get('child_nodes') or []:
                            if clean_title(c['title']).replace(' ', '').startswith(num.replace(' ', '')):
                                for cc in c.get('child_nodes') or []:
                                    for sn, st in re.findall(r'(\d+\.\d+\.\d+)\s*([^\d]+)', cc['title']):
                                        subs.append({'id': '%s-%s' % (sid, sn.split('.')[-1]), 'no': sn,
                                                     'title': st.strip(), 'source': 'platform_tree'})
                    if subs:
                        s['subsections'] = subs
                    u['sections'].append(s)
            elif node is not None and primary:  # 小学：目录页只列单元，节取章节树（课时级）
                k = 0
                kids = node.get('child_nodes') or []
                if norm(node['title']) != norm(e['title']) and any(norm(c['title']) == norm(e['title']) for c in kids):
                    kids = []
                for c in kids:
                    t = clean_title(c['title'])
                    if SKIP_SECTION.match(t):
                        continue
                    k += 1
                    u['sections'].append({'id': '%s-s%d' % (uid, k), 'title': t, 'source': 'platform_tree'})
            units.append(u)
        # 章节树里多出来、目录页没有的顶层条目
        for i, n in enumerate(tops):
            if i in used:
                continue
            t = clean_title(n['title'])
            if primary and '数学广角' in t and units:
                tgt = [u for u in units if u['kind'] == 'review'][-1]
                k = len(tgt['sections']) + 1
                tgt['sections'].append({'id': '%s-s%d' % (tgt['id'], k), 'title': t.lstrip('*'),
                                        'source': 'platform_tree',
                                        'note': '章节树把它列为顶层条目，目录页未单列；按其他册的做法归入复习与关联'})
                discrepancies.append('章节树有、目录页未单列：%s（已并入「%s」）' % (t, tgt['title']))
            elif t == '专题复习':
                discrepancies.append('章节树有、目录页无：专题复习（平台自建复习课，%d 个子条目，不属于教材，未录）'
                                     % len(n.get('child_nodes') or []))
            else:
                discrepancies.append('章节树有、目录页无：%s（未录）' % t)

        tm_date = (v.get('tm_create_time') or '')[:10]
        vol = {
            'id': vid,
            'key': key,
            'title': v['title'],
            'subject': v['subject'],
            'grade': g,
            'term': v['term'],
            'publisher': '人民教育出版社',
            'edition': {
                'label': '根据2022年版课程标准修订（新版）' if revised else '旧版（平台书名无“根据2022年版课程标准修订”字样）',
                'curriculum': ('义务教育%s课程标准（2022年版）' % v['subject']) if revised else '2022年版课标以前的版本（具体版次未在电子书中印出，未核实）',
                'first_school_year': ('%d-%d' % (FIRST_YEAR[subj][g], FIRST_YEAR[subj][g] + 1)) if revised else None,
                'in_use_2026_2027': True,
                'evidence': ('平台“新教材”章节树建立于 %s' % tm_date) if revised else
                            ('平台章节树建立于 %s，无“新教材”标签；截至 2026-11-27 平台未上线该册修订版' % tm_date),
            },
            'source': {
                'platform': '国家中小学智慧教育平台（basic.smartedu.cn）电子教材',
                'page_url': PAGE_URL % v['resource_id'],
                'resource_id': v['resource_id'],
                'detail_url': DETAIL_URL % v['resource_id'],
                'chapter_tree_url': v.get('tree_url'),
                'ebook_mapping_url': v.get('mapping_url'),
                'toc_page_images': [v['preview'].get('Slide%d' % n) for n in tv['toc_slides']],
                'platform_updated': v['update_time'][:10],
            },
            'retrieved': idx['retrieved'] if 'retrieved' in idx else toc['retrieved'],
            'verified': True,
            'verification': {
                'method': '目录页预览图逐张人工誊录（单元/章%s及页码），再与平台章节树逐条对照' % ('' if primary else '、节'),
                'toc_slides': tv['toc_slides'],
                'section_granularity': 'platform_lesson' if primary else 'book',
                'discrepancies': discrepancies,
            },
            'units': units,
        }
        if tv.get('note'):
            vol['verification']['note'] = tv['note']
        out[subj].append(vol)

    order = lambda vol: (vol['grade'], vol['term'] != '上册')
    for subj, vols in out.items():
        vols.sort(key=order)
        doc = {
            'series': 'pep-%s' % subj,
            'subject': '数学' if subj == 'math' else '物理',
            'publisher': '人民教育出版社',
            'scope': '义务教育 1–9 年级' if subj == 'math' else '义务教育 8–9 年级',
            'retrieved': toc['retrieved'],
            'id_rule': 'pep-<学科>-<修订版首个使用学年起始年份|legacy>-g<年级><a上册|b下册|空=全一册>-u<单元或章号>|t<主题活动序号>-s<节序号>',
            'volumes': vols,
        }
        p = os.path.join(TB_DIR, 'pep-%s.json' % subj)
        with open(p, 'w') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
            f.write('\n')
        nu = sum(len(x['units']) for x in vols)
        ns = sum(len(u['sections']) for x in vols for u in x['units'])
        print('%s: %d 册, %d 单元/章, %d 节' % (p, len(vols), nu, ns))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['fetch', 'build'])
    ap.add_argument('--cache', default='/tmp/smartedu-cache')
    a = ap.parse_args()
    fetch(a.cache) if a.cmd == 'fetch' else build(a.cache)


if __name__ == '__main__':
    main()

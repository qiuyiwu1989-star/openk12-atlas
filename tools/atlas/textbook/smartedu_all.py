#!/usr/bin/env python3
"""全学科教材课时清单：从国家中小学智慧教育平台取每个学科「主版本」的全部电子教材章节树，
展开成一课一行的清单 atlas/textbooks/lessons.jsonl（教材知识点层），供之后标注「这一课教哪些能力点」。

与 smartedu.py / smartedu2.py 的区别：那两份逐张核对了目录页图片（人教数学、物理，统编语文，浙教科学）；
这里只用平台章节树，没有人工核对，每行 source 写 platform_tree。

用法（只用标准库，取数靠系统 curl）：
    python3 tools/atlas/textbook/smartedu_all.py fetch --cache <缓存目录>
    python3 tools/atlas/textbook/smartedu_all.py build --cache <缓存目录>

主版本怎么选：同一学段同一学科，按 统编 → 人教（高中数学取人教A版，初中科学取浙教版）→ 人音 / 人美 → 其余里册数最多的 顺序取一个出版社。
不取：地理图册、书法练习指导（配套用书）。
"""
import argparse
import collections
import datetime
import hashlib
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
OUT = os.path.join(ROOT, 'atlas', 'textbooks', 'lessons.jsonl')
VERSION_URL = 'https://s-file-2.ykt.cbern.com.cn/zxx/ndrs/resources/tch_material/version/data_version.json'
DETAIL_URL = 'https://s-file-1.ykt.cbern.com.cn/zxx/ndrv2/resources/tch_material/details/%s.json'
TREE_URL = 'https://s-file-1.ykt.cbern.com.cn/zxx/ndrv2/national_lesson/trees/%s.json'
PAGE_URL = ('https://basic.smartedu.cn/tchMaterial/detail?contentType=assets_document&contentId=%s'
            '&catalogType=tchMaterial&subCatalog=dzjc')
STAGES = ('小学', '初中', '高中')
SKIP = ('地理图册', '语文·书法练习指导')
GRADE = {'一年级': 1, '二年级': 2, '三年级': 3, '四年级': 4, '五年级': 5, '六年级': 6,
         '七年级': 7, '八年级': 8, '九年级': 9}
# 平台学科名 → 图谱学科名（图谱里艺术义务段合称「艺术」，高中分音乐、美术、艺术）
SUBJECT = {'艺术·美术': '艺术', '艺术·音乐': '艺术', '艺术·舞蹈/影视/戏剧': '艺术'}


def curl(url, path, tries=3):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return True
    for _ in range(tries):
        r = subprocess.run(['curl', '-s', '-m', '60', '-o', path, '-w', '%{http_code}', url], capture_output=True, text=True)
        if r.stdout == '200':
            return True
    if os.path.exists(path):
        os.remove(path)
    return False


def tags(r):
    return {t['tag_dimension_id']: t['tag_name'] for t in r.get('tag_list', [])}


def pick_publisher(stage, subject, pubs):
    order = ['统编版']
    if stage == '高中' and subject == '数学':
        order += ['人教A版']
    if stage == '初中' and subject == '科学':
        order += ['浙教版']  # 与已核对的 zj-science.json 一致
    order += ['人教版', '人音版（主编：赵季平，杜永寿）', '人音版', '人美版']
    for p in order:
        if p in pubs:
            return p
    for p in pubs:
        if p and p.startswith('人教'):
            return p
    return pubs.most_common(1)[0][0]


def fetch(cache):
    os.makedirs(cache, exist_ok=True)
    vp = os.path.join(cache, 'data_version.json')
    if not curl(VERSION_URL, vp):
        sys.exit('取不到教材清单')
    rows = []
    for i, u in enumerate(json.load(open(vp))['urls'].split(',')):
        p = os.path.join(cache, 'part_%d.json' % i)
        curl(u, p)
        rows += json.load(open(p))
    groups = collections.defaultdict(list)
    for x in rows:
        t = tags(x)
        if t.get('zxxxd') in STAGES and t.get('zxxxk') and t['zxxxk'] not in SKIP:
            groups[(t['zxxxd'], t['zxxxk'])].append(x)
    picked = []
    for (stage, subj), xs in sorted(groups.items()):
        pubs = collections.Counter(tags(x).get('zxxbb') for x in xs)
        pub = pick_publisher(stage, subj, pubs)
        sel = [x for x in xs if tags(x).get('zxxbb') == pub]
        print('%s %s：取 %s %d 册（共 %d 册，%d 个版本）' % (stage, subj, pub, len(sel), len(xs), len(pubs)), file=sys.stderr)
        picked += sel

    def one(x):
        rid = x['id']
        dp = os.path.join(cache, 'det_%s.json' % rid)
        if not curl(DETAIL_URL % rid, dp):
            return {'resource_id': rid, 'error': 'detail'}
        det = json.load(open(dp))
        t = tags(det) or tags(x)
        rec = {'resource_id': rid, 'title': det.get('title'), 'stage': t.get('zxxxd'), 'platformSubject': t.get('zxxxk'),
               'publisher': t.get('zxxbb'), 'grade': t.get('zxxnj'), 'term': t.get('zxxcc'),
               'update_time': det.get('update_time'), 'page': PAGE_URL % rid}
        em = [i for i in det.get('ti_items', []) if i.get('ti_file_flag') == 'ebook_mapping']
        if not em:
            rec['error'] = 'no ebook_mapping'
            return rec
        mp = os.path.join(cache, 'em_%s.json' % rid)
        if not curl(em[0]['ti_storages'][0].replace('-ndr-private.', '-ndr.'), mp):
            rec['error'] = 'mapping'
            return rec
        eid = json.load(open(mp))['ebook_id']
        rec['ebook_id'] = eid
        if not curl(TREE_URL % eid, os.path.join(cache, 'tree_%s.json' % eid)):
            rec['error'] = 'tree'
        return rec

    with ThreadPoolExecutor(8) as pool:
        index = list(pool.map(one, picked))
    bad = [r for r in index if r.get('error')]
    print('共 %d 册，取到章节树 %d 册，失败 %d' % (len(index), len(index) - len(bad), len(bad)), file=sys.stderr)
    json.dump({'retrieved': datetime.date.today().isoformat(), 'volumes': index},
              open(os.path.join(cache, 'index.json'), 'w'), ensure_ascii=False, indent=1)


def leaves(nodes, path=()):
    for n in nodes or []:
        title = (n.get('title') or '').strip()
        kids = n.get('child_nodes') or []
        if kids:
            yield from leaves(kids, path + (title,))
        elif title:
            yield path, title


def build(cache):
    idx = json.load(open(os.path.join(cache, 'index.json')))
    out, stat, seen = [], collections.Counter(), set()
    # 人音版简谱、五线谱两套共用一棵章节树：只留一套（简谱排前）
    vols = sorted((v for v in idx['volumes'] if not v.get('error')), key=lambda v: '五线谱' in (v.get('title') or ''))
    for v in vols:
        if v['ebook_id'] in seen:
            continue
        seen.add(v['ebook_id'])
        tree = json.load(open(os.path.join(cache, 'tree_%s.json' % v['ebook_id'])))
        nodes = tree.get('child_nodes') if isinstance(tree, dict) else tree
        g = GRADE.get(v['grade'])
        for n, (path, title) in enumerate(leaves(nodes), 1):
            # 编号 = 电子书编号的哈希前 10 位 + 第几课（平台同一批上架的书编号前缀相同，不能只截前几位）
            out.append({'id': '%s-%03d' % (hashlib.sha1(v['ebook_id'].encode()).hexdigest()[:10], n), 'ebook_id': v['ebook_id'],
                        'volume': v['title'], 'resource_id': v['resource_id'],
                        'stage': v['stage'], 'subject': SUBJECT.get(v['platformSubject'], v['platformSubject']),
                        'platformSubject': v['platformSubject'], 'publisher': v['publisher'],
                        'grade': g, 'term': v['term'], 'unit': ' / '.join(p for p in path if p), 'title': title,
                        'source': 'platform_tree', 'page': v['page']})
            stat[(v['stage'], out[-1]['subject'])] += 1
    with open(OUT, 'w', encoding='utf-8') as fh:
        for r in out:
            fh.write(json.dumps(r, ensure_ascii=False) + '\n')
    for k in sorted(stat):
        print('%s %s %d 课' % (k[0], k[1], stat[k]), file=sys.stderr)
    print('共 %d 课 → %s' % (len(out), OUT), file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=('fetch', 'build'))
    ap.add_argument('--cache', required=True)
    a = ap.parse_args()
    (fetch if a.cmd == 'fetch' else build)(a.cache)


if __name__ == '__main__':
    main()

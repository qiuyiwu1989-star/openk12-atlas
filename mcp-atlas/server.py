#!/usr/bin/env python3
"""OpenK12 Atlas · 远程 MCP 服务（公开档，只读）

让任何支持 MCP 的大模型客户端通过 https://k12.chaoneng.net/mcp 查询素养图谱。

  传输     Streamable HTTP（POST /mcp，返回 application/json；不开 SSE 流，不建会话）
  依赖     只用 Python 标准库（3.9+）
  数据     启动时从 atlas 目录读 manifest.json、capabilities/*.jsonl、relations.jsonl，全部放内存
  只读     没有任何写接口；不记请求日志，不看也不存客户端 IP，不存任何学生数据

用法：python3 server.py [--atlas 目录] [--host 127.0.0.1] [--port 18700]
"""
import argparse
import collections
import json
import math
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PROTOCOLS = ['2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05']
STATUS = 'AI 共创版，尚未教研审定'
LIMIT = 64 * 1024          # 单次返回上限（整个 HTTP 响应体）
MAX_BODY = 64 * 1024       # 请求体上限
API = 'https://k12.chaoneng.net/api/v1/capabilities/%s.json'
READY = {'AI 共创版·已交叉审定', 'AI 共创版·已按审定修订'}
LABEL = {'hard': '必须先会', 'soft': '最好先会'}
HERE = os.path.dirname(os.path.abspath(__file__))


class ToolError(Exception):
    pass


# ───────────────────────────── 数据 ─────────────────────────────

class Atlas:
    def __init__(self, root):
        with open(os.path.join(root, 'manifest.json'), encoding='utf-8') as fh:
            man = json.load(fh)
        self.version = man['version']
        self.manifest = man
        self.caps, self.slug_of, self.name_of = {}, {}, {}
        for slug, rel in man['files']['capabilities'].items():
            for c in _rows(os.path.join(root, rel)):
                self.caps[c['id']] = c
                self.slug_of[c['subject']] = slug
                self.name_of[slug] = c['subject']
        self.pre, self.nxt = collections.defaultdict(list), collections.defaultdict(list)
        n = 0
        for r in _rows(os.path.join(root, man['files']['relations'])):
            if r['from'] in self.caps and r['to'] in self.caps:
                self.pre[r['to']].append(r)
                self.nxt[r['from']].append(r)
                n += 1
        self.n_rel = n
        # 教学材料以 UTF-8 保存，仅在按编号读取时解码，适应现有 256 MiB 服务上限。
        self.materials = {}
        for key, path, fields in (
            ('diagnostics', 'companion/diagnostics.jsonl', ('items', 'status')),
            ('diagnostics2', 'companion/diagnostics-2.jsonl', ('items', 'status')),
            ('samples', 'samples/anchors.jsonl', ('task', 'answers', 'status')),
        ):
            self.materials[key] = {
                row['id']: json.dumps({f: row[f] for f in fields}, ensure_ascii=False,
                                      separators=(',', ':')).encode('utf-8')
                for row in _approved(root, path) if row['id'] in self.caps
            }
        self.terms = {r['id']: tuple(t.lower() for t in r['terms'])
                      for r in _approved(root, 'i18n/search-terms.jsonl')}
        mappings = {r['lesson']: r['caps'] for r in _approved(root, 'mappings/lesson-capabilities.jsonl')}
        self.lessons = []
        catalog = os.path.join(root, 'textbooks', 'lessons.jsonl')
        for row in _rows(catalog) if os.path.isfile(catalog) else ():
            if row['id'] not in mappings:
                continue
            lesson = {k: row[k] for k in ('id', 'ebook_id', 'title', 'unit', 'volume', 'subject',
                                          'publisher', 'grade')}
            lesson['caps'] = [{'id': c['id'], 'fit': c['fit'], 'statement': self.caps[c['id']]['statement']}
                              for c in mappings[row['id']] if c['id'] in self.caps]
            self.lessons.append(lesson)
        # 检索用的小写文本
        self.hay = {}
        for c in self.caps.values():
            s = c.get('standard') or {}
            a = c.get('assess') or {}
            self.hay[c['id']] = (
                c['statement'].lower(),
                (s.get('text') or '').lower(),
                ' '.join((c.get('domain') or []) + (s.get('literacy') or []) + [c.get('kind') or '']).lower(),
                ' '.join(a.get('evidence') or []).lower(),
            )
        # 二字片段的稀有度：没有整词命中时，用它给「浮力大小」这类说法做模糊匹配，常见片段（大小、能够）权重低
        df = collections.Counter()
        for hs, ht, _, _ in self.hay.values():
            t = hs + ' ' + ht
            df.update({t[i:i + 2] for i in range(len(t) - 1)})
        n = len(self.hay) or 1
        self.idf = collections.defaultdict(lambda: math.log(n), {b: math.log(n / (1 + k)) + 0.1 for b, k in df.items()})
        self.order = sorted(self.caps.values(), key=lambda c: (c['subject'], c['grades']['from'] or 0, c['id']))

    # —— 参数解析 ——
    def cap(self, cid):
        cid = str(cid or '').strip()
        if not cid:
            raise ToolError('缺少 id。编号形如 ca_26TqD3kA，可先用 search_capabilities 查。')
        c = self.caps.get(cid)
        if not c:
            raise ToolError('没有编号为 %s 的能力点。编号形如 ca_26TqD3kA，可先用 search_capabilities 查。' % cid)
        return c

    def subject(self, s, required=False):
        s = str(s or '').strip()
        if not s:
            if required:
                raise ToolError('缺少 subject。可用 list_subjects 查看全部学科。')
            return None
        if s in self.slug_of:
            return s
        if s.lower() in self.name_of:
            return self.name_of[s.lower()]
        alias = {'生物': '生物学', '政治': '思想政治', '道法': '道德与法治', '体育': '体育与健康',
                 '信息': None, '技术': None}
        if s in alias and alias[s]:
            return alias[s]
        hits = [n for n in self.slug_of if s in n]
        if len(hits) == 1:
            return hits[0]
        if hits:
            raise ToolError('学科「%s」不唯一，可能是：%s' % (s, '、'.join(sorted(hits))))
        raise ToolError('没有学科「%s」。可用学科：%s' % (s, '、'.join(self.slug_of)))

    @staticmethod
    def grade(g):
        if g is None or g == '':
            return None
        try:
            g = int(str(g).strip())
        except ValueError:
            raise ToolError('grade 要填 1–12 的数字（高一=10，高二=11，高三=12）。')
        if not 1 <= g <= 12:
            raise ToolError('grade 要在 1–12 之间（高一=10，高二=11，高三=12）。')
        return g

    @staticmethod
    def number(v, name, default, lo, hi):
        if v is None or v == '':
            return default
        try:
            v = int(v)
        except (TypeError, ValueError):
            raise ToolError('%s 要填整数。' % name)
        return max(lo, min(hi, v))

    # —— 形状 ——
    @staticmethod
    def brief(c):
        return {'id': c['id'], 'statement': c['statement'], 'subject': c['subject'],
                'grades': c['grades'], 'kind': c.get('kind')}

    def link(self, r, other):
        d = self.brief(self.caps[other])
        d.update({'strength': r['strength'], 'strengthLabel': LABEL.get(r['strength'], r['strength']),
                  'relationKind': r.get('kind'), 'reason': r.get('reason'), 'signal': r.get('signal'),
                  'crossSubject': r.get('crossSubject', False)})
        return d

    @staticmethod
    def in_grade(c, g):
        f, t = c['grades']['from'] or 0, c['grades']['to'] or c['grades']['from'] or 0
        return f <= g <= t

    # ───────────────────────── 只读工具 ─────────────────────────

    def list_subjects(self, _a):
        out = []
        for name, slug in self.slug_of.items():
            cs = [c for c in self.caps.values() if c['subject'] == name]
            live = [c for c in cs if not c['status']['deprecated']]
            gs = [c['grades']['from'] for c in live if c['grades']['from']] + \
                 [c['grades']['to'] for c in live if c['grades']['to']]
            out.append({'name': name, 'slug': slug, 'live': len(live), 'deprecated': len(cs) - len(live),
                        'grades': {'from': min(gs) if gs else None, 'to': max(gs) if gs else None}})
        m = self.manifest
        return {'name': m.get('name'), 'capabilities': m.get('capabilities'), 'relations': m.get('relations'),
                'subjects': out, 'hint': 'subject 参数既可填中文学科名，也可填 slug。年级 1–12（高一=10）。'}, []

    def get_capability(self, a):
        c = self.cap(a.get('id'))
        d = {'capability': c}
        d['prerequisites'] = [self.link(r, r['from']) for r in self.pre[c['id']]]
        d['next'] = [self.link(r, r['to']) for r in self.nxt[c['id']]]
        d['url'] = API % c['id']
        if c['status']['deprecated']:
            rb = c['status'].get('replacedBy')
            d['deprecatedNote'] = '该能力点已弃用' + ('，替代编号 %s' % rb if rb else '，暂无替代编号') + '。编号永不复用。'
        d['legend'] = 'capability 是档案本身；prerequisites 是学这一条之前要先会的（直接前置），next 是学会后可以接着学的（直接后继）；' \
                      'strength=hard 必须先会，soft 最好先会。'
        return d, ['next', 'prerequisites']

    def search_capabilities(self, a):
        q = str(a.get('query') or '').strip().lower()
        if not q:
            raise ToolError('缺少 query。')
        subj = self.subject(a.get('subject'))
        g = self.grade(a.get('grade'))
        limit = self.number(a.get('limit'), 'limit', 10, 1, 20)
        terms = [t for t in re.split(r'[\s,，、;；。]+', q) if t][:8]
        grams = {t: {t[i:i + 2] for i in range(len(t) - 1)} for t in terms if len(t) >= 3}
        hits = []
        for c in self.caps.values():
            if c['status']['deprecated'] or (subj and c['subject'] != subj) or (g and not self.in_grade(c, g)):
                continue
            hs, ht, ho, he = self.hay[c['id']]
            aliases = self.terms.get(c['id'], ())
            matched, score, fuzzy = 0, 0.0, False
            for t in terms:
                if t == c['id'].lower():
                    matched, score = matched + 1, score + 100
                elif t in aliases:
                    matched, score = matched + 1, score + 12
                elif t in hs:
                    matched, score = matched + 1, score + 10
                elif any(t in alias for alias in aliases):
                    matched, score = matched + 1, score + 7
                elif t in ht:
                    matched, score = matched + 1, score + 4
                elif t in ho:
                    matched, score = matched + 1, score + 3
                elif t in he:
                    matched, score = matched + 1, score + 2
                elif t in grams and grams[t]:
                    got = [b for b in grams[t] if b in hs or b in ht]
                    w = sum(self.idf[b] for b in grams[t])
                    r = sum(self.idf[b] for b in got) / w if w else 0
                    if r >= 0.5 or len(got) * 2 >= len(grams[t]):
                        rs = sum(self.idf[b] for b in got if b in hs) / w
                        matched, score, fuzzy = matched + 1, score + 6 * rs + 2 * r, True
            if matched:
                hits.append((-matched, -score, len(c['statement']), c['id'], fuzzy))
        hits.sort()
        items, fuzzy = [], False
        for h in hits[:limit]:
            fuzzy = fuzzy or h[4]
            c = self.caps[h[3]]
            d = self.brief(c)
            d['domain'] = c.get('domain') or []
            s = c.get('standard') or {}
            d['source'] = {'doc': s.get('doc'), 'page': s.get('page')}
            items.append(d)
        return {'query': a.get('query'), 'subject': subj, 'grade': g, 'total': len(hits), 'items': items,
                'matchMode': 'fuzzy' if fuzzy else 'exact',
                'hint': ('有的关键词没有整词命中，部分结果按字面片段模糊匹配，可换更短的词或用空格分开再查。' if fuzzy or not items else '') +
                        '只检索在用的能力点；拿到编号后用 get_capability 看档案，get_standard_source 看课标原文。'}, ['items']

    def list_capabilities(self, a):
        subj = self.subject(a.get('subject'), required=True)
        g = self.grade(a.get('grade'))
        limit = self.number(a.get('limit'), 'limit', 50, 1, 100)
        offset = self.number(a.get('offset'), 'offset', 0, 0, 10 ** 6)
        rows = [c for c in self.order if c['subject'] == subj and not c['status']['deprecated']
                and (not g or self.in_grade(c, g))]
        page = rows[offset:offset + limit]
        items = []
        for c in page:
            d = self.brief(c)
            d['domain'] = c.get('domain') or []
            items.append(d)
        nxt = offset + len(items)
        return {'subject': subj, 'slug': self.slug_of[subj], 'grade': g, 'total': len(rows), 'offset': offset,
                'items': items, 'nextOffset': nxt if nxt < len(rows) else None}, ['items']

    def get_prerequisites(self, a):
        c = self.cap(a.get('id'))
        depth = self.number(a.get('depth'), 'depth', 2, 1, 3)
        best = {}          # id -> (level, hard_path, edge, child)
        frontier = [(c['id'], True)]
        seen = {c['id']}
        for level in range(1, depth + 1):
            nxt = []
            for child, hard_path in frontier:
                for r in self.pre[child]:
                    p = r['from']
                    hp = hard_path and r['strength'] == 'hard'
                    if p in best:
                        lv, oh = best[p][0], best[p][1]
                        if lv == level and hp and not oh:
                            best[p] = (level, True, r, child)
                        continue
                    if p in seen:
                        continue
                    best[p] = (level, hp, r, child)
                    nxt.append(p)
            seen.update(nxt)
            frontier = [(p, best[p][1]) for p in nxt]
            if not frontier:
                break
        must, better = [], []
        for p, (lv, hp, r, child) in sorted(best.items(), key=lambda kv: (kv[1][0], not kv[1][1], kv[0])):
            d = self.link(r, p)
            d['level'] = lv
            d['requiredFor'] = child
            d.pop('signal', None)
            (must if hp else better).append(d)
        return {'target': self.brief(c), 'depth': depth,
                'mustKnowFirst': must, 'betterKnowFirst': better,
                'counts': {'mustKnowFirst': len(must), 'betterKnowFirst': len(better)},
                'legend': 'mustKnowFirst＝必须先会（从目标往回每一步都是 hard 关系）；'
                          'betterKnowFirst＝最好先会（路径上有 soft 关系）。level 是往回第几层，'
                          'requiredFor 是它直接支撑的那一条。'}, ['betterKnowFirst', 'mustKnowFirst']

    def get_diagnostics(self, a):
        cid = self.cap(a.get('id'))['id']
        return {'id': cid, **{key: json.loads(self.materials[key].get(cid, b'null'))
                              for key in ('diagnostics', 'diagnostics2')}}, []

    def get_samples(self, a):
        cid = self.cap(a.get('id'))['id']
        return {'id': cid, 'samples': json.loads(self.materials['samples'].get(cid, b'null'))}, []

    def find_by_lesson(self, a):
        query = str(a.get('query') or '').strip().casefold()
        if not query:
            raise ToolError('请提供课时编号或课名关键词 query。')
        subject, grade = self.subject(a.get('subject')), self.grade(a.get('grade'))
        volume = str(a.get('volume') or '').strip().casefold()
        offset = self.number(a.get('offset'), 'offset', 0, 0, 10 ** 6)
        limit = self.number(a.get('limit'), 'limit', 5, 1, 10)
        hits = []
        for lesson in self.lessons:
            if (subject and subject != lesson['subject']) or (grade and grade != lesson['grade']):
                continue
            if volume and volume != lesson['ebook_id'] and volume not in lesson['volume'].casefold():
                continue
            if query == lesson['id'] or query in lesson['title'].casefold():
                hits.append(lesson)
        page = hits[offset:offset + limit]
        return {'total': len(hits), 'items': page, 'offset': offset,
                'nextOffset': offset + len(page) if offset + len(page) < len(hits) else None}, ['items']

    def get_standard_source(self, a):
        c = self.cap(a.get('id'))
        s = dict(c.get('standard') or {})
        d = {'id': c['id'], 'statement': c['statement'], 'subject': c['subject'], 'grades': c['grades'],
             'standard': s, 'url': API % c['id']}
        notes = []
        if not s.get('page'):
            notes.append('页码待补')
        if not s.get('text'):
            notes.append('原文待补')
        d['hint'] = ('；'.join(notes) + '。' if notes else '') + \
            'standard.text 是从课标文件逐字摘出的原文（PDF 抽取，个别字符可能有误），引用时请注明文件名和页码。'
        return d, []


def _rows(path):
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            if line.strip():
                yield json.loads(line)


def _approved(root, relative):
    path = os.path.join(root, relative)
    if os.path.isfile(path):
        yield from (row for row in _rows(path) if row.get('status') in READY)


# ───────────────────────────── 工具清单 ─────────────────────────────

_ID = {'type': 'string', 'description': '能力点编号，形如 ca_26TqD3kA'}
_SUBJ = {'type': 'string', 'description': '学科，中文名或 slug，例如 数学 / math；全部学科见 list_subjects'}
_GRADE = {'type': 'integer', 'minimum': 1, 'maximum': 12, 'description': '年级 1–12（高一=10，高二=11，高三=12）'}
RO = {'readOnlyHint': True, 'destructiveHint': False, 'idempotentHint': True, 'openWorldHint': False}

TOOLS = [
    {'name': 'list_subjects', 'title': '学科列表',
     'description': '列出图谱覆盖的全部学科：中文名、slug、在用能力点数量、年级范围。不确定学科怎么写时先调它。',
     'inputSchema': {'type': 'object', 'properties': {}}},
    {'name': 'search_capabilities', 'title': '关键词检索能力点',
     'description': '用关键词或已审定的日常说法检索能力点（义务教育和高中课标拆出的「学到什么程度算会」）。'
                    '可按学科、年级过滤。多个关键词用空格分开。返回编号、说法、学科、年级和课标出处，最多 20 条。',
     'inputSchema': {'type': 'object', 'required': ['query'], 'properties': {
         'query': {'type': 'string', 'description': '关键词，例如 分数加减、浮力、评价人物'},
         'subject': _SUBJ, 'grade': _GRADE,
         'limit': {'type': 'integer', 'minimum': 1, 'maximum': 20, 'default': 10, 'description': '返回条数，最多 20'}}}},
    {'name': 'list_capabilities', 'title': '按学科列出能力点',
     'description': '列出某学科（可再限定某年级）的在用能力点，按起始年级排序。一次最多 100 条，用 offset 翻页。',
     'inputSchema': {'type': 'object', 'required': ['subject'], 'properties': {
         'subject': _SUBJ, 'grade': _GRADE,
         'limit': {'type': 'integer', 'minimum': 1, 'maximum': 100, 'default': 50, 'description': '返回条数，最多 100'},
         'offset': {'type': 'integer', 'minimum': 0, 'default': 0, 'description': '从第几条开始，用于翻页'}}}},
    {'name': 'get_capability', 'title': '能力点档案',
     'description': '取一个能力点的完整档案：说法、学科、年级、类型、课标出处、学会了的表现证据、常见误区，'
                    '以及直接前置（学之前要先会的）和直接后继（学会后可以接着学的）。',
     'inputSchema': {'type': 'object', 'required': ['id'], 'properties': {'id': _ID}}},
    {'name': 'get_prerequisites', 'title': '往回追溯前置',
     'description': '从一个能力点往回追溯前置知识，最多 3 层，分成「必须先会」（每一步都是硬依赖）'
                    '和「最好先会」（路径上有软依赖）两组，并给出每条依赖的理由。适合查孩子卡在哪里、补什么。',
     'inputSchema': {'type': 'object', 'required': ['id'], 'properties': {
         'id': _ID,
         'depth': {'type': 'integer', 'minimum': 1, 'maximum': 3, 'default': 2, 'description': '往回追几层，1–3，默认 2'}}}},
    {'name': 'get_diagnostics', 'title': '课堂诊断题',
     'description': '按能力点编号取两套已审定的诊断题、答案、错项卡点或观察要点。缺少的题套返回 null。',
     'inputSchema': {'type': 'object', 'required': ['id'], 'properties': {'id': _ID}}},
    {'name': 'get_samples', 'title': '三级样例作答',
     'description': '按能力点编号取已审定的任务、三级样例作答与理由。没有样例时返回 null。',
     'inputSchema': {'type': 'object', 'required': ['id'], 'properties': {'id': _ID}}},
    {'name': 'find_by_lesson', 'title': '按教材课时找能力点',
     'description': '按课名关键词或完整课时编号查教材，返回审定过的核心（main）和部分涉及（part）能力点。',
     'inputSchema': {'type': 'object', 'required': ['query'], 'properties': {
         'query': {'type': 'string', 'description': '课时编号或课名关键词'},
         'volume': {'type': 'string', 'description': '可选，教材册编号或书名关键词'},
         'subject': _SUBJ, 'grade': _GRADE,
         'limit': {'type': 'integer', 'minimum': 1, 'maximum': 10, 'default': 5},
         'offset': {'type': 'integer', 'minimum': 0, 'default': 0}}}},
    {'name': 'get_standard_source', 'title': '课标出处',
     'description': '取一个能力点的课标出处：课程标准文件名、页码、学段或课程、逐字原文和对应的核心素养。引用课标时用它。',
     'inputSchema': {'type': 'object', 'required': ['id'], 'properties': {'id': _ID}}},
]
for _t in TOOLS:
    _t['annotations'] = dict(RO, title=_t['title'])

INSTRUCTIONS = (
    '中国 K12 素养图谱（OpenK12 Atlas）：把义务教育和普通高中课程标准逐字拆成能力点，写清楚学到什么程度算会、'
    '学之前要先会什么。用法：先 search_capabilities 或 list_capabilities 找到编号，再 get_capability 看档案、'
    'get_prerequisites 往回找前置、get_standard_source 取课标原文。也可按课名 find_by_lesson，'
    '再用 get_diagnostics 或 get_samples 取诊断题和样例。引用课标时请写明文件名和页码。'
    '当前为 AI 共创版，尚未经过教研审定，请勿作为唯一依据。图谱不含任何学生数据。'
)


# ───────────────────────────── JSON-RPC ─────────────────────────────

class Server:
    def __init__(self, atlas):
        self.atlas = atlas
        self.handlers = {t['name']: getattr(atlas, t['name']) for t in TOOLS}

    def envelope(self, data):
        out = {'version': self.atlas.version, 'status': STATUS}
        for k, v in data.items():
            if k not in out:            # 版本和「AI 共创版」两项不许被覆盖
                out[k] = v
        return out

    @staticmethod
    def wire_size(text):
        return len(json.dumps(text, ensure_ascii=False).encode('utf-8')) + 300

    def fit(self, out, keys):
        text = json.dumps(out, ensure_ascii=False)
        if self.wire_size(text) <= LIMIT:
            return text
        out['truncated'] = True
        out['truncatedNote'] = '结果超过 64KB，已截掉列表末尾部分；请缩小范围或翻页。'
        while True:
            lists = [k for k in keys if isinstance(out.get(k), list) and out[k]]
            if not lists:
                break
            k = max(lists, key=lambda k: len(out[k]))
            n = len(out[k])
            del out[k][max(0, n - max(1, n // 8)):]
            text = json.dumps(out, ensure_ascii=False)
            if self.wire_size(text) <= LIMIT:
                return text
        return json.dumps(self.envelope({'error': '结果过大，无法在 64KB 内返回。'}), ensure_ascii=False)

    def call_tool(self, params):
        name = params.get('name')
        if name not in self.handlers:
            raise RpcError(-32602, '没有这个工具：%s' % name)
        args = params.get('arguments') or {}
        if not isinstance(args, dict):
            raise RpcError(-32602, 'arguments 必须是对象')
        try:
            data, keys = self.handlers[name](args)
            return {'content': [{'type': 'text', 'text': self.fit(self.envelope(data), keys)}], 'isError': False}
        except ToolError as e:
            text = json.dumps(self.envelope({'error': str(e)}), ensure_ascii=False)
            return {'content': [{'type': 'text', 'text': text}], 'isError': True}

    def handle(self, msg):
        """处理一条消息；通知和响应返回 None。"""
        if not isinstance(msg, dict) or msg.get('jsonrpc') != '2.0':
            return _err(None, -32600, 'Invalid Request')
        if 'method' not in msg:
            return None                      # 客户端发来的响应（我们不发请求），忽略
        mid, method, params = msg.get('id'), msg['method'], msg.get('params') or {}
        if 'id' not in msg:
            return None                      # 通知：notifications/initialized 等
        try:
            if not isinstance(params, dict):
                raise RpcError(-32602, 'params 必须是对象')
            if method == 'initialize':
                want = params.get('protocolVersion')
                res = {'protocolVersion': want if want in PROTOCOLS else PROTOCOLS[0],
                       'capabilities': {'tools': {'listChanged': False}},
                       'serverInfo': {'name': 'openk12-atlas', 'title': '中国 K12 素养图谱 · OpenK12 Atlas',
                                      'version': self.atlas.version},
                       'instructions': INSTRUCTIONS}
            elif method == 'ping':
                res = {}
            elif method == 'tools/list':
                res = {'tools': TOOLS}
            elif method == 'tools/call':
                res = self.call_tool(params)
            elif method == 'resources/list':
                res = {'resources': []}
            elif method == 'resources/templates/list':
                res = {'resourceTemplates': []}
            elif method == 'prompts/list':
                res = {'prompts': []}
            elif method == 'logging/setLevel':
                res = {}
            else:
                raise RpcError(-32601, 'Method not found: %s' % method)
            return {'jsonrpc': '2.0', 'id': mid, 'result': res}
        except RpcError as e:
            return _err(mid, e.code, e.message)
        except Exception as e:  # 不把内部细节暴露出去
            sys.stderr.write('internal error in %s: %r\n' % (method, e))
            return _err(mid, -32603, 'Internal error')


class RpcError(Exception):
    def __init__(self, code, message):
        Exception.__init__(self, message)
        self.code, self.message = code, message


def _err(mid, code, message):
    return {'jsonrpc': '2.0', 'id': mid, 'error': {'code': code, 'message': message}}


# ───────────────────────────── HTTP ─────────────────────────────

GET_NOTE = {'message': '这是中国 K12 素养图谱的 MCP 接口（Streamable HTTP，只接受 POST JSON-RPC）。'
                       '请在支持 MCP 的客户端里添加远程服务器地址 https://k12.chaoneng.net/mcp 。',
            'docs': 'https://k12.chaoneng.net/api/#mcp'}


def make_handler(server):
    class H(BaseHTTPRequestHandler):
        server_version = 'openk12-atlas-mcp'
        sys_version = ''
        timeout = 30

        def log_message(self, *a):   # 不记请求日志，不记 IP
            pass

        def _send(self, code, body=None, extra=None):
            data = b'' if body is None else json.dumps(body, ensure_ascii=False).encode('utf-8')
            self.send_response(code)
            self.send_header('Access-Control-Allow-Origin', '*')
            self.send_header('Access-Control-Expose-Headers', 'Mcp-Session-Id, Mcp-Protocol-Version')
            self.send_header('Cache-Control', 'no-store')
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            if body is not None:
                self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            if data and self.command != 'HEAD':
                self.wfile.write(data)

        def _path(self):
            return self.path.split('?', 1)[0].rstrip('/') or '/'

        def do_OPTIONS(self):
            self._send(204, None, {'Access-Control-Allow-Methods': 'POST, GET, OPTIONS',
                                   'Access-Control-Allow-Headers': 'Content-Type, Accept, Authorization, '
                                   'Mcp-Session-Id, Mcp-Protocol-Version, Last-Event-ID',
                                   'Access-Control-Max-Age': '86400'})

        def do_GET(self):
            p = self._path()
            if p == '/healthz':
                return self._send(200, {'ok': True, 'version': server.atlas.version,
                                        'capabilities': len(server.atlas.caps), 'relations': server.atlas.n_rel})
            if p == '/mcp':
                if 'text/html' in self.headers.get('Accept', ''):
                    return self._send(303, extra={'Location': '/api/#mcp'})
                return self._send(405, GET_NOTE, {'Allow': 'POST, OPTIONS'})
            self._send(404, {'error': 'not found'})

        do_HEAD = do_GET

        def do_DELETE(self):
            self._send(405, {'error': '本服务不建会话，无需 DELETE。'}, {'Allow': 'POST, OPTIONS'})

        def do_POST(self):
            if self._path() != '/mcp':
                return self._send(404, {'error': 'not found'})
            pv = self.headers.get('Mcp-Protocol-Version')
            if pv and pv not in PROTOCOLS:
                return self._send(400, _err(None, -32600, '不支持的 MCP-Protocol-Version：%s' % pv))
            try:
                n = int(self.headers.get('Content-Length') or 0)
            except ValueError:
                n = -1
            if n < 0 or n > MAX_BODY:
                return self._send(413, _err(None, -32600, '请求体过大（上限 64KB）'))
            raw = self.rfile.read(n) if n else b''
            try:
                msg = json.loads(raw.decode('utf-8'))
            except (ValueError, UnicodeDecodeError):
                return self._send(400, _err(None, -32700, 'Parse error'))
            if isinstance(msg, list):
                if not msg or len(msg) > 20:
                    return self._send(400, _err(None, -32600, 'Invalid Request'))
                out = [r for r in (server.handle(m) for m in msg) if r is not None]
            else:
                out = server.handle(msg)
            if not out:
                return self._send(202)
            body = json.dumps(out, ensure_ascii=False).encode('utf-8')
            if len(body) > LIMIT:
                out = _err(msg.get('id') if isinstance(msg, dict) else None, -32603, '返回超过 64KB 上限')
            self._send(200, out)

    return H


def main():
    ap = argparse.ArgumentParser(description='OpenK12 Atlas 远程 MCP 服务')
    ap.add_argument('--atlas', default=os.environ.get('ATLAS_DIR') or os.path.join(HERE, '..', 'atlas'))
    ap.add_argument('--host', default=os.environ.get('HOST', '127.0.0.1'))
    ap.add_argument('--port', type=int, default=int(os.environ.get('PORT', '18700')))
    a = ap.parse_args()
    atlas = Atlas(os.path.abspath(a.atlas))
    httpd = ThreadingHTTPServer((a.host, a.port), make_handler(Server(atlas)))
    httpd.daemon_threads = True
    sys.stderr.write('openk12-atlas mcp %s · %d 能力点 · %d 关系 · http://%s:%d/mcp\n'
                     % (atlas.version, len(atlas.caps), atlas.n_rel, a.host, a.port))
    sys.stderr.flush()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()

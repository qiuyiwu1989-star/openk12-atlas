"""补抽规格的公共写法（gapfill3：初中化学、生物学、地理，2026-11-27）。

每个学科的规格文件逐条列出课标「内容要求」「学业要求」（以及跨学科实践）的条目：
  C(...)  漏抽 → 新增一个能力点（说法、证据、提问都在这里写定）
  H(...)  已有能力点覆盖 → 只记比对结果（covers 写现有编号 ca_xxx，或「学科|新能力点说法」）
两类合起来就是「课标条目 → 能力点」比对表。
"""
import json
import os


class Spec:
    def __init__(self, subject, domains, literacy, kinds, grades):
        self.subject = subject
        self.D, self.L, self.K = domains, literacy, kinds
        self.grades = grades
        self.rows = []

    def C(self, item, section, page, text, statement, kind, dom, lit, ev1, ev2, prompt, grades=None):
        self.rows.append({'type': 'new', 'item': item, 'section': section, 'page': page, 'text': text,
                          'statement': statement, 'kind': self.K[kind], 'domain': [self.D[dom]],
                          'literacy': [self.L[x] for x in lit], 'grades': list(grades or self.grades),
                          'evidence': [ev1, ev2], 'prompt': prompt})

    def H(self, item, section, page, text, covers, note=''):
        self.rows.append({'type': 'have', 'item': item, 'section': section, 'page': page, 'text': text,
                          'covers': covers, 'note': note})

    def dump(self, out):
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        with open(out, 'w', encoding='utf-8') as fh:
            for r in self.rows:
                fh.write(json.dumps(r, ensure_ascii=False) + '\n')
        print('%s：新增 %d，已有覆盖 %d' % (self.subject, sum(r['type'] == 'new' for r in self.rows),
                                       sum(r['type'] == 'have' for r in self.rows)))

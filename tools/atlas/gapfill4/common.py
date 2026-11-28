"""补抽规格的公共写法（gapfill4：义务教育语文、科学，2026-11-27）。

照 gapfill3/common.py：
  C(...)  漏抽 → 新增一个能力点（说法、证据、提问都在这里写定）
  H(...)  已有能力点覆盖 → 只记比对结果（covers 写现有编号 ca_xxx，或「学科|新能力点说法」）
两类合起来就是「课标条目 → 能力点」比对表。
语文、科学跨四个学段，所以多一个「当前学段」：S.stage('一') 之后的条目都记在第一学段（1～2 年级）。
"""
import json
import os

STAGES = {'一': ('第一学段', 1, 2), '二': ('第二学段', 3, 4), '三': ('第三学段', 5, 6), '四': ('第四学段', 7, 9)}


class Spec:
    def __init__(self, subject, domains, literacy, kinds):
        self.subject = subject
        self.D, self.L, self.K = domains, literacy, kinds
        self.rows = []
        self.cur = None
        self.dom = None

    def stage(self, s):
        self.cur = s

    def group(self, d):
        """当前学习任务群 / 学习内容（domain 的默认值）"""
        self.dom = d

    def C(self, item, section, page, text, statement, kind, lit, ev1, ev2, prompt, dom=None, grades=None):
        name, g0, g1 = STAGES[self.cur]
        self.rows.append({'type': 'new', 'item': item, 'section': section, 'page': page, 'text': text,
                          'stage': name, 'statement': statement, 'kind': self.K[kind],
                          'domain': [self.D[dom or self.dom]],
                          'literacy': [self.L[x] for x in lit], 'grades': list(grades or (g0, g1)),
                          'evidence': [ev1, ev2], 'prompt': prompt})

    def H(self, item, section, page, text, covers, note=''):
        self.rows.append({'type': 'have', 'item': item, 'section': section, 'page': page, 'text': text,
                          'stage': STAGES[self.cur][0], 'covers': covers, 'note': note})

    def dump(self, out):
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        with open(out, 'w', encoding='utf-8') as fh:
            for r in self.rows:
                fh.write(json.dumps(r, ensure_ascii=False) + '\n')
        print('%s：新增 %d，已有覆盖 %d' % (self.subject, sum(r['type'] == 'new' for r in self.rows),
                                       sum(r['type'] == 'have' for r in self.rows)))

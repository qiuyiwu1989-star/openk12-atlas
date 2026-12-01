"""覆盖仅由公开数据难以检出的待审过滤、同编号追加和老数据包兼容情况。"""
import json
import tempfile
import unittest
from pathlib import Path

from server import Atlas


class MaterialsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cap = {'id': 'ca_test', 'statement': '用长度单位进行测量', 'subject': '数学',
                    'grades': {'from': 2, 'to': 2}, 'status': {'deprecated': False}, 'standard': {}}
        manifest = {'version': 'test', 'files': {'capabilities': {'math': 'math.jsonl'}, 'relations': 'edges.jsonl'}}
        (self.root / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
        self.write('math.jsonl', [self.cap])
        self.write('edges.jsonl', [])

    def write(self, name, rows):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows), encoding='utf-8')

    def test_core_only_package(self):
        atlas = Atlas(self.root)
        args = {'id': self.cap['id']}
        self.assertIsNone(atlas.get_diagnostics(args)[0]['diagnostics'])
        self.assertIsNone(atlas.get_samples(args)[0]['samples'])
        self.assertEqual(atlas.find_by_lesson({'query': '测量'})[0]['total'], 0)

    def test_drafts_never_replace_approved_material(self):
        approved = {'id': self.cap['id'], 'status': 'AI 共创版·已按审定修订'}
        draft = dict(approved, status='Codex 草稿·待审')
        self.write('companion/diagnostics.jsonl', [dict(approved, items=['甲']), dict(draft, items=['乙'])])
        self.write('companion/diagnostics-2.jsonl', [dict(draft, items=['丙'])])
        self.write('samples/anchors.jsonl', [dict(draft, task='草稿', answers=[])])
        self.write('i18n/search-terms.jsonl', [dict(approved, terms=['用尺子']), dict(draft, terms=['秘密草稿'])])
        self.write('mappings/lesson-capabilities.jsonl', [
            {'lesson':'L1', 'status':approved['status'], 'caps':[{'id':'ca_test','fit':'part'}]},
            {'lesson':'L2', 'status':draft['status'], 'caps':[{'id':'ca_test','fit':'main'}]}])
        base = {'grade':2, 'ebook_id':'b', 'subject':'数学', 'unit':'单元', 'volume':'上册', 'publisher':'示例'}
        self.write('textbooks/lessons.jsonl', [dict(base, id='L1', title='用尺子测量'),
                                               dict(base, id='L2', title='草稿课时')])
        atlas = Atlas(self.root)
        args = {'id': self.cap['id']}
        result = atlas.get_diagnostics(args)[0]
        self.assertEqual(result['diagnostics']['items'], ['甲'])
        self.assertIsNone(result['diagnostics2'])
        self.assertIsNone(atlas.get_samples(args)[0]['samples'])
        self.assertEqual(atlas.search_capabilities({'query':'用尺子'})[0]['total'], 1)
        self.assertEqual(atlas.search_capabilities({'query':'秘密草稿'})[0]['total'], 0)
        self.assertEqual(atlas.find_by_lesson({'query':'用尺子'})[0]['items'][0]['caps'][0]['fit'], 'part')
        self.assertEqual(atlas.find_by_lesson({'query':'草稿课时'})[0]['items'], [])


if __name__ == '__main__':
    unittest.main()

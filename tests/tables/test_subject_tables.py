"""Run from repository root: python3 -m unittest discover -s tests/tables."""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/atlas'))
from subject_tables import build_subject_tables
from check_subject_tables import check


class SubjectTablesTest(unittest.TestCase):
    def test_draft_material_stays_private_and_files_include_retired_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for folder in ('subjects', 'capabilities'):
                (root / folder).mkdir()
            ready = {'AI 共创版·已交叉审定', 'AI 共创版·已按审定修订'}
            cap = dict(id='first', version='test', statement='=1+2', subject='数学',
                       grades={'from': 3, 'to': 4}, status={'deprecated': False}, lessons=[],
                       assess={'levelsStatus': '待审', 'levels': [{'text': '草稿量规'}], 'pitfalls': ['草稿卡点']},
                       samples={'status': '待审'}, diagnostics={'status': '待审'}, diagnostics2=None)
            (root / 'capabilities/first.json').write_text(json.dumps(cap))
            cap.update(id='second', statement='已弃用的能力点', status={'deprecated': True})
            cap['assess'] = dict(levelsStatus='AI 共创版·已按审定修订', pitfalls=['已审卡点'],
                                 levels=[dict(level=2, label='基本达到', text='已审表现')])
            (root / 'capabilities/second.json').write_text(json.dumps(cap))
            (root / 'subjects/math.json').write_text(json.dumps({'items': [{'id': 'first'}, {'id': 'second'}]}))
            index = build_subject_tables(tmp, [dict(slug='math', name='数学', live=1)], 'test', ready)
            self.assertTrue(index['includeDeprecated'])
            self.assertEqual(index['subjects'][0]['count'], 2)
            out = root / 'download/tables'
            (out / 'index.json').write_text(json.dumps(index), encoding='utf-8')
            check(out)
            with (out / 'math.csv').open(encoding='utf-8-sig', newline='') as f:
                headers, first, second = csv.reader(f)
            self.assertEqual(headers, [col['label'] for col in index['columns']])
            self.assertEqual(first[2], "'=1+2")
            self.assertEqual(first[7:], [''] * 6)
            self.assertEqual(second[6], '是')
            self.assertIn('已审表现', second[7])
            with ZipFile(out / 'math.xlsx') as z:
                self.assertIsNone(z.testzip())
                sheet = ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
                ns = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
                self.assertEqual(sheet.find('.//s:c[@r="C2"]/s:is/s:t', ns).text, '=1+2')
                self.assertEqual(sheet.findall('.//s:f', ns), [])
                self.assertEqual(len(sheet.findall('.//s:row', ns)), 3)
                fields = ET.fromstring(z.read('xl/worksheets/sheet2.xml')).findall('.//s:row', ns)
                self.assertEqual(len(fields), len(headers) + 1)
                self.assertEqual([row.find('s:c/s:is/s:t', ns).text for row in fields[1:]], headers)
                parts = {name: z.read(name) for name in z.namelist()}
            sheet = 'xl/worksheets/sheet1.xml'
            parts[sheet] = parts[sheet].replace('已审卡点'.encode(), 'Codex 草稿·待审'.encode())
            with ZipFile(out / 'math.xlsx', 'w') as z:
                for name, content in parts.items():
                    z.writestr(name, content)
            with self.assertRaisesRegex(ValueError, '单元格文本不一致'):
                check(out)


if __name__ == '__main__':
    unittest.main()

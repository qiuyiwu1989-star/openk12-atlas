"""Build the per-subject CSV and XLSX downloads from the published v1 JSON files."""
import csv
import json
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile


COLUMNS = [
    ('version', '数据版本', '本次构建的图谱数据版本。', 16),
    ('id', '能力点编号', '稳定编号，可用于查找能力档案。', 19),
    ('statement', '能力表述', '用一句话描述学生要做到的事。', 54),
    ('subject', '学科', '能力点所属的学科。', 14),
    ('gradeFrom', '起始年级', '适用的最低年级，高一到高三记作 10 到 12。', 12),
    ('gradeTo', '结束年级', '适用的最高年级。', 12),
    ('deprecated', '是否弃用', '是表示已弃用、保留供追溯，否表示在用。', 12),
    ('rubric', '三级量规', '已审量规的等级、名称和表现描述。', 52),
    ('pitfalls', '常见卡点', '与已审量规配套的常见困难。', 46),
    ('diagnostics', '第一套诊断题', '第一套已审题目，含题干、选项、参考答案及卡点，或观察要点。', 68),
    ('diagnostics2', '第二套诊断题', '可用于换题或后测的第二套已审题目，结构同第一套。', 68),
    ('samples', '样例任务与作答', '已审任务和各级样例作答，附分级理由。', 62),
    ('lessons', '教材核心课时', '已审定为本能力点核心内容的教材、单元、课名及课时编号。', 60),
]


def diagnostics(pack, ready):
    if not pack or pack['status'] not in ready:
        return ''
    blocks = []
    for number, item in enumerate(pack['items'], 1):
        lines = [f"{number}. {item['stem']}"]
        if item.get('material'):
            lines.append(item['material'])
        if item['type'] == 'choice':
            lines.extend(f'{key}. {value}' for key, value in sorted(item['options'].items()))
            lines.append('答案：' + item['answer'])
            for key, detail in sorted(item['distractors'].items()):
                prior = '（前置 ' + detail['prereq'] + '）' if detail.get('prereq') else ''
                lines.append(f"{key} 项卡点：{detail['why']}{prior}")
        else:
            lines.extend('观察：' + clue for clue in item['lookFor'])
            for detail in item['stuck']:
                prior = '（前置 ' + detail['prereq'] + '）' if detail.get('prereq') else ''
                lines.append(f"卡住时：{detail['sign']}；可能原因：{detail['why']}{prior}")
        blocks.append('\n'.join(lines))
    return '\n\n'.join(blocks)


def table_row(cap, ready):
    assess = cap['assess'] if cap['assess'].get('levelsStatus') in ready else {}
    samples = cap.get('samples')
    sample_text = ''
    if samples and samples['status'] in ready:
        sample_text = '\n'.join([samples['task']] + [
            f"第{a['level']}级：{a['answer']}（{a['why']}）" for a in samples['answers']])
    return [
        cap['version'], cap['id'], cap['statement'], cap['subject'],
        cap['grades']['from'], cap['grades']['to'], '是' if cap['status']['deprecated'] else '否',
        '\n'.join(f"第{v['level']}级 · {v['label']}：{v['text']}" for v in assess.get('levels', [])),
        '\n'.join(assess.get('pitfalls', [])),
        diagnostics(cap.get('diagnostics'), ready), diagnostics(cap.get('diagnostics2'), ready),
        sample_text, '\n'.join(f"{s['volume']} / {s['publisher']} / {s['unit']} / {s['title']}（{s['lesson']}）"
                               for s in cap['lessons']),
    ]


def csv_cell(value):
    # CSV has no text type. Prevent spreadsheet software evaluating source text as a formula.
    if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')):
        return "'" + value
    return value


SPREADSHEET = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
DOC_REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PACKAGE_REL = 'http://schemas.openxmlformats.org/package/2006/relationships'
CONTENT = 'application/vnd.openxmlformats-officedocument.spreadsheetml.'
STYLES = f'''<styleSheet xmlns="{SPREADSHEET}">
  <fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Calibri"/></font></fonts>
  <fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF234D8F"/><bgColor indexed="64"/></patternFill></fill></fills>
  <borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
  <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
  <cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf></cellXfs>
  <cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>'''


def xml(node):
    return ET.tostring(node, encoding='utf-8', xml_declaration=True)


def worksheet(rows, widths):
    root = ET.Element('worksheet', xmlns=SPREADSHEET)
    views = ET.SubElement(root, 'sheetViews')
    view = ET.SubElement(views, 'sheetView', workbookViewId='0')
    ET.SubElement(view, 'pane', ySplit='1', topLeftCell='A2', activePane='bottomLeft', state='frozen')
    columns = ET.SubElement(root, 'cols')
    for i, width in enumerate(widths, 1):
        ET.SubElement(columns, 'col', min=str(i), max=str(i), width=str(width), customWidth='1')
    data = ET.SubElement(root, 'sheetData')
    for i, values in enumerate(rows, 1):
        row = ET.SubElement(data, 'row', r=str(i))
        for j, value in enumerate(values):
            if value is None or value == '':
                continue
            addr = chr(65 + j) + str(i)
            cell = ET.SubElement(row, 'c', r=addr, s='1' if i == 1 else '2')
            if isinstance(value, int):
                ET.SubElement(cell, 'v').text = str(value)
            else:
                if len(value.encode('utf-16-le')) // 2 > 32767:
                    raise ValueError(f'{addr} 的文本超出 XLSX 单元格上限')
                cell.set('t', 'inlineStr')
                ET.SubElement(ET.SubElement(cell, 'is'), 't', {'xml:space': 'preserve'}).text = value
    ET.SubElement(root, 'autoFilter', ref=f'A1:{chr(64 + len(widths))}{len(rows)}')
    return xml(root)


def relationships(parts):
    root = ET.Element('Relationships', xmlns=PACKAGE_REL)
    for i, (kind, target) in enumerate(parts, 1):
        ET.SubElement(root, 'Relationship', Id=f'rId{i}', Type=f'{DOC_REL}/{kind}', Target=target)
    return xml(root)


def write_xlsx(path, rows, dictionary):
    book = ET.Element('workbook', xmlns=SPREADSHEET, attrib={'xmlns:r': DOC_REL})
    sheets = ET.SubElement(book, 'sheets')
    for i, name in enumerate(('能力点', '数据字典'), 1):
        ET.SubElement(sheets, 'sheet', name=name, sheetId=str(i), attrib={'r:id': f'rId{i}'})
    types = ET.Element('Types', xmlns='http://schemas.openxmlformats.org/package/2006/content-types')
    ET.SubElement(types, 'Default', Extension='rels', ContentType='application/vnd.openxmlformats-package.relationships+xml')
    ET.SubElement(types, 'Default', Extension='xml', ContentType='application/xml')
    parts = [('xl/workbook.xml','sheet.main'), ('xl/styles.xml','styles'),
             ('xl/worksheets/sheet1.xml','worksheet'), ('xl/worksheets/sheet2.xml','worksheet')]
    for part, kind in parts:
        ET.SubElement(types, 'Override', PartName='/' + part, ContentType=CONTENT + kind + '+xml')
    with ZipFile(path, 'w', ZIP_DEFLATED) as archive:
        archive.writestr('[Content_Types].xml', xml(types))
        archive.writestr('_rels/.rels', relationships([('officeDocument', 'xl/workbook.xml')]))
        archive.writestr('xl/workbook.xml', xml(book))
        archive.writestr('xl/_rels/workbook.xml.rels', relationships([
            ('worksheet', 'worksheets/sheet1.xml'), ('worksheet', 'worksheets/sheet2.xml'), ('styles', 'styles.xml')]))
        archive.writestr('xl/styles.xml', STYLES)
        archive.writestr('xl/worksheets/sheet1.xml', worksheet(rows, [col[3] for col in COLUMNS]))
        archive.writestr('xl/worksheets/sheet2.xml', worksheet(dictionary, [20, 25, 72]))


def build_subject_tables(v1, subjects, version, ready):
    root = Path(v1)
    out = root / 'download' / 'tables'
    out.mkdir(parents=True, exist_ok=True)
    dictionary = [('列名', '字段', '含义')] + [(label, key, desc) for key, label, desc, _ in COLUMNS]
    columns = [dict(key=key, label=label, description=desc) for key, label, desc, _ in COLUMNS]
    summary = []
    for subject in subjects:
        slug = subject['slug']
        items = json.loads((root / 'subjects' / f'{slug}.json').read_text(encoding='utf-8'))['items']
        rows = [[col['label'] for col in columns]]
        for item in items:
            path = root / 'capabilities' / (item['id'] + '.json')
            rows.append(table_row(json.loads(path.read_text(encoding='utf-8')), ready))
        with (out / f'{slug}.csv').open('w', newline='', encoding='utf-8-sig') as fh:
            csv.writer(fh).writerows([csv_cell(v) for v in row] for row in rows)
        write_xlsx(out / f'{slug}.xlsx', rows, dictionary)
        base = f'/api/v1/download/tables/{slug}'
        summary.append(dict(slug=slug, name=subject['name'], count=len(items), live=subject['live'],
                            csv=base + '.csv', xlsx=base + '.xlsx'))
    return dict(version=version, includeDeprecated=True, columns=columns, subjects=summary)

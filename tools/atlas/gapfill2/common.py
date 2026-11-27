"""第二轮补抽（gapfill2，2026-11-27）的公共规格写法。

每个学科的规格文件（math_spec.py / english_spec.py / morality_spec.py）调用 C(...) 往 ROWS 里加一行，
再在 RELATIONS 里写关系提议。apply_gapfill2.py 读这些规格写进档案。

C 的参数：
  item      课标条目定位，例如「第二学段·数与运算·内容要求(3)」「一级·语言技能·理解性技能 2」
  section   '内容要求' 或 '学业要求'
  stage     '第一学段' / '第二学段' / '第三学段' / '第四学段'
  page      PDF 页码（扫描件第几页，不是书上印的页码）
  text      课标原文逐字连续摘录（去掉 ①②/(1)/• 序号和末尾标点；不跨条拼接）
  statement 以「能」开头的说法
  kind      概念理解 / 知识 / 技能方法 / 表征 / 语言 / 元认知
  domain    列表
  literacy  列表，subject-literacy.json 规范名
  grades    (from, to)
  ev1, ev2  两条证据，要符合本年级
  prompt    一句话，含 {{name}}
  chapters  只数学用：{章节编号: 'high'|'medium'}
"""
STAGE_GRADES = {'第一学段': (1, 2), '第二学段': (3, 4), '第三学段': (5, 6), '第四学段': (7, 9)}
KINDS = {'概念理解', '知识', '技能方法', '表征', '语言', '元认知'}
LITERACY = {
    '数学小学': {'数感', '量感', '符号意识', '运算能力', '几何直观', '空间观念', '推理意识', '数据意识', '模型意识', '应用意识', '创新意识'},
    '数学初中': {'抽象能力', '运算能力', '几何直观', '空间观念', '推理能力', '数据观念', '模型观念', '应用意识', '创新意识'},
    '英语': {'语言能力', '文化意识', '思维品质', '学习能力'},
    '道德与法治': {'政治认同', '道德修养', '法治观念', '健全人格', '责任意识'},
}


def make_builder(rows, subject):
    def C(item, section, stage, page, text, statement, kind, domain, literacy, grades, ev1, ev2, prompt, chapters=None):
        assert section in ('内容要求', '学业要求'), item
        assert stage in STAGE_GRADES, item
        assert kind in KINDS, (item, kind)
        g = tuple(grades) if isinstance(grades, (tuple, list)) else (grades, grades)
        if subject == '数学':
            lit_ok = LITERACY['数学小学'] if g[1] <= 6 else LITERACY['数学初中']
        else:
            lit_ok = LITERACY[subject]
        bad = [x for x in literacy if x not in lit_ok]
        assert not bad, (item, statement, bad)
        assert statement.startswith('能'), statement
        assert '{{name}}' in prompt, statement
        assert not text.endswith(('。', '；', '，', '、', ';', '.')), text
        rows.append({'item': item, 'section': section, 'stage': stage, 'page': page, 'text': text,
                     'statement': statement, 'kind': kind, 'domain': list(domain), 'literacy': list(literacy),
                     'grades': list(g), 'evidence': [ev1, ev2], 'prompt': prompt, 'chapters': chapters or {}})
    return C

#!/usr/bin/env python3
"""grade_mismatch.py — 找「说法或证据里提到了明显超出本年级的内容」的能力点。只出清单，不改数据。

做法：
  1. 下面 TERMS 是一份手工整理的「典型课文、术语 → 最早出现的年级」，每条注明依据。
     只收高置信的：小学教材或小学课标里也常出现的词（如 杠杆、浮力、水浒传、集合、鸦片战争）一律不收。
     有地区差异的，取全国最早的那一版（例如浙教版科学七、八年级就有的物理化学内容，按七、八年级算）。
  2. 对每个在用能力点，在「说法」「表现证据」「对话提问」里找这些词。
  3. 能力点适用的最高年级 < 该词最早出现的年级，就记一条错配，分两类：
     · 内容超纲：课标原文里没有这个词，是起草时自己加进说法/证据的（多半是证据举错了例子）；
     · 年级标注可疑：课标原文里就有这个词，说明内容没错，可能是这条的年级（学段）标错了。
     「为将来学习××打基础」这类前瞻说法不算。

    python3 tools/atlas/quality/grade_mismatch.py          # 写 atlas/quality/grade-mismatch.jsonl 并打印统计
    python3 tools/atlas/quality/grade_mismatch.py --show 20
"""
import argparse
import collections
import json
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import QDIR, grade_text, load_caps  # noqa: E402

YW, SX, WL, HX, SW, DL, YY = '语文', '数学', '物理', '化学', '生物学', '地理', '英语'
ANY = None

# 依据缩写
TB_YW = '统编版语文'
TB_SX = '人教版数学'
TB_WL = '人教版物理'
TB_HX = '人教版化学'
TB_ZJ = '浙教版科学'
HS = '普通高中课程标准（2017年版2020年修订）'

# (匹配式, 最早年级, 只在这些学科里查(None=全部), 依据)
TERMS = [
    # ---------- 语文：初中课文、名著 ----------
    ('孔乙己', 9, ANY, TB_YW + '九年级下册第二单元课文'),
    ('范进中举|范进', 9, ANY, TB_YW + '九年级上册第六单元课文（选自《儒林外史》）'),
    ('儒林外史', 9, ANY, TB_YW + '九年级下册名著导读'),
    ('简·爱|简爱》', 9, ANY, TB_YW + '九年级下册名著导读'),
    ('岳阳楼记', 9, ANY, TB_YW + '九年级上册第三单元课文'),
    ('醉翁亭记', 9, ANY, TB_YW + '九年级上册第三单元课文'),
    ('出师表', 9, ANY, TB_YW + '九年级下册第六单元课文'),
    ('曹刿论战', 9, ANY, TB_YW + '九年级下册第六单元课文'),
    ('邹忌讽齐王纳谏', 9, ANY, TB_YW + '九年级下册第六单元课文'),
    ('智取生辰纲', 9, ANY, TB_YW + '九年级上册第六单元课文'),
    ('艾青诗选', 9, ANY, TB_YW + '九年级上册名著导读'),
    ('我爱这土地', 9, ANY, TB_YW + '九年级上册第一单元课文'),
    ('沁园春·雪|沁园春雪', 9, ANY, TB_YW + '九年级上册第一单元课文'),
    ('《背影》|朱自清的背影', 8, ANY, TB_YW + '八年级上册第四单元课文'),
    ('藤野先生', 8, ANY, TB_YW + '八年级上册第二单元课文'),
    ('桃花源记', 8, ANY, TB_YW + '八年级下册第三单元课文'),
    ('小石潭记', 8, ANY, TB_YW + '八年级下册第三单元课文'),
    ('《社戏》', 8, ANY, TB_YW + '八年级下册第一单元课文'),
    ('经典常谈', 8, ANY, TB_YW + '八年级下册名著导读'),
    ('红星照耀中国', 7, ANY, TB_YW + '八年级上册名著导读；义务教育语文课标第四学段（7-9）推荐'),
    ('从百草园到三味书屋', 7, ANY, TB_YW + '七年级上册第三单元课文'),
    ('朝花夕拾', 7, ANY, TB_YW + '七年级上册名著导读'),
    ('骆驼祥子', 7, ANY, TB_YW + '七年级下册名著导读'),
    ('阿长与《山海经》|阿长与山海经', 7, ANY, TB_YW + '七年级下册第三单元课文'),
    ('论语十二章', 7, ANY, TB_YW + '七年级上册第三单元课文'),
    ('陋室铭', 7, ANY, TB_YW + '七年级下册第四单元课文'),
    ('爱莲说', 7, ANY, TB_YW + '七年级下册第四单元课文'),
    ('《木兰诗》|木兰诗', 7, ANY, TB_YW + '七年级下册第二单元课文'),
    ('革命烈士诗抄', 7, ANY, '义务教育语文课标（2022）第四学段（7-9）推荐书目'),
    # ---------- 语文：高中课文 ----------
    ('荷塘月色', 10, ANY, TB_YW + '必修上册（高一）'),
    ('《祝福》', 10, ANY, TB_YW + '必修下册（高一）'),
    ('赤壁赋', 10, ANY, TB_YW + '必修上册（高一）'),
    ('《师说》|韩愈.{0,4}师说', 10, ANY, TB_YW + '必修上册（高一）'),
    ('阿房宫赋', 10, ANY, TB_YW + '必修下册（高一）'),
    ('鸿门宴', 10, ANY, TB_YW + '必修下册（高一）'),
    ('琵琶行', 10, ANY, TB_YW + '必修上册（高一）'),
    ('乡土中国', 10, ANY, TB_YW + '必修上册整本书阅读（高一）'),
    ('哈姆莱特|哈姆雷特', 10, ANY, TB_YW + '必修下册（高一）'),
    ('窦娥冤', 10, ANY, TB_YW + '必修下册（高一）'),
    ('林教头风雪山神庙', 10, ANY, TB_YW + '必修下册（高一）'),
    ('装在套子里的人', 10, ANY, TB_YW + '必修下册（高一）'),
    ('记念刘和珍君', 10, ANY, TB_YW + '选择性必修中册（高二）'),
    ('过秦论', 10, ANY, TB_YW + '选择性必修中册（高二）'),
    ('滕王阁序', 10, ANY, TB_YW + '选择性必修下册（高二）'),
    ('离骚', 10, ANY, TB_YW + '选择性必修下册（高二）'),
    ('赤壁怀古', 10, ANY, TB_YW + '必修上册（高一）'),
    ('拿来主义', 10, ANY, TB_YW + '必修上册（高一）'),
    # ---------- 数学：小学内部（跨学段/跨年级） ----------
    ('乘法口诀', 2, (SX,), TB_SX + '二年级上册第四、六单元'),
    ('分数', 3, (SX,), TB_SX + '三年级上册第八单元「分数的初步认识」'),
    ('小数', 3, (SX,), TB_SX + '三年级下册第七单元「小数的初步认识」'),
    ('周长', 3, (SX,), TB_SX + '三年级上册第七单元'),
    ('面积', 3, (SX,), TB_SX + '三年级下册第五单元'),
    ('平均数', 4, (SX,), TB_SX + '四年级下册第八单元'),
    ('方程', 5, (SX,), TB_SX + '五年级上册第五单元「简易方程」'),
    ('因数|倍数|质数|合数', 5, (SX,), TB_SX + '五年级下册第二单元「因数与倍数」'),
    ('体积|容积', 5, (SX,), TB_SX + '五年级下册第三单元'),
    ('折线统计图', 5, (SX,), TB_SX + '五年级下册第七单元'),
    ('百分数|百分率', 6, (SX,), TB_SX + '六年级上册第六单元'),
    ('扇形统计图', 6, (SX,), TB_SX + '六年级上册第七单元'),
    ('圆周率|π', 6, (SX,), TB_SX + '六年级上册第五单元「圆」'),
    ('负数', 6, (SX,), TB_SX + '六年级下册第一单元'),
    ('比例尺|正比例|反比例', 6, (SX,), TB_SX + '六年级下册第四单元「比例」'),
    # ---------- 数学：初中 ----------
    ('勾股定理', 8, ANY, TB_SX + '八年级下册第十七章；义务教育数学课标第四学段'),
    ('一元一次方程', 7, ANY, TB_SX + '七年级上册第三章'),
    ('二元一次方程', 7, ANY, TB_SX + '七年级下册第八章'),
    ('一元二次方程', 9, ANY, TB_SX + '九年级上册第二十一章'),
    ('一次函数', 8, ANY, TB_SX + '八年级下册第十九章'),
    ('正比例函数', 8, ANY, TB_SX + '八年级下册第十九章（小学只学正比例，不叫函数）'),
    ('反比例函数', 9, ANY, TB_SX + '九年级下册第二十六章'),
    ('二次函数', 9, ANY, TB_SX + '九年级上册第二十二章'),
    ('函数', 8, (SX, WL, HX, '科学'), TB_SX + '八年级下册第十九章「变量与函数」首次出现函数概念'),
    ('有理数', 7, ANY, TB_SX + '七年级上册第一章'),
    ('无理数', 7, ANY, TB_SX + '七年级下册第六章「实数」'),
    ('平方根|立方根|算术平方根', 7, ANY, TB_SX + '七年级下册第六章'),
    ('因式分解', 8, ANY, TB_SX + '八年级上册第十四章'),
    ('二次根式', 8, ANY, TB_SX + '八年级下册第十六章'),
    ('全等三角形', 8, ANY, TB_SX + '八年级上册第十二章'),
    ('相似三角形', 9, ANY, TB_SX + '九年级下册第二十七章'),
    ('锐角三角函数', 9, ANY, TB_SX + '九年级下册第二十八章'),
    ('垂径定理|圆周角定理', 9, ANY, TB_SX + '九年级上册第二十四章'),
    ('平面直角坐标系', 7, ANY, TB_SX + '七年级下册第七章'),
    ('一元一次不等式', 7, ANY, TB_SX + '七年级下册第九章'),
    ('方差', 8, ANY, TB_SX + '八年级下册第二十章'),
    ('频数分布直方图', 7, ANY, TB_SX + '七年级下册第十章'),
    # ---------- 数学：高中 ----------
    ('(?<!锐角)三角函数', 10, ANY, HS + ' 数学必修（高一）'),
    ('正弦定理|余弦定理', 10, ANY, HS + ' 数学必修（高一）'),
    ('向量', 10, ANY, HS + ' 数学必修「平面向量」（高一）'),
    ('对数(?=函数|运算|的运算|式)|log', 10, (SX,), HS + ' 数学必修「指数函数与对数函数」（高一）'),
    ('指数函数|幂函数', 10, ANY, HS + ' 数学必修（高一）'),
    ('等差数列|等比数列|数列的|通项公式', 10, (SX,), HS + ' 数学选择性必修「数列」'),
    ('导数', 10, ANY, HS + ' 数学选择性必修「一元函数的导数」'),
    ('复数|虚数', 10, (SX,), HS + ' 数学必修「复数」（高一）'),
    ('双曲线', 10, ANY, HS + ' 数学选择性必修「圆锥曲线」'),
    ('二项式定理|排列数|组合数', 10, ANY, HS + ' 数学选择性必修「计数原理」'),
    ('条件概率|正态分布', 10, ANY, HS + ' 数学选择性必修「概率」'),
    ('充分条件|必要条件', 10, (SX,), HS + ' 数学必修「常用逻辑用语」（高一）'),
    # ---------- 物理：初中 ----------
    ('欧姆定律', 8, ANY, TB_WL + '九年级第十七章；' + TB_ZJ + '八年级上册已出现'),
    ('电功率', 9, ANY, TB_WL + '九年级第十八章；' + TB_ZJ + '九年级上册'),
    ('比热容', 7, ANY, TB_WL + '九年级第十三章；' + TB_ZJ + '七年级上册已出现'),
    ('凸透镜成像', 7, ANY, TB_WL + '八年级上册第五章；' + TB_ZJ + '七年级下册已出现'),
    ('牛顿第一定律|惯性定律', 7, ANY, TB_WL + '八年级下册第八章；' + TB_ZJ + '七年级下册已出现'),
    ('二力平衡', 7, ANY, TB_WL + '八年级下册第八章；' + TB_ZJ + '七年级下册已出现'),
    ('机械效率', 8, ANY, TB_WL + '八年级下册第十二章'),
    ('压强', 7, ANY, TB_WL + '八年级下册第九章；' + TB_ZJ + '七年级下册已出现'),
    ('密度', 7, (WL, '科学', SX, HX), TB_WL + '八年级上册第六章；' + TB_ZJ + '七年级上册已出现'),
    ('电磁感应', 8, ANY, TB_WL + '九年级第二十章；' + TB_ZJ + '八年级下册已出现'),
    ('热机', 9, ANY, TB_WL + '九年级第十四章'),
    # ---------- 物理：高中 ----------
    ('加速度', 10, ANY, HS + ' 物理必修第一册（高一）'),
    ('牛顿第二定律', 10, ANY, HS + ' 物理必修第一册（高一）'),
    ('匀变速直线运动|自由落体运动', 10, ANY, HS + ' 物理必修第一册（高一）'),
    ('动量', 10, ANY, HS + ' 物理选择性必修第一册'),
    ('动能定理', 10, ANY, HS + ' 物理必修第二册（高一）'),
    ('电场强度|库仑定律', 10, ANY, HS + ' 物理必修第三册'),
    ('楞次定律|法拉第电磁感应定律', 10, ANY, HS + ' 物理选择性必修第二册'),
    ('洛伦兹力|安培力', 10, ANY, HS + ' 物理选择性必修第二册'),
    ('简谐运动', 10, ANY, HS + ' 物理选择性必修第一册'),
    ('光电效应|半衰期', 10, ANY, HS + ' 物理选择性必修第三册'),
    ('电动势', 10, ANY, HS + ' 物理必修第三册'),
    # ---------- 化学：初中 ----------
    ('化学方程式', 8, ANY, TB_HX + '九年级上册第五单元；' + TB_ZJ + '八年级下册已出现'),
    ('化合价', 8, ANY, TB_HX + '九年级上册第四单元；' + TB_ZJ + '八年级下册已出现'),
    ('元素周期表', 8, ANY, TB_HX + '九年级上册第三单元；' + TB_ZJ + '八年级下册已出现'),
    ('质量守恒定律', 8, ANY, TB_HX + '九年级上册第五单元；' + TB_ZJ + '八年级下册已出现'),
    ('相对原子质量|相对分子质量', 8, ANY, TB_HX + '九年级上册第三、四单元；' + TB_ZJ + '八年级下册已出现'),
    ('化学式', 8, ANY, TB_HX + '九年级上册第四单元；' + TB_ZJ + '八年级下册已出现'),
    ('中和反应', 9, ANY, TB_HX + '九年级下册第十单元；' + TB_ZJ + '九年级上册'),
    # ---------- 化学：高中 ----------
    ('物质的量|摩尔质量|阿伏加德罗常数', 10, ANY, HS + ' 化学必修第一册（高一）'),
    ('氧化还原反应', 10, ANY, HS + ' 化学必修第一册（高一）'),
    ('离子方程式|电离方程式', 10, ANY, HS + ' 化学必修第一册（高一）'),
    ('化学键|共价键|离子键', 10, ANY, HS + ' 化学必修第一册（高一）'),
    ('化学平衡|勒夏特列', 10, ANY, HS + ' 化学选择性必修1'),
    ('原电池', 10, ANY, HS + ' 化学必修第二册（高一）'),
    ('同分异构|官能团', 10, ANY, HS + ' 化学必修第二册 / 选择性必修3'),
    ('盖斯定律', 10, ANY, HS + ' 化学选择性必修1'),
    # ---------- 生物：初中 / 高中 ----------
    ('基因|DNA|染色体', 8, ANY, '人教版生物学八年级下册「生物的遗传和变异」；义务教育生物学课标（2022）7-9 年级'),
    ('减数分裂|有丝分裂', 10, ANY, HS + ' 生物学必修1、必修2（高一）'),
    ('中心法则|分离定律|自由组合定律', 10, ANY, HS + ' 生物学必修2（高一）'),
    ('内环境|神经递质', 10, ANY, HS + ' 生物学选择性必修1'),
    # ---------- 地理 ----------
    ('等高线', 7, ANY, '人教版地理七年级上册第一章'),
    ('气压带|行星风系|热力环流|地转偏向力', 10, ANY, HS + ' 地理必修第一册 / 选择性必修1'),
    # ---------- 英语语法（中文术语） ----------
    ('现在完成时', 8, ANY, '人教版英语（Go for it）八年级下册'),
    ('被动语态', 9, ANY, '人教版英语（Go for it）九年级'),
    ('定语从句', 9, ANY, '人教版英语（Go for it）九年级'),
    ('虚拟语气|非谓语动词', 10, ANY, HS + ' 英语（高中语法项目）'),
]

# 「为将来学习××积累经验」这类前瞻说法不算错配
FORWARD = re.compile(r'将来|以后|后续|今后|铺垫|为.{0,6}学习|进入初中|进入高中|到了初中|到了高中')

COMPILED = [(re.compile(p), p, g, sc, basis) for p, g, sc, basis in TERMS]


def fields(c):
    a = c.get('assess') or {}
    yield '说法', c.get('statement') or ''
    for i, e in enumerate(a.get('evidence') or []):
        yield '证据%d' % (i + 1), e or ''
    if a.get('prompt'):
        yield '提问', a['prompt']


def snippet(text, m, w=24):
    s, e = max(0, m.start() - w), min(len(text), m.end() + w)
    return ('…' if s else '') + text[s:e] + ('…' if e < len(text) else '')


def find(caps):
    out = []
    for c in caps.values():
        top = c['grades']['to']
        src = (c.get('standard') or {}).get('text') or ''
        hits = {}
        for rx, pat, earliest, scope, basis in COMPILED:
            if top >= earliest or (scope and c['subject'] not in scope):
                continue
            for fname, text in fields(c):
                m = next((m for m in rx.finditer(text) if not FORWARD.search(text[max(0, m.start() - 14):m.start()])), None)
                if m:
                    key = pat
                    if key not in hits:
                        hits[key] = {'term': m.group(0), 'pattern': pat, 'earliestGrade': earliest,
                                     'type': '年级标注可疑' if rx.search(src) else '内容超纲',
                                     'basis': basis, 'field': fname, 'snippet': snippet(text, m)}
                    break
        if hits:
            hs = sorted(hits.values(), key=lambda h: -h['earliestGrade'])
            out.append({
                'id': c['id'], 'subject': c['subject'], 'grades': c['grades'],
                'gradeText': grade_text(c['grades']), 'statement': c['statement'],
                'gap': hs[0]['earliestGrade'] - top, 'hits': hs,
                'inStatement': any(h['field'] == '说法' for h in hs),
                'type': '内容超纲' if any(h['type'] == '内容超纲' for h in hs) else '年级标注可疑',
            })
    out.sort(key=lambda r: (-r['gap'], r['subject'], r['id']))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--out', default=os.path.join(QDIR, 'grade-mismatch.jsonl'))
    ap.add_argument('--show', type=int, default=5)
    args = ap.parse_args()
    caps = load_caps()
    res = find(caps)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as fh:
        for r in res:
            fh.write(json.dumps(r, ensure_ascii=False) + '\n')
    print('词表 %d 条；查了在用能力点 %d 条；疑似年级错配 %d 条 → %s' % (
        len(TERMS), len(caps), len(res), os.path.relpath(args.out)))
    print('  内容超纲 %d 条（说法本身超纲 %d 条），年级标注可疑 %d 条' % (
        sum(r['type'] == '内容超纲' for r in res),
        sum(r['inStatement'] and r['type'] == '内容超纲' for r in res), sum(r['type'] == '年级标注可疑' for r in res)))
    print('  按学科：' + '，'.join('%s %d' % kv for kv in collections.Counter(r['subject'] for r in res).most_common()))
    print('  按差距：' + '，'.join('差 %d 个年级 %d 条' % kv for kv in sorted(collections.Counter(r['gap'] for r in res).items(), reverse=True)))
    print('  最常见的词：' + '，'.join('%s %d' % kv for kv in collections.Counter(
        h['term'] for r in res for h in r['hits']).most_common(12)))
    for r in res[:args.show]:
        h = r['hits'][0]
        print('- %s [%s %s] %s\n    %s「%s」最早 %s；%s' % (r['type'], r['subject'], r['gradeText'], r['statement'],
                                                h['field'], h['snippet'], grade_text({'from': h['earliestGrade'], 'to': h['earliestGrade']}), h['basis']))


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""check_rubrics.py — 三级量规草稿（atlas/rubrics/*.jsonl）的检查。任何一道不过就退出码 1。

1 编号    每条的 id 都在 atlas/capabilities 里，且学科对得上文件；不重复
2 覆盖    试点范围（数学、语文、英语、科学，grades.from ≤ 9，未弃用）每条都有量规
3 结构    三级齐全且顺序固定：正在形成 → 基本达到 → 熟练运用；卡点 1–2 条；有依据；状态是允许的几种之一（草稿·待审、已交叉审定、已按审定修订等）
4 长度    每级 12–80 字，卡点 12–90 字，三级不能互相重复
5 用词    不出现标签词（差生、笨……），见 LABEL_WORDS
6 年级    小学条目（grades.to ≤ 6）里不出现初中课文、初中术语；3–4 年级条目不出现第三学段内容；
          1–2 年级条目不出现中高年级术语。
          这个词只要能力点自己的说法或课标原文里有，就不算量规超纲，改记为「能力点本身疑似年级错配」，只提示。

用法：python3 tools/atlas/rubrics/check_rubrics.py [--partial]
  --partial  只检查已写的条目，跳过覆盖检查（分批起草时用）
Python 3.9 可用，只用标准库。
"""
import collections
import glob
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
CAP = os.path.join(ROOT, 'atlas', 'capabilities')
RUB = os.path.join(ROOT, 'atlas', 'rubrics')
# 覆盖范围：所有有义务段能力点的学科（11-29 起从 4 个试点学科扩到全部 15 个）
PILOT = {'math': '数学', 'chinese': '语文', 'english': '英语', 'science': '科学',
         'physics': '物理', 'chemistry': '化学', 'biology': '生物学', 'geography': '地理', 'history': '历史',
         'morality-law': '道德与法治', 'arts': '艺术', 'pe-health': '体育与健康', 'labor': '劳动',
         'info-tech': '信息科技', 'mental-health': '心理健康'}
LABELS = ['正在形成', '基本达到', '熟练运用']
STATUS = ('AI 草稿·待审', 'AI 共创版·待审', 'AI 共创版·已按审定修订', 'AI 共创版·已交叉审定', 'AI 共创版')
LEVEL_LEN = (12, 80)
PIT_LEN = (12, 90)

# 标签词：评价人、不评价行为的词。卡点和每一级都不许出现。
LABEL_WORDS = ['差生', '后进生', '学困生', '优等生', '尖子生', '学霸', '学渣', '笨', '蠢', '傻', '懒',
               '聪明', '天赋', '天分', '智商', '脑子', '粗心', '马虎', '不认真', '不用心', '态度不端',
               '基础差', '能力差', '底子薄', '没救', '朽木', '坏孩子', '不爱学习', '注意力不集中', '多动']

# 超纲词表 A：初中才学的课文、名著（不该出现在 grades.to ≤ 6 的条目里）
JUNIOR_TEXTS = ['孔乙己', '范进', '背影', '从百草园', '三味书屋', '阿长', '藤野先生', '朝花夕拾', '骆驼祥子', '祥子',
                '钢铁是怎样炼成的', '保尔', '红星照耀中国', '艾青诗选', '红岩', '革命烈士诗抄', '格列佛', '简·爱',
                '海底两万里', '昆虫记', '傅雷家书', '儒林外史', '故乡', '社戏', '变色龙', '于勒',
                '岳阳楼记', '醉翁亭记', '出师表', '桃花源记', '爱莲说', '陋室铭', '小石潭记', '湖心亭', '曹刿',
                '邹忌', '送东阳马生序', '茅屋为秋风所破歌', '木兰诗', '论语十二章', '卖油翁', '智取生辰纲',
                '驿路梨花', '紫藤萝瀑布', '济南的冬天', '白杨礼赞', '回忆鲁迅先生', '秋天的怀念', '老王', '台阶',
                '最后一课', '黄河颂', '土地的誓言', '春望', '望岳', '石壕吏', '天净沙', '枯藤老树', '使至塞上',
                '次北固山下', '钱塘湖春行', '观沧海', '闻王昌龄', '水调歌头', '渔家傲', '破阵子', '过零丁洋',
                '雨巷', '沁园春', '周总理', '谁是最可爱的人', '记承天寺夜游', '核舟记', '愚公移山', '周亚夫',
                '三峡', '答谢中书书', '与朱元思书', '马说', '大道之行也', '鱼我所欲也', '生于忧患', '富贵不能淫',
                '唐雎', '隆中对', '劝学', '师说', '赤壁赋', '滕王阁', '海燕', '变形记']
# 超纲词表 B：初中才出现的术语（数学、语文）
JUNIOR_TERMS = ['函数', '方程组', '二元一次', '一元二次', '一元一次', '不等式', '有理数', '无理数', '实数', '平方根',
                '立方根', '算术平方根', '根号', '绝对值', '相反数', '代数式', '整式', '多项式', '单项式', '因式分解',
                '分式', '科学记数法', '坐标系', '象限', '全等', '相似三角形', '勾股', '圆周角', '弦', '切线', '菱形',
                '矩形', '命题', '定理', '反例', '方差', '中位数', '众数', '加权平均', '四分位', '频数', '直方图',
                '概率', '树状图', '抽样', '三角函数', '同位角', '内错角', '对顶角', '余角', '补角', '互余', '互补',
                '议论文', '议论性', '论点', '论据', '论证', '插叙', '文学鉴赏', '典型形象', '行楷',
                '记叙文', '说明文的说明顺序', '文言虚词', '通假字', '古今异义', '词类活用']
# 超纲词表 C：1–2 年级条目里不该出现的中高年级术语
UPPER_TERMS = ['小数', '分数', '百分', '面积', '周长', '体积', '运算律', '分配律', '结合律', '交换律', '量角器', '度数',
               '方程', '平均数', '统计图', '比例', '负数', '因数', '倍数', '质数', '中心思想', '段意', '修辞', '说明文',
               '文言', '概括', '默读', '略读', '浏览', '习作', '作文']
# 超纲词表 D：3–4 年级（grades.to ≤ 4）条目里不该出现的第三学段内容
MID_TERMS = ['正比例', '成正比', '反比例', '比值', '按比例', '百分数', '百分率', '圆锥', '质数', '合数', '公因数', '公倍数',
             '负数', '扇形统计图', '折线统计图', '比例尺', '可能性']
# 不算超纲的固定搭配（含超纲字样但意思不同）
ALLOW = ['弦外', '琴弦', '弓弦', '真实数', '如实数', '优势互补']


def rows(path):
    with open(path, encoding='utf-8') as fh:
        return [json.loads(l) for l in fh if l.strip()]


def text_of(r):
    parts = [lv.get('text', '') for lv in r.get('levels', [])] + list(r.get('pitfalls', []))
    return '\n'.join(parts)


def hits(text, words):
    t = text
    for a in ALLOW:
        t = t.replace(a, '')
    return [w for w in words if w in t]


def main():
    partial = '--partial' in sys.argv
    fail, warn = [], []
    caps = {}
    for key, subj in PILOT.items():
        for c in rows(os.path.join(CAP, key + '.jsonl')):
            caps[c['id']] = (key, c)
    scope = {i for i, (k, c) in caps.items() if c['grades']['from'] <= 9 and not c['status']['deprecated']}

    rubs = {}
    for key in PILOT:
        path = os.path.join(RUB, key + '.jsonl')
        if not os.path.exists(path):
            if not partial:
                fail.append('缺文件 atlas/rubrics/%s.jsonl' % key)
            continue
        for r in rows(path):
            rid = r.get('id')
            if rid in rubs:
                fail.append('编号重复：%s' % rid)
            rubs[rid] = (key, r)

    # 1 编号
    bad_id = [i for i in rubs if i not in caps]
    wrong_file = [i for i, (k, r) in rubs.items() if i in caps and caps[i][0] != k]
    out_scope = [i for i in rubs if i in caps and i not in scope]
    if bad_id:
        fail.append('%d 个编号不在 capabilities 里，例如 %s' % (len(bad_id), bad_id[0]))
    if wrong_file:
        fail.append('%d 条放错了学科文件，例如 %s' % (len(wrong_file), wrong_file[0]))
    if out_scope:
        warn.append('%d 条不在试点范围（高中或已弃用），例如 %s' % (len(out_scope), out_scope[0]))
    print('1 编号      量规 %d 条，编号不存在 %d，放错文件 %d' % (len(rubs), len(bad_id), len(wrong_file)))

    # 2 覆盖
    missing = sorted(scope - set(rubs))
    by_subj = collections.Counter(caps[i][0] for i in scope)
    done = collections.Counter(caps[i][0] for i in scope if i in rubs)
    cover = '，'.join('%s %d/%d' % (PILOT[k], done[k], by_subj[k]) for k in PILOT)
    if missing and not partial:
        fail.append('%d 条试点能力点还没有量规，例如 %s' % (len(missing), missing[0]))
    print('2 覆盖      %s%s' % (cover, '（分批模式，不判）' if partial else ''))

    # 3 结构 4 长度 5 用词 6 年级
    n_struct = n_len = n_label = n_grade = 0
    cap_mismatch = []
    for rid, (key, r) in sorted(rubs.items()):
        lv = r.get('levels') or []
        if [x.get('label') for x in lv] != LABELS or [x.get('level') for x in lv] != [1, 2, 3]:
            fail.append('%s 三级不齐或顺序不对' % rid); n_struct += 1
        pits = r.get('pitfalls') or []
        if not (1 <= len(pits) <= 2):
            fail.append('%s 卡点应为 1–2 条，现在 %d 条' % (rid, len(pits))); n_struct += 1
        if not (r.get('basis') or '').strip():
            fail.append('%s 缺依据 basis' % rid); n_struct += 1
        if r.get('status') not in STATUS:
            fail.append('%s 状态应为「%s」' % (rid, STATUS)); n_struct += 1
        texts = [x.get('text', '') for x in lv]
        for i, t in enumerate(texts):
            if not (LEVEL_LEN[0] <= len(t) <= LEVEL_LEN[1]):
                fail.append('%s 第 %d 级 %d 字，应在 %d–%d 字' % (rid, i + 1, len(t), *LEVEL_LEN)); n_len += 1
        if len(set(texts)) < len(texts):
            fail.append('%s 有两级写成了同一句' % rid); n_len += 1
        for p in pits:
            if not (PIT_LEN[0] <= len(p) <= PIT_LEN[1]):
                fail.append('%s 卡点 %d 字，应在 %d–%d 字' % (rid, len(p), *PIT_LEN)); n_len += 1
        body = text_of(r)
        lab = hits(body, LABEL_WORDS)
        if lab:
            fail.append('%s 出现标签词：%s' % (rid, '、'.join(lab))); n_label += 1
        if rid not in caps:
            continue
        c = caps[rid][1]
        g = c['grades']
        own = c['statement'] + '\n' + (c['standard'].get('text') or '')
        words = []
        if g['to'] <= 6:
            words += JUNIOR_TEXTS + JUNIOR_TERMS
        if g['to'] <= 4:
            words += MID_TERMS
        if g['to'] <= 2:
            words += UPPER_TERMS
        found = hits(body, words)
        rubric_only = [w for w in found if w not in own]
        cap_own = [w for w in hits(own, words)]
        if rubric_only:
            fail.append('%s（%d–%d 年级）量规里有超纲词：%s' % (rid, g['from'], g['to'], '、'.join(rubric_only))); n_grade += 1
        if cap_own:
            cap_mismatch.append('%s（%d–%d 年级）能力点自己含有：%s' % (rid, g['from'], g['to'], '、'.join(cap_own)))
    print('3 结构      不合格 %d 处' % n_struct)
    print('4 长度      不合格 %d 处（每级 %d–%d 字，卡点 %d–%d 字）' % (n_len, *LEVEL_LEN, *PIT_LEN))
    print('5 用词      出现标签词 %d 条' % n_label)
    print('6 年级      量规超纲 %d 条；能力点本身疑似年级错配 %d 条（只提示）' % (n_grade, len(cap_mismatch)))
    for m in cap_mismatch:
        warn.append('能力点本身疑似年级错配：' + m)

    if warn:
        print('\n提示（不影响通过）：\n  ' + '\n  '.join(warn))
    if fail:
        print('\n✗ 不通过（%d 处）：\n  %s' % (len(fail), '\n  '.join(fail[:80])))
        if len(fail) > 80:
            print('  ……另有 %d 处' % (len(fail) - 80))
        sys.exit(1)
    print('\n✓ 量规检查全部通过')


if __name__ == '__main__':
    main()

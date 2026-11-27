# -*- coding: utf-8 -*-
"""从 atlas/capabilities + atlas/frameworks 生成 atlas/mappings 下的三份映射建议。

只读 capabilities，不改它。运行：python3 tools/frameworks/build_mappings.py
所有规则写在本文件里，改规则后重跑即可覆盖输出。
"""
import collections
import glob
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
A = os.path.join(ROOT, "atlas")
FW = os.path.join(A, "frameworks")
OUT = os.path.join(A, "mappings")
os.makedirs(OUT, exist_ok=True)


def load_fw(name):
    with open(os.path.join(FW, name + ".json"), encoding="utf-8") as f:
        return json.load(f)


FWS = {n: load_fw(n) for n in ["core-competencies", "subject-literacy", "sel", "early-learning",
                               "mental-health", "monitoring", "five-domains", "task-demands"]}
ALL_IDS = set()
for fw in FWS.values():
    for it in fw.get("items", []):
        ALL_IDS.add(it["id"])
    for it in fw.get("subjects", []):
        ALL_IDS.add(it["id"])


def caps():
    for fn in sorted(glob.glob(os.path.join(A, "capabilities", "*.jsonl"))):
        with open(fn, encoding="utf-8") as f:
            for line in f:
                yield json.loads(line)


CAPS = list(caps())


def stage_of(doc):
    if "心理健康教育指导纲要" in doc:  # 心理健康能力点只收了小学和初中
        return "CE"
    if doc.startswith("义务教育"):
        return "CE"
    if doc.startswith("普通高中"):
        return "HS"
    return None


def subject_of(doc):
    if "心理健康教育指导纲要" in doc:
        return "心理健康"
    m = re.match(r"(义务教育|普通高中)(.+?)课程标准", doc)
    return m.group(2) if m else None


def write_jsonl(name, rows):
    with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def write_json(name, obj):
    with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")


# ===================================================================== 1. literacy canonical
SL = FWS["subject-literacy"]
CANON = collections.defaultdict(dict)  # (stage, subject) -> name -> id   （数学义教另行处理）
for it in SL["items"]:
    st = "CE" if it["stage"] == "义务教育" else "HS"
    if it["level"] == "核心素养":
        CANON[(st, it["subject"])][it["name"]] = it["id"]
MATH_P = {it["name"]: it["id"] for it in SL["items"] if it["level"] == "主要表现（小学）"}
MATH_J = {it["name"]: it["id"] for it in SL["items"] if it["level"] == "主要表现（初中）"}

# 跨版本 / 近义写法 → 规范名。(stage, subject, 原写法) -> (规范名, 置信度, 理由)
SYN = {
    # 义务教育语文里混入的高中语文名称
    ("CE", "语文", "文化传承与理解"): ("文化自信", "medium", "高中语文名称，义教2022对应为「文化自信」"),
    ("CE", "语文", "思维发展与提升"): ("思维能力", "high", "高中语文名称，义教2022对应为「思维能力」"),
    ("CE", "语文", "语言建构与运用"): ("语言运用", "high", "高中语文名称，义教2022对应为「语言运用」"),
    ("CE", "语文", "审美鉴赏与创造"): ("审美创造", "high", "高中语文名称，义教2022对应为「审美创造」"),
    # 高中语文里混入的义教名称
    ("HS", "语文", "语言运用"): ("语言建构与运用", "high", "义教语文名称，高中对应为「语言建构与运用」"),
    # 化学
    ("CE", "化学", "宏观辨识与微观探析"): ("化学观念", "medium", "高中化学名称；义教2022把物质组成与结构的认识归入「化学观念」"),
    ("CE", "化学", "变化观念与平衡思想"): ("化学观念", "medium", "高中化学名称；义教2022把物质变化的认识归入「化学观念」"),
    ("CE", "化学", "科学探究与创新意识"): ("科学探究与实践", "high", "高中化学名称，义教2022对应为「科学探究与实践」"),
    ("CE", "化学", "科学态度与社会责任"): ("科学态度与责任", "high", "高中化学名称，义教2022对应为「科学态度与责任」"),
    ("HS", "化学", "科学探究与实践"): ("科学探究与创新意识", "high", "义教化学名称，高中对应为「科学探究与创新意识」"),
    ("HS", "化学", "科学思维"): ("证据推理与模型认知", "medium", "义教化学「科学思维」，高中最接近「证据推理与模型认知」"),
    # 生物学
    ("CE", "生物学", "社会责任"): ("态度责任", "high", "高中生物学名称，义教2022对应为「态度责任」"),
    # 艺术
    ("CE", "艺术", "艺术感知"): ("审美感知", "medium", "高中艺术名称，义教2022最接近「审美感知」"),
    ("CE", "艺术", "创意表达"): ("创意实践", "medium", "高中艺术名称，义教2022最接近「创意实践」"),
    ("HS", "艺术", "审美感知"): ("艺术感知", "medium", "义教艺术/高中音乐名称，高中艺术最接近「艺术感知」"),
    ("HS", "艺术", "艺术表现"): ("创意表达", "low", "义教艺术名称，高中艺术无同名项，最接近「创意表达」"),
    ("HS", "艺术", "创意实践"): ("创意表达", "medium", "义教艺术名称，高中艺术对应为「创意表达」"),
}
# 数学：义教按年级选小学/初中主要表现
MATH_CE_SYN = {  # 原写法 -> (小学规范名, 初中规范名, 置信度, 理由)
    "推理意识": ("推理意识", "推理能力", "high", "小学称推理意识，初中称推理能力"),
    "推理能力": ("推理意识", "推理能力", "high", "小学称推理意识，初中称推理能力"),
    "逻辑推理": ("推理意识", "推理能力", "medium", "高中名称「逻辑推理」"),
    "数据意识": ("数据意识", "数据观念", "high", "小学称数据意识，初中称数据观念"),
    "数据观念": ("数据意识", "数据观念", "high", "小学称数据意识，初中称数据观念"),
    "数据分析": ("数据意识", "数据观念", "medium", "高中名称「数据分析」"),
    "模型意识": ("模型意识", "模型观念", "high", "小学称模型意识，初中称模型观念"),
    "模型观念": ("模型意识", "模型观念", "high", "小学称模型意识，初中称模型观念"),
    "数学建模": ("模型意识", "模型观念", "medium", "高中名称「数学建模」"),
    "数学运算": ("运算能力", "运算能力", "high", "高中名称「数学运算」"),
    "运算能力": ("运算能力", "运算能力", "exact", ""),
    "几何直观": ("几何直观", "几何直观", "exact", ""),
    "空间观念": ("空间观念", "空间观念", "exact", ""),
    "应用意识": ("应用意识", "应用意识", "exact", ""),
    "创新意识": ("创新意识", "创新意识", "exact", ""),
    "数感": ("数感", "抽象能力", "high", "课标：抽象能力（包括数感、量感、符号意识）；初中段归入抽象能力"),
    "量感": ("量感", "抽象能力", "high", "同上"),
    "符号意识": ("符号意识", "抽象能力", "high", "同上"),
    "抽象能力": (None, "抽象能力", "medium", "抽象能力是初中段表现；小学段无同名项，需人工在数感/量感/符号意识中选"),
    "数学抽象": (None, "抽象能力", "medium", "高中名称「数学抽象」；小学段需人工在数感/量感/符号意识中选"),
    "直观想象": (None, None, "ambiguous", "高中名称「直观想象」兼含几何直观与空间观念，需人工二选一"),
}
MATH_HS_SYN = {
    "应用意识": ("数学建模", "low", "义教名称；高中无「应用意识」，最接近「数学建模」"),
    "模型意识": ("数学建模", "high", "义教名称"),
    "符号意识": ("数学抽象", "medium", "义教名称；符号化属于数学抽象"),
    "量感": ("数学抽象", "low", "义教名称；高中无对应项"),
    "空间观念": ("直观想象", "high", "义教名称；高中并入直观想象"),
    "数据观念": ("数据分析", "high", "义教名称"),
}


def math_ce(name, g):
    if name not in MATH_CE_SYN:
        return None
    p, j, conf, why = MATH_CE_SYN[name]
    lo, hi = g["from"], g["to"]
    if hi <= 6:
        tgt, table, band = p, MATH_P, "小学"
    elif lo >= 7:
        tgt, table, band = j, MATH_J, "初中"
    else:
        # 跨小学/初中的能力点：两个都给
        res = []
        for t, tb, b in ((p, MATH_P, "小学"), (j, MATH_J, "初中")):
            if t:
                res.append({"to": t, "toId": tb[t], "band": b})
        return {"targets": res, "confidence": "medium" if res else "ambiguous",
                "rule": "math-ce-span", "why": (why + "；能力点跨小学与初中，两段都列出").strip("；")}
    if not tgt:
        return {"targets": [], "confidence": "ambiguous", "rule": "math-ce-" + band, "why": why}
    rule = "exact" if (conf == "exact" or tgt == name) else "math-ce-" + band
    return {"targets": [{"to": tgt, "toId": table[tgt], "band": band}],
            "confidence": "exact" if rule == "exact" else conf, "rule": rule, "why": why}


def canon_one(stage, subj, name, grades):
    if stage == "CE" and subj == "数学":
        r = math_ce(name, grades)
        if r:
            return r
    table = CANON.get((stage, subj), {})
    if name in table:
        return {"targets": [{"to": name, "toId": table[name]}], "confidence": "exact", "rule": "exact", "why": ""}
    if stage == "HS" and subj == "数学" and name in MATH_HS_SYN:
        t, c, w = MATH_HS_SYN[name]
        return {"targets": [{"to": t, "toId": table[t]}], "confidence": c, "rule": "synonym", "why": w}
    key = (stage, subj, name)
    if key in SYN:
        t, c, w = SYN[key]
        return {"targets": [{"to": t, "toId": table[t]}], "confidence": c, "rule": "synonym", "why": w}
    return {"targets": [], "confidence": "unmapped", "rule": "none", "why": "本学科本学段规范名中无对应项"}


lit_rows = []
variant_table = collections.defaultdict(lambda: collections.Counter())
variant_result = {}
variant_targets = collections.defaultdict(set)
stats = collections.Counter()
per_doc = collections.defaultdict(collections.Counter)
for c in CAPS:
    s = c["standard"]
    doc = s["doc"]
    st, subj = stage_of(doc), subject_of(doc)
    lits = s.get("literacy") or []
    stats["caps"] += 1
    per_doc[doc]["caps"] += 1
    if not lits:
        stats["noLiteracy"] += 1
        per_doc[doc]["noLiteracy"] += 1
        continue
    maps = []
    for name in lits:
        r = canon_one(st, subj, name, c["grades"])
        maps.append({"from": name, **r})
        stats["values"] += 1
        stats["values_" + r["confidence"]] += 1
        variant_table[(doc, name)][r["confidence"]] += 1
        variant_result[(doc, name)] = r
        for t in r["targets"]:
            variant_targets[(doc, name)].add(t["to"] + ("（%s）" % t["band"] if t.get("band") else ""))
    ok = all(m["targets"] for m in maps)
    stats["withLiteracy"] += 1
    per_doc[doc]["withLiteracy"] += 1
    if ok:
        stats["fullyMapped"] += 1
        per_doc[doc]["fullyMapped"] += 1
    canonical = []
    for m in maps:
        for t in m["targets"]:
            if t["toId"] not in [x["toId"] for x in canonical]:
                canonical.append(t)
    lit_rows.append({"id": c["id"], "doc": doc, "grades": c["grades"], "original": lits,
                     "canonical": canonical, "maps": maps,
                     "status": "ok" if ok else "needs-review", "deprecated": c["status"]["deprecated"]})
write_jsonl("literacy-canonical.jsonl", lit_rows)

table_rows = []
for (doc, name), cnt in sorted(variant_table.items()):
    r = variant_result[(doc, name)]
    table_rows.append({"doc": doc, "from": name, "caps": sum(cnt.values()),
                       "to": sorted(variant_targets[(doc, name)]),
                       "confidence": dict(cnt) if len(cnt) > 1 else r["confidence"], "why": r["why"]})
distinct = sorted({n for (_, n) in variant_table})
write_json("literacy-canonical-table.json", {
    "about": "现有 standard.literacy 写法 → subject-literacy.json 规范名的映射表与覆盖统计。按（课标, 原写法）列出，同一写法在不同课标下目标可能不同。",
    "generatedBy": "tools/frameworks/build_mappings.py",
    "distinctVariants": len(distinct),
    "variantsByDoc": len(table_rows),
    "stats": {
        "capabilities": stats["caps"],
        "withLiteracy": stats["withLiteracy"],
        "noLiteracy": stats["noLiteracy"],
        "fullyMapped": stats["fullyMapped"],
        "coverageOfCapsWithLiteracy": round(stats["fullyMapped"] / stats["withLiteracy"], 4),
        "literacyValues": stats["values"],
        "valuesByConfidence": {k[7:]: v for k, v in stats.items() if k.startswith("values_")},
    },
    "perDoc": {d: dict(v) for d, v in sorted(per_doc.items())},
    "table": table_rows,
})
LIT_STATS = stats

# ===================================================================== 2. monitoring domains
DOMAIN_RULE = {  # 义务教育学科 -> (监测领域ID, 置信度, 说明)
    "语文": ("MON.D.CHN", "high", "同名学科领域"),
    "数学": ("MON.D.MATH", "high", "同名学科领域"),
    "英语": ("MON.D.ENG", "high", "同名学科领域"),
    "科学": ("MON.D.SCI", "high", "同名学科领域（小学科学）"),
    "物理": ("MON.D.SCI", "medium", "八年级科学领域；方案未列出科学领域包含哪些分科，按学科性质归入"),
    "生物学": ("MON.D.SCI", "medium", "同上"),
    "化学": ("MON.D.SCI", "low", "同上；化学多在九年级开设，八年级测查时一般尚未学习"),
    "地理": ("MON.D.SCI", "low", "方案未说明地理归属；自然地理部分可能与科学相关，人文地理部分与德育「基本国情常识」相关，需人工确认"),
    "道德与法治": ("MON.D.MORAL", "high", "德育领域：理想信念、道德行为规范以及基本国情常识"),
    "体育与健康": ("MON.D.PE", "high", "同名学科领域"),
    "艺术": ("MON.D.ART", "high", "同名学科领域"),
    "劳动": ("MON.D.LAB", "high", "同名学科领域"),
    "心理健康": ("MON.D.MH", "high", "同名监测领域（依据中小学心理健康教育指导纲要）"),
}
NO_DOMAIN = {"历史": "方案九个学科领域未列历史；德育含「基本国情常识」，部分能力点可能相关，未自动映射",
             "信息科技": "方案九个学科领域未列信息科技"}

# 阅读认知维度：PIRLS 2021。关键词经人工逐条核对过命中样本（见 README）。
READ_OBJ = re.compile(r"阅读|读物|读过|读懂|文章|文本|作品|课文|故事|童话|寓言|诗歌|诗文|古诗|小说|散文|新闻|说明书|材料|整本书|名著|段落|篇|书中|文中|观点|事实|信息|情节|人物|插图|图文|图表")
READ_EXCL = re.compile(r"背诵|默写|书写|写字|识字|拼读|朗读|诵读|写话|习作|作文|改写|缩写|续写|仿写|写出|写一|字典|词典|查找资料|搜集|标点")
READ_DIMS = [
    ("READ.PIRLS21.P4", "high", re.compile(r"评价|鉴赏|赏析|品味|质疑|判断.*(真实|可信|合理|正确)|可信度|提出自己的(观点|看法)|发表.*(看法|见解)|表达效果|好在哪里|区分.*(事实|观点|写实|虚构)")),
    ("READ.PIRLS21.P1", "high", re.compile(r"提取|找出|找到|摘录|获取.*信息|检索|圈画|明确.*信息|显性信息|印象最深")),
    ("READ.PIRLS21.P2", "medium", re.compile(r"推断|推测|猜测|联系上下文|结合上下文|根据.*(线索|插图).*理解|理解.*词(语|句)的意思")),
    ("READ.PIRLS21.P3", "medium", re.compile(r"概括|主要内容|大意|中心|主旨|梳理|整合|比较|把握|体会|感受|领悟|理解|解释|复述|讲述.*(内容|故事)|人物形象|联系|关系|运用文本.*信息")),
]


READ_KNOW = re.compile(r"^(能说出|能列举|能说明.*(属于|是))")
READ_EXPR = re.compile(r"借鉴|写作|表达自己的观点|发表自己的意见|词句和段落|分类整理|口头和书面交流|获取资料|获取.*材料|设计并|合作探索")
READ_STRAT = re.compile(r"略读|浏览|默读|跨媒介阅读|多种媒介阅读|扩大阅读范围|阅读整本书")


def reading_dims(stmt):
    if not READ_OBJ.search(stmt):
        return None
    if READ_KNOW.match(stmt) or READ_EXPR.search(stmt):
        return None
    if READ_EXCL.search(stmt) and not re.search(r"评价|概括|提取|推断|理解", stmt):
        return None
    if READ_STRAT.search(stmt) and not any(p.search(stmt) for _, _, p in READ_DIMS):
        return {"dims": [], "confidence": None, "keywords": [], "type": "阅读策略与习惯",
                "why": "阅读方法或阅读习惯类，不对应具体理解过程"}
    hits = [(d, conf, pat.search(stmt).group(0)) for d, conf, pat in READ_DIMS if pat.search(stmt)]
    if not hits:
        return {"dims": [], "confidence": "low", "keywords": [], "why": "判为阅读类，但未命中认知维度关键词"}
    conf = hits[0][1] if len(hits) == 1 else "medium"
    if len(hits) > 2:
        conf = "low"
    return {"dims": [h[0] for h in hits], "confidence": conf, "keywords": [h[2] for h in hits],
            "why": "关键词：" + "、".join("「%s」→%s" % (h[2], h[0].split(".")[-1]) for h in hits)}


mon_rows = []
mstats = collections.Counter()
rstats = collections.Counter()
for c in CAPS:
    doc = c["standard"]["doc"]
    st, subj = stage_of(doc), subject_of(doc)
    g = c["grades"]
    row = {"id": c["id"], "doc": doc, "grades": g, "deprecated": c["status"]["deprecated"]}
    mstats["caps"] += 1
    if st == "HS":
        row.update({"domain": None, "confidence": None, "why": "普通高中不在国家义务教育质量监测范围"})
        mstats["hs"] += 1
    elif subj in DOMAIN_RULE:
        d, conf, why = DOMAIN_RULE[subj]
        tested = [x for x in (4, 8) if g["from"] <= x <= g["to"]]
        before = [x for x in (4, 8) if g["to"] < x and not tested]
        row.update({"domain": d, "confidence": conf, "why": why,
                    "testedGrades": tested,
                    "gradeNote": ("含监测年级" if tested else
                                  ("早于%s年级，可作为该年级测查的基础" % before[0] if before else "晚于八年级，不在监测年级"))})
        mstats["ce"] += 1
        mstats["mapped"] += 1
        mstats["conf_" + conf] += 1
        if tested:
            mstats["atTestedGrade"] += 1
        if subj == "语文":
            rd = reading_dims(c["statement"])
            if rd is not None:
                row["reading"] = {"framework": "READ.PIRLS21", **rd}
                rstats["reading"] += 1
                rstats["conf_" + str(rd["confidence"])] += 1
                for dd in rd["dims"]:
                    rstats[dd] += 1
            mstats["chinese"] += 1
    else:
        row.update({"domain": None, "confidence": None, "why": NO_DOMAIN.get(subj, "未列入监测学科领域")})
        mstats["ce"] += 1
        mstats["ce_unmapped"] += 1
    mon_rows.append(row)
write_jsonl("monitoring-domains.jsonl", mon_rows)
MON_STATS = (mstats, rstats)

# ===================================================================== 3. development pilot
TD = {it["id"]: it for it in FWS["task-demands"]["items"] if it["level"] == "任务要求"}

# (demand, 正则, 理由模板{kw}, 置信度, 学科 None=两科)
DEV_RULES = [
    # ---- 数学
    ("TD.COG.WM", r"两位数乘三位数|三位数除以两位数|两位数和三位数|三位数乘|多位数|(进行|计算).*(混合运算|四则运算)|竖式|两步|三步|多步|连加|连减", "任务含「{kw}」，计算中要同时保持中间结果和后续步骤", "high", "数学"),
    ("TD.COG.WM", r"口算|心算", "任务要求「{kw}」，不借助纸笔在头脑中保持数和中间结果", "medium", "数学"),
    ("TD.COG.SYM", r"字母表示|用字母|方程|式子|符号表示|数轴|用图形.*表示|表示.*关系", "任务要求「{kw}」，需要用符号或图式代替具体事物", "high", "数学"),
    ("TD.COG.REASON", r"推理|说明理由|说明.*道理|验证|猜想|规律|为什么|解释.*(结果|意义)|判断.*(是否|对错)", "任务要求「{kw}」，需要依据条件有条理地推出结论", "high", "数学"),
    ("TD.COG.SPATIAL", r"展开图|方位|方向|位置|平移|旋转|轴对称|对称|立体|长方体|正方体|圆柱|圆锥|不同方向|不同角度|观察.*物体|示意图|路线|互相平行|平行或垂直|平行线|垂直", "任务涉及「{kw}」，需要在头脑中表征或转换图形与位置关系", "high", "数学"),
    ("TD.COG.QUANT", r"估计|估算|估测|单位|千克|克|吨|米|厘米|毫米|千米|时间|时、分|元、角|面积|体积|容积|质量|量的多少", "任务涉及「{kw}」，需要对数量大小形成感觉并在单位间换算或比较", "medium", "数学"),
    ("TD.EF.INHIB", r"比较.*(分数|小数)|(分数|小数).*比较|(分数|小数).*大小", "任务要求比较分数或小数大小，需要压住按整数经验（数字越大越大）作答的直觉", "medium", "数学"),
    ("TD.CR.APPLY", r"实际问题|生活中|现实|真实情境|情境中|解决.*问题", "任务要求在「{kw}」中运用所学，需要把文字情境转化为数学问题", "high", "数学"),
    ("TD.COG.LANGIN", r"实际问题|情境中|真实情境|用数学语言描述", "任务以「{kw}」呈现，需要先读懂文字或口头叙述的条件", "medium", "数学"),
    ("TD.PH.FINE", r"画出|画图|绘制|作图|用直尺|量角器|三角尺|圆规|描出|补全", "任务要求「{kw}」，需要手部精细控制使用作图工具", "medium", "数学"),
    ("TD.CR.INQ", r"测量|调查|收集.*数据|整理成.*统计|实验|量一量|称出|称重", "任务要求「{kw}」，需要亲手获取数据或进行实际操作", "medium", "数学"),
    ("TD.EF.SHIFT", r"多种方法|不同方法|不同的方法|多种方式|不同的策略|转化", "任务要求「{kw}」，需要在不同表征或策略之间切换", "medium", "数学"),
    ("TD.EF.META", r"检验|验算|检查|反思|合理性|是否合理|合理解释", "任务要求「{kw}」，需要监控并检查自己的过程和结果", "high", "数学"),
    ("TD.COG.REASON", r"分类|随机现象|可能性", "任务涉及「{kw}」，需要确定标准或依据条件作出判断", "medium", "数学"),
    ("TD.CR.GEN", r"设计.*图案|设计一个|创造", "任务要求「{kw}」，需要自己生成方案", "medium", "数学"),
    ("TD.COG.EXPR", r"举例说明|说明|描述|表达|交流", "任务要求「{kw}」，需要把数学想法组织成语言表达出来", "medium", "数学"),
    # ---- 语文
    ("TD.EF.SUSTAIN", r"背诵|默写", "任务要求「{kw}」整篇作品，需要多次诵读、持续巩固", "high", "语文"),
    ("TD.PH.FINE", r"书写|写字|写好|硬笔|毛笔|笔顺|正确书写|端正|整洁", "任务要求「{kw}」，需要手部精细动作控制笔画", "high", "语文"),
    ("TD.COG.WM", r"拼读", "任务要求「{kw}」，需要在头脑中保持声母、韵母并拼合", "medium", "语文"),
    ("TD.COG.WM", r"复述|讲述.*(故事|内容|情节)|概括|主要内容|大意|缩写", "任务要求「{kw}」，需要在头脑中保持并整合较长的情节或信息", "medium", "语文"),
    ("TD.COG.INFER", r"推断|推测|猜测|联系上下文|结合上下文|根据.*语境|借助语境|理解.*意思|体会.*含义|言外之意", "任务要求「{kw}」，需要根据文本线索推出没有明说的意思", "high", "语文"),
    ("TD.COG.LANGIN", r"阅读|读过|读懂|整本书|说明性文字|文章|文本|作品|名著|新闻|非连续性文本", "任务以「{kw}」为对象，需要理解较长的书面语言材料", "medium", "语文"),
    ("TD.SE.PERSP", r"人物|角色|感受|心情|想法|情感|体验|作者.*(态度|观点|意图)|设身处地|换位|站在", "任务涉及「{kw}」，需要站在作者、人物或他人的立场理解想法与感受", "high", "语文"),
    ("TD.EF.META", r"评价|判断.*(真实|可信)|可信度|反思|修改|自我评价|检查|区分.*(事实|观点|材料|写实|虚构)", "任务要求「{kw}」，需要审视和检验信息或自己的表达", "high", "语文"),
    ("TD.CR.GEN", r"想象|联想|续写|续讲|创编|改写|变换|新鲜感|个性化|创意", "任务要求「{kw}」，需要生成新的内容或表达", "high", "语文"),
    ("TD.COG.EXPR", r"讲述|介绍|(口头|书面|语言)表达|表达(自己|交流)|进行表达|说出自己|写话|习作|写出|写.*(日记|书信|报告|方案)|陈述|发言|演讲|提出.*(看法|观点)|说清", "任务要求「{kw}」，需要把想法组织成连贯的口头或书面表达", "medium", "语文"),
    ("TD.EF.PLAN", r"方案|计划|设计|策划|安排|流程图", "任务要求「{kw}」，需要事先安排步骤和材料", "high", "语文"),
    ("TD.SE.COLLAB", r"讨论|交流|合作|小组|分享|倾听|与人|向他人|互相", "任务要求「{kw}」，需要与他人轮流发言、倾听和回应", "medium", "语文"),
    ("TD.CR.INQ", r"调查|搜集|收集|采访|观察|访谈|实地|考察", "任务要求「{kw}」，需要走出文本去观察、搜集材料", "medium", "语文"),
    ("TD.EF.INHIB", r"不出声|不指读", "任务要求默读时「{kw}」，需要压住出声读、用手指读的习惯", "medium", "语文"),
    ("TD.COG.REASON", r"分类.*理由|说明.*理由", "任务要求「{kw}」，需要确定标准并说明依据", "medium", "语文"),
    ("TD.SE.VALUE", r"家国情怀|爱国|革命|热爱|美好|崇敬|敬仰|向往", "任务涉及「{kw}」，需要体会并表达情感态度", "low", "语文"),
]
DEV_RULES = [(d, re.compile(p), t, c, s) for d, p, t, c, s in DEV_RULES]
for d, *_ in DEV_RULES:
    assert d in TD, d

RECALL = re.compile(r"^(能说出|能列举|能说明.*(属于|是))")
dev_rows = []
dstats = collections.Counter()
for c in CAPS:
    doc = c["standard"]["doc"]
    subj = subject_of(doc)
    if stage_of(doc) != "CE" or subj not in ("数学", "语文") or c["grades"]["to"] > 6:
        continue
    if c["status"]["deprecated"]:
        dstats["skippedDeprecated"] += 1
        continue
    stmt = c["statement"]
    dem = []
    recall = bool(RECALL.match(stmt))
    for d, pat, tmpl, conf, s in ([] if recall else DEV_RULES):
        if s != subj or any(x["demand"] == d for x in dem):
            continue
        m = pat.search(stmt)
        if m:
            dem.append({"demand": d, "dimension": TD[d]["parent"], "refs": TD[d]["anchors"],
                        "reason": tmpl.format(kw=m.group(0)), "confidence": conf, "keyword": m.group(0)})
    dem = dem[:3]
    dstats[subj] += 1
    dstats[subj + ("_tagged" if dem else "_none")] += 1
    for x in dem:
        dstats[x["demand"]] += 1
    dev_rows.append({"id": c["id"], "subject": subj, "grades": c["grades"], "statement": stmt,
                     "demands": dem,
                     "note": None if dem else ("事实性知识回忆（能说出/能列举），规则不标注发展维度要求" if recall else "规则未识别出突出的发展维度要求，待人工判断"),
                     "method": "关键词规则（tools/frameworks/build_mappings.py DEV_RULES）",
                     "status": "AI 草稿·待审"})
write_jsonl("development-pilot.jsonl", dev_rows)

# ===================================================================== 引用完整性
bad = []
for fw in FWS.values():
    for it in fw.get("items", []):
        refs = [m["to"] for m in it.get("maps", [])]
        for k in ("anchors", "casel", "crosswalk", "focus"):
            if isinstance(it.get(k), list):
                refs += it[k]
        for ref in refs:
            if ref not in ALL_IDS:
                bad.append((it["id"], ref))
for r in dev_rows:
    for x in r["demands"]:
        for ref in x["refs"] + [x["demand"], x["dimension"]]:
            if ref not in ALL_IDS:
                bad.append((r["id"], ref))
assert not bad, bad

print("literacy:", dict(LIT_STATS), "distinct", len(distinct))
print("monitoring:", dict(MON_STATS[0]), dict(MON_STATS[1]))
print("development:", dict(dstats))

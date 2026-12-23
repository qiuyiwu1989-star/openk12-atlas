# OpenK12 Atlas 2.0 候选发布说明与数据卡

计划发布日为 **2026 年 12 月 31 日**。本目录用于审阅开发候选；正式发布日期以项目发布记录为准。下载或引用时，在 GitHub 的此目录按 `y` 获取带提交号的永久链接。

## 从 1.12 迁移

两代数据沿用能力点稳定编号。1.12 读取 `anchors/` 时使用的 `discipline`、`stageHint` 和 `provenance`，在 2.0 的 `atlas/capabilities/` 分别对应 `subject`、`grades` 和 `standard`。2.0 前置关系的 `from` 为先学项、`to` 为后学项，分别对应旧版 `prerequisiteId` 和 `anchorId`。

<!-- generated:begin -->
| 统计项 | 1.12 | 开发候选 |
| --- | ---: | ---: |
| 全部能力编号（含弃用） | 5,990 | 7,696 |
| 有向前置关系 | 6,635 | 7,151 |

能力编号新增 1,706、移除 0、可比字段修订 277。本轮新弃用 41、恢复在用 0。候选共有 683 个弃用编号，其中 594 个无替代，其余 89 个指向在用编号。

有向关系新增 636、移除 120、原边可比字段修订 963。
<!-- generated:end -->

取用[逐项差异 JSON](changes.json)。`capabilities.added/removed` 按 ID 比对，`revised` 列出变化的可比字段；`newlyDeprecated/reactivated` 只记录状态跃迁。`deprecatedInventory` 是本候选全部弃用 ID，包含本轮之前就被弃用的条目。`replacementStatus` 为「无替代」时 `replacedBy` 明确为 `null`，已有引用可继续按原编号回查，升级程序应将待重选项交给使用者确认。

`relations.added/removed` 按有方向的 `(from, to)` 比对，两端对调会得到一删一增。`revised` 将同一条边的 `strength`、`kind`、`reason`、`signal` 变化逐字段列出。能力点对照涵盖学科、出处学科与页码、说法和年级段；旧版指纹没有课标原文全文和 2.0 配套内容，使用者应随新版本刷新量规、教材、诊断题等缓存。

固定基线来自 [`releases/1.12.json`](../../../releases/1.12.json) 和仓库中冻结的 [`edges/`](../../../edges/)。已核对 [1.12 发布提交](https://github.com/qiuyiwu1989-star/openk12-atlas/commit/b67b9b342fc3448dde76f18f9f7cd2cce9c1948a) 的 `edges` 树为 `9512c97560a31d38700478e34e774a1a2898914b`，与候选仓库的冻结目录相同。1.12 指纹只记了关系总数，复算另核对整套旧关系文件的 SHA-256。`candidate.inputFilesSha256` 覆盖本次比较的全部候选能力文件、关系文件和清单。两个文件集摘要均按相对路径排序，依次拼接路径的 UTF-8 字节、一个 NUL 和该文件 SHA-256 的 32 字节原值，再取整体 SHA-256。

## 数据卡

| 项目 | 内容 |
| --- | --- |
| 数据来源 | 义务教育各学科课程标准（2022 年版）、普通高中各学科课程标准（2017 年版 2020 年修订）和《中小学心理健康教育指导纲要》。以每条 `standard.doc`、`page`、`text` 核对原出处。 |
| 数据单位 | 每条能力档案用一个稳定 ID 表达学生可以展现的能力。前置关系记录有向的学习依赖，教材、发展、评估与诊断材料通过能力点编号关联。 |
| 起草与复核 | 团队与 AI 共同拆分、起草和交叉复核。配套内容是否公开由各数据集的审定状态决定，仓库含待审草稿。使用者优先读取公开接口和下载包。 |
| 总量口径 | `total` 含弃用，`live` 只计在用。当前分学科和学段覆盖见[数据清单](../../../atlas/manifest.json)和[进度看板](https://k12.chaoneng.net/atlas/status/)。看板进度衡量建设覆盖，不能代替教研审定。 |
| 适用与局限 | 支持课程检索、备课和研究对照。地区、教材版本和学生已有经验都会影响学习顺序；一次答错不足以确认某个孩子缺少哪一项前置。正式评价请结合教师观察和更多作答。 |
| 许可 | 数据库结构、ID、关系和清单采用 ODbL 1.0；项目自撰文本采用 CC BY-SA 4.0；课程标准原文的权利归原权利人。详见[许可](../../../LICENSE)。以上是候选阶段的许可；2.0 正式发布时拟改为数据 CC BY 4.0、代码 Apache 2.0，以发布时的 LICENSE 为准。 |

## 首页预览

候选首页把能力档案、老师工作台、学生学伴、区域教研和开发者入口放在首屏，沿用已有数据看板。[手机首屏](previews/home-mobile.jpg) · [桌面首屏](previews/home-desktop.jpg)。截图使用当时的公开接口和看板数据，实时覆盖以各自来源为准。

## 引用与复算

引用示例：超能教育（Chaoneng Education），《中国 K12 素养图谱 · OpenK12 Atlas》，2.0.0-dev，Git 提交 `<完整 SHA>`，能力点 `<ca_…>`，访问日期 `<YYYY-MM-DD>`。论文或产品使用多个能力点时可附编号清单。GitHub 的「Cite this repository」读取根目录的 [CITATION.cff](../../../CITATION.cff)。获取[公开接口与下载包](https://k12.chaoneng.net/api/)。

在完整仓库根目录运行以下命令。第一条重算并核对已提交的 JSON 和本页汇总；第二条测试含等量换边的迁移样例。

```sh
python3 tools/atlas/release_candidate.py --check
python3 -m unittest discover -s tools/atlas -p 'test_release_candidate.py'
```

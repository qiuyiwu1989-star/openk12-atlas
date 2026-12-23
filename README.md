# 中国 K12 素养图谱 · OpenK12 Atlas

**课标、教材、孩子的成长，放进同一个坐标。**

一张开放的中国 K12 图谱：把义务教育和普通高中课程标准逐字拆成能力点，写清楚**学到什么程度算会**、**学之前要先会什么**，并把教材、发展规律和区域监测对到同一套编号上，让教、学、评围绕每一个孩子对齐。

由 **浙江大学人工智能学院团队** 与 **超能教育** 发起，**杭州春芽实验学校** 共创试点。
响应《“人工智能+教育”行动计划》（教科信〔2026〕1号）提出的「提供学生知识、能力和素质图谱等公共产品，降低应用创新门槛」。

[在线浏览](https://k12.chaoneng.net) · [开放接口](https://k12.chaoneng.net/api/) · [数据下载](https://k12.chaoneng.net/api/v1/download/manifest.json) · [参与共建](#参与共建)

---

## 为什么做

课标告诉我们教什么，教材告诉我们用什么教，发展科学告诉我们孩子怎样长大。可这三样各说各的话：区里测出了问题，老师不知道下一节课改什么；每年的抽测内容不同，进步说不清；教育 AI 凭记忆「编」课标。

同一个孩子，在区级监测里被看见一次，在课堂任务里又被看见一次。这张图谱想做的，是把这两次「看见」连起来的共同语言。

## 结构：一个中心，三个来源，两个用途

| | | |
|---|---|---|
| **中心** | 能力点 | 一个孩子能做到的一件具体的事。编号发布后永不改变 |
| **来源** | 课标 · 应该学 | 课标原文、页码、学段、核心素养（主轴） |
| | 教材 · 用什么教 | 教材章节 → 知识点 → 能力点（建设中） |
| | 发展 · 能不能学 | 认知与语言、学习品质、社会情感、创造与实践、身心健康（建设中） |
| **用途** | 评 · 学到什么程度 | 表现证据、分级量规、常见卡点、与监测维度的对照 |
| | 学 · 下一步学什么 | 前置、后继、跨学科联系 |

## 现在有什么（2.0 开发版）

[数据清单](atlas/manifest.json)给出当前在用与弃用能力点、学科分布、关系总数和强弱关系数。[进度看板](https://k12.chaoneng.net/atlas/status/)显示量规、教材等各项覆盖情况。与 1.12 的逐编号变化及引用格式见[2.0 候选发布说明和数据卡](docs/releases/2.0-candidate/)。

> **AI 共创版**：内容由团队与 AI 共同起草和复核，尚未经过教研审定，请勿作为唯一依据。发现问题欢迎直接反馈。

## 三种取法

1. **数据下载**：[`/api/v1/download/`](https://k12.chaoneng.net/api/v1/download/manifest.json)，按学科分文件的 JSONL
2. **网络接口**：静态 JSON，允许跨域
   ```
   GET https://k12.chaoneng.net/api/v1/index.json                  总览
   GET https://k12.chaoneng.net/api/v1/capabilities/{编号}.json     单个能力点 + 前置 + 后继
   GET https://k12.chaoneng.net/api/v1/subjects/{学科}.json         某学科
   GET https://k12.chaoneng.net/api/v1/grades/{1-12}.json           某年级
   ```
3. **AI 工具接口**：让大模型在讲题、出题、评价时引用真实课标（已上线，只读，免密钥）
   连接地址 `https://k12.chaoneng.net/mcp`（远程 MCP，Streamable HTTP）；Claude Code：`claude mcp add --transport http openk12-atlas https://k12.chaoneng.net/mcp`

## 仓库结构

```
atlas/                 能力档案——唯一源头
  capabilities/*.jsonl   按学科，每行一个能力点
  relations.jsonl        前置与跨学科关系
  process/*.jsonl        AI 起草与复核的过程记录
  manifest.json          数量与文件清单
tools/atlas/           生成与检查：check_atlas.py（五道检查）、build_api.py（生成接口）
deploy/chaoneng/       部署到 k12.chaoneng.net
anchors/ edges/ …      1.x 历史数据（已冻结，只读）
```

本地运行：`python3 tools/atlas/check_atlas.py && python3 tools/atlas/build_api.py`（只需 Python 3.9+）。

## 原则

- **稳定**：编号永不改变、永不复用
- **可信**：每条都有出处；AI 共创版与审定版明确区分
- **尊重孩子**：只描述学习目标和一般规律，不包含学生数据，不用于给孩子打分排名
- **AI 记录，人判断**：符合《中小学生成式人工智能使用指南》

## 参与共建

- **老师和教研员**：标记问题、提出修改、参与学科审定
- **学校和区域**：成为试点或共建单位
- **开发者**：接入、反馈、贡献工具（欢迎 Issue 和 Pull Request）
- **研究者**：学习进阶、课标结构、教育大模型评测

## 许可

2.0 的数据和文本采用 [CC BY 4.0](LICENSES/CC-BY-4.0.txt)，代码采用 [Apache 2.0](LICENSES/Apache-2.0.txt)：可以商用和改编，注明出处即可。课标原文版权归原发布机构。1.x 数据集继续按原许可（ODbL 1.0 + CC BY-SA 4.0）。范围和例外见 [LICENSE](LICENSE)。

## 致谢

浙江大学人工智能学院团队 · 超能教育 · 杭州春芽实验学校

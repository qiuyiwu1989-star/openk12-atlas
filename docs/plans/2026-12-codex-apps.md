# OpenK12 Atlas · 2.0 应用开发计划（交给 Codex 执行）

> 写给：Codex（执行方）。发起：负责人邱懿武。起草：Claude（负责审定内容、审代码、部署上线）。
> 时间：2026-12-01 → 2026-12-31（12-31 发布 2.0）。预算：Codex 约 100 亿 token，够用，不必省；但每一步都要可验收。

## 0. 一句话

数据已经厚了：7,043 个能力点，每个大多有三级量规、课堂小诊断（两套）、样例作答、学伴追问、英文说法、教材课时、搜索说法。
**这一个月把它变成老师、学生、家长、区域教研、开发者真正每天用的东西。** 另外，作为「第三家模型」，把 MiMo 没写完、没复核到的内容补齐、查一遍。

---

## 1. 先读这些（半小时）

| 读什么 | 在哪 |
|---|---|
| 项目定位和 2.0 目标 | `README.md`、`SPEC.md`、`DECISIONS.md` |
| 能力档案（唯一数据源） | `atlas/`：`capabilities/*.jsonl`、`relations.jsonl`（前置）、`related.jsonl`（同主题相关）、`rubrics/`、`companion/diagnostics.jsonl`（第一套）、`companion/diagnostics-2.jsonl`（第二套）、`companion/probes.jsonl`、`samples/anchors.jsonl`、`i18n/en.jsonl`、`i18n/search-terms.jsonl`、`textbooks/lessons.jsonl` + `mappings/lesson-capabilities.jsonl`、`mappings/development-*.jsonl`、`frameworks/` |
| 公开接口（应用只读它） | 线上 `https://k12.chaoneng.net/api/v1/`，生成器 `tools/atlas/build_api.py`，说明页 `tools/atlas/api-index.html` |
| 能力点网页 | `tools/atlas/build_pages.py`（`https://k12.chaoneng.net/atlas/<编号>/`） |
| 现有四个应用 | `apps/teacher`、`apps/monitoring`、`apps/portfolio`、`apps/companion`；打包 `tools/atlas/build_apps.py`；发布 `deploy/chaoneng/deploy-apps.sh` |
| 设计系统 | `web/design/oka.css`、`oka.js`、`index.html`（规范页，顶栏页脚从这里取） |
| AI 工具接口（MCP） | `mcp-atlas/server.py`（线上 `/mcp`，6 个只读工具） |
| 检查 | `python3 tools/atlas/check_atlas.py`（五道检查，不过不许合并） |

单个能力点接口 `/api/v1/capabilities/<编号>.json` 里已有：`statement`、`grades`、`assess.levels / pitfalls / evidence / monitoring`、`prerequisites`、`next`、`related`、`companion`（追问）、`diagnostics`、`diagnostics2`、`samples`、`lessons`（教材课时，只含核心课）、`en`、`searchTerms`、`development`、`standard`（课标原文和页码）。

**状态**：只有 `AI 共创版·已交叉审定`、`AI 共创版·已按审定修订` 两种可以显示给用户。`…草稿·待审`、`AI 共创版·待审` 一律不显示。接口已经按这个过滤；你自己从 `atlas/` 读数据时也要过滤。

---

## 2. 红线（任何任务都适用）

1. **不改 `atlas/` 里已审定的内容。** 要新增或修改内容，走第 5 节的「起草 → 换家审」流程；永远不要把自己写的内容直接标成「已审定」。能力点编号永不改、永不复用。
2. **不存学生数据到服务器，不做账号。** 课堂记录、作答只存在使用者自己的浏览器（localStorage / IndexedDB），可导出导入文件。示例里的学生一律虚构。
3. **不给孩子贴标签。** 不出现「差生」「能力低」这类词；发展维度只描述任务要求，不评价孩子；家长端不做排名。
4. **不加外部资源。** 不用 Google Fonts、外部 CDN、统计脚本、第三方登录。全部自托管，中国大陆打开要快。
5. **独立开源项目风格。** 用 `web/design/` 设计系统，页面不出现超能、永乐品牌；简体中文，写给人看，少术语、不露编号以外的内部代码。
6. **应用里不在浏览器调用大模型接口**（没有密钥可放）。需要 AI 的地方，给「复制提示词」或「用 MCP 连本图谱」的说明。
7. **不碰服务器上的其他站点和 nginx 全局配置；不把任何密钥写进仓库。**
8. **一件事一个分支、一个 PR**，不直接推 main，不自己部署生产。合并和上线由 Claude 审完执行（见第 6 节）。

---

## 3. 应用开发任务

优先级：P0 必须在 12-31 前上线；P1 争取上线；P2 有余力再做。每个任务写清了「验收」，做到才算完。

### 阶段一（12-01 → 12-10）：老师马上能用

**A1 · 课时备课包（按教材找）P0** — 新应用 `/apps/lesson/`
- 用户：一线老师。场景：明天上哪一课，打开就知道这一课要学会什么、怎么看学生会没会。
- 做什么：选 学段 → 学科 → 出版社 → 册 → 单元 → 课，显示这一课对应的能力点（核心 / 部分涉及），每个能力点给：大白话说法、三级量规、常见卡点、两套诊断题、样例作答、学伴追问、前置（「学生卡住先回哪」）。
- 一键生成 **「课堂诊断单」**：A4 打印，第一页是给学生的题（选这一课核心能力点的诊断题，不超过一页），第二页是教师版（答案 + 每个错误选项对应的卡点和该回到的前置）。
- 数据：需要先给接口加教材目录。在 `build_api.py` 里新增 `/api/v1/lessons/index.json`（学段 / 学科 / 出版社 / 册 / 单元 / 课的树，只含有审定标注的课）和 `/api/v1/lessons/<册>.json`（这一册每课的能力点，含 main / part），并加进下载包和接口说明页。
- 验收：215 册都能选到；随机抽 20 课，页面内容和 `lesson-capabilities.jsonl` 一致；诊断单在 Chrome 打印预览里正好一页、不截字；手机能用；没有标注的课给出「这一课还没对上能力点」而不是空白。

**A2 · 单元前测 / 后测 P0** — 并入 `/apps/teacher/`
- 选一个单元（或手选若干能力点）→ 前测用第一套诊断题，后测用第二套（没有第二套的能力点，用第一套的另一道题或标明「暂无第二套」）→ 打印或屏幕展示。
- 老师录入每个学生的选项（只存本地）→ 自动汇总：每道题选各项的人数、每个错误选项对应的卡点、全班最该回到的前置能力点 → 前后测对比图。
- 导出 CSV；导入恢复；清空本地数据要二次确认。
- 验收：用 30 个虚构学生的示例数据跑通全流程；关掉浏览器再打开数据还在；导出再导入完全一致。

**A3 · 教师工作台 v2 P1** — `/apps/teacher/`
- 把 A1、A2 的入口并进工作台首页；给学生作品打量规时，在三级描述旁边并排显示「样例作答」（每一级长什么样），老师点哪级就记哪级（本地）。
- 验收：从「选课 → 备课 → 诊断 → 打分 → 看汇总」一条线走通，不跳出工作台。

**A4 · 学伴「往回找」完整流程 P0** — `/apps/companion/` 升级
- 学生做一道诊断题 → 选错 → 按该错误选项的 `prereq` 跳到前置能力点的诊断题 → 一路往回，直到找到「会的地方」 → 给出一条补救路线（从会的地方往上走），每一步配学伴追问和「卡住时先退回哪」。
- 给超能同学等第三方接入：写清楚 JSON 协议（输入：能力点编号和学生选项；输出：下一题 / 路线），附 20 行以内的接入示例；同一套逻辑写成一个零依赖的 JS 模块，供网页和小程序复用。
- 验收：在数学、语文、科学各挑 5 个有前置链的能力点演示，路线不绕圈（遇到环要能停）、不超过 6 步；没有诊断题的前置能力点要优雅跳过。

### 阶段二（12-10 → 12-20）：区域、家长、开发者

**B1 · 监测结果翻译器 v2 P0** — `/apps/monitoring/`
- 场景：区域教研（如杭州上城区）拿到国家质量监测结果，想知道「该教什么、怎么教」。
- 输入：手填或上传 CSV（监测领域、年级、薄弱指标）。输出：对应能力点 → 在哪些教材课时教 → 量规、卡点、诊断题 → 一份可打印的「教研改进建议」（按年级、按学科分节）。
- 验收：用五年级阅读「作出评价」和八年级数学两个示例跑通；打印版 3 页以内；每条建议都能点回能力点原页。

**B2 · 家长版「这学期学什么」P1** — 新应用 `/apps/parent/`
- 选年级 + 教材版本 → 本学期每个单元要学会的能力点（只用大白话，不用课标术语）+ 在家可以和孩子聊的 3 个问题（学伴追问）+ 「孩子卡住了，先回到哪」。
- 不做打分、不做排名、不出现「落后」类字样。
- 验收：小学一年级上册到九年级下册的人教版都能出；请两位不懂教育的人读一遍，能说出「这个单元学什么」。

**B3 · 学习路径 / 补救路线图 P1** — 新应用 `/apps/path/`（或并入 3D/2D 图谱）
- 选一个目标能力点 → 画出它的前置链（可折叠、可打印），每条边标「必须先会 / 建议先会」和「教材顺序相符 / 相反」；点任一节点看它的诊断题。
- 明确提示：前置关系是 AI 共创版，尚未全部经第三方审定。
- 验收：任意能力点 2 秒内出图；200 个节点以上自动只显示最近三层。

**B4 · 开发者套件 P0**
- `docs/api/openapi.yaml`（OpenAPI 3.1，覆盖 `/api/v1` 全部端点，含 A1 新增的 lessons）。
- 零依赖 SDK：`sdk/js/`（ES 模块，浏览器和 Node 都能用）、`sdk/python/`（只用标准库），带测试和 README 示例。
- MCP 扩展：在 `mcp-atlas/server.py` 新增只读工具 `get_diagnostics`、`get_samples`、`find_by_lesson`，`search_capabilities` 支持搜索说法；更新 `/mcp` 说明页。
- 验收：SDK 的示例脚本对线上接口跑通；MCP 自检（`mcp-atlas/check.py`）全过；OpenAPI 能被 Swagger 校验通过。

**B5 · 数据下载包 P1**
- 每学科一张 CSV 和一份 Excel（能力点 + 量规 + 诊断题 + 样例 + 教材课时，只含已审定内容），加数据字典（每列什么意思）和版本号；发布到 `/api/v1/download/tables/`。
- 验收：Excel 打开不乱码；行数和接口一致；数据字典覆盖每一列。

### 阶段三（12-20 → 12-31）：2.0 发布

**C1 · 2.0 首页、文档站、发布说明 P0**
- 首页突出五个入口（能力档案 / 老师 / 学生学伴 / 区域教研 / 开发者）和真实数字（从 `manifest.json` 和看板读，不手写）。
- `CHANGELOG.md`、2.0 发布说明、数据卡（数据从哪来、怎么审、局限）、引用格式（`CITATION.cff`）。
- 验收：所有数字自动生成；手机首屏能看到五个入口。

**C2 · GitHub 共建 P1**
- issue / PR 模板（标错、建议新能力点、建议前置关系、应用问题）；更新 `CONTRIBUTING.md`；整理 20 个「新手可做」的 issue 草稿（发 issue 需负责人授权 GitHub 后再发）。
- 网站「这一条有问题」标错入口 → 一键生成对应 issue 的内容。

**C3 · 全站质量 P0**
- Playwright 端到端测试覆盖所有应用的主流程；链接检查（全站无 404）；手机、平板、桌面三种宽度截图；无障碍基本项（键盘可用、对比度、图片替代文字）；性能预算（首屏 < 1 MB，搜索索引按需加载）。
- 验收：测试脚本进 `tests/e2e/`，一条命令能跑；附一份结果报告。

---

## 4. 内容任务（Codex 作为「第三家模型」，可与第 3 节并行）

规矩：MiMo、Claude 写过的内容由别家审；**Codex 写的内容由 Claude 审，Codex 可以审 MiMo 和 Claude 写的内容。** 详细格式见第 5 节。

**K1 · 补齐没写完的内容（Codex 起草，Claude 审）P0**
提示词和格式直接沿用 `tools/atlas/mimo/draft.py` 里的各任务说明（同样的长度、结构、不出「如图」等要求）。

| 内容 | 还差 | 写到哪 |
|---|---|---|
| 高中课堂小诊断 | 1,022 个能力点 | `atlas/companion/diagnostics.jsonl` |
| 义务段第二套诊断题 | 3,084 | `atlas/companion/diagnostics-2.jsonl` |
| 义务段发展标注 | 3,704 | `atlas/mappings/development-mimo.jsonl`（文件名沿用，draftedBy 写 codex） |
| 搜索说法 | 1,876 | `atlas/i18n/search-terms.jsonl` |
| 高中学伴追问 | 3,279 | `atlas/companion/probes.jsonl` |
| 26 道写了「如图」却没有图的诊断题 | 26 | 起草改写版，放 `atlas/companion/proposals/no-figure.jsonl`，由 Claude 审后替换 |

先做义务段（小学、初中），再做高中。

**K2 · 盲答诊断题 P0**：不看答案自己做 —— 高中诊断题 2,513 道选择题、第二套 677 道。输出格式同 `atlas/companion/diag-blind.jsonl`（`tools/atlas/mimo/blind_diag.py` 的结果格式），写到 `atlas/quality/reviews/codex-blind-*.jsonl`。只给结论，不改题。

**K3 · 复核 Claude 改过、还没换家看过的内容 P1**：共约 7,700 条 —— 样例作答 1,912、教材课时标注 1,385、学伴追问 1,197、英文说法 1,257、高中诊断题 1,005、第二套诊断题 366、搜索说法 577、发展标注 18、量规 4。范围：status 为「AI 共创版·已按审定修订」、reviewedBy 为 claude、没有 `recheck` 字段、也不在 `atlas/quality/reviews/mimo-recheck.jsonl` 里有结论的条目（提示词和写法规定见 `tools/atlas/mimo/review_claude.py --scope revised`，那里写了三级量规等「规定写法不算问题」的说明，照用，否则会误报一大片）。结论写 `atlas/quality/reviews/codex-recheck.jsonl`，只给结论不改内容。

**K4 · 旧前置关系换家审（等负责人）P0，但有前置条件**：MiMo 9 月写的 6,635 条前置还没换家审，其中 274 条和教材顺序相反（`atlas/quality/textbook-order.jsonl`）。**必须先等负责人审完 50 道标准答案**（`atlas/quality/gold-sample.json`），Codex 先在这 50 道上答，一致率的 95% 置信下限 ≥ 80% 才能全量跑（`tools/atlas/quality/agreement.py`）。没达到就停，报告分歧在哪。

**K5 · 卡点诊断评测集 P2**：从已审定的诊断题生成「给出题目和学生选的错误选项 → 判断卡在哪、该回到哪个前置」的评测题，用来评估 AI 学伴；放 `bench/diagnosis/`，附评分脚本和说明。

---

## 5. 数据格式约定（内容任务必须遵守）

- **Codex 起草的内容**：同原文件的字段结构，`"status": "Codex 草稿·待审"`、`"draftedBy": "codex-<模型名>"`。追加写，不改别人的行。
- **Codex 审别人的内容**：只写结论文件 `atlas/quality/reviews/codex-<批次>.jsonl`，每行 `{"kind","id","verdict":"pass|revise","problems":[…],"suggest":"…","reviewedBy":"codex-<模型名>"}`。不直接改被审的内容，由 Claude 裁决：成立就改，不成立写明理由（做法同 `atlas/quality/recheck/`）。
- 每批内容单独一个 PR，PR 里写：多少条、抽 10 条给人看、自检结果（结构、长度、禁用词「如图 / 听录音」、编号都存在）。
- 跑完 `python3 tools/atlas/check_atlas.py` 必须全过。

---

## 6. 怎么交付

1. 每个任务一个分支 `codex/<任务号>-<短名>`，一个 PR，标题用中文写清做了什么。
2. PR 描述必须有：做了什么（三句话以内）；怎么验收（逐条对第 3、4 节的验收标准打勾）；截图（手机和桌面各一张）；本地怎么预览（命令）；有没有改到 `atlas/`、`deploy/`。
3. Claude 审 PR：代码和页面看一遍，内容类按第 5 节审定；通过后合并并用 `deploy/chaoneng/deploy-*.sh` 上线，线上核对后回复 PR。
4. 每周五交一份周报（中文，一页）：本周合并了什么、线上地址、遇到的问题、下周计划。
5. 卡住超过半天、或要改红线以内的东西，先在 PR 里提问，不要自己绕过去。

## 7. 时间表

| 时间 | 应用 | 内容 |
|---|---|---|
| 12-01 → 12-10 | A1 课时备课包、A2 前后测、A4 学伴往回找（A3 有余力） | K1 义务段部分、K2 盲答 |
| 12-10 → 12-20 | B1 监测翻译器 v2、B4 开发者套件（B2、B3、B5 有余力） | K1 高中部分、K3 复核；K4 等标准答案 |
| 12-20 → 12-31 | C1 首页和发布、C3 全站质量（C2 有余力） | K5（可选）；收尾所有内容 PR |
| 12-31 | 2.0 发布 | |

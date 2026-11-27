# atlas/ —— 能力档案（2.0 起的唯一源头）

网站、数据下载、接口都从这里生成；不要在别处另存一份。

- `capabilities/<学科>.jsonl`：每行一个能力点。字段：`id` `statement` `subject` `grades` `kind` `domain`，
  `standard`（课标来源：文件、页码、学段、原文、核心素养），`textbook`（教材来源，建设中），
  `development`（发展来源，建设中），`assess`（表现证据、量规、卡点、对话提问），`status`。
- `relations.jsonl`：`from` 是 `to` 的前置。`strength` 为 hard（必须先会，只在数学、物理）或 soft（最好先会）；
  被确定性规则降级的写在 `downgraded` 里。
- `process/<学科>.jsonl`：1.x 时期 AI 起草、复核、修补的过程记录，按编号对应，只供追溯。
- `manifest.json`：数量与文件清单；`rules-report.json`：迁移时三条确定性规则的结果。

改动后运行 `python3 tools/atlas/check_atlas.py`，五道检查全部通过才能发布。

本目录由 `tools/atlas/build_atlas.py` 从 1.x 数据一次性迁移而来（2026-11-27）。迁移后直接编辑这里，
不要再重跑迁移脚本，否则会覆盖改动。

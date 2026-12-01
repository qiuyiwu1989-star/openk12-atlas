# OpenK12 Atlas Python SDK

`openk12_atlas.py` 只用 Python 3.9 及以上版本的标准库。将它复制到脚本同目录，即可读取公共能力档案、教材和数据下载。

## 用能力点备课

从仓库根目录运行线上示例。它会搜索常用说法，读取一份能力档案并输出诊断题数。

```sh
python3 sdk/python/example.py
```

```python
from openk12_atlas import Atlas

atlas = Atlas()
for hit in atlas.search("带余除法", 3):
    cap = atlas.capability(hit["id"])
    items = (cap.get("diagnostics") or {}).get("items", [])
    print(cap["statement"], len(items))
```

## 可用方法

| 方法 | 返回 |
| --- | --- |
| `index()` | 版本、在用条数、学科与本部署已发布的端点 |
| `capability(id)` | 完整能力档案，含已公开的诊断、样例、教材和前置 |
| `subject(slug)`、`grade(1…12)` | 学科或年级目录，条目在 `items` |
| `search(query, limit=20)` | 在用能力点的索引记录，含 `id`、`statement`、`subject` 等字段 |
| `lessons()`、`volume(book_id)` | A1 教材目录和一册各课的核心、部分涉及能力点 |
| `path(id)` | B3 前置路线、节点和边 |
| `monitoring()` | B1 监测目录 |
| `tables()`、`table(slug, format)` | B5 分学科数据字典和二进制下载，格式可选 csv 或 xlsx |
| `manifest()` | 数据清单 |
| `download(filename)` | 原始下载文件的 `bytes`，例如 `relations.jsonl`、`capabilities/math.jsonl` 或 A1 的 `lessons.zip` |

搜索词匹配说法、编号、学科及常用搜索词。每个客户端首次搜索时下载索引，后续搜索复用它。不同部署可从 `atlas.index()["endpoints"]` 读取其发布的端点。HTTP 错误使用 `urllib.error.HTTPError` 的 `code`，网络错误使用 `urllib.error.URLError`，默认请求超时为 30 秒。

## 本地复测

将已有静态 API 服务的地址传给示例，它会在支持 A1 时继续读取教材目录和具体课时。测试使用标准库 unittest，可离线执行。

```sh
python3 sdk/python/example.py http://127.0.0.1:8000/api/v1/
python3 sdk/python/test_atlas.py
```

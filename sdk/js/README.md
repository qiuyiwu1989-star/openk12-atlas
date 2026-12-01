# OpenK12 Atlas JavaScript SDK

`atlas.mjs` 是独立的 ES 模块。在浏览器或 Node.js 18 及以上版本中直接导入即可，使用原生 `fetch` 读取公共接口。

## 用能力点备课

从仓库根目录运行示例。它会从线上按常用说法搜索，读取一份能力档案并输出诊断题数。

```sh
node sdk/js/example.mjs
```

把模块复制到网页同目录，即可从同源部署的图谱读取相同数据。以下示例适用于部署在图谱站点上的页面。

```html
<script type="module">
  import {Atlas} from './atlas.mjs';
  const atlas = new Atlas(new URL('/api/v1/', location.origin).href);
  const [hit] = await atlas.search('带余除法', 1);
  if (hit) {
    const cap = await atlas.capability(hit.id);
    console.log(cap.statement, cap.diagnostics?.items ?? []);
  }
</script>
```

## 可用方法

| 方法 | 返回 |
| --- | --- |
| `index()` | 版本、在用条数、学科与本部署已发布的端点 |
| `capability(id)` | 完整能力档案，含已公开的诊断、样例、教材和前置 |
| `subject(slug)`、`grade(1…12)` | 学科或年级目录，条目在 `items` |
| `search(query, limit = 20)` | 在用能力点的索引记录，含 `id`、`statement`、`subject` 等字段 |
| `lessons()`、`volume(bookId)` | A1 教材目录和一册各课的核心、部分涉及能力点 |
| `path(id)` | B3 前置路线、节点和边 |
| `monitoring()` | B1 监测目录 |
| `tables()`、`table(slug, format)` | B5 分学科数据字典和二进制下载，格式可选 csv 或 xlsx |
| `manifest()` | 数据清单 |
| `download(filename)` | 原始下载文件的 `Uint8Array`，例如 `relations.jsonl`、`capabilities/math.jsonl` 或 A1 的 `lessons.zip` |

搜索词匹配说法、编号、学科及常用搜索词。每个客户端首次搜索时下载索引，后续搜索复用它。在不同版本的部署上，先用 `index()` 的 `endpoints` 判断新端点是否已经提供。模块通过 Promise 返回读取结果，HTTP 错误抛出带 `status` 的 `AtlasHTTPError`。跨域网页需要接口服务器允许该来源，使用同源部署也可直接读取。

## 本地复测

将已有静态 API 服务的地址传给示例，它会在支持 A1 时继续读取教材目录和具体课时。下面的离线测试使用 Node 自带测试运行器。

```sh
node sdk/js/example.mjs http://127.0.0.1:8000/api/v1/
node --test sdk/js/atlas.test.mjs
```

// node tests/api/check-contract.cjs [构建产物 api/v1 目录]
// 仅验收需可加载 @apidevtools/swagger-parser 12 与 ajv 8。两个 SDK 与 MCP 服务均无此依赖。
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const SwaggerParser = require('@apidevtools/swagger-parser');
const Ajv = require('ajv/dist/2020');

async function run() {
  const spec = path.resolve(__dirname, '../../docs/api/openapi.yaml');
  const api = await SwaggerParser.validate(spec);
  const dir = process.argv[2];
  console.log('Swagger Parser 已验证 %s 个路径。', Object.keys(api.paths).length);
  if (!dir) return;

  const ajv = new Ajv({strict:false});
  const routes = Object.entries(api.paths).map(([name, operation]) => {
    const [media, content] = Object.entries(operation.get.responses['200'].content)[0];
    const pattern = name.split(/(\{[^}]+\})/).map(part =>
      part.startsWith('{') ? '[^/]+' : part.replaceAll('.', '\\.')).join('');
    const schema = content['x-line-schema'] || content.schema;
    return {name, media, pattern:new RegExp('^'+pattern+'$'), validate:schema && ajv.compile(schema)};
  });
  const seen = new Set();
  let files = 0, lines = 0;
  function visit(folder, prefix) {
    for (const entry of fs.readdirSync(folder, {withFileTypes:true})) {
      const url = prefix+'/'+entry.name, file = path.join(folder,entry.name);
      if (entry.isDirectory()) { visit(file,url); continue; }
      const route = routes.find(r => r.name === url) || routes.find(r => r.pattern.test(url));
      assert.ok(route, '未记录的路径 '+url);
      seen.add(route.name); files++;
      const data = fs.readFileSync(file);
      if (route.media === 'application/zip' || file.endsWith('.xlsx')) {
        assert.equal(data.readUInt32LE(0), 0x04034b50, url);
        continue;
      }
      if (route.media === 'text/csv') {
        assert.deepEqual(data.subarray(0,3), Buffer.from([0xef,0xbb,0xbf]),url);
        continue;
      }
      const text = data.toString('utf8');
      const records = route.media === 'application/x-ndjson' ? text.split('\n').filter(Boolean) : [text];
      if (route.media === 'application/x-ndjson') lines += records.length;
      for (const [i,row] of records.entries()) {
        if (!route.validate(JSON.parse(row))) throw Error(url+' 记录 '+(i+1)+' '+ajv.errorsText(route.validate.errors));
      }
    }
  }
  visit(dir,'');
  assert.deepEqual(routes.filter(r => !seen.has(r.name)).map(r => r.name), [], '缺少实际文件的路径');
  console.log('通过 %s 份实际文件、%s 行 JSONL。',files,lines);
}
run().catch(error => { console.error(error); process.exitCode=1; });

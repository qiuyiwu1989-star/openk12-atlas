const assert = require('node:assert/strict');
const {chromium} = require('playwright');

(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
  try {
    const page = await browser.newPage();
    const writes = [];
    page.on('request', req => {if (!['GET','HEAD'].includes(req.method())) writes.push(req.method());});
    await page.goto(new URL('/apps/portfolio/', process.argv[2]).href);
    await page.locator('#sheet').getByText('示例，非真实学生', {exact:true}).waitFor();
    await page.locator('#gen summary').click();
    const records = [{student:'虚构验收同学', capId:'ca_26TqD3kA', statement:'笔算乘除法', subject:'数学',
      grades:{from:3,to:4}, date:'2026-12-01', level:2, note:'虚构的课堂观察'}];
    await page.locator('#file').setInputFiles({name:'class.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({records}))});
    await page.locator('#who').selectOption('虚构验收同学');
    await page.locator('#sheet h2').filter({hasText:'虚构验收同学'}).waitFor();
    await page.getByText('虚构的课堂观察',{exact:false}).waitFor();
    await page.locator('#back').click();
    await page.locator('#sheet').getByText('示例，非真实学生', {exact:true}).waitFor();
    assert.deepEqual(writes, []);
    console.log('虚构课堂记录本地导入、成长档案、回到示例均通过。');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});

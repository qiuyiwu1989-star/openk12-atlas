// 运行前先构建 API 与应用并启动本地预览，确保 Node 可以加载 playwright。
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const os = require('node:os');

async function run() {
  const base = process.env.ATLAS_BASE_URL || 'http://127.0.0.1:8000';
  const dir = await fs.mkdtemp(path.join(os.tmpdir(),'atlas-unit-'));
  const key = 'ok12.teacher.unit.v1';
  const shots = process.env.ATLAS_SCREENSHOTS;
  const errors = [], writes = [], rubricBundles = [];
  const cold = await chromium.launch();
  try {
    for (const width of [390,1280]) {
      const fresh = await cold.newContext({viewport:{width,height:844}});
      const page = await fresh.newPage();
      await page.goto(base+'/apps/teacher/',{waitUntil:'networkidle'});
      const entries = await page.evaluate(() => [...performance.getEntriesByType('navigation'),...performance.getEntriesByType('resource')]
        .map(r => ({path:new URL(r.name).pathname,bytes:r.encodedBodySize})));
      assert.ok(entries.every(r => !r.path.endsWith('/data/rubrics.json')));
      const bytes = entries.reduce((sum,r) => sum + r.bytes,0);
      assert.ok(bytes>0 && bytes<1000000,'首次导航超出 1 MB：'+bytes);
      console.log('教师首访',width+'px',entries.length+' 个请求',bytes+' 字节');
      await fresh.close();
    }
  } finally { await cold.close(); }
  let context;
  async function open() {
    context = await chromium.launchPersistentContext(dir, {viewport:{width:1280,height:860}});
    const page = await context.newPage();
    page.on('pageerror',e => errors.push(e.message));
    page.on('request',r => {
      if (!['GET','HEAD'].includes(r.method())) writes.push(r.method());
      if (new URL(r.url()).pathname.endsWith('/data/rubrics.json')) rubricBundles.push(r.url());
    });
    await page.goto(base+'/apps/teacher/');
    const link = page.getByRole('link',{name:/进入单元前测与后测/});
    if (await link.isVisible()) await link.click();
    else {
      await page.getByRole('button',{name:'单元前后测',exact:true}).click();
      await page.frameLocator('iframe[title="单元前后测"]').locator('#assessment-title').waitFor({state:'attached'});
      await page.goto(base+'/apps/teacher/unit-tests/');
    }
    return page;
  }
  const state = page => page.evaluate(k => JSON.parse(localStorage.getItem(k)),key);
  async function clear(page) {
    let confirmations = 0;
    const accept = async d => { confirmations++; await d.accept(); };
    page.on('dialog',accept); await page.locator('#clear').click(); page.off('dialog',accept);
    assert.equal(confirmations,2); assert.equal(await state(page),null);
  }
  try {
    let page = await open();
    await page.locator('#demo').click();
    await page.locator('#summary table').waitFor();
    let db = await state(page);
    assert.equal(db.size,30);
    for (const p of ['pre','post']) {
      const values = Object.values(db.responses[p]);
      assert.ok(values.length > 0);
      assert.ok(values.every(map => Object.keys(map).length === 30));
    }
    const printed = await page.locator('#paper').innerText();
    await page.locator('#post').click();
    assert.notEqual(await page.locator('#paper').innerText(),printed);
    await page.locator('#student').selectOption('30');
    await page.locator('#entry select').first().selectOption('D');
    await page.locator('#present').click();
    assert.equal(await page.locator('#summary').isVisible(),false);
    await page.keyboard.press('Escape');
    await page.emulateMedia({media:'print'});
    assert.equal(await page.locator('#paper').isVisible(),true);
    assert.equal(await page.locator('#summary').isVisible(),false);
    await page.emulateMedia({media:'screen'});
    db = await state(page);
    const [file] = await Promise.all([page.waitForEvent('download'),page.locator('#save').click()]);
    const csv = await fs.readFile(await file.path(),'utf8');
    assert.ok(csv.includes('"作答","30"'));
    await context.close(); context=null;
    page = await open();
    await page.locator('#summary').waitFor();
    assert.deepEqual(await state(page),db);
    page.once('dialog',d => d.dismiss());
    await page.locator('#clear').click();
    assert.deepEqual(await state(page),db);
    await clear(page);
    await page.locator('#restore').setInputFiles({name:'班级.csv',mimeType:'text/csv',buffer:Buffer.from(csv)});
    await page.locator('#summary').waitFor();
    assert.deepEqual(await state(page),db);
    await page.locator('#restore').setInputFiles({name:'坏.csv',mimeType:'text/csv',buffer:Buffer.from('坏数据')});
    await page.getByRole('status').filter({hasText:'操作未完成'}).waitFor();
    assert.deepEqual(await state(page),db);
    await page.locator('#post').click();
    if (shots) {
      await fs.mkdir(shots,{recursive:true});
      await page.locator('#summary').evaluate(node => window.scrollTo(0,scrollY + node.getBoundingClientRect().top - 80));
      await page.screenshot({path:path.join(shots,'desktop.png')});
    }
    await page.setViewportSize({width:390,height:844});
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    if (shots) {
      await page.evaluate(() => scrollTo(0,0));
      await page.screenshot({path:path.join(shots,'mobile.png')});
    }
    const snapshot=structuredClone(db);
    const question=snapshot.questions.find(q=>q.pre?.type==='choice');
    const wrong=Object.keys(question.pre.options).find(k=>k!==question.pre.answer);
    question.prerequisites={ca_test0001:'候选一',ca_test0002:'候选二'};
    question.pre.distractors[wrong]={why:'可能看漏条件',prereq:['ca_test0001','ca_test0002']};
    snapshot.responses.pre[question.id]={1:wrong};
    await page.evaluate(([k,data])=>localStorage.setItem(k,JSON.stringify(data)),[key,snapshot]);
    await page.reload();
    const causes=page.locator('#summary li').filter({hasText:'可能看漏条件'});
    assert.equal(await causes.getByRole('link').count(),2);
    assert.deepEqual(rubricBundles,[]);
    await clear(page);
    await page.locator('#search').fill('百分数');
    await page.locator('#matches button').first().click();
    await page.locator('#create').click();
    await page.locator('#assessment').waitFor();
    assert.equal((await state(page)).questions.length,1);
    await clear(page);
    await page.locator('#volume').selectOption({index:1});
    await page.waitForFunction(() => !document.getElementById('unit').disabled);
    await page.locator('#unit').selectOption({index:1});
    await page.locator('#add-unit').click();
    await page.locator('#picked li').first().waitFor();
    await page.locator('#create').click();
    await page.locator('#assessment').waitFor();
    assert.ok((await state(page)).questions.length);
    const before = await state(page);
    const iframe = await page.evaluateHandle(() => {
      const frame = document.createElement('iframe');
      frame.src = '/apps/teacher/unit-tests/?workbench=1&ids=ca_9utLFQYK,ca_aZFBQdz2';
      document.body.append(frame);
      return frame;
    });
    const child = await iframe.asElement().contentFrame();
    await child.waitForFunction(() => document.querySelectorAll('#picked li').length === 2);
    assert.ok(await child.locator('#setup').isVisible());
    assert.equal(await child.locator('.oka-header').isVisible(),false);
    assert.deepEqual(await state(page),before);
    assert.deepEqual(errors,[]); assert.deepEqual(writes,[]);
    console.log('通过：选课与手选、30 名虚构学生、重开浏览器、CSV 恢复、损坏保护、清空确认、展示打印及手机宽度。');
  } finally {
    if (context) await context.close();
    await fs.rm(dir,{recursive:true,force:true});
  }
}
run().catch(error => { console.error(error); process.exitCode=1; });

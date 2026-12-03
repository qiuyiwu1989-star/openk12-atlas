// 对开启 gzip 的本地预览运行 node tests/e2e/teacher-workbench.cjs。
const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require('playwright');

async function run() {
  const base = process.env.ATLAS_BASE_URL || 'http://127.0.0.1:8000';
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH || undefined});
  try {
    for (const width of [1440, 390]) {
      const context = await browser.newContext({viewport: {width, height: width === 390 ? 844 : 1000}});
      const page = await context.newPage(), errors = [], writes = [], requests = [];
      page.on('pageerror', err => errors.push(err.message));
      page.on('request', req => {
        requests.push(req);
        if (req.method() !== 'GET') writes.push(req.url());
      });
      await page.goto(base + '/apps/teacher/', {waitUntil: 'networkidle'});
      const lesson = page.frameLocator('#lesson-frame');
      await lesson.locator('.lesson-heading h2').waitFor();
      await page.waitForLoadState('networkidle');
      const cold = requests.slice();
      assert.ok(cold.some(req => req.url().includes('/api/v1/lessons/')));
      const sizes = await Promise.all(cold.map(req => req.sizes()));
      const bytes = sizes.reduce((sum, req) => sum + req.responseBodySize, 0);
      assert.ok(bytes > 0 && bytes < 1000000, '含备课子页面的首次响应体超过 1 MB：' + bytes);
      console.log(width + 'px 首访（含子页面）：' + cold.length + ' 个请求，' + bytes + ' 字节');
      await lesson.locator('#lesson').selectOption('b5734b6b9e-003');
      await page.waitForFunction(() => document.querySelector('#wb-targets')?.value === 'ca_YK9SqQvF');
      await page.locator('#wb-modes [data-mode="assessment"]').focus();
      await page.keyboard.press('Enter');
      const test = page.frameLocator('#assessment-frame');
      await test.locator('#picked li').first().waitFor();
      assert.equal(await test.locator('#picked li').count(), 2);
      await test.locator('#create').click();
      await test.locator('#entry select').first().selectOption({index: 1});
      await test.locator('#summary').waitFor();

      await page.locator('#wb-assessment [data-mode="grade"]').click();
      await page.locator('#e-gen').click();
      await page.locator('[data-stu="01"]').click();
      const second = page.locator('[data-lv="2"]');
      await second.focus();
      await page.keyboard.press('Enter');
      await page.locator('#e-sum').filter({hasText: '已记 1 人'}).waitFor();
      assert.equal(await second.getAttribute('aria-pressed'), 'true');
      assert.equal(await page.locator('#e-levels button').filter({hasText: '暂缺'}).count(), 0);
      if (process.env.ATLAS_SCREENSHOTS) {
        await second.scrollIntoViewIfNeeded();
        await page.screenshot({path: path.join(process.env.ATLAS_SCREENSHOTS, width === 390 ? 'mobile.png' : 'desktop.png')});
      }
      await second.click();
      assert.equal(await page.evaluate(() => JSON.parse(localStorage.getItem('ok12.teacher.v1')).records.length), 1);
      await page.locator('[data-lv="3"]').click();
      await page.locator('[data-act="undo"]').click();
      assert.equal(await second.getAttribute('aria-pressed'), 'true');
      assert.equal(new URL(page.url()).pathname, '/apps/teacher/');
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.reload();
      await page.locator('#e-sum').filter({hasText: '已记 1 人'}).waitFor();
      await page.locator('#capbar [data-go="1"]').click();
      await page.locator('#hits [data-id]').first().waitFor();
      assert.ok(!requests.some(req => new URL(req.url()).pathname.endsWith('/data/rubrics.json')),
        '课时、测评、评分和传统列表都应按能力点读取量规');
      assert.deepEqual(errors, []);
      assert.deepEqual(writes, []);
      await context.close();
      console.log(width + 'px：选课、备课、诊断、作品评分与汇总通过');
    }
  } finally {
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });

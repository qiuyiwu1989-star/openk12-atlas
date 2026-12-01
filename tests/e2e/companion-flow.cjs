const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const path = require('node:path');
const {chromium} = require('playwright');

(async () => {
  const cases = JSON.parse(readFileSync(path.join(process.env.ATLAS_SOURCE_ROOT, 'tests/companion/examples.json'),'utf8'));
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
  try {
    const page = await browser.newPage();
    for (const c of cases) {
      await page.goto(new URL('/apps/companion/?id='+c.id, process.argv[2]).href);
      await page.locator('#practice [data-option="'+c.wrong+'"]').click();
      await page.locator('#trail a[href*="'+c.target+'"]').waitFor();
      await page.locator('#practice [data-option="'+c.answer+'"]').click();
      await page.locator('.cp-steps').waitFor();
      const links = await page.locator('.cp-steps li > b > a').evaluateAll(nodes=>nodes.map(n=>n.getAttribute('href')));
      assert(links.length === 2 && links[0].includes(c.target) && links[1].includes(c.id), c.id);
    }
    console.log(cases.length,'条学伴既有示例在浏览器内完成。');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});

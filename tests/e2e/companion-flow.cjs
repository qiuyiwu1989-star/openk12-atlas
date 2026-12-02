const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {chromium} = require('playwright');
const cases = require('../companion/examples.json');

async function main() {
  const base = process.argv[2];
  const shots = process.env.ATLAS_SCREENSHOTS;
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({viewport:{width:1280,height:860}});
    for (const demo of cases) {
      for (const needsPractice of [false,true]) {
        await page.goto(new URL('/apps/companion/?id='+demo.id,base).href);
        await page.locator('[data-option="'+demo.wrong+'"]').click();
        await page.getByRole('heading',{name:'可能的原因'}).waitFor();
        const ids = await page.locator('#practice section li a').evaluateAll(nodes =>
          nodes.map(n => new URL(n.href).pathname.split('/').filter(Boolean).pop()));
        assert.equal(ids[0],demo.target);
        assert.ok(ids.length<=2);
        for (const id of ids) {
          const r = await page.request.get(new URL('/api/v1/capabilities/'+id+'.json',base).href);
          const cap = await r.json();
          const item = [cap.diagnostics,cap.diagnostics2].flatMap(d=>d?.items || []).find(q=>q.type==='choice');
          if (!item) break;
          await page.getByRole('heading',{name:item.stem,exact:true}).waitFor();
          if (shots && demo===cases[0] && needsPractice && id===demo.target) {
            await fs.mkdir(shots,{recursive:true});
            for (const [width,height,name] of [[1280,860,'desktop'],[390,844,'mobile']]) {
              await page.setViewportSize({width,height});
              await page.screenshot({path:path.join(shots,name+'.png')});
            }
            await page.setViewportSize({width:1280,height:860});
          }
          const letter = needsPractice && id===demo.target ? Object.keys(item.options).find(k=>k!==item.answer) : item.answer;
          await page.locator('[data-option="'+letter+'"]').click();
        }
        await page.getByText('这是根据几道小题的推测。',{exact:true}).waitFor();
        const included = await page.locator('.cp-steps li > b > a').evaluateAll(nodes=>
          nodes.map(n=>new URL(n.href).pathname.split('/').filter(Boolean).pop()));
        assert.deepEqual(included,needsPractice?[demo.target]:[]);
      }
    }
    console.log(cases.length,'组真实题，答对排除和答错入选各通过一次。');
  } finally { await browser.close(); }
}
main().catch(error=>{console.error(error);process.exitCode=1;});

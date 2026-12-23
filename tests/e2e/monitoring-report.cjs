// 本地构建并启动 /apps 和 /api，再运行 node tests/e2e/monitoring-report.cjs。
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs/promises');
const base = process.env.ATLAS_BASE_URL || 'http://127.0.0.1:8000';
const evidence = process.env.ATLAS_SCREENSHOTS;
async function run() {
  if (evidence) await fs.mkdir(evidence,{recursive:true});
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
  try {
    for (const width of [1440,390]) {
      const page = await browser.newPage({viewport:{width,height:width===390 ? 844 : 1000}});
      const errors=[], writes=[];
      page.on('pageerror',e=>errors.push(e.message));
      page.on('request',r=>{if(r.method()!=='GET') writes.push(r.url());});
      await page.goto(base+'/apps/monitoring/?d=READ.UNV.4&g=5');
      const panel = page.locator('.rep-panel');
      await panel.first().waitFor();
      assert.equal(await panel.first().locator('details summary').last().textContent(),'查看全部 4 个能力点');
      await page.locator('#area').selectOption('数学');
      await page.locator('#input-grade').selectOption('8');
      await page.locator('#indicator').fill('一次函数');
      await page.locator('#add').click();
      await panel.nth(1).waitFor();
      const math = panel.nth(1);
      assert.match(await math.textContent(),/一次函数/);
      assert.match(await math.textContent(),/数学八年级|数学.*年级/);
      assert.match(await math.textContent(),/参考选项|课堂诊断题/);
      for(const link of await panel.locator('a').evaluateAll(as=>as.map(a=>a.pathname))) {
        const id=link.split('/')[2];
        assert.equal((await page.request.get(base+'/api/v1/capabilities/'+id+'.json')).status(),200);
      }
      const print = async (name, pages) => {
        const pdf = await page.pdf({preferCSSPageSize:true, path:evidence ? path.join(evidence,name) : undefined});
        assert.equal((pdf.toString('latin1').match(/\/Type\s*\/Page\b/g) || []).length,pages);
      };
      if (width===1440) await print('two-cases.pdf',2);
      if (evidence) {
        if (width===390) await math.evaluate(el=>window.scrollTo(0,el.getBoundingClientRect().top+scrollY-90));
        await page.screenshot({path:path.join(evidence,width===390?'mobile.png':'desktop.png')});
      }
      const upload = (content) => page.locator('#csv').setInputFiles({
        name:'区域指标.csv',mimeType:'text/csv',buffer:Buffer.from(content)
      });
      await upload('监测领域,年级,薄弱指标\n数学,八年级,一次函数\n未知领域,五年级,"调查,结果"\n数学,7,三角形');
      await panel.nth(3).waitFor();
      assert.equal(await panel.count(),4);
      assert.match(await page.locator('#report').textContent(),/当前图谱尚未收录该监测领域/);
      assert.equal(await page.locator('#print-report .rep-sheet').count(),3);
      if(width===1440) await print('batch-1.pdf',3);
      await page.locator('#batch').selectOption('1');
      assert.equal(await page.locator('#print-report .rep-sheet').count(),1);
      await upload('监测领域,年级,薄弱指标\n数学,十年级,一次函数');
      await page.locator('#report-status').filter({hasText:'1 至 9 年级'}).waitFor();
      assert.equal(await panel.count(),4);
      await page.locator('#explore > summary').click();
      await page.locator('#out details.mt-cap .oka-flow').first().waitFor();
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      assert.deepEqual(errors,[]); assert.deepEqual(writes,[]);
      console.log(width+'px：手填、CSV、去重、空映射、完整档案、旧维度浏览和分批打印通过。');
      await page.close();
    }
  } finally { await browser.close(); }
}
run().catch(e=>{console.error(e);process.exitCode=1;});

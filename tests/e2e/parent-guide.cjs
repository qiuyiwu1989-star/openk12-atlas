// 使用已合入 A1 和 B2 的本机预览。真实阅读验收另见 docs/reviews/B2。
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
const fs=require('node:fs/promises');
const path=require('node:path');
async function run() {
  const base=process.env.ATLAS_BASE_URL || 'http://127.0.0.1:8000';
  const shots=process.env.ATLAS_SCREENSHOTS;
  if(shots)await fs.mkdir(shots,{recursive:true});
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
  try {
    for(const width of [1440,390]) {
      const page=await browser.newPage({viewport:{width,height:width===390?844:1000}});
      const errors=[],writes=[];
      page.on('pageerror', e=>errors.push(e.message));
      page.on('request',r=>{if(r.method()!=='GET')writes.push(r.url());});
      await page.goto(base+'/apps/parent/');
      const goals=page.locator('.pg-goals').first();
      await goals.waitFor();
      for(let g=1;g<=9;g++) {
        await page.locator('#grade').selectOption(String(g));
        await page.locator('#publisher').selectOption('人教版');
        for(const semester of ['上学期','下学期']) {
          await page.locator('#semester').selectOption(semester);
          const id=await page.locator('#book').inputValue();
          await page.waitForFunction(id=>new URLSearchParams(location.search).get('book')===id &&
              document.querySelector('#unit-content[aria-busy="false"] .pg-content'),id);
          const source=await (await page.request.get(base+'/api/v1/lessons/'+id+'.json')).json();
          assert.equal(source.grade,g); assert.equal(source.term.endsWith(semester[0]+'册'),true);
          assert.equal(await page.locator('#units button').count(),source.units.length);
        }
      }
      await page.locator('#semester').selectOption('全一册');
      assert.match(await page.locator('#term-note').textContent(),/全年使用/);
      await page.goto(base+'/apps/parent/?book=ac01a19f-5e3d-4a9d-becd-ae42a865601e&unit=4');
      await goals.waitFor(); assert.match(await page.locator('.pg-content h2').textContent(),/一次函数/);
      assert.equal(await page.locator('.pg-probes li').count(),3);
      assert.ok(await page.locator('.pg-stuck').textContent());
      assert.doesNotMatch(await page.locator('main').innerText(),/落后|差生|能力低|排名|打分|评分/);
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      await page.locator('#units button').first().focus(); await page.keyboard.press('Enter');
      await page.waitForFunction(()=>new URLSearchParams(location.search).get('unit')==='0' &&
        document.querySelector('#unit-content[aria-busy="false"] .pg-content'));
      await page.goto(base+'/apps/parent/?book=ba9d9c0b-2c1c-4bba-84d7-369fb405bb13&unit=0');
      await goals.waitFor();
      if(shots){
        if(width===390)await page.locator('.pg-content h2').evaluate(el=>scrollTo(0,scrollY+el.getBoundingClientRect().top-90));
        await page.screenshot({path:path.join(shots,width===390?'mobile.png':'desktop.png')});
      }
      assert.deepEqual(errors,[]);assert.deepEqual(writes,[]);await page.close();
      console.log(width+'px：人教 18 个学期、全一册、指定单元、键盘切换及三句追问通过。');
    }
  }finally{await browser.close();}
}
run().catch(error=>{console.error(error);process.exitCode=1;});

// node tests/path/browser.cjs http://127.0.0.1:8000 [screenshot-directory]
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('playwright');

async function check() {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
  const origin = process.argv[2] || 'http://127.0.0.1:8000';
  const out = process.argv[3];
  try {
    const context = await browser.newContext({viewport:{width:1366,height:960}});
    const page = await context.newPage();
    const errors = [], samples = [];
    page.on('pageerror', e => errors.push(e.message));
    const cdp = await context.newCDPSession(page);
    await cdp.send('Network.enable');
    await cdp.send('Network.setCacheDisabled', {cacheDisabled:true});
    await cdp.send('Network.emulateNetworkConditions', {
      offline:false, latency:60, downloadThroughput:1000000, uploadThroughput:1000000
    });
    for (const id of ['ca_sUQFpAnF','ca_3Vt6cKcs','ca_3uHyEjN5']) {
      await page.goto(new URL('/apps/path/?id=' + id, origin).href, {waitUntil:'commit'});
      await page.locator('#tree button[data-node="'+id+'"]').first().waitFor();
      const elapsed = await page.evaluate(() => new Promise(resolve =>
        requestAnimationFrame(() => requestAnimationFrame(() => resolve(Math.ceil(performance.now()))))));
      assert(elapsed < 2000, id + ': cold graph took ' + elapsed + ' ms');
      samples.push([id,elapsed]);
      const graph = await (await page.request.get(new URL('/api/v1/paths/' + id + '.json', origin).href)).json();
      assert.equal(await page.locator('#tree .edge').count(), graph.edges.length);
      const nodes = await page.locator('#tree [data-node]').evaluateAll(buttons => buttons.map(b=>b.dataset.node));
      assert.equal(new Set(nodes).size, graph.nodes.length);
    }
    await page.locator('#questions details').first().waitFor();
    if (out) {
      fs.mkdirSync(out,{recursive:true});
      await page.screenshot({path:path.join(out,'desktop.png')});
    }
    const fold = page.locator('.fold').first();
    await fold.click();
    assert.equal(await fold.getAttribute('aria-expanded'),'false');
    const nested = page.locator('#tree .branch').first();
    assert(await nested.isHidden());
    // Printing always includes folded branches.
    await page.emulateMedia({media:'print'});
    assert(await nested.isVisible());
    const pdf = await page.pdf({preferCSSPageSize:true});
    assert((pdf.toString('latin1').match(/\/Type\s*\/Page\b/g)||[]).length > 0);
    if (out) fs.writeFileSync(path.join(out,'route.pdf'),pdf);
    await page.emulateMedia({media:'screen'});
    await fold.click();
    const changeStart = await page.evaluate(() => performance.now());
    await page.locator('.examples [data-target="ca_3Vt6cKcs"]').click();
    await page.waitForFunction(()=>document.querySelector('#tree [data-node]')?.dataset.node === 'ca_3Vt6cKcs');
    const switchMs = await page.evaluate(start=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(() =>
      resolve(Math.ceil(performance.now()-start))))),changeStart);
    assert(switchMs < 2000);
    console.log('Switch to painted graph, ms:',switchMs);
    await page.locator('#query').fill('比较分数');
    await page.locator('#hits button').first().click();
    await page.locator('#layout').waitFor();
    await page.setViewportSize({width:390,height:844});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),390);
    if (out) {
      await page.locator('.path-map').scrollIntoViewIfNeeded();
      await page.locator('#map-title').evaluate(e=>e.scrollIntoView({block:'start'}));
      await page.screenshot({path:path.join(out,'mobile.png')});
    }
    const nodeButton = page.locator('#tree .branch [data-node]').first();
    const selected = await nodeButton.getAttribute('data-node');
    await nodeButton.click();
    assert.equal(await page.locator('#info > a').getAttribute('href'), '/atlas/' + selected + '/');
    await page.waitForFunction(()=>document.getElementById('questions')?.textContent !== '正在读题…');
    // Exercise the browser with an actual oversized response from the production generator.
    const {execFileSync} = require('node:child_process');
    const fixture = execFileSync('python3',['-B','-c', [
      'from learning_paths import learning_path',
      'import json',
      'ids = ["ca_demo%04d" % i for i in range(201)]',
      'prior = {b: [{"id": a, "strength":"soft"}] for a,b in zip(ids[1:],ids)}',
      'print(json.dumps(learning_path(ids[0], {i: {"statement": i} for i in ids}, prior)))'
    ].join('\n')], {cwd:path.resolve(__dirname,'../../tools/atlas'),encoding:'utf8'});
    await page.route('**/api/v1/paths/ca_demo0000.json', r=>r.fulfill({contentType:'application/json',body:fixture}));
    await page.goto(new URL('/apps/path/?id=ca_demo0000',origin).href);
    await page.locator('#tree [data-node="ca_demo0000"]').waitFor();
    assert.equal(await page.locator('#tree [data-node]').count(),4);
    assert((await page.locator('#count').textContent()).includes('201 个能力点'));
    assert.equal(await page.locator('#tree .edge').count(),3);
    assert.deepEqual(errors,[]);
    console.log('Cold navigation to painted graph, ms:',JSON.stringify(samples));
  } finally { await browser.close(); }
}
check().catch(e=>{console.error(e);process.exitCode=1;});

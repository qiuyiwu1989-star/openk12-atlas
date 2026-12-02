// node tests/e2e/site.cjs URL EVIDENCE_DIR [--production] [--source PATH] [--site-root PATH]
const fs = require('node:fs/promises');
const path = require('node:path');
const {spawnSync} = require('node:child_process');
const {chromium} = require('playwright');

const args = process.argv.slice(2);
const base = new URL(args[0] || 'http://127.0.0.1:8000');
const out = path.resolve(args[1] || 'build/site-check');
const production = args.includes('--production');
const source = args.includes('--source') ? path.resolve(args[args.indexOf('--source') + 1]) : path.resolve(__dirname, '../..');
const apps = ['lesson', 'teacher', 'companion', 'monitoring', 'parent', 'path', 'portfolio'];
const screens = {mobile: [390, 844], tablet: [768, 1024], desktop: [1366, 900]};
const report = {time: new Date().toISOString(), origin: base.origin, production, pages: [], workflows: [], issues: []};

async function inspect(browser, app, device, dimensions) {
  const ctx = await browser.newContext({viewport: {width: dimensions[0], height: dimensions[1]}, serviceWorkers: 'block'});
  try {
    const page = await ctx.newPage();
    const responses = [];
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    page.on('response', r => responses.push(r));
    const url = new URL('/apps/' + app + '/', base);
    const nav = await page.goto(url.href, {waitUntil: 'networkidle', timeout: 45000});
    const entry = {app, device, status: nav.status(), finalPath: new URL(page.url()).pathname};
    report.pages.push(entry);
    if (!nav.ok() || entry.finalPath !== url.pathname) {
      report.issues.push({app, device, issue: '入口不可用', status: nav.status(), finalPath: entry.finalPath});
      return;
    }
    // All responses up to first idle, including iframe subresources. Read-only browser API;
    // body sizes are the compressed wire payload reported by Chromium, excluding headers.
    let bodyBytes = 0;
    const resources = [];
    for (const response of responses) {
      const sizes = await response.request().sizes();
      bodyBytes += sizes.responseBodySize;
      const u = new URL(response.url());
      resources.push({path: u.origin === base.origin ? u.pathname : u.origin + u.pathname, status: response.status(),
        encoding: (await response.headerValue('content-encoding')) || 'identity', bytes: sizes.responseBodySize});
    }
    Object.assign(entry, {requests: resources.length, bodyBytes, resources, errors});
    if (bodyBytes >= 1000000) report.issues.push({app, device, issue: '首次导航达到 1 MB', bodyBytes});
    if (resources.some(r => r.path.endsWith('/search.json'))) report.issues.push({app, device, issue: '首次导航加载了搜索索引'});
    for (const r of resources.filter(r => r.status >= 400)) report.issues.push({app, device, issue: '资源请求失败', ...r});
    for (const message of errors) report.issues.push({app, device, issue: '脚本异常', message});
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
    if (overflow) report.issues.push({app, device, issue: '出现页面横向滚动'});
    // Performance measurement finishes before injecting the local accessibility checker.
    await page.screenshot({path: path.join(out, app + '-' + device + '.png')});
    if (device === 'mobile') {
      await page.keyboard.press('Tab');
      if (!await page.evaluate(() => document.activeElement !== document.body)) report.issues.push({app, device, issue:'首次 Tab 未移入可交互元素'});
      await page.addScriptTag({path: require.resolve('axe-core/axe.min.js')});
      const audit = await page.evaluate(async () => {
        const result = await axe.run(document, {runOnly: {type:'tag', values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}});
        return result.violations.map(v => ({rule:v.id, impact:v.impact, nodes:v.nodes.length, example:v.nodes[0].target}));
      });
      entry.accessibility = audit;
      for (const finding of audit) report.issues.push({app, device, issue:'无障碍检查', ...finding});
    }
  } finally {
    await ctx.close();
  }
}

async function workflows() {
  const checks = [
    ['lesson','tests/e2e/lesson.cjs'], ['assessment','tests/e2e/unit-assessment.cjs'],
    ['teacher','tests/e2e/teacher-workbench.cjs'], ['monitoring','tests/e2e/monitoring-report.cjs'],
    ['parent','tests/e2e/parent-guide.cjs'], ['path','tests/path/browser.cjs'],
    ['companion','companion-flow.cjs'], ['portfolio','portfolio-flow.cjs']
  ];
  for (const [name, file] of checks) {
    const script = file.startsWith('tests/') ? path.join(source, file) : path.join(__dirname, file);
    const evidence = path.join(out, 'flows', name);
    await fs.mkdir(evidence, {recursive:true});
    const run = spawnSync(process.execPath, [script,base.origin,evidence], {cwd:source, encoding:'utf8', timeout:240000,
      env:{...process.env,ATLAS_BASE_URL:base.origin,ATLAS_SOURCE_ROOT:source,ATLAS_SCREENSHOTS:evidence}});
    await fs.writeFile(path.join(evidence, 'run.log'), (run.stdout || '') + (run.stderr || '') + (run.error || ''));
    report.workflows.push({name, success:run.status === 0});
    if (run.status !== 0) report.issues.push({issue:'用户流程未通过', flow:name, log:'flows/'+name+'/run.log'});
  }
}

async function main() {
  if (!production && !['localhost','127.0.0.1','[::1]'].includes(base.hostname)) throw Error('交互流程请指向本地预览；线上入口采样使用 --production。');
  await fs.mkdir(out,{recursive:true});
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
  try {
    for (const app of apps) {
      for (const [device, dimensions] of Object.entries(screens)) {
        if (production && device !== 'mobile') continue;
        try { await inspect(browser,app,device,dimensions); }
        catch (error) { report.issues.push({app, device, issue:'测量未完成', message:error.message}); }
      }
    }
  } finally { await browser.close(); }
  if (!production) {
    await workflows();
    if (args.includes('--site-root')) {
      const root = path.resolve(args[args.indexOf('--site-root') + 1]);
      const linkArgs = [path.join(__dirname,'site_links.py'),root,base.origin,path.join(out,'links.json')];
      if (args.includes('--deployed-mounts')) linkArgs.push('--deployed-mounts');
      const check = spawnSync('python3', linkArgs, {encoding:'utf8'});
      report.links = {success:check.status === 0, summary:(check.stdout || check.stderr || String(check.error)).trim()};
      if (!report.links.success) report.issues.push({issue:'静态链接检查未通过', detail:report.links.summary});
    } else {
      report.issues.push({issue:'缺少 --site-root，尚未核对全站静态链接'});
    }
  }
  await fs.writeFile(path.join(out,'report.json'),JSON.stringify(report,null,2)+'\n');
  console.log('已记录',report.pages.length,'个入口/视口，',report.workflows.length,'条流程，',report.issues.length,'项待处理。',out);
  if (report.issues.length) process.exitCode = 1;
}
main().catch(error => {console.error(error);process.exitCode=1;});

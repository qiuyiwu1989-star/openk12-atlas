// Run against a local build with Playwright installed:
// node tests/e2e/lesson.cjs http://127.0.0.1:8000 /tmp/lesson-evidence
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('playwright');

const base = process.argv[2] || 'http://127.0.0.1:8000';
const out = process.argv[3];
const source = process.env.ATLAS_SOURCE_ROOT || path.resolve(__dirname, '../..');
const read = file => fs.readFileSync(path.join(source, file), 'utf8').trim().split('\n').map(JSON.parse);
const lessons = read('atlas/textbooks/lessons.jsonl');
const statuses = new Set(['AI 共创版·已交叉审定', 'AI 共创版·已按审定修订']);
const mappings = new Map(read('atlas/mappings/lesson-capabilities.jsonl')
  .filter(row => statuses.has(row.status)).map(row => [row.lesson, row.caps]));

function sample(rows, size) {
  // Fisher-Yates with a fixed seed, so a PR reviewer can replay the same sample.
  const shuffled = [...rows];
  let seed = 20261201;
  for (let i = shuffled.length - 1; i > 0; i--) {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    const j = Math.floor(seed / 2**32 * (i + 1));
    [shuffled[i], shuffled[j]] = [shuffled[j], shuffled[i]];
  }
  return shuffled.slice(0, size);
}

async function choose(page, lesson) {
  const route = [
    ['stage', lesson.stage], ['subject', lesson.subject], ['publisher', lesson.publisher],
    ['volume', lesson.ebook_id], ['unit', lesson.unit || '未分单元'], ['lesson', lesson.id]
  ];
  for (const [id, value] of route) {
    const select = page.locator('#' + id);
    await select.selectOption({value}, {timeout: 10000});
  }
  await page.waitForFunction(({title, id}) =>
    document.querySelector('#lesson').value === id &&
    document.querySelector('.lesson-heading h2')?.textContent === title &&
    document.querySelector('#status').textContent === '', {title:lesson.title, id:lesson.id}, {timeout:10000});
}

async function verifyVolumes(page) {
  const books = new Map(lessons.map(lesson => [lesson.ebook_id, lesson]));
  for (const lesson of books.values()) {
    for (const [field, value] of [
      ['stage', lesson.stage], ['subject', lesson.subject], ['publisher', lesson.publisher],
      ['volume', lesson.ebook_id]
    ]) {
      const select = page.locator('#' + field);
      if (await select.inputValue() !== value) await select.selectOption({value});
    }
    await page.waitForFunction(id => document.querySelector('#volume').value === id &&
      document.querySelector('#lesson').options.length > 0, lesson.ebook_id);
  }
  console.log(books.size + ' 册均可在页面选到课时');
}

async function verifyWorkbench(page) {
  const sample = [
    lessons.find(l => mappings.get(l.id)?.some(c => c.fit === 'main')),
    lessons.find(l => mappings.get(l.id)?.length && mappings.get(l.id).every(c => c.fit === 'part')),
    lessons.find(l => !mappings.get(l.id)?.length)
  ];
  await page.route('**/lesson-frame-test', route => route.fulfill({contentType:'text/html', body:
    '<script>window.events = []; window.addEventListener("message", e => window.events.push(e.data));</script>' +
    '<iframe src="/apps/lesson/?workbench=1"></iframe>'}));
  await page.goto(new URL('/lesson-frame-test', base).href);
  const frame = page.frames().find(f => f.parentFrame());
  assert(await frame.locator('.oka-header').isHidden());
  for (const lesson of sample) {
    await choose(frame, lesson);
    const caps = mappings.get(lesson.id) || [];
    const core = caps.filter(c => c.fit === 'main');
    const ids = (core.length ? core : caps).map(c => c.id);
    await page.waitForFunction(({title,ids}) => {
      const last = window.events.at(-1);
      return last?.type === 'openk12:lesson-selected' && last.title === title && JSON.stringify(last.ids) === JSON.stringify(ids);
    }, {title:lesson.title, ids});
  }
  assert(await page.evaluate(() => window.events.some(event => event.title === '' && event.ids.length === 0)));
}

async function inspectSheet(page, caps) {
  const student = page.locator('#sheets .sheet').nth(0);
  const teacher = page.locator('#sheets .sheet').nth(1);
  const studentRows = student.locator('.question');
  const teacherRows = teacher.locator('.question');
  const count = await studentRows.count();
  assert(count > 0);
  assert.equal(await teacherRows.count(), count);
  const selected = new Set();
  let choices = 0, prereqs = 0, missing = 0;
  for (let i = 0; i < count; i++) {
    const prompt = await studentRows.nth(i).locator('p').first().textContent();
    const teacherText = await teacherRows.nth(i).textContent();
    const cap = caps.find(c => teacherText.includes(c.statement) &&
      [...(c.diagnostics?.items || []), ...(c.diagnostics2?.items || [])].some(q => q.stem === prompt));
    assert(cap, '每一题均应来自本课核心能力点');
    assert(!selected.has(cap.id)); selected.add(cap.id);
    const item = [...(cap.diagnostics?.items || []), ...(cap.diagnostics2?.items || [])].find(q => q.stem === prompt);
    const body = await studentRows.nth(i).textContent();
    assert(!/参考答案|观察要点|暂未指定前置/.test(body), '学生版混入了教师批注');
    if (item.type === 'choice') {
      choices++;
      assert.equal(await teacherRows.nth(i).locator('p').first().textContent(), '参考答案　' + item.answer);
      for (const [key, value] of Object.entries(item.options)) {
        assert(body.includes(key + '. ' + value));
      }
      for (const [key, info] of Object.entries(item.distractors || {})) {
        const note = teacherRows.nth(i).locator('li').filter({has:page.getByText('选 ' + key, {exact:true})});
        assert((await note.textContent()).includes(info.why));
        if (info.prereq) {
          assert.equal(await note.locator('a').getAttribute('href'), '/atlas/' + info.prereq + '/');
          prereqs++;
        } else {
          assert((await note.textContent()).includes('暂未指定前置'));
          missing++;
        }
      }
    } else {
      for (const point of item.lookFor || []) assert(teacherText.includes(point));
    }
  }
  return {count, choices, prereqs, missing};
}

async function main() {
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH || undefined});
  try {
    const page = await browser.newPage({viewport:{width:1366, height:1000}});
    const errors = [];
    page.on('pageerror', err => errors.push(err.message));
    await page.goto(new URL('/apps/lesson/', base).href);
    await verifyVolumes(page);
    const picks = sample(lessons, 20);
    const empty = lessons.find(l => !mappings.get(l.id)?.length);
    const totals = {printable:0, choices:0, prereqs:0, missing:0};
    let saved = false;
    for (const lesson of [...picks, empty]) {
      await choose(page, lesson);
      const expected = mappings.get(lesson.id) || [];
      for (const [fit, title] of [['main','本课核心'], ['part','部分涉及']]) {
        const group = page.locator('.lesson-group').filter({has:page.getByRole('heading', {level:3,name:new RegExp('^' + title)})});
        const actual = await group.locator('a.lesson-ref').evaluateAll(nodes =>
          nodes.map(node => node.getAttribute('href').split('/')[2]));
        assert.deepEqual(actual, expected.filter(c => c.fit === fit).map(c => c.id), lesson.id + ' ' + fit);
      }
      if (!expected.length) {
        assert(await page.getByText('这一课还没对上能力点', {exact:true}).isVisible());
        assert.equal(await page.locator('#print').count(), 0);
      }
      if (await page.locator('#print').count()) {
        totals.printable++;
        const caps = await Promise.all(expected.filter(c => c.fit === 'main').map(async c =>
          (await page.request.get(new URL('/api/v1/capabilities/' + c.id + '.json', base).href)).json()));
        const stats = await inspectSheet(page, caps);
        for (const key of ['choices','prereqs','missing']) totals[key] += stats[key];
        const pdf = await page.pdf({preferCSSPageSize:true, printBackground:true});
        assert.equal((pdf.toString('latin1').match(/\/Type\s*\/Page\b/g) || []).length, 2, lesson.id + ' A4 分页');
        if (out && !saved && stats.choices) {
          fs.mkdirSync(out, {recursive:true});
          fs.writeFileSync(path.join(out, 'worksheet.pdf'), pdf);
          await page.screenshot({path:path.join(out, 'desktop.png')});
          await page.setViewportSize({width:390,height:844});
          assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
          await page.screenshot({path:path.join(out, 'mobile.png')});
          await page.setViewportSize({width:1366,height:1000});
          saved = true;
        }
      }
      console.log(lesson.id, lesson.title, expected.length + ' 项');
    }
    assert(totals.choices && totals.prereqs && totals.missing, '应覆盖选项、前置链接和缺前置提示');
    await verifyWorkbench(page);
    assert.deepEqual(errors, []);
    console.log('20 课随机核对和空状态通过', totals);
  } finally {
    await browser.close();
  }
}
main().catch(err => {console.error(err); process.exitCode=1;});

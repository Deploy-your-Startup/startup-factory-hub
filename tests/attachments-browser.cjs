// Real UI server and uploads. Only Windmill is replaced by a controlled fixture.
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs'), os = require('node:os'), path = require('node:path');
const {spawn, execFileSync} = require('node:child_process');
const {once} = require('node:events');
const fixture = require('./native/fixture.cjs');
const root = path.resolve(__dirname, '..'), port = 8879, origin = 'http://127.0.0.1:' + port;
const flow = JSON.parse(execFileSync(path.join(root, '.venv/bin/python'), ['-c',
  'import json,yaml;print(json.dumps(yaml.safe_load(open("windmill_factory/legacy-v1.yaml"))))'], {cwd:root, encoding:'utf8'}));

// Put files on a paste or drop event like the browser does for real files.
const transfer = (page, selector, type, files, text = '') => page.locator(selector).evaluate((target, {type, files, text}) => {
  const data = new DataTransfer();
  for (const [name, content] of files) data.items.add(new File([content], name));
  if (text) data.setData('text/plain', text);
  const event = type === 'paste' ? new ClipboardEvent('paste', {clipboardData:data, bubbles:true, cancelable:true})
    : new DragEvent(type, {dataTransfer:data, bubbles:true, cancelable:true});
  target.dispatchEvent(event);
  return event.defaultPrevented;
}, {type, files, text});

(async () => {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hub-attachments-')), inbox = path.join(folder, 'inbox');
  fs.mkdirSync(inbox);
  fs.mkdirSync(path.join(root, '.local'), {recursive:true});
  fs.writeFileSync(path.join(folder, 'key'), 'synthetic');
  const server = spawn(process.execPath, ['scripts/serve-ui.mjs'], {cwd:root, stdio:['ignore', 'pipe', 'inherit'], env:{
    ...process.env, HOST:'127.0.0.1', PORT:String(port), WM_BASE_URL:'http://127.0.0.1:1',
    FACTORY_LOCAL_UI_KEY_FILE:path.join(folder, 'key'), FACTORY_UPLOAD_DIR:inbox}});
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
  try {
    await once(server.stdout, 'data');
    const page = await browser.newPage({viewport:{width:1366, height:900}, reducedMotion:'reduce'});
    page.setDefaultTimeout(10000);
    const errors = [], writes = [];
    page.on('pageerror', error => errors.push(error.message));
    const factory = {id:'f0', name:'Atelier', project_id:'p0', configuration:flow};
    const state = {factories:[factory], runs:[], projects:[{id:'p0', name:'Atelier'}], chats:[], factory:flow,
      stations:flow.stations, provider:{model:'fixture', name:'Fixture'}, model_providers:[], windmill:{configured:true},
      project_registry:{connected:false}, portfolio:null};
    let run = null, refuse = false;
    await fixture.install(page, async route => {
      const request = route.request(), url = new URL(request.url());
      if (request.method() === 'POST') {
        const body = request.postDataJSON();
        if (refuse) return route.fulfill({status:409, json:{detail:'The question has changed.'}});
        writes.push([url.pathname, body]);
        if (url.pathname === '/api/runs') {
          run = {id:'r1', order_id:'r1', factory_id:'f0', project_id:'p0', task:body.task, state:'needs_input',
            stage:'specify', created:1700000000, messages:[], previous:{}, base_sha:'a'.repeat(40), sha:'b'.repeat(40),
            attachments:body.attachments.map((item, i) => ({...item, size:1000 * (i + 1)})),
            configuration:{flow, provider:{model:'fixture'}},
            human_request:{kind:'questions', station:'specify', step_id:'s1', questions:[{question:'Which figure?', options:['First']}]}};
          state.runs = [run];
        }
        return route.fulfill({json:run});
      }
      if (url.pathname === '/api/runs/r1') return route.fulfill({json:{run, steps:[{id:'s1', run_id:'r1', stage:'specify', state:'completed'}]}});
      const data = {'/api/state':state, '/api/health':{windmill:'connected'}};
      return route.fulfill({json:data[url.pathname] ?? null});
    });
    // Later routes win: the real server answers for its settings and for uploads.
    await page.route('**/factory-config.json', route => route.continue());
    await page.route('**/api/v1/attachments', route => route.continue());
    // Windmill reads use the wait endpoint with local access. Return the same fixture data.
    await page.route('**/jobs/run_wait_result/**', async route => {
      const name = new URL(route.request().url()).pathname.split('/').pop();
      await route.fulfill({json:{data:name === 'state' ? state : {run, steps:[{id:'s1', run_id:'r1', stage:'specify', state:'completed'}]}}});
    });
    await page.goto(origin + '/?fabrik=f0&view=order');
    const composer = page.locator('#composer');
    await composer.waitFor();
    await composer.getByRole('button', {name:'+ Attach files'}).waitFor();

    // GIVEN files of any type WHEN they are chosen, pasted and dropped THEN all wait with the order
    const list = composer.locator('.attachment-list li');
    await composer.locator('input[type=file]').setInputFiles([
      {name:'figures.xlsx', mimeType:'application/octet-stream', buffer:Buffer.from('PK sheet')},
      {name:'brief.pdf', mimeType:'application/pdf', buffer:Buffer.from('%PDF-1.7')}]);
    assert.ok(await transfer(page, '#task', 'paste', [['image.png', 'pixels']]));
    assert.equal(await transfer(page, '#task', 'paste', [['copy.png', 'pixels']], 'Copied text'), false);
    assert.ok(await transfer(page, '#task', 'dragover', [['notes.docx', 'PK text']]));
    assert.ok(await transfer(page, '#task', 'drop', [['notes.docx', 'PK text']]));
    await page.waitForFunction(() => !document.querySelector('#composer .attachment-list').textContent.includes('%'));
    assert.equal(await list.count(), 4);
    await transfer(page, '#task', 'drop', [['empty.txt', '']]);
    await composer.getByText('empty.txt is empty or a folder.').waitFor();
    await composer.getByRole('button', {name:'Remove notes.docx'}).click();
    assert.equal(await list.count(), 3);
    for (const width of [1366, 390, 320]) {
      await page.setViewportSize({width, height:900});
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Overflow at ' + width);
      await composer.screenshot({path:path.join(root, `.local/attachments-${width}.png`)});
    }
    await page.setViewportSize({width:1366, height:900});
    await page.locator('#task').fill('Use the figures from the sheet');
    // WHEN the order fails THEN the files stay, and the next try sends them
    refuse = true;
    await page.locator('#start').click();
    await page.locator('#toast').getByText('The question has changed.').waitFor();
    assert.equal(await list.count(), 3);
    refuse = false;
    await page.locator('#start').click();
    await page.locator('#order-attachments li').first().waitFor();
    const [address, order] = writes.at(-1);
    assert.equal(address, '/api/runs');
    assert.deepEqual(order.attachments.map(item => item.name), ['figures.xlsx', 'brief.pdf', 'image.png']);
    assert.equal(fs.readFileSync(path.join(inbox, order.attachments[0].id), 'utf8'), 'PK sheet');
    assert.equal(await page.locator('#order-attachments li').count(), 3);

    // GIVEN an open question WHEN a file is added THEN a quick answer takes it along
    await page.locator('#attention-open').click();
    await page.locator('#chat-attachments input[type=file]').setInputFiles(
      {name:'answer.txt', mimeType:'text/plain', buffer:Buffer.from('First')});
    await page.waitForFunction(() => /\d B/.test(document.querySelector('#chat-attachments .attachment-list').textContent));
    await page.locator('#process-chat').screenshot({path:path.join(root, '.local/attachments-answer.png')});
    await page.locator('#chat-request').getByRole('button', {name:'First'}).click();
    await page.locator('#process-chat').waitFor({state:'hidden'});
    const answer = writes.at(-1);
    assert.equal(answer[0], '/api/runs/r1/decision');
    assert.deepEqual(answer[1].attachments.map(item => item.name), ['answer.txt']);
    assert.equal(answer[1].feedback, 'First');
    assert.deepEqual(errors, []);
    console.log('PASS choose, paste, drop, remove, failed start and answer with files');
  } finally {
    await browser.close();
    server.kill();
    fs.rmSync(folder, {recursive:true, force:true});
  }
})().catch(error => { console.error(error); process.exitCode = 1; });

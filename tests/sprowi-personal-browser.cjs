// The real Hub, including the native adapter, with local Windmill job responses.
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const root = path.resolve(__dirname, '..');
const flow = JSON.parse(execFileSync(path.join(root, '.venv/bin/python'),
  ['-c', 'import json,yaml; print(json.dumps(yaml.safe_load(open("windmill_factory/legacy-v1.yaml"))))'], {cwd:root}));
const provider = {name:'Fixture',model:'test'};
const factories = [
  {id:'kursplan',name:'Kursplan',project_id:'project'},
  {id:'without',name:'Without project',project_id:null},
  {id:'alt',name:'Archive',project_id:'project',registry:{imported:true,active:false}}
].map(factory => ({...factory,configuration:flow}));
const state = {
  factories, factory:flow, stations:flow.stations, chats:[], project_registry:{connected:false},
  projects:[{id:'project',name:'Kursplan',source:'https://example.invalid/kursplan',ref:'HEAD'}],
  runs:[], portfolio:null, provider, model_providers:[provider], windmill:{configured:true}
};

(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined});
  try {
    const page = await browser.newPage({viewport:{width:1280,height:840},reducedMotion:'reduce'});
    page.setDefaultTimeout(10000);
    const errors = [], writes = [];
    page.on('pageerror', error => errors.push(String(error)));
    await page.route('http://hub.test/**', route => {
      const url = new URL(route.request().url());
      const file = url.pathname === '/' ? 'static/index.html' : url.pathname.slice(1);
      return file.startsWith('static/') ? route.fulfill({path:path.join(root,file)}) : route.abort();
    });
    await require('./native/fixture.cjs').install(page, async route => {
      const request = route.request(), url = new URL(request.url());
      if (request.method() !== 'GET') {
        writes.push([url.pathname,request.postDataJSON()]);
        if (url.pathname !== '/api/factories') return route.abort();
        const factory = {...request.postDataJSON(),id:'fresh',configuration:flow};
        factories.push(factory);
        return route.fulfill({json:factory});
      }
      if (url.pathname === '/api/state') return route.fulfill({json:state});
      if (url.pathname === '/api/health') return route.fulfill({json:{windmill:'connected'}});
      return route.fulfill({json:null});
    });
    await page.addInitScript(() => sessionStorage.setItem('factory-windmill-token','local-test'));
    await page.goto('http://hub.test/');
    const button = name => page.getByRole('button',{name,exact:true});
    const dialog = page.getByRole('dialog',{name:'Own idea'});
    const input = dialog.getByLabel('Your idea');
    const target = dialog.getByLabel('Target factory');
    const task = page.locator('#task');
    const ask = page.getByRole('textbox',{name:'Question or idea for Sprowi'});
    const openPanel = async () => {
      if (!await ask.isVisible()) await button('Ask Sprowi').click();
      await ask.waitFor();
    };
    const openIdea = async () => {
      await openPanel();
      await button('Own idea').click();
      await input.waitFor();
    };
    const home = () => page.locator('.wordmark').click();

    // GIVEN no portfolio WHEN a personal idea names a connected Factory THEN
    // both fields remain editable until confirmation and no source is invented.
    await openPanel();
    const proposal = 'Students can join a waiting list';
    await ask.fill('Idea for the factory Kursplan: ' + proposal);
    await ask.press('Enter');
    assert.equal(await input.inputValue(),proposal);
    assert.equal(await target.inputValue(),'kursplan');
    assert.deepEqual(await target.locator('option').allTextContents(),['Choose factory …','Kursplan']);
    const edited = proposal + '\nWithout signing up and without an app.';
    await input.fill(edited);
    await button('Prepare order').click();
    await task.waitFor();
    assert.equal(await task.inputValue(),edited);
    assert.equal(new URL(page.url()).searchParams.get('fabrik'),'kursplan');
    await home();

    // GIVEN an existing draft WHEN adding more text THEN a long or blank
    // idea stays in the dialog and valid input is appended without data loss.
    await page.setViewportSize({width:320,height:780});
    await openIdea();
    assert.equal(await input.inputValue(),'');
    assert.ok(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth && el.getBoundingClientRect().right <= innerWidth));
    await target.selectOption('kursplan');
    await button('Append to draft').click();
    assert.match(await dialog.getByRole('alert').innerText(),/your idea first/);
    const limit = await task.evaluate(el => el.maxLength);
    await input.fill('a'.repeat(limit+1));
    await dialog.getByRole('button',{name:'New factory',exact:true}).click();
    assert.match(await dialog.getByRole('alert').innerText(),/idea is too long/);
    await input.fill('a'.repeat(limit));
    await button('Append to draft').click();
    assert.match(await dialog.getByRole('alert').innerText(),/draft is too long/);
    const addition = 'Reminder by email';
    await input.fill(addition);
    await button('Append to draft').click();
    await task.waitFor();
    assert.equal(await task.inputValue(),edited+'\n\n'+addition);
    await home();

    // GIVEN a stale Factory WHEN its connection disappears during polling
    // THEN keep the text for another destination. Canceling creates nothing.
    await openIdea();
    await target.selectOption('kursplan');
    const own = 'Lend tools in the neighborhood';
    await input.fill(own);
    factories[0].registry = {imported:true,active:false};
    await page.locator('#home-count').filter({hasText:'1 factory'}).waitFor({state:'attached'});
    await button('Append to draft').click();
    assert.match(await dialog.getByRole('alert').innerText(),/factory has changed/);
    await dialog.getByRole('button',{name:'New factory',exact:true}).click();
    await page.locator('#factory-settings-name').press('Escape');
    assert.deepEqual(writes,[]);

    // WHEN the owner confirms the new Factory without a repository THEN
    // preserve the idea as an editable draft and require a connection to run.
    await openPanel();
    await ask.fill('What needs me?');
    await ask.press('Enter');
    await openIdea();
    assert.equal(await input.inputValue(),own);
    assert.equal(await target.count(),0);
    await dialog.getByRole('button',{name:'New factory',exact:true}).click();
    await page.locator('#factory-settings-name').fill('Verleih');
    await page.locator('#factory-settings-save').click();
    await task.waitFor();
    assert.equal(await task.inputValue(),own);
    assert.ok(await page.locator('#start').isDisabled());
    assert.deepEqual(writes,[['/api/factories',{name:'Verleih',project_id:null}]]);
    assert.deepEqual(errors,[]);
    console.log('PASS personal ideas, destination, append, limits, stale Factory, cancel and repository-free handoff');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });

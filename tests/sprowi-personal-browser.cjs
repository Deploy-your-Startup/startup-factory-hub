// The real Hub, including the native adapter, with local Windmill job responses.
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const root = path.resolve(__dirname, '..');
const flow = JSON.parse(execFileSync(path.join(root, '.venv/bin/python'),
  ['-c', 'import json,yaml; print(json.dumps(yaml.safe_load(open("factory.yaml"))))'], {cwd:root}));
const provider = {name:'Fixture',model:'test'};
const factories = [
  {id:'kursplan',name:'Kursplan',project_id:'project'},
  {id:'ohne',name:'Ohne Projekt',project_id:null},
  {id:'alt',name:'Archiv',project_id:'project',registry:{imported:true,active:false}}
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
    const dialog = page.getByRole('dialog',{name:'Eigene Idee'});
    const input = dialog.getByLabel('Deine Idee');
    const target = dialog.getByLabel('Zielfabrik');
    const task = page.locator('#task');
    const ask = page.getByRole('textbox',{name:'Frage oder Idee für Sprowi'});
    const openPanel = async () => {
      if (!await ask.isVisible()) await button('Sprowi fragen').click();
      await ask.waitFor();
    };
    const openIdea = async () => {
      await openPanel();
      await button('Eigene Idee').click();
      await input.waitFor();
    };
    const home = () => page.locator('.wordmark').click();

    // GIVEN no portfolio WHEN a personal idea names a connected Factory THEN
    // both fields remain editable until confirmation and no source is invented.
    await openPanel();
    const proposal = 'Schüler können sich auf eine Warteliste setzen';
    await ask.fill('Idee für die Fabrik Kursplan: ' + proposal);
    await ask.press('Enter');
    assert.equal(await input.inputValue(),proposal);
    assert.equal(await target.inputValue(),'kursplan');
    assert.deepEqual(await target.locator('option').allTextContents(),['Fabrik wählen …','Kursplan']);
    const edited = proposal + '\nOhne Anmeldung und ohne App.';
    await input.fill(edited);
    await button('Auftrag vorbereiten').click();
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
    await button('An Entwurf anhängen').click();
    assert.match(await dialog.getByRole('alert').innerText(),/zuerst deine Idee/);
    const limit = await task.evaluate(el => el.maxLength);
    await input.fill('a'.repeat(limit+1));
    await dialog.getByRole('button',{name:'Neue Fabrik',exact:true}).click();
    assert.match(await dialog.getByRole('alert').innerText(),/Idee ist zu lang/);
    await input.fill('a'.repeat(limit));
    await button('An Entwurf anhängen').click();
    assert.match(await dialog.getByRole('alert').innerText(),/Entwurf ist zu lang/);
    const addition = 'Erinnerung per E-Mail';
    await input.fill(addition);
    await button('An Entwurf anhängen').click();
    await task.waitFor();
    assert.equal(await task.inputValue(),edited+'\n\n'+addition);
    await home();

    // GIVEN a stale Factory WHEN its connection disappears during polling
    // THEN keep the text for another destination. Canceling creates nothing.
    await openIdea();
    await target.selectOption('kursplan');
    const own = 'Werkzeug in der Nachbarschaft verleihen';
    await input.fill(own);
    factories[0].registry = {imported:true,active:false};
    await page.locator('#home-count').filter({hasText:'1 Fabrik'}).waitFor({state:'attached'});
    await button('An Entwurf anhängen').click();
    assert.match(await dialog.getByRole('alert').innerText(),/Fabrik hat sich geändert/);
    await dialog.getByRole('button',{name:'Neue Fabrik',exact:true}).click();
    await page.locator('#factory-settings-name').press('Escape');
    assert.deepEqual(writes,[]);

    // WHEN the owner confirms the new Factory without a repository THEN
    // preserve the idea as an editable draft and require a connection to run.
    await openPanel();
    await ask.fill('Was braucht mich?');
    await ask.press('Enter');
    await openIdea();
    assert.equal(await input.inputValue(),own);
    assert.equal(await target.count(),0);
    await dialog.getByRole('button',{name:'Neue Fabrik',exact:true}).click();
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

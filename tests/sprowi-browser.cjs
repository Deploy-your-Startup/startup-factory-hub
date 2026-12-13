// Real Hub and Windmill UI adapter, with local job responses at the API boundary.
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const root = path.resolve(__dirname, '..');
const flow = JSON.parse(execFileSync(path.join(root, '.venv/bin/python'),
  ['-c', 'import json,yaml; print(json.dumps(yaml.safe_load(open("factory.yaml"))))'], {cwd:root}));
const factories = ['Kursplan','Atelier','Markthalle'].map(name =>
  ({name, id:name.toLowerCase(), project_id:'project-'+name, configuration:flow}));
const state = {
  factories, factory:flow, stations:flow.stations, chats:[], project_registry:{connected:false},
  projects:factories.map(f => ({id:f.project_id,name:f.name,source:'https://example.invalid/'+f.name,ref:'HEAD'})),
  runs:[
    {factory_id:'atelier', id:'approve', created:1, task:'Farben wählen', stage:'approval', state:'awaiting_approval'},
    {factory_id:'kursplan', id:'build', created:2, task:'Kalender bauen', stage:'implement', state:'running'}
  ],
  portfolio:{halls:[],discovery:{stations:{}},ideas:[
    {file:'001-links.md',title:'Freie Kursplätze per Link vergeben',target:'Kursplan',markdown:'# Link\n\n## Evidence\n\nDrei Anfragen <b>Text</b>',digest:'abc'},
    {file:'002-tools.md',title:'Werkzeug teilen',target:'new-startup'}
  ]},
  provider:{name:'Fixture',model:'test'}, model_providers:[], windmill:{configured:true}
};

(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined});
  try {
    const page = await browser.newPage({viewport:{width:1366,height:900}});
    page.setDefaultTimeout(7500);
    const errors = [], writes = [];
    let releaseRun;
    const pendingRun = new Promise(resolve => { releaseRun = resolve; });
    page.on('pageerror', error => errors.push(String(error)));
    await page.route('http://hub.test/**', route => {
      const url = new URL(route.request().url());
      const file = url.pathname === '/' ? 'static/index.html' : url.pathname.slice(1);
      if (!file.startsWith('static/')) return route.abort();
      return route.fulfill({path:path.join(root,file)});
    });
    await require('./native/fixture.cjs').install(page, async route => {
      const request = route.request(), url = new URL(request.url());
      if (request.method() !== 'GET') {
        writes.push(url.pathname);
        if (url.pathname === '/api/runs') {
          if (request.postDataJSON().factory_id === 'kursplan') {
            return route.fulfill({status:400,json:{
              detail:'startup-interface.yaml fehlt oder ist keine reguläre Datei am gewählten Git-Stand.'
            }});
          }
          await pendingRun;
          return route.fulfill({json:{id:'submitted'}});
        }
        if (url.pathname !== '/api/factories') return route.abort();
        const factory = {...request.postDataJSON(),id:'fresh',configuration:flow};
        state.factories.push(factory);
        return route.fulfill({json:factory});
      }
      if (url.pathname === '/api/state') return route.fulfill({json:state});
      if (url.pathname === '/api/health') return route.fulfill({json:{windmill:'connected'}});
      if (url.pathname === '/api/runs/approve') {
        const run = {...state.runs[0], messages:[], previous:{}, sha:'a'.repeat(40),
          configuration:{flow,provider:{model:'demo'}}, base_sha:'a'.repeat(40), human_request:{
            kind:'approval', station:'approval', questions:[], summary:'Farben prüfen'
          }};
        return route.fulfill({json:{run,steps:[]}});
      }
      return route.fulfill({json:null});
    });
    await page.addInitScript(() => sessionStorage.setItem('factory-windmill-token','local-test'));
    await page.goto('http://hub.test/');
    await page.locator('#home-count').filter({hasText:'3 Fabriken'}).waitFor({timeout:5000});
    const bubble = page.getByRole('region',{name:'Sprowi, Hub-Leiter'});
    const button = name => page.getByRole('button',{name,exact:true});
    const board = page.getByRole('region',{name:'Factory Hub'});
    const stop = board.locator('a.campus-plot[data-sprowi]');
    const zoom = () => page.locator('#home-zoom-level').innerText();
    const arrived = () => page.locator('.sprowi-character[data-pose=wave]').waitFor();
    const home = () => page.locator('.wordmark').click();
    const ideas = page.getByRole('dialog',{name:'Ideenwerkstatt'});
    const pick = async title => {
      await button('Ideen holen').click();
      await ideas.getByRole('listitem').filter({hasText:title}).getByRole('button',{name:'Idee übernehmen'}).click();
    };

    // GIVEN the real board WHEN asking for priorities, a named hall and an
    // unknown command THEN use the current data and don't send a single job.
    const desk = page.locator('#sprowi-desk');
    const prompt = desk.getByRole('textbox');
    const send = async text => { await prompt.fill(text); await prompt.press('Enter'); };
    const notice = page.locator('.sa-visit');
    await arrived();
    assert.ok(!await notice.isVisible());
    await page.keyboard.press('/');
    await send('Was braucht mich?');
    assert.equal(await desk.locator('[data-id]').count(),1);
    assert.match(await desk.innerText(),/Atelier/);
    assert.match(await desk.innerText(),/1 Fabrik\b/);
    // GIVEN a request for all factories WHEN the owner uses the new name
    // or a former command THEN Sprowi always answers in the current terms.
    for (const command of ['Zeig mir alle Fabriken', 'Hallen', 'Factory Hub']) {
      await send(command);
      assert.equal(await desk.locator('[data-id]').count(),3);
      assert.match(await desk.innerText(),/3 Fabriken/);
      assert.doesNotMatch(await desk.innerText(),/\bHalle(n)?\b/);
    }
    await send('Was ist das Wetter?');
    assert.match(await desk.innerText(),/nicht verstanden/);
    await send('Idee für Unbekannt: Kino');
    assert.match(await desk.innerText(),/Ziel ist nicht eindeutig/);
    await prompt.press('Escape');
    assert.ok(await bubble.isVisible());
    await button('Sprowi fragen').click();
    await send('Zeig mir die Fabrik Kursplan');
    await stop.filter({hasText:'Kursplan'}).waitFor();
    await arrived();

    // GIVEN a filtered view WHEN the status of a hidden hall changes THEN
    // notify once, preserve the search, reveal only on request, and let the
    // user dismiss the next message without losing the current destination.
    const search = page.getByRole('searchbox',{name:'Fabrik finden'});
    await search.fill('Atelier');
    state.runs[1].state='needs_input';
    await notice.filter({hasText:'Kursplan hat eine Frage'}).waitFor({timeout:11500});
    assert.equal(await search.inputValue(),'Atelier');
    await notice.click();
    assert.equal(await search.inputValue(),'');
    assert.equal(await stop.getAttribute('data-id'),'kursplan');
    assert.ok(!await notice.isVisible());
    // A selected stop may be hidden behind the desk. A status refresh is
    // not an acknowledgement, and must leave the owner's text untouched.
    await button('Sprowi fragen').click();
    await prompt.fill('Idee für Kursplan: ');
    state.runs[1].state='completed';
    await page.locator('.sprowi-alert:not([hidden])').filter({hasText:'Kursplan ist fertig'}).waitFor({state:'attached',timeout:15000});
    assert.equal(await prompt.inputValue(),'Idee für Kursplan: ');
    await prompt.press('Escape');
    await button('Meldung verwerfen').click();
    state.runs[1].state='running';
    state.runs[0].state='stopped';
    await notice.filter({hasText:'Atelier hat angehalten'}).waitFor({timeout:11500});
    await button('Meldung verwerfen').click();
    await search.fill('Kursplan');
    await search.fill('');
    assert.ok(!await notice.isVisible());
    assert.deepEqual(writes,[]);

    // GIVEN a requested inspection WHEN the owner stops it THEN keep the
    // selected hall. A complete inspection visits up to three then returns.
    await button('Sprowi fragen').click();
    await send('Schau mal in die Fabrik');
    await button('Anhalten').click();
    assert.equal(await stop.getAttribute('data-id'),'atelier');
    await button('Sprowi fragen').click();
    await button('Kontrollgang').click();
    await bubble.filter({hasText:'Kontrollgang 2 / 3'}).waitFor();
    assert.equal(await stop.getAttribute('data-id'),'kursplan');
    await bubble.filter({hasText:'Kontrollgang beendet'}).waitFor({timeout:15000});
    assert.equal(await stop.count(),0);
    assert.deepEqual(writes,[]);
    state.runs[0].state='awaiting_approval';
    state.runs[1].state='running';
    await page.reload();

    // GIVEN a working hall and a waiting one WHEN touring THEN visit the
    // waiting hall first, walk to it and open its actual run without a write.
    await arrived();
    assert.match(await bubble.innerText(),/Atelier wartet/);
    // The guide keeps the DYS accent. Job signals use the same green and
    // amber as the original factory artwork, including the list and filters.
    const colors = await page.evaluate(() => {
      const style = (selector, pseudo) => getComputedStyle(document.querySelector(selector),pseudo);
      return {
        accent:style('.sprowi-tour').backgroundColor,
        working:style('#home-filters [data-filter="running"]','::before').backgroundColor,
        lamp:style('.campus-plot[data-state="running"] .mf-lamp').fill,
        litWindow:style('.campus-plot[data-state="running"] .mf-window').fill,
        litGlass:style('.campus-plot[data-state="running"] .mf-glass').fill,
        waitingLamp:style('.campus-plot[data-state="waiting"] .mf-lamp').fill,
        waitingWindow:style('.campus-plot[data-state="waiting"] .mf-window').fill,
        activity:style('.campus-plot[data-state="running"] .board-status','::before').backgroundColor,
        waiting:style('#home-filters [data-filter="waiting"]','::before').backgroundColor
      };
    });
    assert.equal(colors.accent,'rgb(169, 197, 223)');
    assert.equal(colors.working,'rgb(100, 219, 160)');
    assert.equal(colors.lamp,colors.working);
    assert.equal(colors.litWindow,'rgb(215, 199, 170)');
    assert.equal(colors.litGlass,colors.litWindow);
    assert.equal(colors.activity,colors.working);
    assert.equal(colors.waiting,'rgb(244, 197, 114)');
    assert.equal(colors.waitingLamp,colors.waiting);
    assert.equal(colors.waitingWindow,'rgb(69, 72, 77)');
    const avatar = button('Mit Sprowi sprechen');
    const start = await avatar.boundingBox();
    await button('Rundgang').click();
    await page.locator('.sprowi-character[data-pose=walking]').waitFor();
    await arrived();
    const end = await avatar.boundingBox();
    assert.ok(Math.hypot(end.x-start.x,end.y-start.y)>50);
    assert.equal(await stop.getAttribute('data-id'),'atelier');
    assert.equal(await stop.getAttribute('href'),'?run=approve');

    // WHEN zooming during the tour and following its action THEN the same
    // hall remains highlighted and Back returns to the saved camera.
    const roof = stop.locator('.mf-roof').first();
    const beforeWidth = (await roof.boundingBox()).width;
    const before = await zoom();
    await button('Hineinzoomen').click();
    const savedZoom = await zoom();
    const zoomed = await avatar.boundingBox();
    const factor = (await roof.boundingBox()).width / beforeWidth;
    assert.ok(Math.abs(zoomed.height-end.height*factor)<.1,'Sprowi must scale with the visited factory');
    assert.ok(parseInt(savedZoom,10)>parseInt(before,10));
    assert.equal(await stop.getAttribute('data-id'),'atelier');
    // WHEN the visited plate crosses the left edge THEN Sprowi stays on
    // that side instead of jumping to the far side and turning around.
    const edge = (await board.boundingBox()).x;
    const steps = Math.ceil((zoomed.x-edge)/60)+1;
    for (let i=0;i<steps;i++) await board.press('ArrowRight');
    assert.ok(Math.abs((await avatar.boundingBox()).x-edge)<2);
    for (let i=0;i<steps;i++) await board.press('ArrowLeft');
    assert.ok(Math.abs((await avatar.boundingBox()).x-zoomed.x)<2);
    await button('Lauf öffnen').click();
    await page.locator('#order-title').filter({hasText:'Farben wählen'}).waitFor();
    assert.equal(new URL(page.url()).search,'?run=approve');
    state.runs[0].state='completed';
    await page.goBack();
    await bubble.filter({hasText:'Das Ergebnis für Atelier'}).waitFor();
    assert.equal(await zoom(),savedZoom);
    assert.equal(await stop.getAttribute('data-state'),'passed');
    await page.emulateMedia({reducedMotion:'reduce'});
    await button('Weiter →').click();
    assert.match(await bubble.innerText(),/Kursplan arbeitet/);
    assert.equal(await stop.getAttribute('data-id'),'kursplan');
    assert.equal(await page.locator('.sprowi-character').evaluate(e=>e.getAnimations({subtree:true}).length),0);
    await button('Weiter →').press('Escape');
    await bubble.waitFor({state:'hidden'});
    await button('Mit Sprowi sprechen').press('Enter');
    await bubble.waitFor();

    // GIVEN a filtered board WHEN changing views THEN only matching halls
    // are toured and a hidden hall cannot remain the current destination.
    await search.fill('Atelier');
    await button('Rundgang').click();
    assert.equal(await stop.getAttribute('data-id'),'atelier');
    await button('Zum Eingang').waitFor();
    await page.locator('#home-list-toggle').click();
    await page.locator('#home-list a[data-sprowi][data-id="atelier"]').waitFor();
    await page.locator('#home-list-toggle').click();
    await search.fill('Markthalle');
    await button('Rundgang').click();
    assert.equal(await stop.getAttribute('data-id'),'markthalle');
    assert.match(await bubble.innerText(),/Markthalle/);
    assert.match(await bubble.innerText(),/Fabrik 1 \/ 1/);
    assert.ok(await button('Fabrik öffnen').isVisible());
    await button('Zum Eingang').click();
    await search.press('Escape');
    assert.deepEqual(writes,[]);

    await page.emulateMedia({reducedMotion:'no-preference'});
    // GIVEN a saved idea WHEN selecting a connected Factory THEN prepare an
    // editable order. A second handoff preserves the owner's unsent work.
    await pick('Freie Kursplätze');
    assert.equal(await ideas.getByLabel('Zielfabrik').inputValue(),'kursplan');
    await ideas.getByText('Recherche lesen').click();
    assert.equal(await ideas.locator('.idea-content b').count(),0);
    await button('Auftrag vorbereiten').click();
    await page.locator('.idea-journey.sent').waitFor();
    const task = page.locator('#task');
    await task.waitFor();
    assert.equal(new URL(page.url()).searchParams.get('fabrik'),'kursplan');
    assert.match(await task.inputValue(),/Freie Kursplätze.*ideas\/001-links.md/s);
    assert.match(await task.inputValue(),/Drei Anfragen <b>Text<\/b>/);
    await task.fill('Mein vorhandener Entwurf');
    await home();
    await pick('Freie Kursplätze');
    await button('An Entwurf anhängen').click();
    await task.waitFor();
    assert.match(await task.inputValue(),/^Mein vorhandener Entwurf\s+Freie Kursplätze/);
    await home();
    await page.setViewportSize({width:320,height:800});
    const fits = async () => {
      const bounds = await bubble.boundingBox();
      assert.ok(bounds.x>=0 && bounds.x+bounds.width<=320);
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    };
    await fits();
    await pick('Werkzeug teilen');
    assert.equal(await ideas.getByLabel('Zielfabrik').inputValue(),'');
    assert.ok(await button('Auftrag vorbereiten').isDisabled());
    await ideas.getByRole('button',{name:'Neue Fabrik',exact:true}).click();
    await page.keyboard.press('Escape');
    assert.deepEqual(writes,[]);

    // WHEN the owner confirms the new Factory THEN only the Factory is
    // created. The first order is still a draft, even on a narrow screen.
    await pick('Werkzeug teilen');
    await ideas.getByRole('button',{name:'Neue Fabrik',exact:true}).click();
    await page.locator('#factory-settings-name').fill('Verleih');
    await page.locator('#startup-cli summary').click();
    assert.match(await page.locator('#startup-cli code').textContent(),/startup bootstrap --output-dir projects\/startups --project-name verleih$/);
    await page.locator('#factory-settings-project').selectOption('project-Atelier');
    await page.locator('#factory-settings-save').click();
    await page.locator('.idea-journey.built').waitFor();
    await page.emulateMedia({reducedMotion:'reduce'});
    await task.waitFor();
    assert.match(await page.locator('#composer-project').innerText(),/Verleih.*Atelier/);
    assert.match(await task.inputValue(),/^Werkzeug teilen.*ideas\/002-tools.md/s);
    await home();

    // GIVEN a changed import WHEN trying to reuse an open idea THEN the UI
    // refuses the stale selection. All seven halls are now on one board.
    await pick('Freie Kursplätze');
    state.portfolio.ideas[0].title = 'Anderer Inhalt';
    for (let i=0;i<3;i++) state.factories.push({id:'extra'+i,name:'Test '+i,configuration:flow});
    await page.locator('#home-count').filter({hasText:'7 Fabriken'}).waitFor({state:'attached'});
    await button('An Entwurf anhängen').click();
    assert.match(await ideas.getByRole('alert').innerText(),/geändert/);
    await page.keyboard.press('Escape');
    assert.equal(await board.locator('a.campus-plot').count(),7);
    await button('Rundgang').click();
    for (let i=0;i<6;i++) {
      await fits();
      await button('Weiter →').click();
    }
    assert.match(await bubble.innerText(),/Test 2/);
    assert.equal(await stop.getAttribute('data-id'),'extra2');
    assert.equal(await stop.getAttribute('href'),'?fabrik=extra2&view=design');
    await fits();
    await button('Zum Eingang').click();
    await fits();
    assert.deepEqual(writes,['/api/factories']);

    // GIVEN an idea for an older project WHEN Windmill rejects the missing
    // contract THEN the owner sees which file is missing and keeps the draft.
    await pick('Anderer Inhalt');
    await button('An Entwurf anhängen').click();
    await task.waitFor();
    const rejected = await task.inputValue();
    assert.match(rejected,/Anderer Inhalt/);
    await page.locator('#start').click();
    await page.locator('#toast').filter({hasText:'startup-interface.yaml fehlt'}).waitFor();
    assert.equal(await task.inputValue(),rejected);
    assert.equal(new URL(page.url()).searchParams.get('fabrik'),'kursplan');
    assert.deepEqual(writes,['/api/factories','/api/runs']);
    await home();

    // GIVEN a slow run request WHEN the owner switches halls and prepares
    // another idea THEN receiving the old run must leave the new draft alone.
    await pick('Werkzeug teilen');
    await ideas.getByLabel('Zielfabrik').selectOption('fresh');
    await button('An Entwurf anhängen').click();
    await task.waitFor();
    const [request] = await Promise.all([
      page.waitForRequest('**/jobs/run/p/f/factory/new_run'),
      page.locator('#start').click()
    ]);
    assert.equal(JSON.parse(request.postDataJSON().payload).value.factory_id,'fresh');
    await home();
    await pick('Anderer Inhalt');
    await button('An Entwurf anhängen').click();
    await task.waitFor();
    const saved = await task.inputValue();
    assert.equal(saved,rejected);
    releaseRun();
    await page.locator('#toast').filter({hasText:'Feature angenommen'}).waitFor();
    assert.equal(await task.inputValue(),saved);
    assert.ok(saved.startsWith('Mein vorhandener Entwurf'));
    assert.equal(new URL(page.url()).searchParams.get('fabrik'),'kursplan');
    assert.deepEqual(writes,['/api/factories','/api/runs','/api/runs']);
    assert.deepEqual(errors,[]);
    console.log('PASS Sprowi tour, zoom, Back, filtered list, drafts, contract rejection, new Factory, stale ideas, mobile and reduced motion');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });

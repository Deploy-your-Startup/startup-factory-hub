// The shipped Hub via the native adapter, with local Windmill job responses.
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const path = require('node:path');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const fixture = require('./native/fixture.cjs');
const root = path.resolve(__dirname,'..');
const flow = JSON.parse(execFileSync(path.join(root,'.venv/bin/python'),[
  '-c','import json,yaml; print(json.dumps(yaml.safe_load(open("factory.yaml"))))'
],{cwd:root,encoding:'utf8'}));
const names = ['Kursplan','Atelier','Markthalle','Leselampe','Lastenrad','Kiezgarten','Klangbild','Nordlicht','Holz & Ton'];
const factories = names.map((name,i)=>({name,id:'f'+i,project_id:'p'+i,configuration:flow}));
const state = {
  factories, factory:flow, stations:flow.stations, chats:[], project_registry:{connected:false},
  projects:factories.map(f=>({id:f.project_id,name:f.name,source:'https://example.invalid/'+f.id,ref:'HEAD'})),
  runs:[
    {factory_id:'f0',id:'build',created:1,task:'Kalender bauen',stage:'implement',state:'running'},
    {factory_id:'f1',id:'review',created:2,task:'Farben wählen',stage:'approval',state:'awaiting_approval'},
    {factory_id:'f2',id:'photos',order_id:'photos',created:3,task:'Fotos ergänzen',stage:'implement',state:'running'},
    {factory_id:'f2',id:'menu',order_id:'menu',created:4,task:'Menü prüfen',stage:'result',state:'completed'}
  ],
  portfolio:{halls:[],discovery:{stations:{}},ideas:[{file:'001-links.md',title:'Kursplätze vergeben',target:'Kursplan'}]},
  provider:{name:'Fixture',model:'test'},model_providers:[],windmill:{configured:true}
};

(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined});
  try {
    const page = await browser.newPage({viewport:{width:1366,height:900},reducedMotion:'reduce'});
    page.setDefaultTimeout(9000);
    const errors = [], writes = [];
    page.on('pageerror',error=>errors.push(error.message));
    await page.route('**/*',route=>{
      const url = new URL(route.request().url());
      const file = url.pathname==='/' ? '/static/index.html' : url.pathname;
      if (url.origin!=='http://campus.test' || !file.startsWith('/static/')) return route.abort();
      return route.fulfill({path:path.join(root,file)});
    });
    await fixture.install(page,route=>{
      const request = route.request(), url = new URL(request.url());
      if (request.method()!=='GET') {
        writes.push(url.pathname);
        return route.abort();
      }
      if (url.pathname==='/api/state') return route.fulfill({json:state});
      if (url.pathname==='/api/health') return route.fulfill({json:{windmill:'connected'}});
      return route.fulfill({json:null});
    });
    await page.addInitScript(()=>sessionStorage.setItem('factory-windmill-token','campus-fixture'));
    await page.goto('http://campus.test/');
    const board = page.getByRole('region',{name:'Factory Hub',exact:true});
    const toggle = page.locator('#home-scene-toggle');
    const scene = page.getByRole('region',{name:'Fabrikgelände',exact:true});
    const plots = scene.locator('svg a.yard-plot[data-id]');
    const ids = () => plots.evaluateAll(links=>links.map(a=>a.dataset.id));
    const bubble = page.getByRole('region',{name:'Sprowi, Hub-Leiter'});
    const button = name => page.getByRole('button',{name,exact:true});
    const search = page.getByRole('searchbox',{name:'Fabrik finden'});
    const fits = async () => {
      const bounds = await bubble.boundingBox();
      assert.ok(bounds && bounds.x>=0 && bounds.x+bounds.width<=page.viewportSize().width+1);
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    };

    // GIVEN nine halls WHEN switching from the default board THEN each hall
    // occurs once across the two sections, with its own status and destination.
    await board.locator('[data-id="f8"]').waitFor();
    const exterior = root => root.locator('[data-id="f0"] .mf-factory').innerHTML();
    const original = await exterior(board);
    await toggle.click();
    await scene.waitFor();
    await fits();
    await page.reload();
    await plots.first().waitFor();
    const first = await ids();
    assert.equal(first.length,6);
    assert.equal(await exterior(scene),original);
    const night = page.locator('#yard-night');
    const isNight = () => page.locator('#home-page').evaluate(home=>home.classList.contains('night'));
    assert.equal(await night.getAttribute('aria-pressed'),'false');
    await night.click();
    assert.equal(await night.getAttribute('aria-pressed'),'true');
    assert.ok(await isNight());
    await night.click();
    assert.equal(await night.getAttribute('aria-pressed'),'false');
    assert.ok(!await isNight());
    assert.deepEqual(await ids(),first);
    await page.locator('#yard-next').click();
    const second = await ids();
    const workshop = scene.getByRole('button',{name:'Ideenwerkstatt, 1 Idee',exact:true});
    await workshop.press('Space');
    await page.locator('#portfolio-ideas-dialog').waitFor();
    await page.keyboard.press('Escape');
    await scene.getByRole('button',{name:/Neue Fabrik/}).click();
    await page.locator('#factory-settings-name').waitFor();
    await page.keyboard.press('Escape');
    assert.deepEqual([...first,...second].sort(),factories.map(f=>f.id).sort());
    const away = factories.find(f=>second.includes(f.id) && !state.runs.some(run=>run.factory_id===f.id));
    const plot = id => scene.locator('a.yard-plot[data-id="'+id+'"]');

    // WHEN opening an idle hall from the second section THEN it opens the
    // designer and Back restores the same section instead of resetting the view.
    const destination = '?fabrik='+away.id+'&view=design';
    assert.equal(await plot(away.id).getAttribute('href'),destination);
    await plot(away.id).click();
    await page.locator('#designer-title').waitFor();
    assert.equal(new URL(page.url()).search,destination);
    assert.equal(new URL(page.url()).searchParams.get('view'),'design');
    await page.goBack();
    await scene.waitFor();
    assert.deepEqual(await ids(),second);
    await page.goForward();
    await page.locator('#designer-title').waitFor();
    await page.goBack();
    await scene.waitFor();
    assert.deepEqual(await ids(),second);
    await page.locator('#yard-prev').click();
    assert.deepEqual(await ids(),first);
    assert.equal(await plot('f0').getAttribute('data-state'),'running');
    assert.equal(await plot('f1').getAttribute('href'),'?run=review');

    // Multiple orders must open the same choice of line and runs as the board.
    await plot('f2').press('Enter');
    const overview = page.locator('#factory-runs');
    await overview.waitFor();
    assert.equal(new URL(page.url()).search,'?fabrik=f2&view=runs');
    const lines = overview.getByRole('navigation',{name:'Produktionslinien'});
    assert.equal(await lines.getByRole('link',{name:/Standardlinie/}).getAttribute('href'),'?fabrik=f2&view=design');
    assert.equal(await overview.locator('a[href^="?run="]').count(),2);
    await page.goBack();
    await scene.waitFor();
    assert.deepEqual(await ids(),first);

    // GIVEN one approval WHEN touring THEN Sprowi starts there. A request
    // for a named hall can take him to another section without opening it.
    await button('Rundgang').click();
    await scene.locator('.yard-plot[data-sprowi][data-id="f1"]').waitFor();
    assert.match(await bubble.innerText(),/Atelier/);
    await button('Sprowi fragen').click();
    const prompt = page.getByRole('textbox',{name:'Frage oder Idee für Sprowi'});
    await prompt.fill('Zeig mir '+away.name);
    await prompt.press('Enter');
    await scene.locator('.yard-plot[data-sprowi][data-id="'+away.id+'"]').waitFor();
    assert.deepEqual(await ids(),second);

    // WHEN searching in the narrow view THEN only the requested hall is
    // available. Clearing the search and switching back restores all nine.
    await page.setViewportSize({width:320,height:780});
    await search.fill('Holz & Ton');
    await plot('f8').waitFor();
    assert.deepEqual(await ids(),['f8']);
    const result = await plot('f8').boundingBox();
    assert.ok(result.x>=0 && result.x+result.width<=page.viewportSize().width);
    const roof = await plot('f8').locator('.mf-roof').first().boundingBox();
    const panel = await bubble.boundingBox();
    assert.ok(panel.y+panel.height<=roof.y);
    await search.press('Enter');
    assert.ok(await plot('f8').evaluate(link=>document.activeElement===link));
    await fits();
    await search.press('Escape');
    assert.deepEqual(await ids(),second);
    await search.fill('Kein Treffer');
    assert.deepEqual(await ids(),[]);
    await button('Filter löschen').click();
    assert.equal(await search.inputValue(),'');
    assert.deepEqual(await ids(),first);
    await toggle.click();
    await board.waitFor();
    assert.equal(await board.locator('a.campus-plot:visible').count(),9);
    assert.ok(!await scene.isVisible());
    await page.reload();
    await board.locator('[data-id="f8"]').waitFor();
    assert.equal(await toggle.getAttribute('aria-pressed'),'false');
    assert.deepEqual(errors,[]);
    assert.deepEqual(writes,[]);
    console.log('PASS campus: day/night, sections, destinations, history, Sprowi tour, cross-section question, mobile search and board reload');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});

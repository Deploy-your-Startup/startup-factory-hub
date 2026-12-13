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

function center({x,y,width,height}) {
  return {x:x+width/2,y:y+height/2};
}

async function assertMoved(element,previous,dx,dy) {
  const start = center(previous), end = center(await element.boundingBox());
  assert.ok(Math.abs(end.x-start.x-dx)<2 && Math.abs(end.y-start.y-dy)<2,
    'Expected displacement '+[dx,dy]+', got '+[end.x-start.x,end.y-start.y]);
}

async function assertInView(scene,plots) {
  const area = await scene.boundingBox();
  const clipped = await plots.evaluateAll((links,area)=>links.filter(link=>{
    const box = link.getBoundingClientRect();
    return !box.width || !box.height || box.left<area.x-1 || box.right>area.x+area.width+1 ||
      box.top<area.y-1 || box.bottom>area.y+area.height+1;
  }).map(link=>link.dataset.id),area);
  assert.deepEqual(clipped,[],'Factories clipped by the floor viewport');
}

(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined});
  try {
    const page = await browser.newPage({viewport:{width:1366,height:900},hasTouch:true,reducedMotion:'reduce'});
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
    const plot = id => scene.locator('a.yard-plot[data-id="'+id+'"]');
    const ids = () => plots.evaluateAll(links=>links.map(a=>a.dataset.id));
    const zoom = async () => parseInt(await page.locator('#home-zoom-level').innerText(),10);
    const bubble = page.getByRole('region',{name:'Sprowi, Hub-Leiter'});
    const button = name => page.getByRole('button',{name,exact:true});
    const search = page.getByRole('searchbox',{name:'Fabrik finden'});
    const fits = async () => {
      const bounds = await bubble.boundingBox();
      assert.ok(bounds && bounds.x>=0 && bounds.x+bounds.width<=page.viewportSize().width+1);
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    };

    // GIVEN nine factories WHEN switching from the board THEN every factory
    // fits on one continuous floor, with its own status and destination.
    await board.locator('[data-id="f8"]').waitFor();
    const exterior = root => root.locator('[data-id="f0"] .mf-factory').innerHTML();
    const original = await exterior(board);
    await toggle.click();
    await scene.waitFor();
    await fits();
    await page.reload();
    await plots.first().waitFor();
    const all = await ids();
    assert.deepEqual([...all].sort(),factories.map(f=>f.id).sort());
    assert.equal(await page.locator('#yard-pages, #yard-prev, #yard-next').count(),0);
    await assertInView(scene,plots);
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
    assert.deepEqual(await ids(),all);
    const workshop = scene.getByRole('button',{name:'Ideenwerkstatt, 1 Idee',exact:true});
    await workshop.press('Space');
    await page.locator('#portfolio-ideas-dialog').waitFor();
    await page.keyboard.press('Escape');
    await scene.getByRole('button',{name:/Neue Fabrik/}).click();
    await page.locator('#factory-settings-name').waitFor();
    await page.keyboard.press('Escape');

    // WHEN zooming by button or wheel THEN the floor changes size. The roof
    // under the pointer stays anchored while zooming with the wheel.
    const away = factories[6], target = plot(away.id), peer = plot('f4');
    // GIVEN normal motion, camera changes must reach the avatar in the same
    // frame as the floor, keeping the same proportions without a trailing animation.
    await page.emulateMedia({reducedMotion:'no-preference'});
    const avatar = button('Mit Sprowi sprechen');
    const building = target.locator('.mf-roof').first();
    const entrance = await avatar.boundingBox();
    const roofWidth = (await building.boundingBox()).width;
    const stableGuide = async () => {
      const after = await avatar.boundingBox();
      assert.deepEqual(await avatar.evaluate(el=>el.getAnimations().map(a=>a.transitionProperty)),[]);
      const factor = (await building.boundingBox()).width / roofWidth;
      assert.ok(Math.abs(after.height-entrance.height*factor)<.1 && Math.abs(after.width-entrance.width*factor)<.1,
        'Sprowi and the roof must scale together at '+await zoom()+'%');
    };
    await scene.press('ArrowLeft');
    await assertMoved(avatar,entrance,60,0);
    await scene.press('ArrowRight');
    await assertMoved(avatar,entrance,0,0);
    await button('Alle einpassen').click();
    const fittedZoom = await zoom(), fitted = await target.boundingBox();
    await button('Hineinzoomen').click();
    assert.ok(await zoom()>fittedZoom && (await target.boundingBox()).width>fitted.width);
    await stableGuide();
    await button('Herauszoomen').click();
    assert.equal(await zoom(),fittedZoom);
    for (const [key,id] of [['+','in'],['-','out']]) {
      const control = page.locator('#home-zoom-'+id);
      for (let i=0;i<32 && await control.isEnabled();i++) {
        await scene.press(key);
        await stableGuide();
      }
      assert.ok(await control.isDisabled());
    }
    await button('Alle einpassen').click();
    const originalRoof = await building.boundingBox(), anchor = center(originalRoof);
    await page.mouse.move(anchor.x,anchor.y);
    await page.mouse.wheel(0,-120);
    await page.waitForFunction(level=>parseInt(document.querySelector('#home-zoom-level').innerText,10)>level,fittedZoom);
    await assertMoved(building,originalRoof,0,0);
    const scaled = await target.boundingBox(), neighbor = await peer.boundingBox();
    assert.ok(scaled.width>fitted.width);

    // WHEN dragging a building THEN the whole floor pans. No click opens it
    // and no custom arrangement is saved to the separate board.
    assert.ok(await target.evaluate(link=>link.matches(':hover')));
    await page.mouse.down();
    await page.mouse.move(anchor.x-36,anchor.y+17,{steps:6});
    await page.mouse.up();
    await assertMoved(target,scaled,-36,17);
    await assertMoved(peer,neighbor,-36,17);
    await stableGuide();
    await page.emulateMedia({reducedMotion:'reduce'});
    assert.equal(new URL(page.url()).search,'');
    assert.ok(await scene.isVisible());

    // WHEN opening an idle factory THEN the designer opens. Back restores
    // both the zoom and the pan, even after traversing history twice.
    const saved = await target.boundingBox(), savedZoom = await zoom();
    const destination = '?fabrik='+away.id+'&view=design';
    assert.equal(await target.getAttribute('href'),destination);
    await target.click();
    await page.locator('#designer-title').waitFor();
    assert.equal(new URL(page.url()).search,destination);
    assert.equal(new URL(page.url()).searchParams.get('view'),'design');
    await page.goBack();
    await scene.waitFor();
    assert.equal(await zoom(),savedZoom);
    await assertMoved(target,saved,0,0);
    await page.goForward();
    await page.locator('#designer-title').waitFor();
    await page.goBack();
    await scene.waitFor();
    assert.equal(await zoom(),savedZoom);
    await assertMoved(target,saved,0,0);
    await scene.press('0');
    assert.equal(await zoom(),fittedZoom);
    await assertMoved(target,fitted,0,0);
    await assertInView(scene,plots);
    assert.deepEqual(await ids(),all);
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
    assert.deepEqual(await ids(),all);

    // GIVEN a zoomed floor WHEN touring THEN Sprowi brings the pending
    // approval and then a named factory into view without opening either.
    for (let i=0;i<3;i++) await scene.press('+');
    assert.ok(await zoom()>fittedZoom);
    await button('Rundgang').click();
    await scene.locator('.yard-plot[data-sprowi][data-id="f1"]').waitFor();
    await assertInView(scene,plot('f1'));
    assert.match(await bubble.innerText(),/Atelier/);
    await button('Sprowi fragen').click();
    const prompt = page.getByRole('textbox',{name:'Frage oder Idee für Sprowi'});
    await prompt.fill('Zeig mir '+away.name);
    await prompt.press('Enter');
    await scene.locator('.yard-plot[data-sprowi][data-id="'+away.id+'"]').waitFor();
    await assertInView(scene,target);
    assert.deepEqual(await ids(),all);

    // GIVEN a narrow viewport WHEN spreading two fingers THEN the same floor
    // zooms, not the document. Fitting shows all nine factories together.
    await page.setViewportSize({width:320,height:780});
    await button('Alle einpassen').click();
    await assertInView(scene,plots);
    await stableGuide();
    const compact = await target.boundingBox();
    // Keep both touches on the floor, clear of the visiting Sprowi button.
    const yard = await scene.boundingBox();
    const x = yard.x+yard.width/2, y = yard.y+yard.height*.8;
    const session = await page.context().newCDPSession(page);
    const fingers = offset => [{id:1,x:x-offset,y},{id:2,x:x+offset,y}];
    await session.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:fingers(25)});
    await session.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:fingers(50)});
    await session.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
    await session.detach();
    assert.ok((await target.boundingBox()).width>compact.width);
    await stableGuide();
    assert.equal(await page.evaluate(()=>visualViewport.scale),1);
    await button('Alle einpassen').click();
    await assertInView(scene,plots);

    // WHEN searching in the narrow view THEN only the requested hall is
    // available. Clearing the search and switching back restores all nine.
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
    assert.deepEqual(await ids(),all);
    await search.fill('Kein Treffer');
    assert.deepEqual(await ids(),[]);
    await button('Filter löschen').click();
    assert.equal(await search.inputValue(),'');
    assert.deepEqual(await ids(),all);
    await toggle.click();
    await board.waitFor();
    assert.equal(await board.locator('a.campus-plot:visible').count(),9);
    assert.ok(!await page.locator('#home-reset').isVisible());
    assert.ok(!await scene.isVisible());
    await page.reload();
    await board.locator('[data-id="f8"]').waitFor();
    assert.equal(await toggle.getAttribute('aria-pressed'),'false');
    assert.deepEqual(errors,[]);
    assert.deepEqual(writes,[]);
    console.log('PASS campus: continuous floor, zoom, pan, pinch, history, destinations, day/night, Sprowi, mobile search and board reload');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});

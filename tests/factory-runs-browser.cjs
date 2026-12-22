// The shipped app and native adapter, with only Windmill replaced by a controlled fixture.
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const fixture = require('./native/fixture.cjs');
const root = path.resolve(__dirname, '..');
const [flow, split] = JSON.parse(execFileSync(path.join(root,'.venv/bin/python'), [
  '-c',`import json,yaml
from windmill_factory.line import configure
template = yaml.safe_load(open("windmill_factory/legacy-v1.yaml"))
print(json.dumps([template, configure(template, {"split_build":True}, template)]))`
], {cwd:root,encoding:'utf8'}));
const origin = 'http://factory-runs.test';

async function exercise(browser, linked) {
  const page = await browser.newPage({viewport:linked ? {width:390,height:844} : {width:1366,height:900},
    hasTouch:linked,reducedMotion:'reduce'});
  page.setDefaultTimeout(10000);
  const errors = [];
  page.on('pageerror', err => errors.push(err.message));
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    const file = url.pathname === '/' ? '/static/index.html' : url.pathname;
    if (url.origin !== origin || !file.startsWith('/static/')) return route.abort();
    return route.fulfill({path:path.join(root,file)});
  });
  const factories = ['Atelier','Druckerei'].map((name,i) => ({
    id:'f'+i, name, project_id:'p'+i, configuration:flow
  }));
  const runs = [
    {id:'old', order_id:'colors', task:'Check colors', state:'stopped', stage:'feedback'},
    {id:'approval', order_id:'colors', task:'Check colors', state:'awaiting_approval', stage:'approval'},
    {id:'finished', task:'Check texts', state:'completed', stage:'result'},
    {id:'parallel', task:'Adjust view', state:'running', stage:'frontend', configuration:{flow:split}},
    {id:'solo', factory_id:'f1', task:'Print brochure', state:'running', stage:'implement'}
  ].map((run,i) => ({factory_id:'f0',order_id:run.id,created:1700000000+i,...run}));
  const line = {entry:'intake',spine:['intake'],stations:{
    intake:{label:'Review order',uses:'feature.prepare',crew:'machine',on:{}}
  }};
  const archived = {job:'archive',title:'Choose font',outcome:'ready',station:'intake',
    project:'Satzerei',started:'2026-01-01T10:00:00Z',revision:'a'.repeat(40)};
  const state = {
    factories,runs,projects:factories.map(f => ({id:f.project_id,name:f.name})),chats:[],
    factory:flow,stations:flow.stations,provider:null,model_providers:[],
    windmill:{configured:true},project_registry:{connected:false},
    portfolio:linked ? {ideas:[],discovery:line,halls:[{name:'Atelier',line,runs:[],receipt:null}]} : null
  };
  let releaseRun;
  const pendingRun = new Promise(resolve => { releaseRun = resolve; });
  await fixture.install(page, async route => {
    const request = route.request(), url = new URL(request.url());
    if (request.method()==='POST' && url.pathname==='/api/runs/approval/archive') {
      state.runs.find(r=>r.id==='approval').archived=true;
      return route.fulfill({json:{id:'approval',archived:true}});
    }
    if (request.method() !== 'GET') {
      errors.push('Unexpected write: '+url.pathname);
      return route.abort();
    }
    const run = runs.find(r => url.pathname === '/api/runs/'+r.id);
    if (run?.id === 'parallel') await pendingRun;
    if (run) return route.fulfill({json:{run:{...run,messages:[],previous:{},base_sha:'a'.repeat(40),
      sha:'b'.repeat(40),configuration:{flow:run.configuration?.flow || flow,provider:{model:'fixture'}}},steps:[]}});
    const data = {'/api/state':state,'/api/health':{windmill:'connected'},'/api/runs/portfolio-archive':archived};
    return route.fulfill({json:data[url.pathname] ?? null});
  });
  await page.addInitScript(() => sessionStorage.setItem('factory-windmill-token','runs-fixture'));
  await page.goto(origin);
  const board = page.getByRole('region',{name:'Factory Hub'});
  const plot = board.getByRole('link',{name:/Atelier/});
  const single = board.getByRole('link',{name:/Druckerei/});
  await plot.waitFor();
  const footer = page.locator('main > footer');
  const boardFooter = await footer.boundingBox();
  // GIVEN two active orders, one finished order and a prior attempt,
  // WHEN entering the factory, THEN the user chooses the run.
  assert.equal(await board.getByRole('link').count(),2);
  if (linked) assert.equal(await plot.getAttribute('data-project'),'Atelier');
  else assert.equal(await plot.getAttribute('data-factory-id'),'f0');
  assert.equal(await plot.getAttribute('href'),'?fabrik=f0&view=runs');
  assert.equal(await single.getAttribute('href'),'?run=solo');
  // A decision on one order must not hide another order in progress.
  const filter = state => page.locator('#home-filters [data-filter="'+state+'"]');
  assert.equal(await filter('running').locator('span').innerText(),'2');
  await filter('running').click();
  assert.ok(await plot.isVisible() && await single.isVisible());
  await filter('waiting').click();
  assert.ok(await plot.isVisible() && await single.isHidden());
  assert.ok(await filter('interrupted').isHidden(), 'An old attempt is not a new interruption');
  await filter('all').click();
  const overview = page.locator('#factory-runs');
  const entry = id => overview.locator('.run-link[href="?run='+id+'"]');
  const zoom = () => page.locator('#home-zoom-level').innerText();
  await page.locator('#home-zoom-in').click();
  const level = await zoom(), position = await plot.boundingBox();
  if (linked) await plot.tap();
  else await plot.press('Enter');
  await overview.waitFor();
  const url = page.url();
  assert.equal(new URL(url).search,'?fabrik=f0&view=runs');
  assert.equal(await overview.locator('.run-link[href^="?run="]').count(),4);
  const lines=overview.getByRole('navigation',{name:'Production lines'});
  assert.equal(await lines.getByRole('link').count(),linked?1:0);
  assert.equal(await lines.locator('#runs-designer .hall-svg[aria-hidden=true] .cell-t').count(),Object.keys(flow.stations).length);
  if (linked) assert.equal(await lines.locator('#runs-hall .hall-svg[aria-hidden=true] .cell-t').count(),1);
  assert.equal(await lines.locator('svg a').count(),0);
  await lines.getByRole('button',{name:/Standard line/}).click();
  const choices=page.locator('#floor-detail .floor-order');
  assert.equal(await choices.count(),2);
  assert.match(await choices.first().innerText(),/Review plan/);
  await page.keyboard.press('Escape');
  assert.doesNotMatch(await overview.innerText(),/\b(Halls?|Fabriken)\b/);
  assert.match(await overview.innerText(),/4 runs · 2 open/);
  assert.match(await entry('parallel').innerText(),/Implement frontend/);
  assert.match(await entry('old').innerText(),/Attempt 1/);
  assert.match(await entry('approval').innerText(),/Attempt 2/);
  assert.equal(await entry('solo').count(),0);
  assert.doesNotMatch(await overview.innerText(), /Print brochure/);
  for (const [id,label] of [['old',/stopped/i],['approval',/Approval/i],
    ['parallel',/Working|Running/i],['finished',/Result|Completed|Done/i]]) {
    const row = entry(id);
    assert.ok(await row.isVisible(), 'Missing run '+id);
    const text = await row.innerText();
    assert.ok(text.includes(runs.find(r => r.id === id).task), 'Missing task for '+id);
    assert.match(text,label);
  }
  assert.ok(await overview.evaluate(el => el.scrollWidth <= el.clientWidth && document.documentElement.scrollWidth <= innerWidth));

  // GIVEN a slow run request, WHEN its loading screen appears, THEN the
  // footer stays at the bottom instead of jumping up below the spinner.
  const navigation=[];
  const track=request=>navigation.push(new URL(request.url()).pathname);
  page.on('request',track);
  await entry('parallel').click();
  await page.getByText('Loading order …', {exact:true}).waitFor();
  await page.waitForFunction(()=>!document.getElementById('factory-entry').hidden);
  page.off('request',track);
  assert.ok(!navigation.some(path=>path.endsWith('/f/factory/state')), 'Known orders reuse the loaded board');
  const loadingFooter = await footer.boundingBox();
  assert.ok(Math.abs(loadingFooter.y + loadingFooter.height - page.viewportSize().height) <= 1,
    'Footer must reach the bottom of the loading screen');
  if (!linked) assert.ok(Math.abs(loadingFooter.y - boardFooter.y) <= 1);
  releaseRun();
  await page.locator('#order-title').filter({hasText:'Adjust view'}).waitFor();
  const order = await page.locator('#factory-page').boundingBox();
  assert.ok((await footer.boundingBox()).y >= order.y + order.height, 'Footer must not cover the order');

  // WHEN selecting a different run than the one awaiting approval, THEN Back
  // and Forward keep both destinations, including the original board camera.
  assert.equal(new URL(page.url()).search,'?run=parallel');
  assert.equal(await page.locator('#order-factory-link').getAttribute('href'),'?fabrik=f0&view=runs');
  await page.goBack();
  await overview.waitFor();
  assert.equal(page.url(),url);
  assert.ok(await entry('parallel').evaluate(el => el === document.activeElement));
  await page.goBack();
  await overview.waitFor({state:'hidden'});
  await plot.waitFor();
  assert.equal(page.url(),origin+'/');
  assert.equal(await zoom(),level);
  assert.ok(await plot.evaluate(el => el === document.activeElement));
  const restored = await plot.boundingBox();
  assert.ok(Math.abs(restored.x-position.x) < 1 && Math.abs(restored.y-position.y) < 1);
  await page.goForward();
  await overview.waitFor();
  assert.equal(page.url(),url);
  await page.reload();
  await entry('old').waitFor();
  assert.equal(page.url(),url);
  await page.goBack();
  await overview.waitFor({state:'hidden'});

  // GIVEN a single run, THEN clicking its factory still opens it directly.
  await page.locator('#home-fit').click();
  await single.click();
  await page.locator('#order-title').filter({hasText:'Print brochure'}).waitFor();
  assert.equal(new URL(page.url()).search,'?run=solo');

  // GIVEN just the two attempts of one order, WHEN using the list, THEN both
  // are still reachable even though the factory has only one order ID.
  state.runs = runs.filter(r => r.order_id === 'colors');
  await page.goto(origin);
  await page.locator('#home-list-toggle').click();
  await page.locator('#home-list').getByRole('link',{name:/Atelier/}).click();
  await entry('old').waitFor();
  assert.ok(await entry('approval').isVisible());
  assert.equal(await overview.locator('.run-link[href^="?run="]').count(),2);

  // GIVEN a stopped latest attempt, WHEN archived, THEN both attempts remain in History.
  state.runs = state.runs.map(r=>({...r,state:'stopped'}));
  await page.reload();
  const archive = overview.getByRole('button',{name:'Archive order'});
  const more = overview.getByRole('button',{name:'Order actions'});
  await more.waitFor();
  assert.ok(await archive.isHidden());
  const card = await entry('approval').boundingBox(), dots = await more.boundingBox();
  assert.ok(dots.y>=card.y && dots.y-card.y<10);
  assert.ok(Math.abs(card.x+card.width-dots.x-dots.width)<10);
  await more.press('Enter');
  await archive.waitFor();
  assert.ok(await archive.evaluate(button=>button===document.activeElement));
  await page.keyboard.press('Escape');
  assert.ok(await archive.isHidden());
  await more.click();
  await overview.locator('#runs-title').click();
  assert.ok(await archive.isHidden());
  if (linked) await more.tap();
  else await more.click();
  await archive.waitFor();
  const action = await archive.boundingBox();
  assert.ok(action.y>=dots.y+dots.height && Math.abs(action.x+action.width-dots.x-dots.width)<12);
  assert.equal(await archive.count(),1);
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await archive.click();
  const history = overview.locator('#runs-content .run-link');
  await history.filter({hasText:'Archived'}).waitFor();
  await page.reload();
  await history.filter({hasText:'Archived'}).waitFor();
  assert.equal(await history.count(),2);
  assert.equal(await overview.locator('#runs-attention .run-link').count(),0);
  assert.ok(await entry('approval').isVisible());

  if (linked) {
    // GIVEN a factory with two lines but no jobs, WHEN it opens, THEN the
    // owner can pick a line, return to that choice and reload a saved address.
    state.runs = [];
    await page.goto(origin);
    await plot.tap();
    await lines.waitFor();
    assert.match(await overview.innerText(),/2 production lines · 0 runs/);
    // WHEN another tab changes only the effective flow, THEN the open
    // standard line preview updates even though the portfolio plot is unchanged.
    const cells = lines.locator('#runs-designer .hall-svg .cell-t');
    const baseCount = Object.keys(flow.stations).length;
    assert.equal(await cells.count(),baseCount);
    factories[0].effective = split;
    await cells.nth(baseCount).waitFor({state:'attached',timeout:15000});
    assert.equal(await cells.count(),Object.keys(split.stations).length);
    factories[0].effective = flow;
    await cells.nth(baseCount).waitFor({state:'detached',timeout:15000});
    assert.equal(await cells.count(),baseCount);
    const portfolioLine=lines.getByRole('link',{name:/Idea development/});
    assert.equal(await portfolioLine.getAttribute('href'),'?fabrik=Atelier&linie=ideen');
    await portfolioLine.tap();
    await page.locator('#portfolio-line').waitFor();
    assert.equal(new URL(page.url()).search,'?fabrik=Atelier&linie=ideen');
    assert.equal(await page.locator('#portfolio-hall .hall-station').count(),1);
    const shortcut = page.locator('#portfolio-native-run');
    assert.ok(await shortcut.isHidden());
    await page.goBack();
    await lines.waitFor();
    assert.ok(await portfolioLine.evaluate(el=>el===document.activeElement));
    await page.goto(origin+'/?hall=Atelier&view=runs');
    await lines.waitFor();
    assert.equal(new URL(page.url()).search,'?fabrik=Atelier&linie=portfolio&view=runs');
    await page.reload();
    await lines.waitFor();
    assert.equal(await lines.locator('.production-line').count(),2);

    // One native order and one portfolio receipt also require a choice.
    state.runs = runs.filter(r => r.id === 'parallel');
    state.portfolio.halls[0].receipt = {...archived,project:'Atelier'};
    await page.goto(origin);
    await plot.tap();
    await entry('parallel').waitFor();
    assert.equal(new URL(page.url()).search,'?fabrik=f0&view=runs');
    assert.ok(await overview.locator('.run-link[href="?lauf=archive"]').isVisible());
    assert.match(await entry('parallel').innerText(),/Standard line/);
    assert.match(await overview.locator('.run-link[href="?lauf=archive"]').innerText(),/Portfolio line/);
    // The same portfolio destination offers the current standard run on
    // both direct navigation and browser history restoration.
    await portfolioLine.tap();
    await page.locator('#portfolio-line').waitFor();
    assert.equal(new URL(page.url()).search,'?fabrik=Atelier&linie=ideen');
    assert.ok(await shortcut.isVisible());
    await page.goBack();
    await lines.waitFor();
    await page.goForward();
    await page.locator('#portfolio-line').waitFor();
    assert.ok(await shortcut.isVisible());
    await page.locator('#line-new').click();
    assert.equal(await page.locator('#line-focus').inputValue(),'Atelier');
    assert.ok(await page.locator('#line-focus').isDisabled());
    await page.keyboard.press('Escape');
    await page.goBack();
    await page.locator('#runs-review').click();
    await page.locator('#portfolio-line').waitFor();
    assert.equal(new URL(page.url()).search,'?fabrik=Atelier&linie=portfolio');
    // WHEN a new attempt starts in another tab, THEN the open shortcut
    // follows the new attempt as soon as the refreshed state arrives.
    const [prior] = state.runs;
    const retry = {...prior,id:'retry',created:prior.created+1};
    runs.push(retry);
    state.runs = [{...prior,state:'stopped'},retry];
    state.portfolio.halls[0].receipt.job = 'refreshed';
    await page.locator('#portfolio-latest-link[href="?lauf=refreshed"]').waitFor({timeout:15000});
    await shortcut.tap();
    await page.locator('#order-title').filter({hasText:'Adjust view'}).waitFor();
    assert.equal(new URL(page.url()).search,'?run=retry');

    // GIVEN a receipt also listed in history, WHEN Sprowi shows the hall,
    // THEN each job appears once and a report closes back to its overview.
    const receipt = {...archived,job:'recent',title:'Check font',outcome:'running',started:'2026-01-02T10:00:00Z'};
    state.portfolio.halls = [{name:'Satzerei',line,receipt,runs:[archived,{...receipt,title:'Old title'}]}];
    await page.goto(origin);
    const imported = board.getByRole('link',{name:/Satzerei/});
    assert.equal(await imported.getAttribute('href'),'?fabrik=Satzerei&linie=portfolio&view=runs');
    await page.getByRole('searchbox',{name:'Find factory'}).fill('Satzerei');
    await page.getByRole('button',{name:'Tour',exact:true}).click();
    await page.getByRole('button',{name:'View runs',exact:true}).click();
    await overview.waitFor();
    assert.equal(new URL(page.url()).search,'?fabrik=Satzerei&linie=portfolio&view=runs');
    assert.equal(await overview.locator('.run-link[href^="?lauf="]').count(),2);
    assert.match(await overview.locator('.run-link[href="?lauf=recent"]').innerText(),/Check font/);
    await overview.locator('.run-link[href="?lauf=archive"]').click();
    await page.locator('#portfolio-report[open] #report-title').filter({hasText:archived.title}).waitFor();
    assert.equal(new URL(page.url()).search,'?lauf=archive');
    await page.keyboard.press('Escape');
    await page.waitForURL(origin+'/?fabrik=Satzerei&linie=portfolio&view=runs');
    await overview.waitFor();
  }
  assert.deepEqual(errors,[]);
  await page.close();
}

(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined,args:['--no-sandbox']});
  try {
    await exercise(browser,false);
    await exercise(browser,true);
    console.log('PASS factory runs: native and linked board, parallel orders, earlier attempts, direct entry, history and mobile');
  } finally { await browser.close(); }
})().catch(err => {console.error(err); process.exitCode = 1;});

// The shipped UI + native adapter. Only the Windmill boundary receives fixture data.
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const fixture = require('./native/fixture.cjs');
const root = path.resolve(__dirname, '..');
const flow = JSON.parse(execFileSync(path.join(root, '.venv/bin/python'), [
  '-c', 'import json,yaml; print(json.dumps(yaml.safe_load(open("factory.yaml"))))'
], {cwd:root, encoding:'utf8'}));
const line = {entry:'intake', spine:['intake','inspect','accept'], stations:{
  accept:{label:'Freigabe', uses:'factory.approval', crew:'human', on:{}},
  intake:{label:'Auftrag lesen', uses:'feature.prepare', crew:'machine', on:{ready:{to:'inspect'}}},
  inspect:{label:'Entwurf prüfen', uses:'sprowi.plan-review', crew:'ai', on:{findings:{to:'accept'}}}
}};
const origin = 'http://board.test';
const errors = [];

async function openBoard(browser, count, viewport) {
  const page = await browser.newPage({viewport, hasTouch:viewport.width < 500, reducedMotion:'reduce'});
  page.setDefaultTimeout(10000);
  page.on('pageerror', error => errors.push(error.message));
  // Serve the real static files locally, including requests to bookmarked URLs on reload.
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    const file = url.pathname === '/' ? '/static/index.html' : url.pathname;
    if (url.origin !== origin || !file.startsWith('/static/')) return route.abort();
    return route.fulfill({path:path.join(root, file)});
  });
  const halls = Array.from({length:count}, (_, index) => ({
    name:'Werk ' + String(index + 1).padStart(2, '0'), line, runs:[], receipt:null,
  }));
  const state = {
    factories:[], projects:[], runs:[], chats:[], factory:flow, stations:flow.stations,
    provider:null, model_providers:[], windmill:{configured:true}, project_registry:{connected:false},
    portfolio:{ideas:[], discovery:line, halls},
  };
  await fixture.install(page, route => {
    const request = route.request(), url = new URL(request.url());
    if (request.method() !== 'GET') {
      errors.push('Unexpected write: ' + url.pathname);
      return route.abort();
    }
    const data = {'/api/state':state, '/api/health':{windmill:'connected'}, '/api/factory/coach':null};
    return route.fulfill({json:data[url.pathname]});
  });
  await page.addInitScript(() => sessionStorage.setItem('factory-windmill-token','board-fixture'));
  await page.goto(origin);
  const campus = page.getByRole('region', {name:'Factory Hub', exact:true});
  await campus.locator('.campus-plot').first().waitFor();
  // GIVEN more than one former page of halls, WHEN Home opens, THEN all are available at once.
  assert.equal(await campus.locator('.campus-plot[data-project]').count(), count, 'Missing halls on the board');
  assert.equal(await campus.locator('a.campus-plot').count(), count);
  // GIVEN idle factories, WHEN the board opens, THEN each building uses the
  // original DYS drawing and façade colours, independent of its layout or ID.
  const {miniFactory} = await import('../static/vendor/dys/hall.mjs');
  const changed = await campus.evaluate((view, markup) => {
    const original = document.createElementNS('http://www.w3.org/2000/svg','svg');
    original.innerHTML = markup;
    return [...view.querySelectorAll('.campus-plot')].filter(plot => {
      const building = plot.querySelector('.mf-factory');
      return !building || building.innerHTML !== original.innerHTML ||
        getComputedStyle(building.querySelector('.mf-roof')).fill !== 'rgb(183, 189, 197)' ||
        getComputedStyle(building.querySelector('.mf-wall-f')).fill !== 'rgb(148, 154, 162)' ||
        getComputedStyle(building.querySelector('.mf-window')).fill !== 'rgb(69, 72, 77)';
    }).map(plot=>plot.dataset.project);
  }, miniFactory(line.spine.map(()=>'pending')));
  assert.deepEqual(changed, [], 'Factories no longer match the reference drawing');
  assert.equal(await page.locator('#home-count').innerText(), count + ' Fabriken');
  assert.equal(await page.locator('#home-prev, #home-next').count(), 0);
  assert.ok(await page.locator('#portfolio-ideas').isVisible());
  assert.ok(await page.locator('#home-new-factory').isVisible());
  return {page, campus, halls};
}

function center({x, y, width, height}) {
  return {x:x + width / 2, y:y + height / 2};
}

async function assertMoved(plot, previous, dx, dy) {
  const {x, y} = center(await plot.boundingBox());
  const before = center(previous);
  assert.ok(Math.abs(x - before.x - dx) < 2 && Math.abs(y - before.y - dy) < 2,
    'Expected displacement ' + [dx,dy] + ', got ' + [x-before.x,y-before.y]);
}

async function assertFits(campus) {
  const unavailable = await campus.evaluate(view => {
    const board = view.getBoundingClientRect();
    const plots = [...view.querySelectorAll('.campus-plot')].map(plot => ({
      name:plot.dataset.project, box:plot.getBoundingClientRect()
    }));
    return plots.filter(({box}) => {
      const x = box.left + box.width / 2, y = box.top + box.height / 2;
      return !box.width || !box.height || box.left < board.left - 1 || box.right > board.right + 1
        || box.top < board.top - 1 || box.bottom > board.bottom + 1
        || plots.some(({box:other}) => other !== box && x > other.left && x < other.right &&
          y > other.top && y < other.bottom);
    }).map(plot => plot.name);
  });
  assert.deepEqual(unavailable, [], 'Clipped or overlapping halls after fitting the board');
}

async function assertOriginalLine(page) {
  const {renderHallScene} = await import('../static/vendor/dys/hall.mjs');
  const spine = line.spine.map(id => ({...line.stations[id],id}));
  // The drawing is shared with the website. Links, text, the sign and the
  // route overlays belong to the Hub and can change independently.
  const {markup} = renderHallScene({spine, stations:spine, edges:[]}, {
    html:String, labelOf:s=>s.label, shortOf:s=>s.label, stateOf:()=>'pending', hrefOf:()=>'#'
  });
  const matches = await page.locator('#portfolio-hall .hall-svg').evaluate((actual, html) => {
    const reference = document.createElement('template');
    reference.innerHTML = html;
    const drawing = svg => {
      const copy = svg.cloneNode(true);
      copy.querySelectorAll('.sign,[data-edge],text,title').forEach(node=>node.remove());
      return [...copy.querySelectorAll('polygon,polyline,rect,circle,ellipse,path')].map(node=>node.outerHTML).join('');
    };
    return drawing(actual) === drawing(reference.content.querySelector('.hall-svg')) &&
      getComputedStyle(actual.querySelector('.wall-f')).fill === 'rgb(40, 42, 45)' &&
      getComputedStyle(actual.querySelector('.slab-t')).fill === 'rgb(33, 35, 38)';
  },markup);
  assert.ok(matches, 'Production line no longer matches the reference drawing');
}

async function drag(page, {x, y}, dx, dy) {
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + dx, y + dy, {steps:8});
  await page.mouse.up();
}

async function desktop(browser) {
  const {page, campus, halls} = await openBoard(browser, 10, {width:1440, height:1000});
  const plot = campus.locator('[data-project="Werk 06"]');
  const peer = campus.locator('[data-project="Werk 07"]');
  const zoom = async () => parseInt(await page.locator('#home-zoom-level').innerText(), 10);
  const initialUrl = page.url();
  await page.locator('#home-fit').click();
  await assertFits(campus);
  const original = await plot.boundingBox(), neighbor = await peer.boundingBox();
  const baseZoom = await zoom();
  assert.equal(await campus.locator('.floor-path').count(), 0, 'No shared paths between factories');
  // Details follow this hall's actual line, regardless of JSON key order.
  await page.locator('#home-search').fill('Werk 06');
  await page.locator('#home-zoom-in').click();
  const stages = plot.locator('.board-stages');
  await stages.waitFor();
  assert.deepEqual(await stages.locator('span').allTextContents(), ['1 · Auftrag lesen','2 · Entwurf prüfen','3 · Freigabe']);
  await page.locator('#home-search').press('Escape');
  assert.equal(await zoom(),baseZoom);
  await assertFits(campus);
  await page.locator('#home-zoom-in').click();
  const enlarged = await zoom();
  assert.ok(enlarged > baseZoom && (await plot.boundingBox()).width > original.width);
  await page.locator('#home-zoom-out').click();
  assert.ok(await zoom() < enlarged);
  await page.locator('#home-fit').click();

  // Cancelling a drag before release restores the position without opening anything.
  const start = center(original);
  await page.mouse.move(start.x,start.y);
  await page.mouse.down();
  await page.mouse.move(start.x-30,start.y+5);
  await page.keyboard.press('Escape');
  await page.mouse.up();
  await assertMoved(plot, original, 0, 0);
  assert.equal(page.url(),initialUrl);

  // GIVEN a fitted board, WHEN dragging a hall, THEN only that hall moves and no link activates.
  await drag(page, center(original), 32, -20);
  await assertMoved(plot, original, 32, -20);
  await assertMoved(peer, neighbor, 0, 0);
  assert.equal(page.url(), initialUrl);
  assert.ok(await campus.isVisible());

  // WHEN a status update arrives and the page reloads, THEN the new placement survives both.
  halls[0].receipt = {job:'fixture-job', title:'Ein Auftrag', station:'intake', outcome:'running', findings:[]};
  await campus.locator('[data-project="Werk 01"][data-state="running"]').waitFor();
  await assertMoved(plot, original, 32, -20);
  await page.reload();
  await plot.waitFor();
  await assertMoved(plot, original, 32, -20);
  await assertMoved(peer, neighbor, 0, 0);
  await plot.press('Shift+ArrowRight');
  assert.ok((await plot.boundingBox()).x > original.x + 32);
  await assertMoved(peer, neighbor, 0, 0);
  const adjusted = await plot.boundingBox();
  await page.locator('#home-reset').click();
  await assertMoved(plot, original, 0, 0);
  await page.getByRole('button', {name:'Zurücksetzen rückgängig machen'}).click();
  await assertMoved(plot, adjusted, 0, 0);
  await page.locator('#home-reset').click();

  // WHEN filtering to active work, THEN the other halls stay available via fit.
  await page.locator('#home-filters [data-filter="running"]').click();
  assert.equal(await campus.locator('.campus-plot:visible').count(), 1);
  assert.ok(await campus.locator('[data-project="Werk 01"]').isVisible());
  await campus.press('0');
  assert.equal(await campus.locator('.campus-plot:visible').count(), 10);

  // WHEN dropping directly on a neighbor, THEN neither hall is buried or opened.
  await drag(page, center(original), neighbor.x - original.x, neighbor.y - original.y);
  await assertMoved(plot, original, 0, 0);
  await assertMoved(peer, neighbor, 0, 0);
  assert.equal(page.url(), initialUrl);

  // WHEN zooming with the wheel, THEN the hall under the pointer stays anchored.
  const anchor = center(original);
  await page.mouse.move(anchor.x, anchor.y);
  await page.mouse.wheel(0, -120);
  await page.waitForFunction(level => parseInt(document.querySelector('#home-zoom-level').innerText, 10) > level, baseZoom);
  await assertMoved(plot, original, 0, 0);
  const scaled = await plot.boundingBox(), scaledPeer = await peer.boundingBox();
  assert.ok(scaled.width > original.width);

  // WHEN dragging the background, THEN every hall pans without triggering navigation.
  const free = await campus.evaluate(view => {
    const rect = view.getBoundingClientRect();
    for (let y = rect.top + 10; y < rect.bottom - 30; y += 12) {
      for (let x = rect.left + 10; x < rect.right - 40; x += 12) {
        const element = document.elementFromPoint(x, y);
        if (view.contains(element) && !element.closest('a,button,input')) return {x,y};
      }
    }
  });
  assert.ok(free, 'No draggable space on the board');
  await drag(page, free, 24, 16);
  await assertMoved(plot, scaled, 24, 16);
  await assertMoved(peer, scaledPeer, 24, 16);
  assert.equal(page.url(), initialUrl);

  // WHEN holding Space, THEN a drag starting on a hall also pans the entire view.
  await campus.focus();
  await page.keyboard.down('Space');
  await drag(page, center(await plot.boundingBox()), -16, 10);
  await page.keyboard.up('Space');
  await assertMoved(plot, scaled, 8, 26);
  await assertMoved(peer, scaledPeer, 8, 26);
  assert.equal(page.url(), initialUrl);

  // GIVEN a custom view, WHEN traversing browser history, THEN both the view and hall are restored.
  const saved = await plot.boundingBox(), savedZoom = await zoom();
  await plot.click();
  const heading = page.getByRole('heading', {name:'Werk 06', exact:true});
  await heading.waitFor();
  await assertOriginalLine(page);
  const factoryUrl = page.url();
  assert.deepEqual(Object.fromEntries(new URL(factoryUrl).searchParams), {fabrik:'Werk 06', linie:'portfolio'});
  assert.equal(await page.title(), 'Werk 06 · Startup Factory');
  await page.goBack();
  await plot.waitFor();
  assert.equal(page.url(), initialUrl);
  assert.equal(await page.title(), 'Factory Hub · Startup Factory');
  assert.equal(await zoom(), savedZoom);
  await assertMoved(plot, saved, 0, 0);
  await page.goForward();
  await heading.waitFor();
  assert.equal(page.url(), factoryUrl);
  await page.reload();
  await heading.waitFor();
  // GIVEN an old bookmark, WHEN loaded directly, THEN the same factory opens
  // with the canonical production line URL, including after reload.
  for (const [bookmark,name] of [['#portfolio-Werk%2003','Werk 03'],['?hall=Werk%2004','Werk 04']]) {
    await page.goto(origin+'/'+bookmark);
    const title = page.getByRole('heading', {name, exact:true});
    await title.waitFor();
    assert.deepEqual(Object.fromEntries(new URL(page.url()).searchParams), {fabrik:name, linie:'portfolio'});
    assert.equal(new URL(page.url()).hash,'');
    await page.reload();
    await title.waitFor();
  }
  await page.locator('#portfolio-back').click();
  await page.locator('#portfolio-discovery').click();
  assert.equal(new URL(page.url()).search, '?view=discovery');
  await page.goBack();
  await plot.waitFor();
  await page.goForward();
  await page.getByRole('heading',{name:'Ideenwerkstatt',exact:true}).waitFor();
  await page.close();
}

async function mobile(browser) {
  const {page, campus} = await openBoard(browser, 50, {width:390, height:844});
  await page.locator('#home-fit').click();
  await assertFits(campus);
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  // WHEN spreading two fingers on the board, THEN only the board zooms.
  const last = campus.locator('[data-project="Werk 50"]');
  const fitted = await last.boundingBox();
  const {x,y} = center(await campus.boundingBox());
  const session = await page.context().newCDPSession(page);
  const fingers = offset => [{id:1, x:x-offset, y}, {id:2, x:x+offset, y}];
  await session.send('Input.dispatchTouchEvent', {type:'touchStart', touchPoints:fingers(25)});
  await session.send('Input.dispatchTouchEvent', {type:'touchMove', touchPoints:fingers(50)});
  await session.send('Input.dispatchTouchEvent', {type:'touchEnd', touchPoints:[]});
  await session.detach();
  assert.ok((await last.boundingBox()).width > fitted.width);
  assert.equal(await page.evaluate(() => visualViewport.scale), 1);
  await page.locator('#home-fit').click();
  await assertFits(campus);

  // GIVEN 50 halls on a phone, WHEN opening the list, THEN even the last hall is reachable.
  await page.locator('#home-list-toggle').click();
  const list = page.locator('#home-list');
  await list.waitFor();
  const row = list.getByRole('link', {name:/Werk 50/});
  await row.scrollIntoViewIfNeeded();
  const scroll = await list.evaluate(element => element.scrollTop);
  assert.ok(scroll > 0);
  await row.click();
  await page.getByRole('heading', {name:'Werk 50', exact:true}).waitFor();
  await page.goBack();
  await list.waitFor();
  assert.equal(await list.evaluate(element => element.scrollTop), scroll);
  await page.locator('#home-list-toggle').click();
  await list.waitFor({state:'hidden'});

  // WHEN confirming a unique search, THEN focus moves to the result before opening it.
  const search = page.getByRole('searchbox', {name:'Fabrik finden', exact:true});
  await search.fill('Werk 99');
  await page.locator('#home-no-results').waitFor();
  await page.locator('#home-clear').click();
  assert.equal(await search.inputValue(), '');
  await search.fill('werk 50');
  await search.press('Enter');
  assert.ok(await last.evaluate(plot => document.activeElement === plot));
  assert.ok((await last.boundingBox()).width > fitted.width);
  await page.keyboard.press('Enter');
  await page.getByRole('heading', {name:'Werk 50', exact:true}).waitFor();
  await page.goBack();
  await last.waitFor();
  assert.equal(await search.inputValue(), 'werk 50');
  assert.ok(await last.evaluate(plot => document.activeElement === plot));
  await page.close();
}

(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined, args:['--no-sandbox']});
  try {
    await desktop(browser);
    await mobile(browser);
    assert.deepEqual(errors, []);
    console.log('PASS board: 10/50 halls, drag, persistence, reset/undo, wheel, pinch, pan, history, mobile list and search');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });

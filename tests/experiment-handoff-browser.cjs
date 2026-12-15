// Exercise the shipped app and native adapter with Windmill responses at the boundary.
const assert = require('node:assert/strict');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const fixture = require('./native/fixture.cjs');

const root = path.resolve(__dirname, '..');
const origin = 'http://experiment-handoff.test';
const [flow, experiment] = JSON.parse(execFileSync(path.join(root,'.venv/bin/python'), ['-c', `
import json
from windmill_factory import core, line, product_experiment
print(json.dumps([line.resolve_feature(core.FLOW, core.FLOW), product_experiment.GRAPH]))
`], {cwd:root, encoding:'utf8'}));
const digest = '5'.repeat(64);
const factory = {id:'studio', name:'Studio', project_id:'atlas', configuration:flow};
const parent = {
  id:'abc123456789', factory_id:'studio', task:'Suchhinweise', state:'completed', stage:'choose',
  created:1700000000, messages:[], configuration:{flow:experiment},
};
const child = {
  ...parent, id:'cdef12345678', stage:'specify', state:'queued', project_id:'atlas',
  configuration:{flow}, experiment_source:{run_id:parent.id,digest},
};
const record = {
  spec:{audience:'Suchende', distribution:'Suche', window:{start:'2026-01-01', end:'2026-01-02'},
    primaryKpi:{minimumSample:10, successAtLeast:3, event:'Klick', source:'Zähler'}},
  measurements:[{observation:{eventCount:4, sampleSize:10, source:'Zähler', recordedAt:'2026-01-03'},
    evaluation:{verdict:'supported'}}],
  decision:'approve',
};

async function main() {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
  try {
    const page = await browser.newPage({viewport:{width:390,height:844}, reducedMotion:'reduce'});
    const state = {
      factories:[factory], runs:[parent], projects:[{id:'atlas', name:'Atlas'}], chats:[],
      factory:flow, experiment_line:experiment, stations:flow.stations, provider:{model:'fixture'},
      model_providers:[], windmill:{configured:true}, project_registry:{connected:false},
    };
    const requests = [], errors = [];
    page.setDefaultTimeout(15000);
    page.on('pageerror', failure => errors.push(failure.message));
    await page.route(origin+'/**', route => {
      const {pathname} = new URL(route.request().url());
      const file = pathname === '/' ? 'static/index.html' : pathname.slice(1);
      return file.startsWith('static/') ? route.fulfill({path:path.join(root,file)}) : route.abort();
    });
    await fixture.install(page, route => {
      const request = route.request(), {pathname} = new URL(request.url());
      const send = json => route.fulfill({json});
      if (pathname === '/api/state') return send(state);
      if (pathname === '/api/health') return send({windmill:'connected'});
      if (pathname === '/api/runs/'+parent.id) return send({run:parent, steps:[], experiment:record});
      if (pathname === '/api/runs/'+child.id) return send({run:child, steps:[]});
      if (pathname === '/api/runs' && request.method()==='POST') {
        requests.push(request.postDataJSON());
        if (requests.length===1) return route.fulfill({status:409,json:{detail:'Entscheidung veraltet'}});
        state.runs.push(child);
        parent.feature_run_id = child.id;
        return send(child);
      }
      if (request.method() !== 'GET') errors.push('Unexpected write: '+pathname);
      return send(null);
    });
    await page.addInitScript(() => sessionStorage.setItem('factory-windmill-token','experiment-fixture'));
    const start = page.getByRole('button',{name:'Standardlinie starten →'});
    // GIVEN a completed experiment without a pinned rule THEN no handoff is offered.
    await page.goto(origin+'/?run='+parent.id);
    await page.getByText('Ziel erreicht',{exact:true}).waitFor();
    assert.equal(await start.count(),0);
    // WHEN an eligible result is displayed THEN a separate owner action is still necessary.
    record.feature_digest = digest;
    await page.reload();
    await start.waitFor();
    assert.equal(requests.length,0);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1));
    await start.click();
    await page.getByText('Entscheidung veraltet').waitFor();
    assert.deepEqual(requests[0],{experiment_id:parent.id,experiment_digest:digest});
    // WHEN an explicit launch succeeds THEN both views link to the other without a duplicate start.
    await start.click();
    await page.getByRole('link',{name:'← Zum bestätigten Produktexperiment'}).click();
    const followup = page.getByRole('link',{name:'Folgeauftrag öffnen →'});
    await followup.waitFor();
    assert.equal(await start.count(),0);
    assert.equal(await followup.getAttribute('href'),'?run='+child.id);
    assert.equal(requests.length,2);
    assert.deepEqual(errors,[]);
    console.log('PASS experiment handoff, denial, owner opt-in and linked navigation');
  } finally { await browser.close(); }
}

main().catch(error => { console.error(error); process.exitCode = 1; });

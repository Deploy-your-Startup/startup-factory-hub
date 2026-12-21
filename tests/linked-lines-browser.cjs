// Exercise the shipped Designer, run views and native adapter with Windmill job fixtures.
const assert = require('node:assert/strict');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const fixture = require('./native/fixture.cjs');

const root = path.resolve(__dirname, '..');
const origin = 'http://linked-lines.test';
const [flow, integration] = JSON.parse(execFileSync(path.join(root,'.venv/bin/python'), ['-c', `
import json, yaml
from windmill_factory import line, integration_line
template = yaml.safe_load(open('windmill_factory/legacy-v1.yaml'))
feature = line.resolve_feature(line.configure(template, {}, template), template)
print(json.dumps([feature, integration_line.resolve(feature)]))
`], {cwd:root, encoding:'utf8'}));

const factory = {id:'studio', name:'Studio', project_id:'atlas', configuration:flow};
const emptyFactory = {id:'empty', name:'New factory', project_id:null, configuration:flow};
const base_sha = 'a'.repeat(40);
const eligible = [
  {run_id:'form', sha:'1'.repeat(40), title:'Check form'},
  {run_id:'list', sha:'2'.repeat(40), title:'Improve list'},
  {run_id:'copy', sha:'3'.repeat(40), title:'Check labels'},
];
const run = (id, task, extra = {}) => ({
  id, factory_id:'studio', project_id:'atlas', order_id:id, task, state:'completed', stage:'result',
  created:1700000000, messages:[], base_sha, configuration:{flow}, ...extra,
});
const sourceRuns = eligible.map(source => run(source.run_id, source.title));
const linkedRun = run('integration','Integrate form and list', {
  state:'running', stage:'merge_candidates', created:1700000001, configuration:{flow:integration},
  run_inputs:eligible.slice(0,2).map(source => ({...source, base_sha})),
});

async function main() {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
  try {
    const page = await browser.newPage({viewport:{width:1366,height:900}, reducedMotion:'reduce'});
    const state = {
      factories:[factory,emptyFactory], runs:[...sourceRuns], projects:[{id:'atlas', name:'Atlas'}], chats:[],
      factory:flow, stations:flow.stations, provider:{model:'fixture'}, model_providers:[],
      windmill:{configured:true}, project_registry:{connected:false},
    };
    const requests = [], errors = [];
    let config = {revision:'rev-1', available:true, enabled:false, automatic:false, eligible:[], error:null, minimum:2};
    let conflict = true, rejected = true;
    page.setDefaultTimeout(12000);
    page.on('pageerror', failure => errors.push(failure.message));
    await page.route(origin+'/**', route => {
      const {pathname} = new URL(route.request().url());
      const file = pathname === '/' ? 'static/index.html' : pathname.slice(1);
      return file.startsWith('static/') ? route.fulfill({path:path.join(root,file)}) : route.abort();
    });
    await fixture.install(page, route => {
      const request = route.request(), {pathname} = new URL(request.url());
      const send = json => route.fulfill({json});
      if (pathname === '/api/factories/empty/links') {
        return send({available:false, revision:'empty', enabled:false, automatic:false, eligible:[], error:null});
      }
      if (pathname === '/api/factories/studio/links') {
        requests.push({method:request.method(), value:request.postDataJSON()});
        if (request.method() === 'GET') return send(config);
        const value = request.postDataJSON();
        assert.equal(value.revision,config.revision);
        if (conflict) {
          conflict = false;
          config.revision = 'rev-2';
          return route.fulfill({status:409,json:{detail:'The link has changed in the meantime.'}});
        }
        config = {...config, ...value, revision:'rev-saved', eligible:value.enabled ? eligible : []};
        return send(config);
      }
      if (pathname === '/api/factories/studio/links/start') {
        const value = request.postDataJSON();
        requests.push({method:'START', value});
        assert.deepEqual(value,{run_ids:['form','list']});
        if (rejected) {
          rejected = false;
          return route.fulfill({status:409,json:{detail:'Another result is already in progress.'}});
        }
        state.runs.push(linkedRun);
        config.last_run_id = linkedRun.id;
        return send(linkedRun);
      }
      if (pathname === '/api/state') return send(state);
      if (pathname === '/api/health') return send({windmill:'connected'});
      const detail = state.runs.find(r => pathname === '/api/runs/'+r.id);
      if (detail) return send({run:detail, steps:[]});
      if (request.method() !== 'GET') errors.push('Unexpected write: '+pathname);
      return send(null);
    });
    await page.addInitScript(() => sessionStorage.setItem('factory-windmill-token','linked-lines-fixture'));
    const button = name => page.getByRole('button',{name,exact:true});
    const dialog = page.getByRole('dialog',{name:'Link results'});
    const enable = dialog.getByRole('checkbox',{name:'Enable linking'});
    const auto = dialog.getByRole('checkbox',{name:'Start automatically'});
    const save = button('Save settings');
    const start = button('Start integration run');
    const openDesigner = id => page.goto(origin+'/?fabrik='+id+'&view=design');

    // GIVEN a regular production line, WHEN opening its designer, THEN the
    // standard graph renders and settings load only on explicit request.
    const card = page.locator('#runs-integration');
    await page.goto(origin+'/?fabrik=studio&view=runs');
    await page.locator('#runs-designer').waitFor();
    assert.ok(await card.isHidden());
    await openDesigner('studio');
    await page.locator('#designer-hall').getByRole('button',{name:'Implement · Edit'}).waitFor();
    assert.deepEqual(requests,[]);
    await button('Link results').click();
    await enable.waitFor();
    assert.ok(!await enable.isChecked() && await auto.isDisabled());
    assert.ok(await save.isDisabled() && await start.isHidden());

    // A stale settings revision preserves the server's copy and exposes a reload.
    await enable.check();
    await save.click();
    await dialog.getByRole('alert').getByText(/has changed in the meantime/).waitFor();
    assert.ok(await save.isDisabled());
    await button('Reload').click();
    await page.locator('#linked-lines-enabled:enabled').waitFor();
    assert.ok(!await enable.isChecked());

    await enable.check();
    await auto.check();
    await save.click();
    await dialog.getByText('Settings saved.',{exact:true}).waitFor();
    assert.deepEqual(requests.at(-1),{method:'POST',value:{revision:'rev-2',enabled:true,automatic:true}});

    // The configuration remains per factory and the chooser requires exactly two sources.
    await page.keyboard.press('Escape');
    await page.setViewportSize({width:360,height:800});
    await openDesigner('empty');
    await button('Link results').click();
    await dialog.getByText('Connect a repository to this factory first.').waitFor();
    assert.ok(await enable.isHidden());
    await page.keyboard.press('Escape');
    await openDesigner('studio');
    await button('Link results').click();
    const first = dialog.getByRole('checkbox',{name:/Check form/});
    const second = dialog.getByRole('checkbox',{name:/Improve list/});
    const third = dialog.getByRole('checkbox',{name:/Check labels/});
    await first.waitFor();
    assert.ok(await auto.isChecked());
    assert.ok(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth));
    assert.match(await dialog.innerText(), /Check form\s+111111111111/);
    await first.check();
    assert.ok(await start.isDisabled());
    await second.check();
    await third.check();
    assert.ok(await start.isDisabled());
    await third.uncheck();
    await start.click();
    await dialog.getByRole('alert').getByText(/already in progress/).waitFor();
    assert.ok(await first.isChecked() && await second.isChecked());
    await start.click();
    await dialog.waitFor({state:'hidden'});

    const sourceList = page.getByRole('region',{name:'Linked results'});
    await sourceList.waitFor();
    assert.equal(new URL(page.url()).search,'?run=integration');
    assert.match(await page.locator('#run-line').innerText(),/Integration line/);
    assert.match(await sourceList.innerText(),/Revision 111111111111\s+Base aaaaaaaaaaaa/);
    const merge = page.locator('#factory-hall').getByRole('button',{name:'Combine results'});
    assert.equal(await merge.getAttribute('data-station'),'merge_candidates');
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await merge.click();
    await page.getByRole('dialog',{name:'Combine results'}).waitFor();
    await page.keyboard.press('Escape');
    await sourceList.getByRole('link',{name:/Check form/}).click();
    await page.waitForURL(origin+'/?run=form');
    await page.locator('#factory-hall').getByRole('button',{name:'Implement'}).waitFor();
    assert.ok(await sourceList.isHidden());

    await page.goto(origin+'/?fabrik=studio&view=runs');
    const entry = page.locator('#runs-content a[href="?run=integration"]');
    await entry.getByText(/Integration line/).waitFor();
    assert.match(await page.locator('#runs-designer').innerText(),/No open runs/);
    await card.waitFor();
    assert.match(await card.innerText(),/Integration line/);
    assert.match(await card.innerText(),/9 stations · 1 open/);
    assert.match(await page.locator('#runs-count').innerText(),/2 production lines/);
    const line = {entry:'intake',spine:['intake'],stations:{
      intake:{label:'Review order',uses:'feature.prepare',crew:'machine',on:{}}
    }};
    state.portfolio = {ideas:[],discovery:line,halls:[{name:'Atlas',line,runs:[],receipt:null}]};
    state.experiment_line = {...flow,line_label:'Product experiment'};
    factory.integration_line = integration;
    await page.setViewportSize({width:1118,height:780});
    await page.reload();
    await card.waitFor();
    assert.match(await page.locator('#runs-count').innerText(),/4 production lines · 4 runs · 1 open/);
    const cards = page.locator('#production-lines .production-line:visible');
    assert.equal(await cards.count(),4);
    assert.equal(new Set(await cards.evaluateAll(items=>items.map(item=>item.offsetTop))).size,2);
    await page.setViewportSize({width:390,height:844});
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await card.click();
    await page.waitForURL(origin+'/?run=integration');
    state.runs = [...sourceRuns];
    await page.goto(origin+'/?fabrik=studio&view=runs');
    await card.waitFor();
    assert.match(await card.innerText(),/No open runs/);
    await card.click();
    await page.locator('#floor-detail').getByRole('button',{name:'Edit line'}).click();
    await dialog.waitFor();
    await page.keyboard.press('Escape');
    await openDesigner('studio');
    await button('Link results').click();
    await dialog.getByRole('link',{name:/Open latest integration run/}).waitFor();

    // A project-owned route replaces the switches and leaves manual starts available.
    config = {...config, release_check:{
      check:'git_merge', next:{clean:'complete', conflict:'integration', failed:'stop'},
    }};
    const configWrites = requests.filter(request => request.method === 'POST').length;
    await button('Reload').click();
    const rule = dialog.getByRole('region',{name:'Git check before delivery'});
    await rule.waitFor();
    assert.match(await rule.innerText(),/No conflicts\s+Complete result/);
    assert.match(await rule.innerText(),/Conflict detected\s+Start integration run/);
    assert.match(await rule.innerText(),/Check failed\s+Stop delivery/);
    assert.ok(await save.isHidden() && await auto.isHidden() && await enable.isHidden());
    await first.check();
    await second.check();
    await start.click();
    await sourceList.waitFor();
    assert.equal(requests.filter(request => request.method === 'POST').length,configWrites);

    // Publishing stays blocked while the release check runs and after it routes a conflict.
    const checkedFlow = {...flow, release_check:config.release_check};
    sourceRuns[0].configuration = {flow:checkedFlow};
    await sourceList.getByRole('link',{name:/Check form/}).click();
    const receipt = page.getByRole('region',{name:'Check before delivery'});
    const integrationLink = receipt.getByRole('link',{name:'Open integration run →'});
    await page.getByRole('region',{name:'Current run status'}).getByText('Delivery check running',{exact:true}).waitFor();
    assert.ok(await receipt.isHidden());
    const handoff = page.locator('#factory-hall').getByRole('button',{name:'Handoff',exact:true});
    const process = page.getByRole('dialog',{name:'Handoff'});
    const publish = button('Create pull request ↗');
    await handoff.click();
    await process.waitFor();
    assert.ok(await publish.isHidden());
    sourceRuns[0].release_decision = {
      outcome:'conflict', target:'integration', summary:'A conflict is handled on the integration line.',
      conflicts:['ui/forms.ts'], partners:['list'],
    };
    await page.locator('#run-release-route').filter({hasText:'Conflict detected · To integration line'}).waitFor();
    assert.ok(await publish.isHidden());
    await page.keyboard.press('Escape');
    await receipt.getByText('Conflict detected · To integration line').waitFor();
    assert.match(await receipt.innerText(),/ui\/forms\.ts/);
    assert.equal(await receipt.getByRole('link',{name:'Improve list'}).getAttribute('href'),'?run=list');
    assert.ok(await integrationLink.isHidden());
    sourceRuns[0].release_decision.run_id = 'integration';
    await integrationLink.click();
    await sourceList.waitFor();
    assert.ok(await receipt.isHidden());

    sourceRuns[1].configuration = {flow:checkedFlow};
    sourceRuns[1].release_decision = {outcome:'clean', target:'complete', summary:'The Git merge had no conflicts.'};
    await sourceList.getByRole('link',{name:/Improve list/}).click();
    await receipt.getByText('No conflicts · Result completed').waitFor();
    await handoff.click();
    await publish.waitFor();

    sourceRuns[2].configuration = {flow:checkedFlow};
    sourceRuns[2].release_decision = {outcome:'failed', target:'stop', summary:'The Git check could not be completed.'};
    await page.goto(origin+'/?run=copy');
    await receipt.getByText('Check failed · Delivery stopped').waitFor();
    assert.ok(await integrationLink.isHidden());
    await handoff.click();
    await process.waitFor();
    assert.ok(await publish.isHidden());
    // GIVEN a graph without integration, WHEN opening it on mobile, THEN
    // show its only rule without manual starts or project setting overrides.
    const scope = {uses:'changed_files',paths:['backend/*.lock','ui/<em>test</em>.ts'],
      next:{matched:'complete',unmatched:'stop',failed:'stop'}};
    delete config.release_check;
    config = {...config, trigger:'routing', enabled:false, automatic:false,
      routing:{start:'scope', stations:{scope}}};
    await openDesigner('studio');
    await button('Link results').click();
    const routes = dialog.getByRole('region',{name:'Routes before delivery'});
    await routes.getByRole('heading',{name:/Start.*scope.*Changed files/}).waitFor();
    assert.match(await routes.innerText(),/backend\/\*\.lock, ui\/<em>test<\/em>\.ts/);
    assert.equal(await routes.locator('em').count(),0);
    assert.ok(await save.isHidden() && await enable.isHidden() && await start.isHidden());

    // WHEN the policy changes, THEN preserve the named edges in start order
    // even for a station named "integration" and a shared destination.
    const routing = {start:'scope',stations:{
      integration:{uses:'workflow',workflow:'integration',next:{completed:'stop',failed:'stop'}},
      compare:{uses:'git_merge',next:{clean:'complete',conflict:'integration',failed:'stop'}},
      scope:{...scope,next:{matched:'compare',unmatched:'compare',failed:'stop'}},
    }};
    config = {...config, enabled:true, routing};
    await button('Reload').click();
    await routes.getByRole('heading',{name:/compare.*Git check/}).waitFor();
    assert.deepEqual(await routes.locator('h4 code').allTextContents(),['scope','compare','integration']);
    assert.match(await routes.innerText(),/Matching file changed\s+compare/);
    assert.match(await routes.innerText(),/Conflict detected\s+integration/);
    assert.match(await routes.innerText(),/Integration run completed\s+Stop delivery/);
    assert.ok(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth));
    assert.ok(await start.isDisabled() && await save.isHidden());
    assert.equal(requests.filter(request => request.method === 'POST').length,configWrites);

    // THEN a source shows only its actual visits, without inventing a
    // completion for its child or releasing the source while routing.
    sourceRuns[0].configuration = {flow:{...flow,routing}};
    delete sourceRuns[0].release_decision;
    await page.goto(origin+'/?run=form');
    await page.getByRole('region',{name:'Current run status'}).getByText('Delivery check running',{exact:true}).waitFor();
    await handoff.click();
    await process.waitFor();
    assert.ok(await publish.isHidden());
    await page.keyboard.press('Escape');
    const steps = receipt.getByRole('list',{name:'Chosen route'});
    sourceRuns[0].release_decision = {
      outcome:'conflict',target:'integration',run_id:'integration',summary:'The integration run was started.',
      steps:[
        {station:'scope',uses:'changed_files',outcome:'matched',target:'compare',summary:'One file matches.',matches:['backend/uv.lock']},
        {station:'compare',uses:'git_merge',outcome:'conflict',target:'integration'},
        {station:'integration',uses:'workflow',outcome:'started',target:'integration'},
      ],
    };
    await steps.waitFor();
    assert.match(await steps.innerText(),/scope · Matching file changed → compare\s+One file matches\./);
    assert.match(await steps.innerText(),/compare · Conflict detected → integration\s+integration · Integration run started/);
    await steps.getByText('Matching files (1)').click();
    await steps.getByText('backend/uv.lock').waitFor();
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    Object.assign(linkedRun,{state:'completed',stage:'result',
      workflow_route:{station:'integration',next:{completed:'stop',failed:'stop'}}});
    await integrationLink.click();
    await sourceList.waitFor();
    await handoff.click();
    await process.waitFor();
    assert.ok(await publish.isHidden());
    await page.keyboard.press('Escape');
    linkedRun.release_decision = {outcome:'completed',target:'stop',summary:'The rule holds back the result.',
      steps:[{station:'integration',uses:'workflow',outcome:'completed',target:'stop'}]};
    await receipt.getByText('Integration run completed · Delivery stopped').waitFor();
    assert.match(await steps.innerText(),/integration · Integration run completed → Stop delivery/);
    await handoff.click();
    await process.waitFor();
    assert.ok(await publish.isHidden());

    // A compatible result skips the workflow entirely and allows publication.
    sourceRuns[1].configuration = {flow:{...flow,routing}};
    sourceRuns[1].release_decision = {outcome:'clean',target:'complete',summary:'No conflicts found.',
      steps:[
        {station:'scope',uses:'changed_files',outcome:'unmatched',target:'compare'},
        {station:'compare',uses:'git_merge',outcome:'clean',target:'complete'},
      ]};
    await page.goto(origin+'/?run=list');
    await steps.waitFor();
    assert.equal(await steps.getByRole('listitem').count(),2);
    assert.match(await steps.innerText(),/compare · No conflicts → Complete result/);
    assert.ok(await integrationLink.isHidden());
    await handoff.click();
    await publish.waitFor();
    // Multiple conflicts stop dispatch and expose the manual selection path.
    sourceRuns[2].configuration = {flow:{...flow,routing}};
    sourceRuns[2].release_decision = {outcome:'conflict',target:'stop',summary:'Several results conflict.',
      selection_required:true,partners:['form','list'],
      steps:[{station:'integration',uses:'workflow',outcome:'selection_required',target:'stop'}]};
    await page.goto(origin+'/?run=copy');
    await steps.getByText(/Manual selection required/).waitFor();
    assert.equal(await receipt.getByRole('link',{name:'Designer'}).getAttribute('href'),'?fabrik=studio&view=design');
    assert.ok(await integrationLink.isHidden());
    // Completed work may still be held, or belong to an integration run.
    await page.goto(origin+'/?fabrik=studio&view=runs');
    const history = page.locator('#runs-content');
    await history.getByRole('link',{name:/Check form.*Handed over to the integration line/}).waitFor();
    await history.getByRole('link',{name:/Improve list.*Result ready/}).waitFor();
    const attention = page.locator('#runs-attention');
    await attention.getByRole('link',{name:/Check labels.*Manual selection required/}).waitFor();
    await attention.getByRole('link',{name:/Integrate form and list.*Delivery stopped/}).waitFor();
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    assert.deepEqual(errors,[]);
    console.log('PASS linked lines: settings, source selection, provenance, mobile, project routing, publication state and async receipt updates');
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });

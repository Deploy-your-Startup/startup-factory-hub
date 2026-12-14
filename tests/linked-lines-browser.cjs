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
template = yaml.safe_load(open('factory.yaml'))
feature = line.resolve_feature(line.configure(template, {}, template), template)
print(json.dumps([feature, integration_line.resolve(feature)]))
`], {cwd:root, encoding:'utf8'}));

const factory = {id:'studio', name:'Studio', project_id:'atlas', configuration:flow};
const emptyFactory = {id:'empty', name:'Neue Fabrik', project_id:null, configuration:flow};
const base_sha = 'a'.repeat(40);
const eligible = [
  {run_id:'form', sha:'1'.repeat(40), title:'Formular prüfen'},
  {run_id:'list', sha:'2'.repeat(40), title:'Liste verbessern'},
  {run_id:'copy', sha:'3'.repeat(40), title:'Beschriftungen prüfen'},
];
const run = (id, task, extra = {}) => ({
  id, factory_id:'studio', project_id:'atlas', order_id:id, task, state:'completed', stage:'result',
  created:1700000000, messages:[], base_sha, configuration:{flow}, ...extra,
});
const sourceRuns = eligible.map(source => run(source.run_id, source.title));
const linkedRun = run('integration','Formular und Liste integrieren', {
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
          return route.fulfill({status:409,json:{detail:'Die Verknüpfung wurde inzwischen geändert.'}});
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
          return route.fulfill({status:409,json:{detail:'Ein anderes Ergebnis ist bereits in Arbeit.'}});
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
    const dialog = page.getByRole('dialog',{name:'Ergebnisse verknüpfen'});
    const enable = dialog.getByRole('checkbox',{name:'Verknüpfung aktivieren'});
    const auto = dialog.getByRole('checkbox',{name:'Automatisch starten'});
    const save = button('Einstellungen speichern');
    const start = button('Integrationslauf starten');
    const openDesigner = id => page.goto(origin+'/?fabrik='+id+'&view=design');

    // GIVEN a regular production line, WHEN opening its designer, THEN the
    // standard graph renders and settings load only on explicit request.
    const card = page.locator('#runs-integration');
    await page.goto(origin+'/?fabrik=studio&view=runs');
    await page.locator('#runs-designer').waitFor();
    assert.ok(await card.isHidden());
    await openDesigner('studio');
    await page.locator('#designer-hall').getByRole('link',{name:'Umsetzen bearbeiten'}).waitFor();
    assert.deepEqual(requests,[]);
    await button('Ergebnisse verknüpfen').click();
    await enable.waitFor();
    assert.ok(!await enable.isChecked() && await auto.isDisabled());
    assert.ok(await save.isDisabled() && await start.isHidden());

    // A stale settings revision preserves the server's copy and exposes a reload.
    await enable.check();
    await save.click();
    await dialog.getByRole('alert').getByText(/inzwischen geändert/).waitFor();
    assert.ok(await save.isDisabled());
    await button('Neu laden').click();
    await page.locator('#linked-lines-enabled:enabled').waitFor();
    assert.ok(!await enable.isChecked());

    await enable.check();
    await auto.check();
    await save.click();
    await dialog.getByText('Einstellungen gespeichert.',{exact:true}).waitFor();
    assert.deepEqual(requests.at(-1),{method:'POST',value:{revision:'rev-2',enabled:true,automatic:true}});

    // The configuration remains per factory and the chooser requires exactly two sources.
    await page.keyboard.press('Escape');
    await page.setViewportSize({width:360,height:800});
    await openDesigner('empty');
    await button('Ergebnisse verknüpfen').click();
    await dialog.getByText('Verbinde zuerst ein Repository mit dieser Fabrik.').waitFor();
    assert.ok(await enable.isHidden());
    await page.keyboard.press('Escape');
    await openDesigner('studio');
    await button('Ergebnisse verknüpfen').click();
    const first = dialog.getByRole('checkbox',{name:/Formular prüfen/});
    const second = dialog.getByRole('checkbox',{name:/Liste verbessern/});
    const third = dialog.getByRole('checkbox',{name:/Beschriftungen prüfen/});
    await first.waitFor();
    assert.ok(await auto.isChecked());
    assert.ok(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth));
    assert.match(await dialog.innerText(), /Formular prüfen\s+111111111111/);
    await first.check();
    assert.ok(await start.isDisabled());
    await second.check();
    await third.check();
    assert.ok(await start.isDisabled());
    await third.uncheck();
    await start.click();
    await dialog.getByRole('alert').getByText(/bereits in Arbeit/).waitFor();
    assert.ok(await first.isChecked() && await second.isChecked());
    await start.click();
    await dialog.waitFor({state:'hidden'});

    const sourceList = page.getByRole('region',{name:'Verknüpfte Ergebnisse'});
    await sourceList.waitFor();
    assert.equal(new URL(page.url()).search,'?run=integration');
    assert.match(await page.locator('#run-line').innerText(),/Integrationslinie/);
    assert.match(await sourceList.innerText(),/Stand 111111111111\s+Basis aaaaaaaaaaaa/);
    const merge = page.locator('#factory-hall').getByRole('link',{name:'Ergebnisse zusammenführen'});
    assert.equal(await merge.getAttribute('data-station'),'merge_candidates');
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await merge.click();
    await page.getByRole('dialog',{name:'Ergebnisse zusammenführen'}).waitFor();
    await page.keyboard.press('Escape');
    await sourceList.getByRole('link',{name:/Formular prüfen/}).click();
    await page.waitForURL(origin+'/?run=form');
    await page.locator('#factory-hall').getByRole('link',{name:'Umsetzen'}).waitFor();
    assert.ok(await sourceList.isHidden());

    await page.goto(origin+'/?fabrik=studio&view=runs');
    const entry = page.locator('#runs-content a[href="?run=integration"]');
    await entry.getByText(/Integrationslinie/).waitFor();
    assert.match(await page.locator('#runs-designer').innerText(),/Keine offenen Läufe/);
    await card.waitFor();
    assert.match(await card.innerText(),/Integrationslinie/);
    assert.match(await card.innerText(),/9 Stationen · 1 offen/);
    assert.match(await page.locator('#runs-count').innerText(),/2 Produktionslinien/);
    const line = {entry:'intake',spine:['intake'],stations:{
      intake:{label:'Auftrag prüfen',uses:'feature.prepare',crew:'machine',on:{}}
    }};
    state.portfolio = {ideas:[],discovery:line,halls:[{name:'Atlas',line,runs:[],receipt:null}]};
    state.experiment_line = {...flow,line_label:'Produktexperiment'};
    factory.integration_line = integration;
    await page.setViewportSize({width:1118,height:780});
    await page.reload();
    await card.waitFor();
    assert.match(await page.locator('#runs-count').innerText(),/4 Produktionslinien · 4 Läufe · 1 offen/);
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
    assert.match(await card.innerText(),/Keine offenen Läufe/);
    await card.click();
    await dialog.waitFor();
    await page.keyboard.press('Escape');
    await openDesigner('studio');
    await button('Ergebnisse verknüpfen').click();
    await dialog.getByRole('link',{name:/Letzten Integrationslauf öffnen/}).waitFor();

    // A project-owned route replaces the switches and leaves manual starts available.
    config = {...config, release_check:{
      check:'git_merge', next:{clean:'complete', conflict:'integration', failed:'stop'},
    }};
    const configWrites = requests.filter(request => request.method === 'POST').length;
    await button('Neu laden').click();
    const rule = dialog.getByRole('region',{name:'Git-Prüfung vor der Auslieferung'});
    await rule.waitFor();
    assert.match(await rule.innerText(),/Konfliktfrei\s+Ergebnis abschließen/);
    assert.match(await rule.innerText(),/Konflikt erkannt\s+Integrationslauf starten/);
    assert.match(await rule.innerText(),/Prüfung fehlgeschlagen\s+Auslieferung stoppen/);
    assert.ok(await save.isHidden() && await auto.isHidden() && await enable.isHidden());
    await first.check();
    await second.check();
    await start.click();
    await sourceList.waitFor();
    assert.equal(requests.filter(request => request.method === 'POST').length,configWrites);

    // Publishing stays blocked while the release check runs and after it routes a conflict.
    const checkedFlow = {...flow, release_check:config.release_check};
    sourceRuns[0].configuration = {flow:checkedFlow};
    await sourceList.getByRole('link',{name:/Formular prüfen/}).click();
    const receipt = page.getByRole('region',{name:'Prüfung vor der Auslieferung'});
    const integrationLink = receipt.getByRole('link',{name:'Integrationslauf öffnen →'});
    await page.getByText('Auslieferungsprüfung läuft',{exact:true}).waitFor();
    assert.ok(await receipt.isHidden());
    const handoff = page.locator('#factory-hall').getByRole('link',{name:'Übergabe',exact:true});
    const process = page.getByRole('dialog',{name:'Übergabe'});
    const publish = button('Pull Request erstellen ↗');
    await handoff.click();
    await process.waitFor();
    assert.ok(await publish.isHidden());
    sourceRuns[0].release_decision = {
      outcome:'conflict', target:'integration', summary:'Ein Konflikt wird auf der Integrationslinie bearbeitet.',
      conflicts:['ui/forms.ts'], partners:['list'],
    };
    await page.locator('#run-release-route').filter({hasText:'Konflikt erkannt · An Integrationslinie'}).waitFor();
    assert.ok(await publish.isHidden());
    await page.keyboard.press('Escape');
    await receipt.getByText('Konflikt erkannt · An Integrationslinie').waitFor();
    assert.match(await receipt.innerText(),/ui\/forms\.ts/);
    assert.equal(await receipt.getByRole('link',{name:'Liste verbessern'}).getAttribute('href'),'?run=list');
    assert.ok(await integrationLink.isHidden());
    sourceRuns[0].release_decision.run_id = 'integration';
    await integrationLink.click();
    await sourceList.waitFor();
    assert.ok(await receipt.isHidden());

    sourceRuns[1].configuration = {flow:checkedFlow};
    sourceRuns[1].release_decision = {outcome:'clean', target:'complete', summary:'Die Git-Zusammenführung war konfliktfrei.'};
    await sourceList.getByRole('link',{name:/Liste verbessern/}).click();
    await receipt.getByText('Konfliktfrei · Ergebnis abgeschlossen').waitFor();
    await handoff.click();
    await publish.waitFor();

    sourceRuns[2].configuration = {flow:checkedFlow};
    sourceRuns[2].release_decision = {outcome:'failed', target:'stop', summary:'Die Git-Prüfung konnte nicht abgeschlossen werden.'};
    await page.goto(origin+'/?run=copy');
    await receipt.getByText('Prüfung fehlgeschlagen · Auslieferung gestoppt').waitFor();
    assert.ok(await integrationLink.isHidden());
    await handoff.click();
    await process.waitFor();
    assert.ok(await publish.isHidden());
    assert.deepEqual(errors,[]);
    console.log('PASS linked lines: settings, source selection, provenance, mobile, project routing, publication state and async receipt updates');
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });

// Exercise the shipped application with the same resolved lines as the Windmill fixture.
const assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const {execFileSync}=require('node:child_process');
const path=require('node:path');
const fixture=require('./native/fixture.cjs');
const root=path.resolve(__dirname,'..'),origin='http://floor.test';
const [standard,nested,integration,experiment]=JSON.parse(execFileSync(path.join(root,'.venv/bin/python'),['-c',`
import json
from pathlib import Path
from windmill_factory import core, factory_config, line, integration_line, product_experiment
recipe = core.CONFIG_PATH.read_text()+"""
routing:
  start: handover
  stations:
    handover:
      uses: workflow
      workflow: release
      on: {completed: publish, failed: stop}
workflows:
  experiment:
    on: {approved: {workflow: feature}}
  release:
    label: Auslieferung
    start: compare
    stations:
      compare:
        uses: git_merge
        on: {clean: publish, conflict: combine, failed: stop}
      combine:
        uses: workflow
        workflow: integration
        on: {completed: publish, failed: stop}
"""
recipe+=Path("tests/native/compact.yaml").read_text()
feature=line.resolve_feature(factory_config.validate(recipe),core.FLOW)
nested=recipe.replace('workflow: release','workflow: gate').replace('label: Auslieferung','label: Versand')+"""
  gate:
    label: Eingangskontrolle
    start: forward
    stations:
      forward:
        uses: workflow
        workflow: release
        on: {completed: publish, failed: stop}
"""
print(json.dumps([feature,line.resolve_feature(factory_config.validate(nested),core.FLOW),
                  integration_line.resolve(feature),product_experiment.GRAPH]))
`],{cwd:root,encoding:'utf8'}));

async function visit(browser,mobile,flow) {
  const page=await browser.newPage({viewport:mobile?{width:390,height:844}:{width:1280,height:840},
    hasTouch:mobile,reducedMotion:'reduce'});
  page.setDefaultTimeout(8500);
  const errors=[],writes=[];
  page.on('pageerror',err=>errors.push(err.message));
  const factory={id:'factory',name:'Druckerei',project_id:'repo',effective:flow,configuration:flow,integration_line:integration};
  const runs=[{id:'one',factory_id:factory.id,task:'Layout prüfen',stage:'approval',state:'awaiting_approval',created:1},
    {id:'two',factory_id:factory.id,task:'Farben wählen',stage:'result',state:'completed',created:2,
      release_decision:{outcome:'clean',target:'complete',steps:[{line:'release',station:'compare',outcome:'clean'}]}}];
  const state={factories:[factory],runs,projects:[{id:'repo',name:'Druckerei'}],chats:[],factory:flow,stations:flow.stations,
    experiment_line:experiment,provider:null,model_providers:[],project_registry:{connected:false},windmill:{configured:true}};
  const discovery={entry:'intake',spine:['intake'],stations:{
    intake:{label:'Auftrag prüfen',uses:'feature.prepare',crew:'machine',on:{}}
  }};
  state.portfolio={ideas:[],discovery,halls:[{name:'Druckerei',line:discovery,runs:[],receipt:null}]};
  await page.route('**/*',route=>{
    const url=new URL(route.request().url()),file=url.pathname==='/'?'/static/index.html':url.pathname;
    if(url.origin!==origin||!file.startsWith('/static/'))return route.abort();
    return route.fulfill({path:path.join(root,file)});
  });
  await fixture.install(page,route=>{
    const request=route.request(),url=new URL(request.url());
    if(request.method()!=='GET')writes.push(url.pathname);
    const data={'/api/state':state,'/api/health':{windmill:'connected'}};
    return route.fulfill({json:data[url.pathname]??null});
  });
  await page.addInitScript(()=>sessionStorage.setItem('factory-windmill-token','fixture'));
  // GIVEN two connected lines and one measured experiment WHEN opening the factory
  // THEN the same station artwork and actual branches are present, including the waiting order.
  await page.goto(origin+'/?fabrik=factory&view=runs');
  const map=page.getByRole('region',{name:'Produktionslinien erkunden'});
  const detail=page.getByRole('complementary',{name:'Details zur Linie'});
  const gate=map.locator('.ff-station[data-line="feature"][data-station="approval"]');
  await gate.waitFor();
  // GIVEN the real Hub WHEN switching brand THEN the mark changes independently of work status.
  const mark = page.locator('header .brand-symbol');
  const color = () => mark.evaluate(el => getComputedStyle(el).color);
  const lamp = () => gate.locator('.cell-t').first().evaluate(el => getComputedStyle(el).fill);
  const waiting = await lamp();
  assert.equal(await color(), 'rgb(255, 206, 116)');
  await page.evaluate(() => document.documentElement.dataset.brand = 'blue');
  assert.equal(await color(), 'rgb(169, 197, 223)');
  assert.equal(await lamp(), waiting);
  await page.evaluate(() => document.documentElement.removeAttribute('data-brand'));
  assert.equal(await gate.getAttribute('data-active'),'true');
  // GIVEN the resolved YAML, derive expectations independently of the UI model.
  // WHEN opening the overview THEN every line occurs exactly once in all views.
  const expected=[
    ['feature','Standardlinie'],['ideas','Ideenentwicklung'],['integration',integration.line_label],['experiment',experiment.line_label],
    ...Object.entries(flow.routing.workflows).map(([id,line])=>['workflow:'+id,line.label||id])
  ].sort();
  const nav=page.getByRole('navigation',{name:'Produktionslinien'});
  assert.equal(await page.locator('#runs-count').innerText(),expected.length+' Produktionslinien · 2 Läufe · 1 offen');
  assert.deepEqual((await map.locator('.ff-line:visible').evaluateAll(nodes=>
    nodes.map(n=>[n.dataset.line,n.getAttribute('aria-label')]))).sort(),expected);
  assert.deepEqual((await nav.locator('.production-line:visible strong').allTextContents()).sort(),
    expected.map(([,label])=>label).sort(),'Missing or duplicate line cards');
  assert.deepEqual((await nav.locator('.production-line:visible').evaluateAll(nodes=>
    nodes.map(n=>[n.dataset.line,n.querySelector('strong').textContent]))).sort(),expected);
  for(const [id] of expected) {
    const stations=await map.locator('.ff-station[data-line="'+id+'"]').count();
    const card=nav.locator('.production-line[data-line="'+id+'"]');
    assert.ok(stations>0,id);
    assert.equal(await card.locator('small').innerText(),
      stations+(stations===1?' Station':' Stationen')+' · '+(id==='feature'?'1 offen':'Keine offenen Läufe'),id);
  }
  assert.equal(await map.locator('.ff-station .cell-t').count(),Object.keys(flow.stations).length+
    Object.keys(integration.stations).length+Object.keys(experiment.stations).length+1+
    Object.values(flow.routing.workflows).reduce((n,line)=>n+Object.keys(line.stations).length,0));
  assert.match(await map.innerText().catch(()=>map.textContent()),/Konflikt erkannt/i);
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  // WHEN zooming and exploring with touch or keyboard THEN details and navigation are usable.
  const initialZoom=parseInt(await page.locator('.ff-zoom').locator('button').nth(1).innerText());
  await page.getByRole('button',{name:'Vergrößern',exact:true}).and(page.locator('.ff-zoom button')).click();
  assert.equal(parseInt(await page.locator('.ff-zoom').locator('button').nth(1).innerText()),initialZoom+15);
  if(mobile)await gate.tap();else await gate.press('Enter');
  await detail.getByText(/Layout prüfen/).waitFor();
  await page.keyboard.press('Escape');
  await detail.waitFor({state:'hidden'});
  const probe=map.locator('.ff-station[data-line="workflow:release"][data-station="route:compare"]');
  if(mobile)await probe.tap();else await probe.click();
  await detail.getByText('Konfliktfrei',{exact:true}).waitFor();
  await detail.getByText('Konflikt erkannt',{exact:true}).waitFor();
  await detail.getByRole('button',{name:'Integration',exact:true}).click();
  await detail.getByRole('button',{name:/→ Integrationslinie/}).click();
  await detail.getByRole('heading',{name:'Integrationslinie'}).waitFor();
  assert.deepEqual(await map.locator('.ff-station[data-line="integration"]').evaluateAll(
    nodes=>nodes.map(node=>node.dataset.station).sort()),['analyze','implement','result','review','verify']);
  assert.match(await detail.innerText(),/Analyse/);
  assert.doesNotMatch(await detail.innerText(),/Brief|Planreview|Freigabe/);
  await detail.getByRole('button',{name:'Details schließen'}).click();
  await page.locator('#floor-toggle').click();
  assert.ok(await map.isHidden());
  // WHEN the map is collapsed THEN a custom line card still opens its own stations.
  const label=flow.routing.workflows.release.label;
  const release=nav.getByRole('button',{name:new RegExp(label)});
  assert.match(await release.innerText(),/2 Stationen/);
  await release.click();
  await map.waitFor();
  await detail.getByRole('heading',{name:label}).waitFor();
  await detail.getByRole('button',{name:'Git-Prüfung'}).click();
  await detail.getByText('Konfliktfrei',{exact:true}).waitFor();
  // The designer shows just the standard line, even in a multi-line factory.
  await nav.getByRole('link',{name:/Standardlinie/}).click();
  await page.locator('#designer-hall .hall-svg').waitFor();
  assert.equal(await page.locator('#designer-selection').innerText(),'Gesamte Standardlinie');
  assert.equal(await page.locator('#designer-preview-status').innerText(),'Aktuelle Standardlinie · kein offener Vorschlag');
  for(const action of ['verkleinern','einpassen','vergrößern']) {
    assert.ok(await page.getByRole('button',{name:'Standardlinie '+action,exact:true}).isVisible());
  }
  assert.deepEqual(errors,[]);
  assert.deepEqual(writes,[]);
  await page.close();
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined});
  try {await visit(browser,false,standard);await visit(browser,true,standard);await visit(browser,false,nested);}
  finally {await browser.close();}
  console.log('PASS YAML lines, floor, cards, counts, designer scope, approval, nested workflow, integration transfer, keyboard, touch and read-only exploration');
})().catch(err=>{console.error(err);process.exitCode=1;});

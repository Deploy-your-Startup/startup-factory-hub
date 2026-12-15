// Exercise the shipped application with the same resolved lines as the Windmill fixture.
const assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const {execFileSync}=require('node:child_process');
const path=require('node:path');
const fixture=require('./native/fixture.cjs');
const root=path.resolve(__dirname,'..'),origin='http://floor.test';
const [flow,integration,experiment]=JSON.parse(execFileSync(path.join(root,'.venv/bin/python'),['-c',`
import json
from windmill_factory import core, factory_config, line, integration_line, product_experiment
template = factory_config.validate(core.CONFIG_PATH.read_text()+"""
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
""")
feature=line.resolve_feature(template,core.FLOW)
print(json.dumps([feature,integration_line.resolve(feature),product_experiment.GRAPH]))
`],{cwd:root,encoding:'utf8'}));

async function visit(browser,mobile) {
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
  assert.equal(await gate.getAttribute('data-active'),'true');
  assert.equal(await map.locator('.ff-line').count(),4);
  assert.equal(await map.locator('.ff-station .cell-t').count(),Object.keys(flow.stations).length+
    Object.keys(integration.stations).length+Object.keys(experiment.stations).length+2);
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
  await detail.getByRole('button',{name:'Details schließen'}).click();
  await page.locator('#floor-toggle').click();
  assert.ok(await map.isHidden());
  await page.locator('#floor-toggle').click();
  await map.waitFor();
  assert.deepEqual(errors,[]);
  assert.deepEqual(writes,[]);
  await page.close();
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined});
  try {await visit(browser,false);await visit(browser,true);}
  finally {await browser.close();}
  console.log('PASS isometric floor, approval, nested workflow, integration transfer, keyboard, touch and read-only exploration');
})().catch(err=>{console.error(err);process.exitCode=1;});

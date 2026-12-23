// Presentation tests: real application and renderer, controlled API states, no live jobs or writes.
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const assert=require('node:assert/strict');
const fs=require('fs');const path=require('path');const http=require('http');
const {execFileSync}=require('child_process');
const root=path.resolve(__dirname,'..');
const flow=JSON.parse(execFileSync(path.join(root,'.venv/bin/python'),['-c','import json,yaml; print(json.dumps(yaml.safe_load(open("windmill_factory/legacy-v1.yaml"))))'],{cwd:root,encoding:'utf8'}));
const processChange={digest:'fixture-digest',scope:'startup',source:'/fixture/startup',branch:'refs/heads/main',base:'a'.repeat(40),diff:'+ reviewed process change',files:{'factory.yaml':'version: 1'}};
const runId='status-fixture';
let budgetGrant=null, savedBudget=null, restart=null;
let savedModel=null,draftReply=null;
let adviser=null, portfolio=null, connected=false;
const step=(id,stage,status,summary)=>({id,stage,state:'completed',created:Number(id),result:{status,summary},input_sha:'a'.repeat(40),output_sha:'b'.repeat(40)});
const problem=step('2','plan_review','revise','The required theme is in the locked directory deployment/.');
let detail={run:{id:runId,factory_id:'factory-a',order_id:runId,created:1,state:'stopped',stage:'plan_review',task:'Design the password page and check all requirements. '.repeat(12),configuration:{flow,provider:{model:'fixture'}},human_request:null,base_sha:'a'.repeat(40),sha:'b'.repeat(40),messages:[],spec_path:'openspec/test',previous:{summary:'Limit for plan revisions reached.'}},steps:[step('1','specify','pass','Plan created.'),problem]};
const measured = {calls:1,total:100,api_usd:0.54,api_eur:0.5};
detail.usage={summary:measured,stations:{specify:measured},pricing:{version:'test',fx_date:'test',usd_per_eur:1.08},
 calls:[{...measured,model:'fixture',protocol:'openai',stage:'specify',input:88,output:12,cached:60,cache_write:0,reasoning:2}]};
const server=http.createServer((req,res)=>{
 const file=req.url==='/'?'static/index.html':decodeURIComponent(req.url.split('?')[0]).slice(1);
 const target=path.resolve(root,file);if(!target.startsWith(root+'/static/')){res.writeHead(404);res.end();return;}
 try{res.setHeader('Content-Type',({'.html':'text/html','.js':'text/javascript','.mjs':'text/javascript','.css':'text/css','.svg':'image/svg+xml'})[path.extname(target)]||'application/octet-stream');res.end(fs.readFileSync(target));}catch{res.writeHead(404);res.end();}
});
async function checkProcessLayout(page,state){
 const menu=page.locator('#process-menu');
 const original=page.viewportSize();
 for(const width of [1440,390,320]){
  await page.setViewportSize({width,height:width===1440?1100:740});
  await menu.screenshot({path:path.join(root,'.local',state+'-'+width+'.png')});
  const buttons=await menu.locator('button:visible').evaluateAll(nodes=>nodes.map(node=>{
   const {left,right,top,bottom}=node.getBoundingClientRect();
   return {id:node.id||node.ariaLabel,left,right,top,bottom};
  }));
  for(const [i,a] of buttons.entries())for(const b of buttons.slice(i+1)){
   assert.ok(Math.max(a.left-b.right,b.left-a.right,a.top-b.bottom,b.top-a.bottom)>=8,
    state+' '+width+'px: '+a.id+' too close to '+b.id);
  }
  assert.ok(await menu.evaluate(el=>el.scrollWidth<=el.clientWidth),'Horizontal overflow at '+width);
 }
 await page.setViewportSize(original);
}
(async()=>{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||undefined,args:['--no-sandbox']});
 try{
 const page=await browser.newPage({viewport:{width:1440,height:1100}});const errors=[];const writes=[];page.on('pageerror',e=>{errors.push(String(e));console.error('Browser error:',String(e));});
 await require('./native/fixture.cjs').install(page,route=>{
  const url=new URL(route.request().url());let data={};
  if(url.pathname==='/api/factories/factory-a/stations/plan_review/model'){
   if(route.request().postDataJSON().preview)return route.fulfill({json:{process_change:processChange}});
   savedModel=route.request().postDataJSON();
   return route.fulfill({json:{revision:'after'}});
  }
  if(url.pathname==='/api/factories/factory-a/stations/specify/model'){
   savedModel=route.request().postDataJSON();
   detail.run.model_revision++;
   detail.run.configuration.station_models.specify={id:'p',model:savedModel.model,effort:savedModel.effort};
   return route.fulfill({json:{revision:1}});
  }
  if(url.pathname==='/api/model-providers/p/models')return route.fulfill({json:{provider_id:'p',provider_name:'Test',models:['first','second'],efforts:{second:['low','high']}}});
  if(url.pathname==='/api/runs/'+runId+'/decision'&&detail.run.human_request?.kind==='tool'){
   detail.answer=route.request().postDataJSON();return route.fulfill({json:{}});
  }
  if(url.pathname==='/api/runs/'+runId+'/decision'&&detail.run.human_request?.kind==='questions'){
   draftReply=route.request().postDataJSON();return route.fulfill({json:{}});
  }
  if(url.pathname==='/api/runs/'+runId+'/decision'&&detail.run.state==='budget_paused'){
   budgetGrant=route.request().postDataJSON();detail.run.state='running';return route.fulfill({json:{}});
  }
  if(restart&&url.pathname==='/api/runs/'+runId+'/retry'){
   restart.push('retry');
   if(!restart.includes('allow'))return route.fulfill({status:428,json:{detail:'This order was already restarted 2 times.'}});
   return route.fulfill({json:detail.run});
  }
  if(restart&&url.pathname==='/api/runs/'+runId+'/allow-restart'){
   assert.deepEqual(route.request().postDataJSON(),{owner_confirmed:true});
   restart.push('allow');return route.fulfill({json:detail.run});
  }
  if(url.pathname==='/api/factory/config'&&route.request().method()==='POST'){
   if(route.request().postDataJSON().preview)return route.fulfill({json:{process_change:processChange}});
   savedBudget=route.request().postDataJSON();return route.fulfill({json:{}});
  }
  if(route.request().method()!=='GET'){writes.push(url.pathname);return route.abort();}
  if(url.pathname==='/api/state')data={portfolio,factories:[{id:'factory-a',name:'GeldSpur',project_id:connected?'repo-a':null,configuration:flow}],factory:flow,stations:flow.stations,runs:[detail.run],projects:connected?[{id:"repo-a",name:"Beispielbetrieb"}]:[],provider:null,model_providers:[{id:'p'}],windmill:{configured:true}};
  else if(url.pathname==='/api/factory/config')data={revision:'before',content:'version: 1',effective:{...flow,acceptance:'local'},harness:{sha:'ab'.repeat(20),base_sha:'ab'.repeat(20),actions:{'checks.test':{argv:['./scripts/check','--strict']}},selected:['checks.test'],resources:{}}};
  else if(url.pathname==='/api/health')data={windmill:'connected'};
  else if(url.pathname==='/api/runs/portfolio-test-job')data={
   ...portfolio.halls[0].receipt,project:'Beispielbetrieb',revision:'a'.repeat(40),
   steps:[{id:'prepare',inputs:{brief:'Order receipt'},output:{},success:true}]
  };
  else if(url.pathname===`/api/runs/${runId}`)data=detail;
  else if(url.pathname.startsWith('/api/factory/coach')&&!url.pathname.endsWith('-models'))data=adviser;
  else if(url.pathname.endsWith('/session'))data={recorded:false,step:detail.steps.find(s=>s.id===url.pathname.split('/')[3]),events:[]};
  return route.fulfill({json:data});
 });
 await page.addInitScript(id=>{sessionStorage.setItem('factory-windmill-token','presentation-test');sessionStorage.setItem('factory-run',id);sessionStorage.setItem('factory-view','order');},runId);
 await page.goto('http://127.0.0.1:'+server.address().port+'/');
 // A retry is automatic and its countdown must advance between API polls.
 detail.run.state='running';
 detail.run.activity={phase:'retry',reason:'capacity',until:Date.now()/1000+60,model:'fixture-two'};
 await page.reload();
 await page.locator('#run-summary-title').filter({hasText:'Model at capacity'}).waitFor();
 const timer=page.locator('#run-summary-title [role=timer]');
 await page.setViewportSize({width:390,height:844});
 await timer.waitFor();
 if(await page.locator("#drawer-close").isVisible())await page.locator("#drawer-close").click();
 for(const width of [390,360,340,320]){
  await page.setViewportSize({width,height:844});
  const layout=await timer.evaluate(el=>{
   const rect=el.getBoundingClientRect();
   return {fragments:el.getClientRects().length,visible:document.elementFromPoint(rect.x+5,rect.y+5)===el,
    fits:rect.right<=innerWidth};
  });
  assert.deepEqual(layout,{fragments:1,visible:true,fits:true},'Retry countdown at '+width);
 }
 await page.setViewportSize({width:390,height:844});
 const initial=await timer.textContent();
 assert.match(initial,/Retry in [0-9]+ s/);
 await page.waitForFunction(t=>document.querySelector('#run-summary-title [role=timer]')?.textContent!==t,initial);
 assert.match(await page.locator('#run-notice-copy').textContent(),/fixture-two/);
 assert.ok(await timer.evaluate(el=>el.getBoundingClientRect().right<=innerWidth));
 await page.setViewportSize({width:1440,height:1100});
 delete detail.run.activity;
 // GIVEN a paused run WHEN raising a ceiling THEN send the current gate and absolute amount.
 detail.run.state='budget_paused';detail.run.gate_job_id='budget-gate';
 detail.usage.limits=[{scope:'run',key:'max_tokens',spent:100,limit:90,reached:true}];
 await page.reload();
 const budgetInput=page.getByLabel('Entire run · New limit in tokens');
 await budgetInput.fill('95');
 await page.getByRole('button',{name:'Approve budget and continue'}).click();
 assert.equal(budgetGrant,null);
 await budgetInput.fill('200');
 await page.getByRole('button',{name:'Approve budget and continue'}).click();
 await page.locator('#budget-pause').waitFor({state:'hidden'});
 assert.deepEqual(budgetGrant,{action:'extend_budget',question_id:'budget-gate',budgets:{run:{max_tokens:200}}});
 // GIVEN usage from earlier attempts and other orders WHEN paused THEN show and extend the shared limits.
 budgetGrant=null;detail.run.state='budget_paused';detail.run.gate_job_id='order-gate';
 detail.usage.limits=[
  {scope:'whole-order',key:'max_tokens',spent:20100000,limit:20000000,reached:true},
  {scope:'project-day',key:'max_tokens',spent:31000000,limit:40000000,warning:true,unmeasured:2},
  {scope:'codex-week',key:'max_percent',spent:86,limit:80,reached:true},
 ];
 await page.reload();
 await page.getByLabel('Whole order · all attempts · New limit in tokens').fill('30000000');
 await page.getByLabel('Codex weekly limit · New limit in percent').fill('95');
 assert.match(await page.locator('#budget-pause').textContent(),/20,100,000 tokens of 20,000,000 tokens/);
 assert.match(await page.locator('#run-usage summary').first().textContent(),/Whole order 20,100,000 tokens of 20,000,000 tokens/);
 await page.locator('#run-usage summary').first().click();
 assert.match(await page.locator('#run-usage .budget-meter').nth(1).textContent(),/This project · last 24 hours · 31,000,000 tokens \/ 40,000,000 tokens · 2 failed calls unmeasured/);
 fs.mkdirSync(path.join(root,'.local'),{recursive:true});
 for(const width of [320,1440]){
  await page.setViewportSize({width,height:1100});
  if(await page.locator('#drawer-close').isVisible())await page.locator('#drawer-close').click();
  assert.ok(await page.locator('#budget-pause').evaluate(el=>el.scrollWidth<=el.clientWidth),'Budget overflow at '+width);
  await page.locator('#budget-pause').screenshot({path:path.join(root,'.local','order-budget-'+width+'.png')});
 }
 await page.locator('#run-usage').screenshot({path:path.join(root,'.local','order-usage.png')});
 await page.getByRole('button',{name:'Approve budget and continue'}).click();
 await page.locator('#budget-pause').waitFor({state:'hidden'});
 assert.deepEqual(budgetGrant.budgets,{'whole-order':{max_tokens:30000000},'codex-week':{max_percent:95}});
 // GIVEN the restart limit WHEN retrying THEN only the owner's separate decision starts an attempt.
 detail.run.state='stopped';delete detail.usage.limits;restart=[];
 await page.reload();
 await page.locator('#retry-order').click();
 const approval=page.getByRole('dialog',{name:'Allow another attempt'});
 await approval.getByText('already restarted 2 times').waitFor();
 await approval.screenshot({path:path.join(root,'.local','restart-approval.png')});
 await approval.getByRole('button',{name:'Cancel'}).click();
 await approval.waitFor({state:'detached'});
 assert.deepEqual(restart,['retry']);
 await page.locator('#retry-order').click();
 await approval.getByRole('button',{name:'Allow one more attempt'}).click();
 await approval.waitFor({state:'detached'});
 await page.locator('.toast, #toast').filter({hasText:'Attempt opened'}).waitFor();
 assert.deepEqual(restart,['retry','retry','allow','retry']);
 restart=null;
 await page.goto('http://127.0.0.1:'+server.address().port+'/');
 detail.diagnostics=[{stage:'specify',step:'1',seconds:120,queue:1,started:5,turns_limit:2,
   outcome:'failed',reason:'turn_limit',tools:{source:'timed',events:[{tool:'shell',started:8,seconds:4,exit:127}]}}];
 Object.assign(detail.usage.calls[0],{step:'1',started:5,seconds:2,state:'done'});
 detail.usage.calls.push({step:'1',stage:'specify',started:13,seconds:9,state:'done',model:'fixture',protocol:'openai'});
 Object.assign(measured,{calls:2,total_missing:1});
 await page.reload();
 // GIVEN a metered run WHEN opening usage THEN the station explains the inclusive counts.
 await page.getByText(/^Run diagnostics .*100 tokens .*API equivalent €0\.50/).click();
 const diag=page.locator('.run-diagnostics');
 await diag.getByText(/Turn limit reached/).click();
 assert.match(await diag.innerText(),/Token coverage 1\/2 calls/);
 assert.match(await diag.innerText(),/shell · exit 127 · 4s/);
 for(const width of [1440,390]){
  await page.setViewportSize({width,height:900});
  if(await page.locator('#drawer-close').isVisible())await page.locator('#drawer-close').click();
  await diag.scrollIntoViewIfNeeded();
  assert.ok(await diag.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
  await page.screenshot({path:path.join(root,'.local','diagnostics-'+width+'.png')});
 }
 await page.setViewportSize({width:1440,height:1100});
 await page.locator('#run-usage div > details summary').click();
 await page.getByText(/cache read 60.*of which reasoning 2/).waitFor();
 await page.locator('#run-usage > summary').click();
 await page.locator('#run-notice').filter({hasText:'Run stopped'}).waitFor();
 // GIVEN a long order WHEN opened THEN the line is visible without scrolling.
 const taskTitle=page.locator('#order-title');
 const preview=await taskTitle.boundingBox();
 assert.ok(preview.height<=44);
 assert.ok((await page.locator('#factory-hall').boundingBox()).y<=210);
 await page.getByRole('button',{name:'Show more',exact:true}).click();
 assert.ok((await taskTitle.boundingBox()).height>preview.height);
 await page.getByRole('button',{name:'Show less',exact:true}).click();
 // WHEN focusing the line THEN navigation disappears and both exit paths restore it.
 const focusButton=page.locator('#run-fullscreen');
 for(const exit of ['button','Escape']){
  await focusButton.click();
  await page.waitForFunction(()=>document.fullscreenElement!==null);
  assert.ok(await page.locator('header').isHidden());
  assert.ok(await taskTitle.isHidden());
  assert.ok(await page.locator('#factory-hall').isVisible());
  if(exit==='button')await focusButton.click();
  else await page.keyboard.press('Escape');
  await page.waitForFunction(()=>document.fullscreenElement===null);
  assert.ok(await taskTitle.isVisible());
 }
 await page.locator('#run-summary-title').click();
 // During a repair, the prior round's checks remain inspectable but cannot complete the new build.
 const rounds=await page.evaluate(async () => {
  const {stationStatus,processStatus}=await import('/static/run-status.js');
  const stages=['implement','frontend','verify','review','second_review','rework'];
  const sample={run:{stage:'implement',state:'running'},steps:stages.map(stage=>({id:stage,stage,state:'completed',result:{status:stage==='second_review'?'revise':'pass'}}))};
  const retry=stages.map(stage=>stationStatus(stage,sample));
  const history=processStatus('verify',sample,'verify').tone,now=processStatus('verify',sample).title;
  sample.steps.push({stage:'implement',state:'completed',result:{status:'pass'}});
  sample.run.stage='frontend';
  return {retry,history,now,next:stages.map(stage=>stationStatus(stage,sample))};
 });
 assert.deepEqual(rounds.retry,['running','previous','previous','previous','previous','passed']);
 assert.equal(rounds.history,'passed');
 assert.match(rounds.now,/Previous round/);
 assert.deepEqual(rounds.next,['passed','running','previous','previous','previous','passed']);
 assert.equal(await page.locator('#startup-interface, #observability').count(),0);
 assert.ok((await page.locator('#run-notice').innerText()).includes('not waiting for a chat answer'));
 assert.ok((await page.locator('#run-notice').innerText()).includes('Limit for plan revisions'));
 assert.ok((await page.locator('#run-notice').innerText()).includes('deployment/'));
 assert.ok(await page.locator('#human-attention').isHidden());
 assert.ok(await page.locator('#retry-order').isVisible());
 assert.ok((await page.locator('#retry-hint').innerText()).includes('Starts again from planning'));
 const hall=page.locator('#factory-hall a[aria-label="Plan review"]'),list=page.locator('#stations [data-station="plan_review"]');
 assert.equal(await hall.getAttribute('data-state'),'stopped');
 assert.match(await page.locator('#run-notice').innerText(),/Run stopped · Plan review/);
 assert.equal(await page.locator('#factory-hall [data-site]').count(),8);
 assert.deepEqual(await page.locator('.floor .crew-key li').allTextContents(),['Human','KI','Human + AI','Machine']);
 assert.ok(await hall.evaluate(el=>['--x','--y'].every(k=>el.style.getPropertyValue(k)===document.querySelector('#factory-hall [data-pallet]').style.getPropertyValue(k))));
 assert.equal(await list.getAttribute('data-state'),'stopped');
 assert.equal(await hall.locator('.lamp').evaluate(e=>getComputedStyle(e).fill),await list.evaluate(e=>getComputedStyle(e,'::before').backgroundColor));
 assert.equal(await hall.locator('.lamp').evaluate(e=>getComputedStyle(e).animationName),'none');
 await hall.click();
 assert.ok((await page.locator('#process-status').innerText()).includes('Stopped here'));
 assert.ok((await page.locator('#process-status').innerText()).includes('Limit for plan revisions'));
 assert.ok(await page.locator('#process-human').isHidden());
 // GIVEN a legacy run WHEN editing the factory default THEN the historical visit stays unchanged.
 await checkProcessLayout(page,'stopped');
 assert.match(await page.locator('#visit-in').innerText(),/Input revision/);
 assert.match(await page.locator('#visit-out').innerText(),/Configured routes/);
 assert.equal(await page.locator('#visit-out .taken-route').count(),0);
 // WHEN a pointer leaves the dialog during a drag, THEN it stays open.
 await page.locator('#process-title').hover();
 await page.mouse.down();await page.mouse.move(1,1);await page.mouse.up();
 assert.ok(await page.locator('#process-menu').isVisible());
 const legacyMenu=page.locator('#process-menu');
 await legacyMenu.getByRole('tab',{name:'Settings'}).click();
 await legacyMenu.getByRole('button',{name:'Change default'}).click();
 const legacyThinking=legacyMenu.getByLabel('Thinking');
 await legacyThinking.waitFor();
 assert.equal(await legacyThinking.inputValue(),'medium');
 await legacyThinking.selectOption('low');
 await legacyMenu.getByRole('button',{name:'Save as default'}).click();
 await page.getByRole('button',{name:'Approve and save in Git',exact:true}).click();
 await legacyThinking.waitFor({state:'hidden'});
 assert.deepEqual(savedModel,{provider_id:null,model:null,effort:'low',revision:'before',process_scope:'startup',process_digest:'fixture-digest'});
 assert.match(await legacyMenu.locator('#run-model-current').innerText(),/fixture · Thinking Model default/);
 await page.locator('#process-view').click();
 assert.ok((await page.locator('#chat-status').innerText()).includes('deployment/'));
 assert.ok(!(await page.locator('#chat-status').innerText()).includes('Run stopped'));
 assert.ok(await page.locator('#chat-answer-form').isHidden());assert.ok(await page.locator('#chat-events').isVisible());
 for(const width of [390,320]){
  await page.setViewportSize({width,height:900});
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Page fits '+width);
  assert.ok(await page.locator('#process-chat').evaluate(e=>e.scrollWidth<=e.clientWidth),'Chat fits '+width);
 }
 await page.getByRole('button',{name:'Close chat'}).click();
 await page.setViewportSize({width:1440,height:1100});
 await page.locator('#factory-hall a[aria-label="Approval"]').click();
 assert.ok((await page.locator('#process-status').innerText()).includes('Not visited yet'));
 assert.ok(!(await page.locator('#process-status').innerText()).includes('deployment/'));
 await page.getByRole('button',{name:'Close process menu'}).click();
 assert.equal(await page.locator('#factory-hall a[aria-label="Specify feature"] .hands > *').count(),2);
 await page.locator('#factory-hall a[aria-label="Specify feature"]').click();
 assert.ok((await page.locator('#process-status').innerText()).includes('Completed'));
 assert.ok((await page.locator('#process-status').innerText()).includes('Plan created.'));
 await page.getByRole('button',{name:'Close process menu'}).click();
 const savedRun=detail.run;
 const savedSteps=detail.steps;
 // GIVEN a retry from an unchanged candidate WHEN verification resumes
 // THEN the hull exists without claiming another visit to Build.
 detail.run={...savedRun,state:'running',stage:'verify',resume_verify:true,approved_sha:'a'.repeat(40)};
 detail.steps=[];
 const pallet=page.locator('#factory-hall [data-pallet]');
 await page.locator('#stations [data-station="verify"][data-state="running"]').waitFor();
 const paintedParts=()=>pallet.locator('.rocket .part').evaluateAll(parts=>parts
  .filter(part=>getComputedStyle(part).opacity==='1' && [...part.children].every(shape=>getComputedStyle(shape).fill!=='none'))
  .map(part=>part.classList[1]).sort());
 const hull=['part-base','part-core','part-top'];
 assert.deepEqual(await paintedParts(),hull);
 assert.equal(await page.locator('#stations [data-station="implement"]').getAttribute('data-state'),'pending');
 // The rocket is this order's workpiece, so no crates travel through it on the belt.
 await page.locator('#factory-hall').screenshot({path:path.join(root,'.local/building-hall.png')});
 assert.equal(await page.locator('#factory-hall .ys-cargo').count(),0);

 // WHEN the handoff completes THEN every piece is painted and actions have space.
 detail.steps=['verify','review','result'].map((stage,i)=>step(String(i+3),stage,'pass','Ready.'));
 detail.run={...detail.run,state:'completed',stage:'result',branch:'feat/'+ 'candidate'.repeat(18),
  delivery:{sha:'b'.repeat(40)},pr_url:'https://example.org/pull/1'};
 await page.locator('#stations [data-station="result"][data-state="passed"]').waitFor();
 assert.deepEqual(await paintedParts(),[...hull,'part-fins','part-nose'].sort());
 assert.equal(await page.locator('#factory-hall .shell').count(),1);
 await page.locator('#factory-hall').screenshot({path:path.join(root,'.local/handoff-hall.png')});

 await page.locator('#factory-hall a[aria-label="Handoff"]').click();
 const handoffMenu=page.locator('#process-menu');
 await handoffMenu.getByRole('button',{name:'View result'}).waitFor();
 await checkProcessLayout(page,'handoff');
 await page.getByRole('button',{name:'Close process menu'}).click();
 // WHEN rework invalidates the candidate THEN old parts cannot survive.
 detail.steps=[step('7','rework','pass','Rebuild.')];
 detail.run={...detail.run,state:'running',stage:'implement',delivery:null,pr_url:null};
 await page.locator('#stations [data-station="implement"][data-state="running"]').waitFor();
 assert.deepEqual(await paintedParts(),[]);
 detail.steps=savedSteps;
 // GIVEN a line without delivery WHEN it finishes THEN no output or push is offered.
 const noDelivery=structuredClone(flow);
 noDelivery.publish.mode='none';
 delete noDelivery.stations.result;
 delete noDelivery.stations.review.next.pass;
 detail.run={...savedRun,state:'completed',configuration:{...savedRun.configuration,flow:noDelivery}};
 await page.locator('#run-notice').filter({hasText:'No delivery'}).waitFor();
 await page.locator('#stations [data-station="result"]').waitFor({state:'detached'});
 assert.ok(await page.locator('#process-publish').isHidden());
 detail.run=savedRun;
 // The same review finding while automatically revising is NOT a request to the human.
 detail.steps=detail.steps.slice(0,2);detail.run={...detail.run,state:'queued',stage:'specify'};
 await page.locator('#run-notice').filter({hasText:'Next step queued'}).waitFor();
 assert.ok((await page.locator('#run-notice').innerText()).includes('automatically'));
 assert.ok(await page.locator('#human-attention').isHidden());
 // GIVEN a running visit WHEN its menu opens THEN only the actions look clickable.
 const reviewSteps=detail.steps;
 detail.run.configuration.flow.stations.specify.skills=['skills.grilling','skills.codex.guide.abc'];
 detail.steps=[{id:'1',stage:'specify',state:'running',created:1}];
 const settings={id:'p',model:'first',effort:'low'};
 detail.steps[0].model_settings=settings;
 detail.run={...detail.run,state:'running',model_revision:0,configuration:{...detail.run.configuration,station_models:{specify:settings}}};
 await page.locator('#run-notice').filter({hasText:'Factory working'}).waitFor();
 assert.ok(await page.locator('#retry-order').isHidden());
 const activeList=page.locator('#stations [data-station="specify"]');
 assert.equal(await page.locator('#factory-hall a[aria-label="Specify feature"] .lamp').evaluate(e=>getComputedStyle(e).fill),await activeList.evaluate(e=>getComputedStyle(e,'::before').backgroundColor));
 await activeList.click();
 const menu=page.locator('#process-menu'), status=menu.getByRole('status');
 assert.equal(await menu.getByRole('heading',{level:2}).innerText(),'Specify feature');
 assert.match(await menu.locator('#process-skills').innerText(),/Grilling, guide · Codex/);
 assert.equal(await status.locator('strong').innerText(),'Visit 1 · Working');
 assert.match(await status.innerText(),/New output appears in the history\./);
 assert.ok(await status.evaluate(el=>{
  const style=getComputedStyle(el);
  return style.borderWidth==='0px' && style.backgroundColor==='rgba(0, 0, 0, 0)' && el.tabIndex<0;
 }));
 for(const name of [/View process/,/Adjust with agent/])assert.ok(await menu.getByRole('button',{name}).isVisible());
 // GIVEN a running visit WHEN editing its next visit THEN the active settings remain visible.
 assert.match(await activeList.innerText(),/first · Thinking low/);
 await menu.getByRole('tab',{name:'Settings'}).click();
 await menu.getByRole('button',{name:'Change',exact:true}).click();
 await menu.getByLabel('Model',{exact:true}).selectOption({label:'second'});
 assert.equal(await menu.getByLabel('Thinking').locator('option').count(),3);
 await menu.getByLabel('Thinking').selectOption('high');
 await menu.getByRole('button',{name:'Save for this run'}).click();
 await menu.getByText('Next visit · second · Thinking high').waitFor();
 assert.deepEqual(savedModel,{run_id:runId,provider_id:'p',model:'second',effort:'high',revision:0});
 assert.equal(await menu.locator('#run-model-current').innerText(),'first · Thinking low');
 await menu.getByRole('button',{name:'Close process menu'}).click();
 detail.steps=reviewSteps;
 detail.run={...detail.run,stage:'rework'};await page.locator('#factory-hall .pallet[data-work=inspect][data-working=true]').waitFor();
 assert.ok(await page.locator('#factory-hall .tool-inspect').isVisible());
 assert.equal(await page.locator('#factory-hall .tool-inspect .lens').evaluate(e=>getComputedStyle(e).animationName),'tool-lens');
 await page.emulateMedia({reducedMotion:'reduce'});assert.equal(await page.locator('#factory-hall .tool-inspect .lens').evaluate(e=>getComputedStyle(e).animationName),'none');await page.emulateMedia({reducedMotion:'no-preference'});
 await require('./tool-access.cjs').decisions(page,detail);
 // GIVEN a rough idea WHEN the owner requests a draft THEN only the pinned question is answered.
 detail.run={...detail.run,state:'needs_input',stage:'specify',human_request:{kind:'questions',station:'specify',step_id:'1',draft_offer:true,questions:[{question:'Does the order fit?',context:'Change the mobile view only.',options:['Draft ticket']}]}};
 await page.locator('#human-attention').filter({hasText:'Does the order fit?'}).waitFor();
 await page.locator('#attention-open').click();
 await page.getByRole('button',{name:'Accept',exact:true}).click();
 await page.locator('#process-chat').waitFor({state:'hidden'});
 assert.deepEqual(draftReply,{action:'request_draft',question_id:'1'});
 // Only an actual persisted question enables human interaction, and it remains amber.
 detail.run={...detail.run,state:'needs_input',stage:'plan_review',human_request:{kind:'questions',station:'plan_review',step_id:'2',questions:[{question:'Which flow?',context:'Please choose the entry point.',options:['Sign-in','Registration']}]}};
 await page.locator('#human-attention').filter({hasText:'Which flow?'}).waitFor();
 assert.ok(await page.locator('#run-notice').isHidden());
 // GIVEN a pending decision WHEN focusing the line THEN the question stays actionable.
 await focusButton.click();
 await page.waitForFunction(()=>document.fullscreenElement!==null);
 assert.ok(await page.locator('#attention-open').isVisible());
 await focusButton.click();
 await page.waitForFunction(()=>document.fullscreenElement===null);
 assert.equal(await hall.getAttribute('data-state'),'waiting');
 await page.waitForFunction(()=>getComputedStyle(document.querySelector('#factory-hall a[aria-label="Plan review"] .lamp')).fill===getComputedStyle(document.querySelector('#stations [data-station="plan_review"]'),'::before').backgroundColor);
 assert.equal(await hall.locator('.lamp').evaluate(e=>getComputedStyle(e).fill),await list.evaluate(e=>getComputedStyle(e,'::before').backgroundColor));
 await hall.click();assert.ok(await page.locator('#process-status').isHidden());
 const humanCard=page.locator('#process-human');assert.ok(await humanCard.isVisible());assert.ok((await humanCard.innerText()).includes('Which flow?'));assert.ok((await humanCard.innerText()).includes('Answer question →'));assert.equal(await page.locator('#process-menu .run-status-copy:visible').count(),1);
 await humanCard.focus();await page.keyboard.press('Enter');assert.ok(await page.locator('#process-menu').isHidden());assert.ok(await page.locator('#chat-answer-form').isVisible());assert.ok(await page.locator('#chat-events').isVisible());
 // WHEN dismissing outside with a draft, THEN cancelling keeps the exact answer.
 await page.locator('#chat-answer').fill('Draft reply');
 const prompt=page.waitForEvent('dialog').then(dialog=>dialog.dismiss());
 await page.mouse.click(1,1);
 await prompt;
 assert.equal(await page.locator('#chat-answer').inputValue(),'Draft reply');
 await page.locator('#chat-answer').fill('');
 assert.ok((await page.locator('#chat-request').innerText()).includes('Please choose the entry point.'));await page.locator('#chat-request').getByRole('button',{name:'Sign-in',exact:true}).click();await page.locator('#process-chat').waitFor({state:'hidden'});
 assert.deepEqual(draftReply,{action:'reply',feedback:'Sign-in',question_id:'2'});
 // Other stations retain their static status while a question is pending elsewhere.
 assert.equal(await page.locator('#factory-hall a[aria-label="Specify feature"] .hands > *').count(),2);
 await page.locator('#factory-hall a[aria-label="Specify feature"]').click();assert.ok(await page.locator('#process-human').isHidden());assert.ok(await page.locator('#process-status').isVisible());await page.getByRole('button',{name:'Close process menu'}).click();
 // Viewing an approval remains read-only; only HUMAN opens decision controls.
 detail.run={...detail.run,state:'awaiting_approval',stage:'approval',approval_digest:'plan-v1',human_request:{kind:'approval',station:'approval',questions:[],summary:'Please review the plan.'}};
 await page.locator('#attention-open').filter({hasText:'Review plan'}).waitFor();
 await page.locator('#factory-hall a[aria-label="Approval"]').click();
 assert.ok(await page.locator('#process-status').isHidden());assert.ok((await humanCard.innerText()).includes('Approval needed'));assert.ok((await humanCard.innerText()).includes('Review plan →'));assert.equal(await page.locator('#process-menu .run-status-copy:visible').count(),1);
 await checkProcessLayout(page,'process-status-action');
 assert.ok(await page.locator('#process-stop').isVisible());
 await page.locator('#process-view').click();assert.ok(await page.locator('#chat-approval').isHidden());
 await page.getByRole('button',{name:'Close chat'}).click();
 await page.locator('#factory-hall a[aria-label="Approval"]').click();await humanCard.focus();await page.keyboard.press('Space');assert.ok(await page.locator('#chat-approve').isVisible());assert.ok(await page.locator('#chat-revise').isVisible());assert.ok(await page.locator('#chat-events').isHidden());
 assert.ok(await page.locator('#chat-request').isHidden());assert.equal((await page.locator('#process-chat').innerText()).split('Please review the plan.').length-1,1);assert.equal(await page.locator('#chat-status .status-next').count(),0);
 await page.locator('#process-chat').screenshot({path:path.join(root,'.local/approval-without-duplicate.png')});
 // A poll replaced the plan under the same station. Only a reopened dialog may approve it.
 detail.run.approval_digest='plan-v2';
 await page.locator('#chat-error').getByText(/plan has changed/).waitFor();
 assert.ok(await page.locator('#chat-approval').isHidden());
 await page.getByRole('button',{name:'Close chat'}).click();
 // Distinct approval context remains available even without the duplicate summary.
 detail.run.human_request={...detail.run.human_request,plan_context:'Design the entry page only.',findings:['Consider keyboard operation.']};
 await page.reload();await page.locator('#attention-open').click();assert.ok(await page.locator('#chat-request').isVisible());assert.ok((await page.locator('#chat-request').innerText()).includes('Design the entry page only.'));assert.ok((await page.locator('#chat-request').textContent()).includes('Consider keyboard operation.'));assert.ok(!(await page.locator('#chat-request').innerText()).includes('Please review the plan.'));await page.getByRole('button',{name:'Close chat'}).click();
 // Polling replaces the action card with a static status once help is no longer needed.
 await page.locator('#factory-hall a[aria-label="Approval"]').click();detail.run={...detail.run,state:'queued',stage:'implement',human_request:null};await page.locator('#process-human').waitFor({state:'hidden'});assert.ok(await page.locator('#process-status').isVisible());await page.getByRole('button',{name:'Close process menu'}).click();
 // GIVEN a redelivery WHEN the native job fails THEN offer the safe action without raw output.
 detail.steps.push({...step('9','implement','failed','SECRET_FIXTURE'),state:'failed'});
 detail.run={...detail.run,state:'stopped',error:'Unexpected Git revision.',failure:{redeliveries:1,next:'Check the run branch.'}};
 const notice=page.locator('#run-notice');
 await notice.filter({hasText:'Check the run branch.'}).waitFor();
 if(!await page.locator('#run-details').evaluate(el=>el.open))await page.locator('#run-summary-title').click();
 assert.match(await notice.innerText(),/Run stopped · Implement/);
 assert.match(await notice.innerText(),/delivered the same job again/);
 assert.match(await notice.innerText(),/Unexpected Git revision/);
 assert.doesNotMatch(await notice.innerText(),/SECRET_FIXTURE|“Try again” starts/);
 await page.locator('#run-notice-open').click();
 await page.locator('#chat-status').filter({hasText:'Check the run branch.'}).waitFor();
 await page.getByRole('button',{name:'Close chat'}).click();
 await page.locator('#run-summary-title').click();
 delete detail.run.failure; detail.steps.pop();
 // Resolved earlier findings must not be presented as the cause of a later manual stop.
 detail.steps.push(step('3','specify','pass','Finding fixed.'),step('4','stop','pass','Stopped by a human.'));
 detail.run={...detail.run,state:'stopped',stage:'implement',error:'Stopped by a human.',human_request:null};
 await page.locator('#run-notice').filter({hasText:'Stopped by a human'}).waitFor();
 assert.ok(!(await page.locator('#run-notice').innerText()).includes('deployment/'));
 if(!await page.locator('#workspace-drawer').evaluate(e=>e.open))await page.locator('#drawer-toggle').click();
 await page.locator('.drawer-new-order').click();
 await page.waitForFunction(()=>document.querySelector('main').dataset.runId==='');
 assert.ok(await page.locator('#run-notice').isHidden());
 assert.ok(await page.locator('#retry-order').isHidden());
 await page.locator('#order-budget summary').click();
 await page.getByLabel('Whole order · all attempts · Tokens',{exact:true}).fill('9000000');
 await page.getByLabel('Whole order · all attempts · Restarts',{exact:true}).fill('1');
 await page.locator('#order-budget').screenshot({path:path.join(root,'.local','order-start-budget.png')});
 await page.getByLabel('Entire run · Tokens',{exact:true}).fill('50000');
 await page.getByLabel('Implement · euros',{exact:true}).fill('2.5');
 assert.deepEqual(await page.evaluate(async()=> (await import('/static/budgets.js')).orderLimits()),
    {'whole-order':{max_tokens:9000000,max_restarts:1},run:{max_tokens:50000},implement:{max_cost:2.5}});
 if(!await page.locator('#workspace-drawer').evaluate(e=>e.open))await page.locator('#drawer-toggle').click();
 await page.locator('[data-order-id="'+runId+'"]').click();
 await page.locator('#run-notice').filter({hasText:'Run stopped'}).waitFor();
 if(await page.locator('#workspace-drawer').evaluate(e=>e.open))await page.locator('#drawer-close').click();
 await page.setViewportSize({width:320,height:700});
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 assert.ok((await page.locator('#factory-hall').boundingBox()).y<350);
 await page.setViewportSize({width:1279,height:955});
 await page.locator('#factory-hall a[aria-label="Plan review"]').click();await page.locator('#process-coach').click();
 await page.locator('#coach-hall .ff-world').waitFor();assert.equal(await page.locator('#coach-hall .hall-station').count(),8);assert.equal(await page.locator('#coach-hall .pallet').count(),0);
 await page.screenshot({path:path.join(root,'.local','process-coach-topdown.png'),fullPage:true});
 await page.locator('#coach-hall [data-station="plan_review"]').click();assert.ok(await page.locator('.coach-hall-properties').evaluate(e=>e.open));assert.ok((await page.locator('.coach-hall-properties').innerText()).includes('Plan review'));
 await page.locator('#coach-progress').waitFor({state:'hidden'});await page.getByRole('button',{name:'Close factory agent'}).click();
 const after=structuredClone(flow);after.stations.plan_review.instructions='Check write paths.';after.project_access={'abcdef123456':{write_paths:['deployment/keycloak-theme/geldspur/**']}};
 const meta={name:'GeldSpur',project_id:connected?'repo-a':null};adviser={id:'preview-fixture',messages:[],preview:{before:flow,after,factory_before:meta,factory_after:meta,stale:false},proposal:{content:'Preview',diff:'Changes',changes:[],write_paths:[],error:''}};
 await page.locator('#factory-hall a[aria-label="Plan review"]').click();await page.locator('#process-coach').click();await page.locator('#coach-hall[data-global-changed=true]').waitFor();
 assert.equal(await page.locator('#coach-hall a[data-changed=true]').count(),1);
 await page.locator('#coach-hall .factory-shell').focus();await page.keyboard.press('Enter');assert.ok((await page.locator('.coach-hall-properties').innerText()).includes('deployment/keycloak-theme/geldspur/**'));
 for(const width of [390,320]){await page.setViewportSize({width,height:955});assert.ok(await page.locator('#factory-coach').evaluate(e=>e.scrollWidth<=e.clientWidth));}
 await page.locator('#coach-progress').waitFor({state:'hidden'});await page.getByRole('button',{name:'Close factory agent'}).click();
 adviser={...adviser,preview:{...adviser.preview,stale:true}};
 await page.locator('#factory-hall a[aria-label="Plan review"]').click();await page.locator('#process-coach').click();await page.locator('#coach-hall[data-global-changed=false]').waitFor();assert.equal(await page.locator('#coach-hall a[data-changed=true]').count(),0);await page.locator('#coach-progress').waitFor({state:'hidden'});await page.getByRole('button',{name:'Close factory agent'}).click();
 await page.setViewportSize({width:1279,height:955});
 await page.locator('#factory-hall .ff-line').focus();await page.keyboard.press('Enter');await page.locator('#factory-runs').waitFor();await page.locator('#runs-edit').click();await page.locator('#designer-title').filter({hasText:'GeldSpur'}).waitFor();
 // GIVEN an AI station WHEN saving a default THEN preserve the revision and target.
 await page.locator('#designer-hall [data-station="implement"]').click();
 await require('./tool-access.cjs').editor(page,()=>savedBudget);
 // GIVEN default isolation WHEN selecting restricted HTTPS THEN the Git proposal targets this station only.
 await page.getByRole('tab',{name:'Sandbox',exact:true}).click();
 const sandbox=page.locator('#property-panel-sandbox');
 assert.equal(await sandbox.getByLabel('Isolation').inputValue(),'inherit');
 assert.ok(await sandbox.getByLabel('Network').isDisabled());
 await sandbox.getByLabel('Isolation').selectOption('on');
 await sandbox.getByLabel('Network').selectOption('restricted');
 await sandbox.getByLabel('Allowed domains').fill('example.com');
 await sandbox.getByRole('button',{name:'Save sandbox'}).click();
 await page.getByRole('button',{name:'Approve and save in Git',exact:true}).click();
 await page.getByText('Sandbox settings saved for new orders.').waitFor();
 assert.equal(savedBudget.stage,'implement');
 assert.deepEqual(savedBudget.sandbox,{enabled:true,network:{mode:'restricted',allow:['example.com']}});
 await page.getByRole('tab',{name:'Budget',exact:true}).click();
 await page.getByLabel('Station budget · euros').fill('4.25');
 await page.getByRole('button',{name:'Save budget'}).click();
 await page.getByRole('button',{name:'Approve and save in Git',exact:true}).click();
 await page.getByText('Budget for new runs saved.').waitFor();
 assert.equal(savedBudget.stage,'implement');
 assert.deepEqual(savedBudget.budget,{max_cost:4.25});
 await page.keyboard.press('Escape');
 // GIVEN a configured project WHEN opening its verification station THEN see the selected action and scope.
 await page.locator('#designer-hall [data-station="verify"]').click();
 await page.getByRole('tab',{name:'Project & YAML'}).click();
 const contract=page.locator('#property-panel-contract');
 await contract.getByText('Local for the result branch').waitFor();
 await contract.getByText('Draft PR → main · automatic').waitFor();
 await contract.getByText(/checks.test · Check patch/).waitFor();
 assert.match(await contract.innerText(),/scripts\/check/);
 await page.keyboard.press('Escape');
 const line = {entry:'intake',spine:['intake','inspect','accept'],stations:{
  intake:{label:'Read order',uses:'feature.prepare',crew:'machine',on:{ready:{to:'inspect'}}},
  inspect:{label:'Check draft',uses:'sprowi.plan-review',crew:'ai',on:{findings:{to:'accept'}}},
  accept:{label:'Approval',uses:'factory.approval',crew:'human',on:{}}
 }};
 const portfolioHall = {name:'Beispielbetrieb',line,runs:[],receipt:null};
 portfolio = {ideas:[],discovery:line,halls:[portfolioHall,{...portfolioHall,name:'Other factory'}]};
 await page.locator('#designer-home').click();
 const plot = page.locator('#home-campus a.campus-plot[data-project="Beispielbetrieb"]');
 await plot.waitFor();
 assert.equal(await plot.getAttribute('data-state'),'pending');
 assert.equal(await plot.getAttribute('aria-label'),'Beispielbetrieb · Connect repository');
 // GIVEN one native factory and two independent portfolio halls, THEN each counts once.
 assert.equal(await page.locator('#home-count').innerText(),'3 factories');
 portfolioHall.receipt={job:'test-job',title:'One order',station:'intake',outcome:'running',findings:[]};
 await page.locator('#home-campus [data-project="Beispielbetrieb"][data-state="running"]').waitFor();
 assert.ok(await plot.locator('.mf-steam').first().isVisible());
 portfolioHall.receipt.active_review=true;
 await page.locator('#home-campus').getByRole('link',{name:'Beispielbetrieb · Check draft',exact:true}).waitFor();
 // GIVEN a running hall, WHEN opening its report, THEN Back, Forward and Escape follow the dialog.
 const boardUrl=page.url(), report=page.locator('#portfolio-report[open]');
 await plot.locator('.mf-roof').first().click();
 await report.waitFor();
 await report.locator('#report-title').filter({hasText:'One order'}).waitFor();
 assert.equal(new URL(page.url()).searchParams.get('lauf'),'test-job');
 // GIVEN a receipt open over the report, WHEN going Back, THEN both dialogs leave the board usable.
 await report.locator('#report-trace').getByRole('button',{name:'Order ↗',exact:true}).click();
 await page.locator('#reader[open] #reader-body').filter({hasText:'Order receipt'}).waitFor();
 await page.goBack();
 await report.waitFor({state:'hidden'});
 await page.locator('#reader').waitFor({state:'hidden'});
 await plot.waitFor();
 assert.equal(page.url(),boardUrl);
 await page.goForward();
 // Wait for the restored report to finish loading before dismissing it.
 // Its asynchronous response may still be updating the board on a slower runner.
 await report.locator('#report-title').filter({hasText:'One order'}).waitFor();
 assert.equal(new URL(page.url()).searchParams.get('lauf'),'test-job');
 await page.keyboard.press('Escape');
 await page.waitForURL(boardUrl);
 await report.waitFor({state:'hidden'});
 await plot.waitFor();
 const runningReceipt=portfolioHall.receipt;
 portfolioHall.receipt=null;
 await page.locator('#home-campus [data-project="Beispielbetrieb"][data-state="pending"]').waitFor();
 await plot.click();
 portfolioHall.receipt=runningReceipt;
 await page.locator('#portfolio-hall [aria-label="Check draft"][data-working="true"]').waitFor();
 portfolioHall.receipt={...portfolioHall.receipt,active_review:false,outcome:'findings',station:'inspect',next:'accept',assessment:{outcome:'findings'}};
 await page.locator('#portfolio-hall [aria-label="Approval"][data-state="waiting"]').waitFor();
 await page.locator('#portfolio-back').click();
 assert.equal(await plot.getAttribute('data-state'),'waiting');
 assert.ok(await plot.locator('.mf-steam').first().isHidden());
 assert.equal(await page.locator('#home-campus [data-project="Other factory"]').getAttribute('data-state'),'pending');
 connected=true;
 portfolioHall.receipt=null;
 detail.run.state='running';
 await page.locator('#home-campus [data-project="Beispielbetrieb"][aria-label="Beispielbetrieb · Working"]').waitFor();
 // WHEN the native project is linked to a hall, THEN its two sources share a single plot.
 assert.equal(await page.locator('#home-count').innerText(),'2 factories');
 assert.equal(await page.locator('#home-campus .campus-plot').count(),2);
 await plot.focus();await page.keyboard.press('Enter');
 await page.locator('#order-title').waitFor();
 await page.locator('main[data-run-id="'+runId+'"]').waitFor();
 assert.equal(new URL(page.url()).searchParams.get('run'),runId);
 assert.ok(await page.locator('#portfolio-line').isHidden());
 assert.deepEqual(errors,[]);assert.deepEqual(writes,[]);
 console.log('Status browser tests passed: direct status action for questions/approval, Enter/Space activation, no duplicate approval summary, distinct context retained, polling restores static status, other stations unchanged; stopped/rework/question semantics, hall/list colors, mobile, run switching; scoped model edit and no unintended writes.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;}).finally(()=>server.close());

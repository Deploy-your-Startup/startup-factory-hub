// Presentation tests: real application and renderer, controlled API states, no live jobs or writes.
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const assert=require('node:assert/strict');
const fs=require('fs');const path=require('path');const http=require('http');
const {execFileSync}=require('child_process');
const root=path.resolve(__dirname,'..');
const flow=JSON.parse(execFileSync(path.join(root,'.venv/bin/python'),['-c','import json,yaml; print(json.dumps(yaml.safe_load(open("factory.yaml"))))'],{cwd:root,encoding:'utf8'}));
const processChange={digest:'fixture-digest',scope:'startup',source:'/fixture/startup',branch:'refs/heads/main',base:'a'.repeat(40),diff:'+ reviewed process change',files:{'factory.yaml':'version: 1'}};
const runId='status-fixture';
let budgetGrant=null, savedBudget=null;
let savedModel=null,draftReply=null;
let adviser=null, portfolio=null, connected=false;
const step=(id,stage,status,summary)=>({id,stage,state:'completed',created:Number(id),result:{status,summary},input_sha:'a'.repeat(40),output_sha:'b'.repeat(40)});
const problem=step('2','plan_review','revise','Das benötigte Theme liegt im gesperrten Verzeichnis deployment/.');
let detail={run:{id:runId,factory_id:'factory-a',order_id:runId,created:1,state:'stopped',stage:'plan_review',task:'Passwortseite gestalten und alle Anforderungen prüfen. '.repeat(12),configuration:{flow,provider:{model:'fixture'}},human_request:null,base_sha:'a'.repeat(40),sha:'b'.repeat(40),messages:[],spec_path:'openspec/test',previous:{summary:'Limit für Planüberarbeitungen erreicht.'}},steps:[step('1','specify','pass','Plan erstellt.'),problem]};
const measured = {calls:1,total:100,api_usd:0.54,api_eur:0.5};
detail.usage={summary:measured,stations:{specify:measured},pricing:{version:'test',fx_date:'test',usd_per_eur:1.08},
 calls:[{...measured,model:'fixture',protocol:'openai',stage:'specify',input:88,output:12,cached:60,cache_write:0,reasoning:2}]};
const server=http.createServer((req,res)=>{
 const file=req.url==='/'?'static/index.html':decodeURIComponent(req.url.split('?')[0]).slice(1);
 const target=path.resolve(root,file);if(!target.startsWith(root+'/static/')){res.writeHead(404);res.end();return;}
 try{res.setHeader('Content-Type',({'.html':'text/html','.js':'text/javascript','.mjs':'text/javascript','.css':'text/css','.svg':'image/svg+xml'})[path.extname(target)]||'application/octet-stream');res.end(fs.readFileSync(target));}catch{res.writeHead(404);res.end();}
});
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
  if(url.pathname==='/api/runs/'+runId+'/decision'&&detail.run.human_request?.draft_offer){
   draftReply=route.request().postDataJSON();return route.fulfill({json:{}});
  }
  if(url.pathname==='/api/runs/'+runId+'/decision'&&detail.run.state==='budget_paused'){
   budgetGrant=route.request().postDataJSON();detail.run.state='running';return route.fulfill({json:{}});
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
   steps:[{id:'prepare',inputs:{brief:'Auftragsbeleg'},output:{},success:true}]
  };
  else if(url.pathname===`/api/runs/${runId}`)data=detail;
  else if(url.pathname.startsWith('/api/factory/coach')&&!url.pathname.endsWith('-models'))data=adviser;
  else if(url.pathname.endsWith('/session'))data={recorded:false,step:detail.steps.find(s=>s.id===url.pathname.split('/')[3]),events:[]};
  return route.fulfill({json:data});
 });
 await page.addInitScript(id=>{sessionStorage.setItem('factory-windmill-token','presentation-test');sessionStorage.setItem('factory-run',id);sessionStorage.setItem('factory-view','order');},runId);
 await page.goto('http://127.0.0.1:'+server.address().port+'/');
 // GIVEN a paused run WHEN raising a ceiling THEN send the current gate and absolute amount.
 detail.run.state='budget_paused';detail.run.gate_job_id='budget-gate';
 detail.usage.limits=[{scope:'run',key:'max_tokens',spent:100,limit:90,reached:true}];
 await page.reload();
 const budgetInput=page.getByLabel('Gesamtlauf · Neues Limit in Tokens');
 await budgetInput.fill('95');
 await page.getByRole('button',{name:'Budget freigeben und fortsetzen'}).click();
 assert.equal(budgetGrant,null);
 await budgetInput.fill('200');
 await page.getByRole('button',{name:'Budget freigeben und fortsetzen'}).click();
 await page.locator('#budget-pause').waitFor({state:'hidden'});
 assert.deepEqual(budgetGrant,{action:'extend_budget',question_id:'budget-gate',budgets:{run:{max_tokens:200}}});
 detail.run.state='stopped';delete detail.usage.limits;
 await page.reload();
 // GIVEN a metered run WHEN opening usage THEN the station explains the inclusive counts.
 await page.getByText(/^100 Tokens · API-Gegenwert 0,50/).click();
 await page.locator('#run-usage details summary').click();
 await page.getByText(/Cache gelesen 60.*davon Reasoning 2/).waitFor();
 await page.locator('#run-usage > summary').click();
 await page.locator('#run-notice').filter({hasText:'Lauf gestoppt'}).waitFor();
 // GIVEN a long order WHEN opened THEN the line is visible without scrolling.
 const taskTitle=page.locator('#order-title');
 const preview=await taskTitle.boundingBox();
 assert.ok(preview.height<=44);
 assert.ok((await page.locator('#factory-hall').boundingBox()).y<=210);
 await page.getByRole('button',{name:'Mehr anzeigen',exact:true}).click();
 assert.ok((await taskTitle.boundingBox()).height>preview.height);
 await page.getByRole('button',{name:'Weniger anzeigen',exact:true}).click();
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
 assert.match(rounds.now,/Vorige Runde/);
 assert.deepEqual(rounds.next,['passed','running','previous','previous','previous','passed']);
 assert.equal(await page.locator('#startup-interface, #observability').count(),0);
 assert.ok((await page.locator('#run-notice').innerText()).includes('keine Chatantwort'));
 assert.ok((await page.locator('#run-notice').innerText()).includes('Limit für Planüberarbeitungen'));
 assert.ok((await page.locator('#run-notice').innerText()).includes('deployment/'));
 assert.ok(await page.locator('#human-attention').isHidden());
 assert.ok(await page.locator('#retry-order').isVisible());
 assert.ok((await page.locator('#retry-hint').innerText()).includes('Neuer Start ab Planung'));
 const hall=page.locator('#factory-hall a[aria-label="Planreview"]'),list=page.locator('#stations [data-station="plan_review"]');
 assert.equal(await hall.getAttribute('data-state'),'stopped');
 assert.match(await page.locator('#run-notice').innerText(),/Lauf gestoppt · Planreview/);
 assert.equal(await page.locator('#factory-hall [data-site]').count(),8);
 assert.deepEqual(await page.locator('.floor .crew-key li').allTextContents(),['Mensch','KI','Mensch + KI','Maschine']);
 assert.ok(await hall.evaluate(el=>['--x','--y'].every(k=>el.style.getPropertyValue(k)===document.querySelector('#factory-hall [data-pallet]').style.getPropertyValue(k))));
 assert.equal(await list.getAttribute('data-state'),'stopped');
 assert.equal(await hall.locator('.lamp').evaluate(e=>getComputedStyle(e).fill),await list.evaluate(e=>getComputedStyle(e,'::before').backgroundColor));
 assert.equal(await hall.locator('.lamp').evaluate(e=>getComputedStyle(e).animationName),'none');
 await hall.click();
 assert.ok((await page.locator('#process-status').innerText()).includes('Hier gestoppt'));
 assert.ok((await page.locator('#process-status').innerText()).includes('Limit für Planüberarbeitungen'));
 assert.ok(await page.locator('#process-human').isHidden());
 // GIVEN a legacy run WHEN editing the factory default THEN the historical visit stays unchanged.
 const legacyMenu=page.locator('#process-menu');
 await legacyMenu.getByRole('button',{name:'Vorgabe ändern'}).click();
 const legacyThinking=legacyMenu.getByLabel('Thinking');
 await legacyThinking.waitFor();
 assert.equal(await legacyThinking.inputValue(),'medium');
 await legacyThinking.selectOption('low');
 await legacyMenu.getByRole('button',{name:'Als Vorgabe speichern'}).click();
 await page.getByRole('button',{name:'Genehmigen und in Git speichern',exact:true}).click();
 await legacyThinking.waitFor({state:'hidden'});
 assert.deepEqual(savedModel,{provider_id:null,model:null,effort:'low',revision:'before',process_scope:'startup',process_digest:'fixture-digest'});
 assert.match(await legacyMenu.locator('#run-model-current').innerText(),/fixture · Thinking Modellstandard/);
 await page.locator('#process-view').click();
 assert.ok((await page.locator('#chat-status').innerText()).includes('deployment/'));
 assert.ok(!(await page.locator('#chat-status').innerText()).includes('Lauf gestoppt'));
 assert.ok(await page.locator('#chat-answer-form').isHidden());assert.ok(await page.locator('#chat-events').isVisible());
 for(const width of [390,320]){
  await page.setViewportSize({width,height:900});
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Page fits '+width);
  assert.ok(await page.locator('#process-chat').evaluate(e=>e.scrollWidth<=e.clientWidth),'Chat fits '+width);
 }
 await page.getByRole('button',{name:'Chat schließen'}).click();
 await page.setViewportSize({width:1440,height:1100});
 await page.locator('#factory-hall a[aria-label="Freigabe"]').click();
 assert.ok((await page.locator('#process-status').innerText()).includes('Noch nicht besucht'));
 assert.ok(!(await page.locator('#process-status').innerText()).includes('deployment/'));
 await page.getByRole('button',{name:'Prozessmenü schließen'}).click();
 assert.equal(await page.locator('#factory-hall a[aria-label="Feature spezifizieren"] .hands > *').count(),2);
 await page.locator('#factory-hall a[aria-label="Feature spezifizieren"]').click();
 assert.ok((await page.locator('#process-status').innerText()).includes('Abgeschlossen'));
 assert.ok((await page.locator('#process-status').innerText()).includes('Plan erstellt.'));
 await page.getByRole('button',{name:'Prozessmenü schließen'}).click();
 // GIVEN a line without delivery WHEN it finishes THEN no output or push is offered.
 const savedRun=detail.run;
 const noDelivery=structuredClone(flow);
 noDelivery.publish.mode='none';
 delete noDelivery.stations.result;
 delete noDelivery.stations.review.next.pass;
 detail.run={...savedRun,state:'completed',configuration:{...savedRun.configuration,flow:noDelivery}};
 await page.locator('#run-notice').filter({hasText:'keine Auslieferung'}).waitFor();
 await page.locator('#stations [data-station="result"]').waitFor({state:'detached'});
 assert.ok(await page.locator('#process-publish').isHidden());
 detail.run=savedRun;
 // The same review finding while automatically revising is NOT a request to the human.
 detail.steps=detail.steps.slice(0,2);detail.run={...detail.run,state:'queued',stage:'specify'};
 await page.locator('#run-notice').filter({hasText:'Nächster Schritt in Warteschlange'}).waitFor();
 assert.ok((await page.locator('#run-notice').innerText()).includes('automatisch weiter'));
 assert.ok(await page.locator('#human-attention').isHidden());
 // GIVEN a running visit WHEN its menu opens THEN only the actions look clickable.
 const reviewSteps=detail.steps;
 detail.run.configuration.flow.stations.specify.skills=['skills.grilling','skills.codex.guide.abc'];
 detail.steps=[{id:'1',stage:'specify',state:'running',created:1}];
 const settings={id:'p',model:'first',effort:'low'};
 detail.steps[0].model_settings=settings;
 detail.run={...detail.run,state:'running',model_revision:0,configuration:{...detail.run.configuration,station_models:{specify:settings}}};
 await page.locator('#run-notice').filter({hasText:'Fabrik arbeitet'}).waitFor();
 assert.ok(await page.locator('#retry-order').isHidden());
 const activeList=page.locator('#stations [data-station="specify"]');
 assert.equal(await page.locator('#factory-hall a[aria-label="Feature spezifizieren"] .lamp').evaluate(e=>getComputedStyle(e).fill),await activeList.evaluate(e=>getComputedStyle(e,'::before').backgroundColor));
 await activeList.click();
 const menu=page.locator('#process-menu'), status=menu.getByRole('status');
 assert.equal(await menu.getByRole('heading').innerText(),'Feature spezifizieren');
 assert.match(await menu.locator('#process-skills').innerText(),/Grilling, guide · Codex/);
 assert.equal(await status.locator('strong').innerText(),'Besuch 1 · Arbeitet');
 assert.match(await status.innerText(),/Neue Ausgaben erscheinen im Verlauf\./);
 assert.ok(await status.evaluate(el=>{
  const style=getComputedStyle(el);
  return style.borderWidth==='0px' && style.backgroundColor==='rgba(0, 0, 0, 0)' && el.tabIndex<0;
 }));
 for(const name of [/Prozess anschauen/,/Mit Agent nachsteuern/])assert.ok(await menu.getByRole('button',{name}).isVisible());
 // GIVEN a running visit WHEN editing its next visit THEN the active settings remain visible.
 assert.match(await activeList.innerText(),/first · Thinking low/);
 await menu.getByRole('button',{name:'Ändern',exact:true}).click();
 await menu.getByLabel('Modell',{exact:true}).selectOption({label:'second'});
 assert.equal(await menu.getByLabel('Thinking').locator('option').count(),3);
 await menu.getByLabel('Thinking').selectOption('high');
 await menu.getByRole('button',{name:'Für diesen Lauf speichern'}).click();
 await menu.getByText('Nächster Besuch · second · Thinking high').waitFor();
 assert.deepEqual(savedModel,{run_id:runId,provider_id:'p',model:'second',effort:'high',revision:0});
 assert.equal(await menu.locator('#run-model-current').innerText(),'first · Thinking low');
 await menu.getByRole('button',{name:'Prozessmenü schließen'}).click();
 detail.steps=reviewSteps;
 detail.run={...detail.run,stage:'rework'};await page.locator('#factory-hall .pallet[data-work=inspect][data-working=true]').waitFor();
 assert.ok(await page.locator('#factory-hall .tool-inspect').isVisible());
 assert.equal(await page.locator('#factory-hall .tool-inspect .lens').evaluate(e=>getComputedStyle(e).animationName),'tool-lens');
 await page.emulateMedia({reducedMotion:'reduce'});assert.equal(await page.locator('#factory-hall .tool-inspect .lens').evaluate(e=>getComputedStyle(e).animationName),'none');await page.emulateMedia({reducedMotion:'no-preference'});
 // GIVEN a rough idea WHEN the owner requests a draft THEN only the pinned question is answered.
 detail.run={...detail.run,state:'needs_input',stage:'specify',human_request:{kind:'questions',station:'specify',step_id:'1',draft_offer:true,questions:[{question:'Passt der Auftrag?',context:'Nur die mobile Ansicht ändern.',options:['Ticket entwerfen']}]}};
 await page.locator('#human-attention').filter({hasText:'Passt der Auftrag?'}).waitFor();
 await page.locator('#attention-open').click();
 await page.getByRole('button',{name:'Ticket entwerfen',exact:true}).click();
 await page.locator('#process-chat').waitFor({state:'hidden'});
 assert.deepEqual(draftReply,{action:'reply',feedback:'Ticket entwerfen',question_id:'1'});
 // Only an actual persisted question enables human interaction, and it remains amber.
 detail.run={...detail.run,state:'needs_input',stage:'plan_review',human_request:{kind:'questions',station:'plan_review',step_id:'2',questions:[{question:'Welcher Ablauf?',context:'Bitte den Einstieg wählen.',options:['Anmeldung','Registrierung']}]}};
 await page.locator('#human-attention').filter({hasText:'Welcher Ablauf?'}).waitFor();
 assert.ok(await page.locator('#run-notice').isHidden());
 // GIVEN a pending decision WHEN focusing the line THEN the question stays actionable.
 await focusButton.click();
 await page.waitForFunction(()=>document.fullscreenElement!==null);
 assert.ok(await page.locator('#attention-open').isVisible());
 await focusButton.click();
 await page.waitForFunction(()=>document.fullscreenElement===null);
 assert.equal(await hall.getAttribute('data-state'),'waiting');
 await page.waitForFunction(()=>getComputedStyle(document.querySelector('#factory-hall a[aria-label="Planreview"] .lamp')).fill===getComputedStyle(document.querySelector('#stations [data-station="plan_review"]'),'::before').backgroundColor);
 assert.equal(await hall.locator('.lamp').evaluate(e=>getComputedStyle(e).fill),await list.evaluate(e=>getComputedStyle(e,'::before').backgroundColor));
 await hall.click();assert.ok(await page.locator('#process-status').isHidden());
 const humanCard=page.locator('#process-human');assert.ok(await humanCard.isVisible());assert.ok((await humanCard.innerText()).includes('Welcher Ablauf?'));assert.ok((await humanCard.innerText()).includes('Frage beantworten →'));assert.equal(await page.locator('#process-menu .run-status-copy:visible').count(),1);
 await humanCard.focus();await page.keyboard.press('Enter');assert.ok(await page.locator('#process-menu').isHidden());assert.ok(await page.locator('#chat-answer-form').isVisible());assert.ok(await page.locator('#chat-events').isVisible());
 assert.ok((await page.locator('#chat-request').innerText()).includes('Bitte den Einstieg wählen.'));await page.locator('#chat-request').getByRole('button',{name:'Anmeldung',exact:true}).click();assert.equal(await page.locator('#chat-answer').inputValue(),'Anmeldung');
 await page.getByRole('button',{name:'Chat schließen'}).click();
 // Other stations retain their static status while a question is pending elsewhere.
 assert.equal(await page.locator('#factory-hall a[aria-label="Feature spezifizieren"] .hands > *').count(),2);
 await page.locator('#factory-hall a[aria-label="Feature spezifizieren"]').click();assert.ok(await page.locator('#process-human').isHidden());assert.ok(await page.locator('#process-status').isVisible());await page.getByRole('button',{name:'Prozessmenü schließen'}).click();
 // Viewing an approval remains read-only; only HUMAN opens decision controls.
 detail.run={...detail.run,state:'awaiting_approval',stage:'approval',approval_digest:'plan-v1',human_request:{kind:'approval',station:'approval',questions:[],summary:'Bitte den Plan prüfen.'}};
 await page.locator('#attention-open').filter({hasText:'Plan prüfen'}).waitFor();
 await page.locator('#factory-hall a[aria-label="Freigabe"]').click();
 assert.ok(await page.locator('#process-status').isHidden());assert.ok((await humanCard.innerText()).includes('Freigabe nötig'));assert.ok((await humanCard.innerText()).includes('Plan prüfen →'));assert.equal(await page.locator('#process-menu .run-status-copy:visible').count(),1);
 for(const width of [1440,390,320]){await page.setViewportSize({width,height:1100});assert.ok(await page.locator('#process-menu').evaluate(e=>e.scrollWidth<=e.clientWidth),'Status card fits '+width);await page.locator('#process-menu').screenshot({path:path.join(root,'.local/process-status-action-'+width+'.png')});}await page.setViewportSize({width:1440,height:1100});
 assert.ok(await page.locator('#process-stop').isVisible());
 await page.locator('#process-view').click();assert.ok(await page.locator('#chat-approval').isHidden());
 await page.getByRole('button',{name:'Chat schließen'}).click();
 await page.locator('#factory-hall a[aria-label="Freigabe"]').click();await humanCard.focus();await page.keyboard.press('Space');assert.ok(await page.locator('#chat-approve').isVisible());assert.ok(await page.locator('#chat-revise').isVisible());assert.ok(await page.locator('#chat-events').isHidden());
 assert.ok(await page.locator('#chat-request').isHidden());assert.equal((await page.locator('#process-chat').innerText()).split('Bitte den Plan prüfen.').length-1,1);assert.equal(await page.locator('#chat-status .status-next').count(),0);
 await page.locator('#process-chat').screenshot({path:path.join(root,'.local/approval-without-duplicate.png')});
 // A poll replaced the plan under the same station. Only a reopened dialog may approve it.
 detail.run.approval_digest='plan-v2';
 await page.locator('#chat-error').getByText(/Plan wurde geändert/).waitFor();
 assert.ok(await page.locator('#chat-approval').isHidden());
 await page.getByRole('button',{name:'Chat schließen'}).click();
 // Distinct approval context remains available even without the duplicate summary.
 detail.run.human_request={...detail.run.human_request,plan_context:'Nur den Einstieg gestalten.',findings:['Tastaturbedienung berücksichtigen.']};
 await page.reload();await page.locator('#attention-open').click();assert.ok(await page.locator('#chat-request').isVisible());assert.ok((await page.locator('#chat-request').innerText()).includes('Nur den Einstieg gestalten.'));assert.ok((await page.locator('#chat-request').textContent()).includes('Tastaturbedienung berücksichtigen.'));assert.ok(!(await page.locator('#chat-request').innerText()).includes('Bitte den Plan prüfen.'));await page.getByRole('button',{name:'Chat schließen'}).click();
 // Polling replaces the action card with a static status once help is no longer needed.
 await page.locator('#factory-hall a[aria-label="Freigabe"]').click();detail.run={...detail.run,state:'queued',stage:'implement',human_request:null};await page.locator('#process-human').waitFor({state:'hidden'});assert.ok(await page.locator('#process-status').isVisible());await page.getByRole('button',{name:'Prozessmenü schließen'}).click();
 // GIVEN a redelivery WHEN the native job fails THEN offer the safe action without raw output.
 detail.steps.push({...step('9','implement','failed','SECRET_FIXTURE'),state:'failed'});
 detail.run={...detail.run,state:'stopped',error:'Abweichender Git-Stand.',failure:{redeliveries:1,next:'Prüfe den Laufbranch.'}};
 const notice=page.locator('#run-notice');
 await notice.filter({hasText:'Prüfe den Laufbranch.'}).waitFor();
 if(!await page.locator('#run-details').evaluate(el=>el.open))await page.locator('#run-summary-title').click();
 assert.match(await notice.innerText(),/Lauf gestoppt · Umsetzen/);
 assert.match(await notice.innerText(),/erneut zugestellt/);
 assert.match(await notice.innerText(),/Abweichender Git-Stand/);
 assert.doesNotMatch(await notice.innerText(),/SECRET_FIXTURE|ab der Planung/);
 await page.locator('#run-notice-open').click();
 await page.locator('#chat-status').filter({hasText:'Prüfe den Laufbranch.'}).waitFor();
 await page.getByRole('button',{name:'Chat schließen'}).click();
 await page.locator('#run-summary-title').click();
 delete detail.run.failure; detail.steps.pop();
 // Resolved earlier findings must not be presented as the cause of a later manual stop.
 detail.steps.push(step('3','specify','pass','Befund behoben.'),step('4','stop','pass','Vom Menschen gestoppt.'));
 detail.run={...detail.run,state:'stopped',stage:'implement',error:'Vom Menschen gestoppt.',human_request:null};
 await page.locator('#run-notice').filter({hasText:'Vom Menschen gestoppt'}).waitFor();
 assert.ok(!(await page.locator('#run-notice').innerText()).includes('deployment/'));
 if(!await page.locator('#workspace-drawer').evaluate(e=>e.open))await page.locator('#drawer-toggle').click();
 await page.locator('.drawer-new-order').click();
 await page.waitForFunction(()=>document.querySelector('main').dataset.runId==='');
 assert.ok(await page.locator('#run-notice').isHidden());
 assert.ok(await page.locator('#retry-order').isHidden());
 await page.locator('#order-budget summary').click();
 await page.getByLabel('Gesamtlauf · Tokens',{exact:true}).fill('50000');
 await page.getByLabel('Umsetzen · Euro',{exact:true}).fill('2.5');
 assert.deepEqual(await page.evaluate(async()=> (await import('/static/budgets.js')).orderLimits()),
    {run:{max_tokens:50000},implement:{max_cost:2.5}});
 if(!await page.locator('#workspace-drawer').evaluate(e=>e.open))await page.locator('#drawer-toggle').click();
 await page.locator('[data-order-id="'+runId+'"]').click();
 await page.locator('#run-notice').filter({hasText:'Lauf gestoppt'}).waitFor();
 if(await page.locator('#workspace-drawer').evaluate(e=>e.open))await page.locator('#drawer-close').click();
 await page.setViewportSize({width:320,height:700});
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 assert.ok((await page.locator('#factory-hall').boundingBox()).y<350);
 await page.setViewportSize({width:1279,height:955});
 await page.locator('#factory-hall a[aria-label="Planreview"]').click();await page.locator('#process-coach').click();
 await page.locator('#coach-hall .topdown-hall').waitFor();assert.equal(await page.locator('#coach-hall .hall-station').count(),8);assert.equal(await page.locator('#coach-hall .pallet').count(),0);
 await page.screenshot({path:path.join(root,'.local','process-coach-topdown.png'),fullPage:true});
 await page.locator('#coach-hall a[href="#configure-plan_review"]').click();assert.ok(await page.locator('.coach-hall-properties').evaluate(e=>e.open));assert.ok((await page.locator('.coach-hall-properties').innerText()).includes('Planreview'));
 await page.locator('#coach-progress').waitFor({state:'hidden'});await page.getByRole('button',{name:'Fabrik-Agent schließen'}).click();
 const after=structuredClone(flow);after.stations.plan_review.instructions='Schreibpfade prüfen.';after.project_access={'abcdef123456':{write_paths:['deployment/keycloak-theme/geldspur/**']}};
 const meta={name:'GeldSpur',project_id:connected?'repo-a':null};adviser={id:'preview-fixture',messages:[],preview:{before:flow,after,factory_before:meta,factory_after:meta,stale:false},proposal:{content:'Preview',diff:'Changes',changes:[],write_paths:[],error:''}};
 await page.locator('#factory-hall a[aria-label="Planreview"]').click();await page.locator('#process-coach').click();await page.locator('#coach-hall[data-global-changed=true]').waitFor();
 assert.equal(await page.locator('#coach-hall a[data-changed=true]').count(),1);
 await page.locator('#coach-hall .factory-shell').focus();await page.keyboard.press('Enter');assert.ok((await page.locator('.coach-hall-properties').innerText()).includes('deployment/keycloak-theme/geldspur/**'));
 for(const width of [390,320]){await page.setViewportSize({width,height:955});assert.ok(await page.locator('#factory-coach').evaluate(e=>e.scrollWidth<=e.clientWidth));}
 await page.locator('#coach-progress').waitFor({state:'hidden'});await page.getByRole('button',{name:'Fabrik-Agent schließen'}).click();
 adviser={...adviser,preview:{...adviser.preview,stale:true}};
 await page.locator('#factory-hall a[aria-label="Planreview"]').click();await page.locator('#process-coach').click();await page.locator('#coach-hall[data-global-changed=false]').waitFor();assert.equal(await page.locator('#coach-hall a[data-changed=true]').count(),0);await page.locator('#coach-progress').waitFor({state:'hidden'});await page.getByRole('button',{name:'Fabrik-Agent schließen'}).click();
 await page.setViewportSize({width:1279,height:955});
 await page.getByRole('button',{name:'Fabrik-Konfiguration öffnen',exact:true}).focus();await page.keyboard.press('Enter');try{await page.locator('#factory-designer').waitFor({state:'visible',timeout:10000});}catch(error){console.error(await page.evaluate(()=>({view:sessionStorage.getItem('factory-view'),toast:document.getElementById('toast').textContent,focus:document.activeElement?.getAttribute('aria-label')})));throw error;}await page.locator('#designer-title').filter({hasText:'GeldSpur'}).waitFor();
 // GIVEN an AI station WHEN saving a default THEN preserve the revision and target.
 await page.locator('#designer-hall a[href="#configure-implement"]').click();
 await page.getByRole('tab',{name:'Budget',exact:true}).click();
 await page.getByLabel('Stationsbudget · Euro').fill('4.25');
 await page.getByRole('button',{name:'Budget speichern'}).click();
 await page.getByRole('button',{name:'Genehmigen und in Git speichern',exact:true}).click();
 await page.getByText('Budget für neue Läufe gespeichert.').waitFor();
 assert.equal(savedBudget.stage,'implement');
 assert.deepEqual(savedBudget.budget,{max_cost:4.25});
 await page.keyboard.press('Escape');
 // GIVEN a configured project WHEN opening its verification station THEN see the selected action and scope.
 await page.locator('#designer-hall a[href="#configure-verify"]').click();
 await page.getByRole('tab',{name:'Projekt & YAML'}).click();
 const contract=page.locator('#property-panel-contract');
 await contract.getByText('Lokal für den Ergebnisbranch').waitFor();
 await contract.getByText('Draft-PR → main · automatisch').waitFor();
 await contract.getByText(/checks.test · Patch/).waitFor();
 assert.match(await contract.innerText(),/scripts\/check/);
 await page.keyboard.press('Escape');
 const line = {entry:'intake',spine:['intake','inspect','accept'],stations:{
  intake:{label:'Auftrag lesen',uses:'feature.prepare',crew:'machine',on:{ready:{to:'inspect'}}},
  inspect:{label:'Entwurf prüfen',uses:'sprowi.plan-review',crew:'ai',on:{findings:{to:'accept'}}},
  accept:{label:'Freigabe',uses:'factory.approval',crew:'human',on:{}}
 }};
 const portfolioHall = {name:'Beispielbetrieb',line,runs:[],receipt:null};
 portfolio = {ideas:[],discovery:line,halls:[portfolioHall,{...portfolioHall,name:'Andere Fabrik'}]};
 await page.locator('#designer-home').click();
 const plot = page.locator('#home-campus a.campus-plot[data-project="Beispielbetrieb"]');
 await plot.waitFor();
 assert.equal(await plot.getAttribute('data-state'),'pending');
 assert.equal(await plot.getAttribute('aria-label'),'Beispielbetrieb · Repository verbinden');
 // GIVEN one native factory and two independent portfolio halls, THEN each counts once.
 assert.equal(await page.locator('#home-count').innerText(),'3 Fabriken');
 portfolioHall.receipt={job:'test-job',title:'Ein Auftrag',station:'intake',outcome:'running',findings:[]};
 await page.locator('#home-campus [data-project="Beispielbetrieb"][data-state="running"]').waitFor();
 assert.ok(await plot.locator('.mf-steam').first().isVisible());
 portfolioHall.receipt.active_review=true;
 await page.locator('#home-campus').getByRole('link',{name:'Beispielbetrieb · Entwurf prüfen',exact:true}).waitFor();
 // GIVEN a running hall, WHEN opening its report, THEN Back, Forward and Escape follow the dialog.
 const boardUrl=page.url(), report=page.locator('#portfolio-report[open]');
 await plot.locator('.mf-roof').first().click();
 await report.waitFor();
 await report.locator('#report-title').filter({hasText:'Ein Auftrag'}).waitFor();
 assert.equal(new URL(page.url()).searchParams.get('lauf'),'test-job');
 // GIVEN a receipt open over the report, WHEN going Back, THEN both dialogs leave the board usable.
 await report.locator('#report-trace').getByRole('button',{name:'Auftrag ↗',exact:true}).click();
 await page.locator('#reader[open] #reader-body').filter({hasText:'Auftragsbeleg'}).waitFor();
 await page.goBack();
 await report.waitFor({state:'hidden'});
 await page.locator('#reader').waitFor({state:'hidden'});
 await plot.waitFor();
 assert.equal(page.url(),boardUrl);
 await page.goForward();
 await report.waitFor();
 assert.equal(new URL(page.url()).searchParams.get('lauf'),'test-job');
 await page.keyboard.press('Escape');
 await page.waitForURL(boardUrl);
 const runningReceipt=portfolioHall.receipt;
 portfolioHall.receipt=null;
 await page.locator('#home-campus [data-project="Beispielbetrieb"][data-state="pending"]').waitFor();
 await plot.click();
 portfolioHall.receipt=runningReceipt;
 await page.locator('#portfolio-hall [aria-label="Entwurf prüfen"][data-working="true"]').waitFor();
 portfolioHall.receipt={...portfolioHall.receipt,active_review:false,outcome:'findings',station:'inspect',next:'accept',assessment:{outcome:'findings'}};
 await page.locator('#portfolio-hall [aria-label="Freigabe"][data-state="waiting"]').waitFor();
 await page.locator('#portfolio-back').click();
 assert.equal(await plot.getAttribute('data-state'),'waiting');
 assert.ok(await plot.locator('.mf-steam').first().isHidden());
 assert.equal(await page.locator('#home-campus [data-project="Andere Fabrik"]').getAttribute('data-state'),'pending');
 connected=true;
 portfolioHall.receipt=null;
 detail.run.state='running';
 await page.locator('#home-campus [data-project="Beispielbetrieb"][aria-label="Beispielbetrieb · Arbeitet"]').waitFor();
 // WHEN the native project is linked to a hall, THEN its two sources share a single plot.
 assert.equal(await page.locator('#home-count').innerText(),'2 Fabriken');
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

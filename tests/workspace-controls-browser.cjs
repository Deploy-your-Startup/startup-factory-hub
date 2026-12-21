// Real UI and Windmill adapter; only external job results use synthetic data.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {execFileSync}=require('node:child_process');
const {chromium}=require('playwright');
const fixture=require('./native/fixture.cjs');
const root=path.resolve(__dirname,'..');
const flow=JSON.parse(execFileSync(path.join(root,'.venv/bin/python'),['-c','import json; from windmill_factory import core, line; print(json.dumps(line.configure(core.FLOW, {}, core.FLOW)))'],{cwd:root}));
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined});
 try{
  const page=await browser.newPage({viewport:{width:1614,height:1315},reducedMotion:'reduce'});
  page.setDefaultTimeout(10000);
  const errors=[],writes=[];page.on('pageerror',e=>errors.push(e.message));
  const factories=['alpha','beta'].map(id=>({id,name:id.toUpperCase(),project_id:id,effective:flow,configuration:flow,process_setup:{missing_files:id==='beta'?['factory.yaml','factory-interface.yaml']:[]}}));
  const runs=[1,2,3].map(n=>({id:'run'+n,order_id:n<3?'order':'active',factory_id:'alpha',task:n<3?'Improve account settings':'Active order',created:n,state:n<3?'stopped':'running',stage:flow.start,configuration:{flow}}));
  const state={factories,factory:flow,stations:flow.stations,runs,chats:[],projects:factories.map(f=>({id:f.id,name:f.name,source:'https://example.invalid/'+f.id,ref:'main'})),provider:{model:'standard'},model_providers:[{id:'demo',name:'Demo'}],windmill:{configured:true},project_registry:{connected:false}};
  let empty=true;
  let release,started,deleteFailure=true,coach;
  const requestStarted=new Promise(resolve=>started=resolve);
  const proposal={id:'proposal',content:'version: 1',interface_yaml:'version: 1',initialization:true,write_paths:[],
   diff:Array.from({length:35},(_,i)=>'+ check_'+i+': '+('Run project tests before delivery. '.repeat(3))).join('\n'),
   changes:[{title:'Project checks',before:'No process file.',after:'Use the project test command and preserve owner approval.'}]};
  await page.route('http://workspace.test/**',route=>{
   const url=new URL(route.request().url()),file=url.pathname==='/'?'static/index.html':url.pathname.slice(1);
   return file.startsWith('static/')?route.fulfill({path:path.join(root,file)}):route.abort();
  });
  await fixture.install(page,async route=>{
   const request=route.request(),url=new URL(request.url()),send=json=>route.fulfill({json});
   if(request.method()==='POST')writes.push(url.pathname);
   if(url.pathname==='/api/state')return send(empty?{...state,provider:null,model_providers:[],factories:[],projects:[],runs:[],factory:{stations:{}},stations:{}}:state);
   if(url.pathname==='/api/health')return send({windmill:'connected'});
   if(url.pathname==='/api/factory/config')return send({revision:'fixture',effective:flow,line:flow.line});
   if(['/api/factory/coach-models','/api/model-providers/demo/models'].includes(url.pathname))return send({provider_id:'demo',provider_name:'Demo',models:['standard']});
   if(url.pathname==='/api/factory/coach'&&request.method()==='POST'){
    assert.equal(request.postDataJSON().initialize,true);assert.equal(request.postDataJSON().factory_id,'beta');
    const pending=new Promise(resolve=>release=resolve);started();await pending;
    coach={id:'session',initialization:true,proposal,messages:[{role:'assistant',content:('Repository analyzed. Review the project checks and approval requirements.\n\n').repeat(12)}]};
    return send(coach);
   }
   if(url.pathname==='/api/factory/coach/session/apply'){
    assert.equal(request.postDataJSON().proposal_id,'proposal');factories[1].process_setup.missing_files=[];
    coach={...coach,applied_revision:'saved',process_commit:'b'.repeat(40)};return send(coach);
   }
   if(url.pathname==='/api/factories/alpha/orders/order/delete'){
    assert.equal(request.postDataJSON().task,'Improve account settings');
    if(deleteFailure)return route.fulfill({status:409,json:{detail:'Another order uses this result.'}});
    state.runs=state.runs.filter(r=>r.order_id!=='order');return send({deleted:'order',run_ids:['run1','run2']});
   }
   assert.equal(request.method(),'GET','Unexpected write: '+url.pathname);return send(null);
  });
  await page.addInitScript(()=>sessionStorage.setItem('factory-windmill-token','fixture'));
  // The initial workspace has no project YAML and therefore no start station.
  for(const viewport of [{width:390,height:844},{width:1614,height:1315}]){
   await page.setViewportSize(viewport);
   await page.goto('http://workspace.test/');
   await page.locator('#home-count').filter({hasText:'0 factories'}).waitFor();
   await page.locator('#home-new-factory').waitFor();
   assert.equal(await page.locator('#stations button').count(),0);
  }
  empty=false;
  await page.goto('http://workspace.test/?fabrik=beta&view=runs');
  const notice=page.locator('#factory-runs [data-process-setup]');await notice.waitFor();
  assert.match(await notice.textContent(),/factory.yaml, factory-interface.yaml/);
  assert.equal(await notice.locator('[data-setup-initialize]').count(),0);
  await notice.getByRole('button',{name:'Open configuration'}).click();
  const setup=page.locator('[data-setup-owner="beta"]');
  await setup.getByRole('button',{name:'Initialize'}).click();await requestStarted;
  assert.ok(await setup.locator('button').isDisabled());
  await page.locator('#factory-designer').waitFor();
  release();await page.locator('#coach-proposal').waitFor({state:'attached'});
  await page.waitForFunction(()=>!document.getElementById('coach-proposal').hidden);
  const input=page.locator('#coach-input');await input.fill('Keep this draft');
  const changes=page.getByRole('tab',{name:/Changes/});await changes.click();
  assert.equal(await page.locator('#coach-preview').evaluate(el=>el.parentElement.id),'designer-changes');
  assert.equal(await page.locator('#factory-coach #coach-preview').count(),0);
  assert.ok(await page.locator('#coach-changes').isVisible());
  for(const viewport of [{width:1614,height:1315},{width:390,height:844}]){
   await page.setViewportSize(viewport);
   await changes.click();await page.locator('#coach-change-title').scrollIntoViewIfNeeded();
   assert.ok(await page.locator('#coach-preview').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   fs.mkdirSync(path.join(root,'.local/workspace-controls'),{recursive:true});
   await page.screenshot({path:path.join(root,'.local/workspace-controls','changes-'+viewport.width+'.png')});
   await page.getByRole('tab',{name:'Factory',exact:true}).click();
   assert.ok(await page.locator('#designer-hall .ff-world').isVisible());
   await page.locator('#designer-factory-tab').scrollIntoViewIfNeeded();
   await page.screenshot({path:path.join(root,'.local/workspace-controls','factory-'+viewport.width+'.png')});
   assert.equal(await input.inputValue(),'Keep this draft');
   await page.getByRole('tab',{name:'Factory',exact:true}).press('ArrowRight');
   assert.equal(await changes.getAttribute('aria-selected'),'true');
  }
  assert.deepEqual(writes,['/api/factory/coach'],'Switching tabs cannot apply a change');
  await page.locator('#coach-apply').click();await page.locator('#coach-saved').waitFor();
  assert.match(await changes.textContent(),/Saved/);
  await page.setViewportSize({width:1614,height:1315});
  await page.goto('http://workspace.test/?fabrik=beta&view=order');
  await page.locator('#factory-hall .ff-world').waitFor();
  assert.ok(await page.locator('#composer [data-process-setup]').isHidden());
  await page.locator('#factory-hall [data-line="feature"][role="button"]:not([data-station])').first().click();
  await page.locator('#factory-runs').waitFor();
  assert.ok(await page.locator('#floor-scene .ff-world').isVisible());
  await page.goto('http://workspace.test/?fabrik=alpha&view=design');
  await page.locator('#designer-hall .ff-world').waitFor();
  await page.getByRole('tab',{name:/Changes/}).click();
  await page.locator('#coach-empty-changes').waitFor();
  assert.ok(await page.locator('#coach-proposal').isHidden(),'Another factory cannot inherit the prior proposal');
  await page.locator('#drawer-toggle').click();
  const remove=page.locator('[data-delete-order-id="order"]');await remove.click();
  await page.locator('#delete-order-cancel').click();
  assert.equal(writes.length,2,'Cancel must not delete');
  assert.ok(await page.locator('[data-delete-order-id="active"]').isDisabled());
  await remove.click();await page.locator('#delete-order-confirm').click();
  await page.locator('#delete-order-error').getByText('Another order uses this result.').waitFor();
  assert.ok(await remove.isVisible());deleteFailure=false;
  await page.locator('#delete-order-confirm').click();
  await page.locator('#delete-order-dialog').waitFor({state:'hidden'});
  await remove.waitFor({state:'detached'});
  assert.equal(await page.locator('[data-order-id="active"]').count(),1);
  assert.deepEqual(errors,[]);
  console.log('PASS workspace: setup visibility and configuration initialization, shared floors, review tabs/drafts/approval/mobile, order deletion/cancel/failure/retry/active protection');
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});

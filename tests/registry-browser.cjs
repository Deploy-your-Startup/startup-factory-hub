// Real UI and native API adapter; controlled catalog responses, no external repository writes.
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');const path=require('node:path');const http=require('node:http');
const {execFileSync}=require('node:child_process');
const root=path.resolve(__dirname,'..');
const flow=JSON.parse(execFileSync(path.join(root,'.venv/bin/python'),['-c','import json,yaml; print(json.dumps(yaml.safe_load(open("windmill_factory/legacy-v1.yaml"))))'],{cwd:root,encoding:'utf8'}));
const catalog='https://example.invalid/startups.git';
const state={factories:[],projects:[],runs:[],chats:[],factory:flow,stations:flow.stations,provider:null,model_providers:[],windmill:{configured:true},project_registry:{connected:false}};
const imported=(id,name,source)=>({id,name,project_id:null,configuration:flow,registry:{name,source,ref:'HEAD',active:true,imported:true,catalog}});
const writes=[];let failSync=false;
const server=http.createServer((req,res)=>{
 const file=req.url==='/'?'static/index.html':decodeURIComponent(req.url.split('?')[0]).slice(1);
 const target=path.resolve(root,file);if(!target.startsWith(root+'/static/')){res.writeHead(404);res.end();return;}
 try{res.setHeader('Content-Type',({'.html':'text/html','.js':'text/javascript','.mjs':'text/javascript','.css':'text/css','.svg':'image/svg+xml'})[path.extname(target)]||'application/octet-stream');res.end(fs.readFileSync(target));}catch{res.writeHead(404);res.end();}
});
(async()=>{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||undefined,args:['--no-sandbox']});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1000},reducedMotion:'reduce'});
  const errors=[];page.on('pageerror',error=>errors.push(String(error)));
  let preview;
  await require('./native/fixture.cjs').install(page,async route=>{
   const request=route.request(),url=new URL(request.url());
   if(request.method()==='GET'){
    let data={};
    if(url.pathname==='/api/state')data=state;
    else if(url.pathname==='/api/health')data={windmill:'connected'};
    else if(url.pathname==='/api/factory/coach'){await preview;data=null;}
    return route.fulfill({json:data});
   }
   const body=request.postDataJSON();writes.push({path:url.pathname,body});
   if(url.pathname==='/api/project-registry'){
    assert.deepEqual(body,{source:catalog,ref:'main',git_token:writes.filter(w=>w.path==='/api/project-registry').length===1?'catalog-token':'',clear_git_token:false});
    if(!state.factories.length)state.factories=[imported('panda','panda-puff','https://example.invalid/panda-puff.git'),imported('geld','GeldSpur','https://example.invalid/geldspur.git')];
    state.project_registry={connected:true,source:catalog,ref:'main',project_count:2,has_git_token:true,synced_at:Date.now()/1000,last_attempt:Date.now()/1000,error:null};
    return route.fulfill({json:state.project_registry});
   }
   if(url.pathname==='/api/projects'){
    assert.equal(body.factory_id,'panda');assert.equal(body.source,'https://example.invalid/panda-puff.git');assert.equal(body.git_token,'project-token');
    for (const dir of ['frontend/**','shared/**','assets/**'])assert.ok(body.allowed_paths.includes(dir));
    assert.ok(!('checks' in body));assert.ok(!('clear_git_token' in body));
    const project={...body,id:'panda-project',sha:'a'.repeat(40)};delete project.git_token;
    state.projects=[project];state.factories[0].project_id=project.id;
    return route.fulfill({json:{...project,factory_id:'panda'}});
   }
   if(url.pathname==='/api/project-registry/sync'){
    assert.equal(typeof body.force,'boolean');
    state.project_registry.last_attempt=Date.now()/1000;
    if(failSync){state.project_registry.error='Git access failed.';return route.fulfill({json:state.project_registry});}
    state.project_registry.error=null;state.project_registry.synced_at=Date.now()/1000;
    if(!state.factories.some(f=>f.id==='third'))state.factories.push(imported('third','New startup','https://example.invalid/new.git'));
    state.project_registry.project_count=3;
    return route.fulfill({json:state.project_registry});
   }
   throw new Error('Unexpected write: '+url.pathname);
  });
  await page.addInitScript(()=>sessionStorage.setItem('factory-windmill-token','registry-ui-fixture'));
  await page.goto('http://127.0.0.1:'+server.address().port+'/');
  await page.locator('#home-count').filter({hasText:'0 factories'}).waitFor();
  await page.locator('#home-registry-settings').click();
  await page.locator('#registry-configure').click();
  const form=page.locator('#project-form');
  assert.ok(await page.locator('#repo-name-field').isHidden());
  assert.equal(await form.locator('details:visible').count(),0);
  await form.locator('[name=source]').fill(catalog);await form.locator('[name=ref]').fill('main');await form.locator('[name=git_token]').fill('catalog-token');
  await page.locator('#repo-submit').click();await page.locator('#repo-dialog').waitFor({state:'hidden'});
  await page.locator('#registry-status').filter({hasText:'2 projects'}).waitFor();
  await page.locator('#registry-configure').click();
  assert.equal(await form.locator('[name=git_token]').inputValue(),'');
  assert.ok((await form.locator('[name=git_token]').getAttribute('placeholder')).includes('keep'));
  assert.ok(await page.locator('#registry-clear-token-field').isVisible());
  await page.locator('#repo-submit').click();await page.locator('#repo-dialog').waitFor({state:'hidden'});
  await page.locator('#configuration-back').click();
  assert.equal(await page.locator('#home-campus [data-factory-id]').count(),2);
  // GIVEN a slow designer preview, WHEN going Back before it loads, THEN return to the board.
  const panda=page.locator('#home-campus a.campus-plot[data-factory-id=panda]');
  const designer=page.locator('#designer-title').filter({hasText:'panda-puff'});
  const boardUrl=page.url();
  let release;
  preview=new Promise(resolve=>{release=resolve;});
  await panda.click();
  await designer.waitFor();
  await page.locator('#designer-chat-host #coach-preview[aria-busy="true"]').waitFor({state:'attached'});
  assert.equal(new URL(page.url()).searchParams.get('fabrik'),'panda');
  assert.equal(new URL(page.url()).searchParams.get('view'),'design');
  await page.goBack();
  release();
  await panda.waitFor();
  assert.equal(page.url(),boardUrl);
  await page.goForward();
  await designer.waitFor();
  await page.locator('#designer-chat-host #coach-preview[aria-busy="false"]').waitFor({state:'attached'});
  await page.locator('#repo-chip').click();
  assert.ok(await page.locator('#repo-name-field').isVisible());assert.equal(await form.locator('details:visible').count(),2);
  assert.equal(await form.locator('[name=source]').inputValue(),'https://example.invalid/panda-puff.git');
  assert.equal(await form.locator('[name=name]').inputValue(),'panda-puff');
  await form.locator('[name=git_token]').fill('project-token');
  await form.locator('details').first().locator('summary').click();await form.getByText(/Define the commands in factory-interface.yaml/).waitFor();
  await page.locator('#repo-submit').click();await page.locator('#project-result').filter({hasText:'Connected'}).waitFor();
  assert.equal(await form.locator('[name=git_token]').inputValue(),'');
  await page.getByRole('button',{name:'Close repository',exact:true}).click();
  await page.locator('#designer-home').click();
  // GIVEN two connected projects, WHEN switching designers over a slow connection,
  // THEN an order can only be composed for the newly selected factory.
  state.factories[1].project_id='geld-project';
  state.projects.push({id:'geld-project',name:'GeldSpur',source:'https://example.invalid/geldspur.git',ref:'main'});
  // Receive the other tab's project connection before reusing the board.
  await page.reload();
  await panda.waitFor();
  await page.setViewportSize({width:390,height:844});
  for(const factory of state.factories){
   await page.locator('#drawer-toggle').click();
   preview=new Promise(resolve=>{release=resolve;});
   await page.getByRole('button',{name:factory.name+' · Edit factory',exact:true}).click();
   await page.locator('#designer-title').filter({hasText:factory.name}).waitFor();
   assert.ok(await page.locator('#factory-entry').isHidden());
   assert.ok(await page.locator('#designer-new-order').isDisabled());
   const task=page.locator('#task');
   assert.ok(await task.isHidden());
   release();
   await page.locator('#designer-new-order').click();
   await task.waitFor();
   assert.equal(new URL(page.url()).searchParams.get('fabrik'),factory.id);
   assert.equal(new URL(page.url()).searchParams.get('view'),'order');
   assert.equal(await page.locator('main').getAttribute('data-factory-id'),factory.id);
   assert.ok((await page.locator('#composer-project').innerText()).startsWith('Order for '+factory.name+' · '+factory.name));
   assert.equal(await task.inputValue(),'');
   await task.fill('Draft for '+factory.name);
   await page.locator('.wordmark').click();
  }
  await page.setViewportSize({width:1440,height:1000});
  await page.locator('#home-registry-settings').click();
  failSync=true;await page.locator('#registry-refresh').click();await page.locator('#registry-error').filter({hasText:'Git access'}).waitFor();
  await page.locator('#configuration-back').click();assert.equal(await page.locator('#home-campus [data-factory-id]').count(),2);
  assert.ok((await page.locator('#home-registry-status').innerText()).includes('is kept'));
  failSync=false;
  await page.evaluate(()=>{const now=Date.now;Date.now=()=>now()+61000;});
  await page.locator('#home-count').filter({hasText:'3 factories'}).waitFor({timeout:15000});
  assert.ok(writes.some(w=>w.path==='/api/project-registry/sync'&&w.body.force===false));
  assert.equal(await page.locator('#home-campus [data-factory-id]').count(),3);
  state.factories.find(f=>f.id==='third').registry.active=false;
  await page.locator('#home-count').filter({hasText:'2 factories'}).waitFor({timeout:10000});
  // GIVEN an open order, WHEN polling removes its factory, THEN return to the board
  // instead of offering an order for a different project at the old address.
  await panda.click();
  await page.locator('#designer-new-order').click();
  await page.locator('#task').waitFor();
  assert.equal(new URL(page.url()).searchParams.get('fabrik'),'panda');
  assert.equal(new URL(page.url()).searchParams.get('view'),'order');
  state.factories=state.factories.filter(factory=>factory.id!=='panda');
  await page.waitForURL(boardUrl,{timeout:10000});
  await page.locator('#home-campus [data-factory-id=geld]').waitFor();
  assert.ok(await page.locator('#task').isHidden());
  assert.equal(await panda.count(),0);
  await page.setViewportSize({width:390,height:844});
  await page.locator('#home-registry-settings').click();await page.locator('#registry-configure').click();
  assert.ok(await page.locator('#repo-submit').isVisible());
  assert.deepEqual(errors,[]);
  console.log('PASS registry UI: credentials, designer history, project-specific orders, failure retention, automatic refresh, removed projects and mobile settings');
 }finally{await browser.close();await new Promise(resolve=>server.close(resolve));}
})().catch(error=>{console.error(error);server.close();process.exitCode=1;});

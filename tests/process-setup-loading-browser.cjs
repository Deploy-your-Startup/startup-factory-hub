// Real Designer and Windmill adapter; hold the external agent response to inspect its loading state.
const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
const {execFileSync}=require('node:child_process');
const {chromium}=require('playwright');
const fixture=require('./native/fixture.cjs');
const root=path.resolve(__dirname,'..');
const raw=JSON.parse(execFileSync(path.join(root,'.venv/bin/python'),['-c',
 'import json; from windmill_factory import core, line; print(json.dumps(line.configure(core.FLOW, {}, core.FLOW)))'],{cwd:root}));
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined});
 try{
  for(const mobile of [false,true]){
   const page=await browser.newPage({viewport:{width:mobile?390:1440,height:1000},reducedMotion:mobile?'reduce':'no-preference'});
   page.setDefaultTimeout(10000);
   const errors=[];page.on('pageerror',error=>errors.push(error.message));
   const factory={id:'studio',name:'Studio',project_id:'app',configuration:raw,effective:raw,
    process_setup:{missing_files:['factory.yaml','factory-interface.yaml']}};
   const state={factories:[factory],factory:raw,stations:raw.stations,runs:[],chats:[],
    projects:[{id:'app',name:'Example',source:'https://example.invalid/app.git',ref:'main'}],
    provider:{model:'standard'},model_providers:[{id:'demo',name:'Demo'}],windmill:{configured:true},project_registry:{connected:false}};
   let requests=0,release,started,states=0;
   const nextRequest=()=>new Promise(resolve=>{started=resolve;});
   await page.route('http://setup.test/**',route=>{
    const pathname=new URL(route.request().url()).pathname;
    const file=pathname==='/'?'static/index.html':pathname.slice(1);
    return file.startsWith('static/')?route.fulfill({path:path.join(root,file)}):route.abort();
   });
   await fixture.install(page,async route=>{
    const request=route.request(),url=new URL(request.url()),send=json=>route.fulfill({json});
    if(url.pathname==='/api/state'){states++;return send(state);}
    if(url.pathname==='/api/health')return send({windmill:'connected'});
    if(url.pathname==='/api/factory/config')return send({revision:'revision',effective:raw,line:raw.line});
    if(['/api/factory/coach-models','/api/model-providers/demo/models'].includes(url.pathname))return send({provider_id:'demo',provider_name:'Demo',models:['standard']});
    if(url.pathname==='/api/factory/coach'&&request.method()==='POST'){
     requests++;assert.equal(request.postDataJSON().initialize,true);
     const response=new Promise(resolve=>{release=resolve;});started();
     const fail=await response;
     return fail?route.fulfill({status:500,json:{detail:'Analysis unavailable'}}):send({id:'setup-session',initialization:true,proposal:null,messages:[{role:'assistant',content:'Project analyzed. The files are ready for your review.'}]});
    }
    assert.equal(request.method(),'GET','No unrelated writes');return send(null);
   });
   await page.addInitScript(()=>sessionStorage.setItem('factory-windmill-token','fixture'));
   await page.goto('http://setup.test/?fabrik=studio&view=design');
   await page.locator('#coach-input:enabled').waitFor();
   const notice=page.locator('#factory-designer [data-process-setup]');
   const button=notice.locator('[data-setup-initialize]');
   const progress=notice.locator('[data-setup-progress]');
   assert.ok(await progress.isHidden());
   // GIVEN a missing contract WHEN initialization starts THEN both entry buttons stay locked until the agent finishes.
   const first=nextRequest();await button.click();await first;
   await notice.getByText('Sprowi is analyzing your startup …').waitFor();
   await page.waitForFunction(()=>document.querySelector('#coach-input').disabled);
   assert.equal(await notice.getAttribute('aria-busy'),'true');
   assert.ok(await button.isDisabled());
   assert.ok(await page.locator('#composer [data-setup-initialize]').isDisabled());
   assert.notEqual(await button.evaluate(el=>getComputedStyle(el).backgroundColor),'rgb(255, 206, 116)');
   await button.evaluate(el=>el.click());
   assert.equal(requests,1,'A second click cannot start another agent request');
   if(!mobile){
    const before=states;
    await page.waitForResponse(response=>response.url().includes('/jobs/run/p/f/factory/state'),{timeout:15000});
    assert.ok(states>before,'The real polling refresh ran during analysis');
    assert.ok(await button.isDisabled(),'Polling must not unlock initialization');
    assert.ok(await progress.isVisible());
   }
   const walker=notice.locator('.process-setup-walker');
   if(mobile){
    assert.equal(await walker.evaluate(el=>el.getAnimations().length),0);
    assert.equal(await notice.locator('.sg-thigh').first().evaluate(el=>el.getAnimations().length),0);
   }else{
    const positions=await walker.evaluate(async el=>{
     const animation=el.getAnimations()[0];
     if(!animation)throw new Error('Walking animation missing');
     animation.pause();animation.currentTime=1000;await new Promise(requestAnimationFrame);const left=el.getBoundingClientRect().left;
     animation.currentTime=4000;await new Promise(requestAnimationFrame);return [left,el.getBoundingClientRect().left];
    });
    assert.ok(positions[1]>positions[0]+50,'Sprowi walks from left to right');
   }
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Fits the viewport');
   fs.mkdirSync(path.join(root,'.local/initialization-loading'),{recursive:true});
   await notice.screenshot({path:path.join(root,'.local/initialization-loading',mobile?'mobile.png':'desktop.png')});
   // GIVEN an agent failure THEN the animation stops and initialization can be retried.
   release(true);
   await page.locator('#coach-error').getByText('Analysis unavailable',{exact:true}).waitFor();
   await page.waitForFunction(()=>!document.querySelector('#factory-designer [data-setup-initialize]').disabled);
   assert.ok(await progress.isHidden());assert.equal(await notice.getAttribute('aria-busy'),'false');
   const retry=nextRequest();await button.click();await retry;await progress.waitFor();
   await page.waitForFunction(()=>document.querySelector('#coach-input').disabled);
   assert.equal(requests,2);
   release(false);
   await page.getByText('Project analyzed. The files are ready for your review.').waitFor();
   await page.waitForFunction(()=>!document.querySelector('#factory-designer [data-setup-initialize]').disabled);
   assert.ok(await progress.isHidden());assert.equal(await button.textContent(),'Initialize');
   assert.deepEqual(errors,[]);
   await page.close();
  }
  console.log('PASS initialization loading: locked buttons, single request, rightward Sprowi, failure/retry, completion, mobile and reduced motion');
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});

// Real connection dialog and native API adapter; synthetic account states only.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');const path=require('node:path');const http=require('node:http');
const {execFileSync}=require('node:child_process');
const root=path.resolve(__dirname,'..');
const flow=JSON.parse(execFileSync(path.join(root,'.venv/bin/python'),['-c','import json,yaml; print(json.dumps(yaml.safe_load(open("windmill_factory/legacy-v1.yaml"))))'],{cwd:root,encoding:'utf8'}));
const state={factories:[],projects:[],runs:[],chats:[],factory:flow,stations:flow.stations,provider:null,model_providers:[],windmill:{configured:true},project_registry:{connected:false}};
const {generateKeyPairSync,privateDecrypt}=require('node:crypto');
const {privateKey,publicKey}=generateKeyPairSync('rsa',{modulusLength:2048});
const command='docker exec -it -e CLAUDE_CONFIG_DIR=/factory-data/claude 0123456789ab claude auth login';
const types={'.html':'text/html','.js':'text/javascript','.mjs':'text/javascript','.css':'text/css','.svg':'image/svg+xml'};
const server=http.createServer((req,res)=>{
 const target=path.resolve(root,req.url==='/'?'static/index.html':decodeURIComponent(req.url.split('?')[0]).slice(1));
 if(!target.startsWith(root+'/static/')||!fs.existsSync(target)){res.writeHead(404);res.end();return;}
 res.setHeader('Content-Type',types[path.extname(target)]||'application/octet-stream');res.end(fs.readFileSync(target));
});
(async()=>{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined,args:['--no-sandbox']});
 try{
  for(const viewport of [{width:1280,height:900},{width:390,height:844}]){
   let signedIn=false;const writes=[],errors=[];state.provider=null;state.model_providers=[];
   const page=await browser.newPage({viewport,reducedMotion:'reduce'});page.on('pageerror',e=>errors.push(String(e)));
   await require('./native/fixture.cjs').install(page,async route=>{
    const request=route.request(),url=new URL(request.url()).pathname;
    if(url==='/api/state')return route.fulfill({json:state});
    if(url==='/api/health')return route.fulfill({json:{windmill:'connected'}});
    if(url==='/api/provider/browser-login' && request.postDataJSON().terminal_input){
     const body=request.postDataJSON().terminal_input;
     assert.deepEqual(Object.keys(body),['attempt_id','ciphertext']);
     assert.equal(privateDecrypt({key:privateKey,oaepHash:'sha256'},Buffer.from(body.ciphertext,'base64')).toString(),'sample#state');
     signedIn=true;
     return route.fulfill({json:{status:'verifying'}});
    }
    if(url==='/api/provider/browser-login'){
     assert.equal(request.postDataJSON().provider,'claude');
     return route.fulfill({json:{id:'attempt',status:'starting'}});
    }
    if(url==='/api/provider/browser-login/attempt')return route.fulfill({json:signedIn?{status:'authorized'}:{
     status:'waiting',authorization_url:'https://claude.com/cai/oauth/authorize?state=fixture',
     public_key:publicKey.export({format:'der',type:'spki'}).toString('base64')}});
    if(url==='/api/provider/browser-login/attempt/cancel')return route.fulfill({json:{status:'cancelled'}});
    if(url==='/api/provider/discover')return route.fulfill({json:{connections:[signedIn
     ?{id:'claude-code',name:'Claude Code',detail:'Signed in · Claude Max',available:true,model:''}
     :{id:'claude-code',name:'Claude Code',detail:'Use your Claude subscription. Sign in through Claude Code.',command,available:false,model:''}]}});
    if(url==='/api/provider/existing-models')return route.fulfill({json:{models:['claude-opus-5-5','claude-sonnet-5-5'],model:''}});
    if(url==='/api/provider/use-existing'){
     const body=request.postDataJSON();writes.push(body);
     state.provider={id:'claude',name:'Claude Code',protocol:'claude',base_url:'https://claude.ai',model:body.model,verified:true};
     state.model_providers=[state.provider];return route.fulfill({json:state.provider});
    }
    if(request.method()==='GET')return route.fulfill({json:{}});
    throw new Error('Unexpected write: '+url);
   });
   await page.addInitScript(()=>{
    sessionStorage.setItem('factory-windmill-token','claude-ui-fixture');
    Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>{window.copied=text;}}});
   });
   await page.goto('http://127.0.0.1:'+server.address().port+'/');
   await page.locator('#home-registry-settings').click();
   await page.locator('#configuration-add-provider').click();
   // GIVEN Claude Code without a sign-in, THEN the dialog offers the exact terminal command and no model.
   const card=page.locator('.detected-card').filter({hasText:'Claude Code'});
   await card.getByRole('button',{name:'Continue with Claude'}).click();
   await card.getByRole('link',{name:/Open Anthropic/}).waitFor();
   await card.getByRole('button',{name:/Cancel Claude/}).click();
   await card.locator('summary').click();
   await card.getByText(command,{exact:true}).waitFor();
   assert.equal(await card.locator('select').count(),0);
   await card.getByRole('button',{name:'Copy command'}).click();
   await card.getByText('Copied to clipboard').waitFor();
   assert.equal(await page.evaluate(()=>window.copied),command);
   const box=await card.boundingBox();assert.ok(box.x>=0&&box.x+box.width<=viewport.width);
   assert.ok(await card.locator('.detected-command').evaluate(e=>e.scrollWidth<=e.clientWidth));

   // WHEN the owner completes the browser sign-in, THEN a model can be connected.
   await card.locator('summary').click();
   await card.getByRole('button',{name:'Continue with Claude'}).click();
   await card.getByLabel('One-time code from Anthropic').waitFor();
   if(process.env.SHOT_DIR)await page.screenshot({path:path.join(process.env.SHOT_DIR,'claude-'+viewport.width+'.png')});
   await card.getByLabel('One-time code from Anthropic').fill('sample#state');
   await card.getByRole('button',{name:'Finish sign-in'}).click();
   await card.getByText('Signed in · Claude Max').waitFor();
   await card.getByRole('button',{name:'Sign in again with Claude'}).waitFor();
   await card.getByLabel('Model for Claude Code').selectOption('claude-sonnet-5-5');
   await card.getByRole('button',{name:'Use model →'}).click();
   await card.getByText('Connected model: claude-sonnet-5-5').waitFor();
   assert.deepEqual(writes,[{connection_id:'claude-code',model:'claude-sonnet-5-5',add_only:true}]);
   await page.getByRole('button',{name:'Close model provider',exact:true}).click();
   // WHEN editing the saved access, THEN neither the API key form nor the ChatGPT sign-in applies.
   await page.reload();await page.locator('#home-registry-settings').click();
   await page.getByRole('button',{name:'Edit access'}).click();await card.waitFor();
   assert.ok(await page.locator('#provider-form').isHidden());assert.ok(await page.locator('#browser-login').isHidden());
   assert.deepEqual(errors,[]);await page.close();
   // GIVEN a managed server WHEN opening the model dialog THEN discovery stays disabled.
   const pilot=await browser.newPage({viewport,reducedMotion:'reduce'});
   const calls=[];
   state.provider=null;state.model_providers=[];
   await require('./native/fixture.cjs').install(pilot,async route=>{
    const url=new URL(route.request().url()).pathname;
    calls.push(url);
    return route.fulfill({json:url==='/api/state'?state:{windmill:'connected'}});
   });
   await pilot.route('**/factory-config.json',route=>route.fulfill({json:{
    workspace:'fixture',actions:require('../windmill/actions.json'),managed:true,deviceLogin:true
   }}));
   let phase='idle';
   await pilot.route('**/private/device/*',route=>{
    const action=new URL(route.request().url()).pathname.split('/').pop();
    if(action==='start')phase='waiting';
    if(action==='disconnect')phase='idle';
    return route.fulfill({json:phase==='waiting'?{status:phase,code:'FAKE-1234'}:{status:phase}});
   });
   await pilot.addInitScript(()=>sessionStorage.setItem('factory-windmill-token','pilot-ui-fixture'));
   await pilot.goto('http://127.0.0.1:'+server.address().port+'/');
   await pilot.locator('#home-registry-settings').click();
   await pilot.locator('#configuration-add-provider').click();
   const check=pilot.locator('#private-login');
   await check.getByRole('button',{name:'Continue with ChatGPT'}).click();
   await check.getByText('FAKE-1234').waitFor();
   assert.equal(await check.locator('a').getAttribute('href'),'https://auth.openai.com/codex/device');
   assert.ok(await check.evaluate(el=>el.scrollWidth<=el.clientWidth));
   phase='verified';
   await check.getByRole('button',{name:'Disconnect'}).click();
   await check.getByText('Disconnected.').waitFor();
   assert.equal(await check.locator('strong').textContent(),'');
   assert.ok(!calls.includes('/api/provider/discover'));
   assert.ok(await pilot.locator('#provider-dialog').isHidden());
   await pilot.close();

  }
  console.log('PASS Claude Code sign-in command, model choice and saved access on desktop and mobile');
 }finally{await browser.close();server.close();}
})().catch(e=>{console.error(e);process.exit(1);});

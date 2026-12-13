const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');const path=require('node:path');const {spawn}=require('node:child_process');
const root=path.resolve(__dirname,'../..');
(async()=>{
 const live=process.env.FACTORY_LIVE_URL;
 const base=live||'http://127.0.0.1:8879';
 const server=live?null:spawn('node',['scripts/serve-ui.mjs'],{cwd:root,env:{...process.env,PORT:'8879',WM_WORKSPACE:'factory-native-test'},stdio:'ignore'});
 const token=fs.readFileSync(path.join(root,live?'.local/native-ui-token':'.local/native-test/native-ui-token'),'utf8').trim();
 const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||undefined,args:['--no-sandbox']});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1100}}),errors=[],requests=[];
  page.on('pageerror',e=>{errors.push(String(e));console.error('Browser error:',String(e));});
  page.on('request',r=>{if(r.url().includes('/api/'))requests.push(new URL(r.url()).pathname);});
  // GIVEN a large response WHEN Windmill omits the inline payload THEN load the same job once.
  await page.route('**/jobs_u/get/*',async route=>{
   const response=await route.fetch(),job=await response.json();
   if(job.success)job.result='WINDMILL_TOO_BIG';
   await route.fulfill({response,json:job});
  });
  await page.goto(base+'/#token='+encodeURIComponent(token));
  await page.locator('#auth-wall').waitFor({state:'hidden'});
  await page.waitForFunction(()=>document.getElementById('health')?.textContent.includes('Windmill verbunden'),{},{timeout:15000});
  assert.ok(requests.some(p=>p.includes('/jobs/run/p/f/factory/state')));
  assert.ok(requests.some(p=>p.includes('/jobs_u/completed/get_result/')));
  assert.ok(requests.every(p=>p.startsWith('/api/w/')),'Only native Windmill API calls');
  assert.equal(await page.locator('input[name=image]').count(),0);
  const jobs=await page.evaluate(async token=>{
   const settings=await(await fetch('/factory-config.json')).json();
   const response=await fetch('/api/w/'+settings.workspace+'/variables/list',{headers:{Authorization:'Bearer '+token}});
   return response.status;
  },token);
  assert.equal(jobs,401,'UI token must not grant direct secret management');
  await page.screenshot({path:path.join(root,live?'.local/native-live-home.png':'.local/native-test/browser.png'),fullPage:true});
  assert.deepEqual(errors,[]);
  console.log('PASS real browser → scoped Windmill token → native state/health jobs');
 }catch(error){const page=browser.contexts()[0]?.pages()[0];if(page)console.error(await page.evaluate(()=>({health:document.getElementById('health')?.textContent,toast:document.getElementById('toast')?.textContent,auth:document.getElementById('auth-wall')?.hidden})));throw error;}finally{await browser.close();if(server)server.kill();}
})().catch(error=>{console.error(error);process.exit(1);});

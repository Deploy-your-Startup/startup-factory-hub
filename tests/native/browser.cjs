const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');const path=require('node:path');const {spawn}=require('node:child_process');
const root=path.resolve(__dirname,'../..');
(async()=>{
 const live=process.env.FACTORY_LIVE_URL;
 const base=live||'http://127.0.0.1:8879';
 const server=live?null:spawn('node',['scripts/serve-ui.mjs'],{cwd:root,env:{...process.env,PORT:'8879',WM_WORKSPACE:'factory-native-test'},stdio:'ignore'});
 const token=fs.readFileSync(process.env.FACTORY_TEST_TOKEN_FILE||path.join(root,live?'.local/native-ui-token':'.local/native-test/native-ui-token'),'utf8').trim();
 const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||undefined,args:['--no-sandbox']});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1100}}),errors=[],requests=[];
  page.on('pageerror',e=>{errors.push(String(e));console.error('Browser error:',String(e));});
  page.on('request',r=>{if(r.url().includes('/api/'))requests.push(new URL(r.url()).pathname);});
  const unchanged=[];
  // GIVEN a large response WHEN Windmill omits the inline payload THEN load the same job once.
  await page.route('**/jobs_u/get/*',async route=>{
   const response=await route.fetch(),job=await response.json();
   if(job.result?.state_unchanged)unchanged.push(job.result);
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
  if (!live) {
   // GIVEN an unchanged workspace WHEN polling twice THEN the second saved job
   // contains only a revision and UI edits cannot corrupt the cached snapshot.
   const compact=await page.evaluate(async token=>{
    const {nativeApi}=await import('/static/windmill-api.js?isolated-poll');
    const first=await nativeApi('/state',undefined,token);
    const count=first.factories.length;
    first.factories.push({id:'local-only'});
    const second=await nativeApi('/state',undefined,token);
    return {count,after:second.factories.length};
   },token);
   assert.equal(compact.count,compact.after);
   assert.ok(unchanged.some(result=>JSON.stringify(result).length<150),'expected a compact Windmill result');
   // GIVEN a new draft WHEN archived, restored and deleted THEN it stays absent after reload.
   const name='Lifecycle-'+Date.now();
   const click=async selector=>page.locator(selector).click();
   await click('#drawer-toggle');
   await click('#new-factory');
   await page.getByLabel('Name der Fabrik',{exact:true}).fill(name);
   await click('#factory-settings-save');
   await page.locator('#designer-title').filter({hasText:name}).waitFor();
   await page.locator('#coach-input:enabled').waitFor();
   await click('#designer-rules');
   await page.locator('#factory-actions').getByText('Archivieren',{exact:true}).click();
   await click('#factory-change-confirm');
   await page.getByText('Fabrik archiviert.',{exact:true}).waitFor();
   await click('#home-registry-settings');
   await page.getByText('Fabriken verwalten und Archiv öffnen').click();
   const row=page.locator('#factory-management > div').filter({hasText:name});
   await row.getByRole('button',{name:'Wiederherstellen'}).click();
   await click('#factory-change-confirm');
   await row.getByRole('button',{name:'Endgültig löschen'}).click();
   await page.locator('#factory-change-name').fill('wrong');
   assert.ok(await page.locator('#factory-change-confirm').isDisabled());
   await click('#factory-change-cancel');
   await row.getByRole('button',{name:'Endgültig löschen'}).click();
   await page.locator('#factory-change-name').fill(name);
   await click('#factory-change-confirm');
   await page.getByText('Fabrik gelöscht.',{exact:true}).waitFor();
   await page.reload();
   await page.locator('#health').filter({hasText:'Windmill verbunden'}).waitFor({state:'attached'});
   assert.equal(await row.count(),0);
  }
  assert.deepEqual(errors,[]);
  console.log('PASS real browser → scoped Windmill token → native state/health jobs');
 }catch(error){const page=browser.contexts()[0]?.pages()[0];if(page)console.error(await page.evaluate(()=>({health:document.getElementById('health')?.textContent,toast:document.getElementById('toast')?.textContent,auth:document.getElementById('auth-wall')?.hidden})));throw error;}finally{await browser.close();if(server)server.kill();}
})().catch(error=>{console.error(error);process.exit(1);});

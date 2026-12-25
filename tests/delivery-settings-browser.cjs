// GIVEN a commented factory.yaml, edit its delivery through the shipped form and the real configuration actions.
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const path=require('node:path');
const fixture=require('./native/fixture.cjs');
const root=path.resolve(__dirname,'..'),origin='http://delivery.test';

(async()=>{
  const server=spawn(path.join(root,'.venv/bin/python'),['tests/native/delivery_server.py'],
    {cwd:root,env:{...process.env,PYTHONPATH:root},stdio:['pipe','pipe','inherit']});
  const base='http://127.0.0.1:'+String((await once(server.stdout,'data'))[0]).trim();
  const call=async(url,body)=>{
    const response=await fetch(base+url,body?{method:'POST',body:JSON.stringify(body)}:undefined);
    return {status:response.status,json:await response.json()};
  };
  const file=async()=>(await call('/file')).json;
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined});
  try {
    const original=await file();
    const page=await browser.newPage({viewport:{width:1440,height:900},reducedMotion:'reduce'});
    page.setDefaultTimeout(15000);
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.route('**/*',route=>{
      const url=new URL(route.request().url()),name=url.pathname==='/'?'/static/index.html':url.pathname;
      if(url.origin!==origin||!name.startsWith('/static/'))return route.abort();
      return route.fulfill({path:path.join(root,name)});
    });
    await fixture.install(page,async route=>{
      const request=route.request(),url=new URL(request.url());
      if(url.pathname==='/api/factory/config'){
        const stage=url.searchParams.get('stage');
        return route.fulfill(request.method()==='POST'?await call('/config',request.postDataJSON())
          :await call('/config'+(stage?'?stage='+stage:'')));
      }
      if(url.pathname==='/api/state'){
        const config=(await call('/config')).json;
        const factory={id:'alpha',name:'Print shop',project_id:'alpha',configuration:config.effective,effective:config.effective,
          commands:[],station_commands:{},contract_error:null,process_revision:config.revision};
        return route.fulfill({json:{factories:[factory],runs:[],projects:[{id:'alpha',name:'Print shop',source:'demo',ref:'main'}],
          chats:[],factory:config.effective,stations:config.effective.stations,provider:{model:'fixture'},model_providers:[],
          project_registry:{connected:false},windmill:{configured:true}}});
      }
      return route.fulfill({json:{'/api/health':{windmill:'connected'}}[url.pathname]??null});
    });
    await page.addInitScript(()=>sessionStorage.setItem('factory-windmill-token','fixture'));
    const form=page.locator('.delivery-form'),field=name=>form.getByLabel(name,{exact:true});
    const save=form.getByRole('button',{name:'Save delivery'}),status=form.getByRole('status');
    const approval=page.getByRole('dialog').filter({has:page.getByRole('heading',{name:'Approve process change'})});
    const approve=approval.getByRole('button',{name:'Approve and save in Git'});
    const shot=async(name,locator)=>{
      if(!process.env.DELIVERY_SHOTS)return;
      if(locator)await locator.scrollIntoViewIfNeeded();
      await page.screenshot({path:process.env.DELIVERY_SHOTS+name+'.png'});
    };
    const saved=async()=>{
      await page.waitForFunction(()=>[...document.querySelectorAll('dialog[open] button')]
        .some(button=>button.textContent==='Approve and save in Git'&&!button.disabled));
      await approve.click();
      await page.locator('#toast').filter({hasText:'Delivery for new orders saved.'}).waitFor();
    };

    // WHEN opening the line's properties THEN the delivery is reachable by keyboard and starts with the saved values
    await page.goto(origin+'/?fabrik=alpha&view=design');
    // While the chat loads, the button opens the chat instead of the properties.
    await page.locator('#designer-title').filter({hasText:'Print shop'}).waitFor();
    await page.locator('#coach-preview[aria-busy="false"]').waitFor({state:'attached'});
    await page.locator('#designer-rules').click();
    await page.getByRole('tab',{name:'Overview'}).focus();
    for(let i=0;i<8&&await page.locator('#property-tab-delivery').getAttribute('aria-selected')!=='true';i++)await page.keyboard.press('ArrowRight');
    await form.waitFor();
    assert.equal(await field('After the checks').inputValue(),'pull_request');
    assert.deepEqual(await field('After the checks').locator('option').allTextContents(),
      ['Open a pull request','Push a branch','Keep a branch in the Hub']);
    // Blocked controls explain themselves.
    for(const [name,reason] of [['Instructions for the agent',/Only for the agent/],['If a workflow fails',/Name a workflow first/],
      ['Require a passing test for every approved scenario',/needs an approved plan/]]) {
      assert.ok(await field(name).isDisabled(),name);
      const note=await field(name).getAttribute('aria-describedby');
      assert.match(await page.locator('#'+note).innerText(),reason);
    }
    // WHEN an agent writes the text and red workflows return THEN only declared stations are offered
    await field('Text written by').selectOption('agent');
    await field('Instructions for the agent').fill('Name the ticket.\nKeep it short.');
    await field('Allowed title types').fill('feat, fix');
    await field('Open as').selectOption('false');
    await field('Wait for these workflows').fill('Tests\nBrowser');
    assert.deepEqual(await field('If a workflow fails').locator('option').allTextContents(),
      ['Leave the pull request open and tell me','Send back to Implement','Send back to Verify']);
    await field('If a workflow fails').selectOption('implement');
    await shot('desktop-top',field('After the checks'));
    await shot('desktop-bottom',save);
    // THEN the exact diff waits for approval, and cancelling keeps the file and the draft
    await save.click();
    const diff=approval.locator('pre');
    await diff.filter({hasText:'ci_failed: implement'}).waitFor();
    assert.match(await diff.innerText(),/\+      ci: \[Tests, Browser\]/);
    await shot('desktop-diff');
    assert.equal(await file(),original);
    await approval.getByRole('button',{name:'Cancel'}).click();
    await status.filter({hasText:'not applied'}).waitFor();
    assert.equal(await field('Allowed title types').inputValue(),'feat, fix');
    await save.click();
    await saved();
    const updated=await file();
    for(const comment of original.match(/#.*/g))assert.ok(updated.includes(comment),comment);
    assert.match(updated,/kind: agent\n        on:\n          pass: complete/);

    // WHEN the server refuses a value THEN the reason appears before anything can be approved
    await field('Allowed title types').fill('Feat');
    await save.click();
    await approval.getByRole('alert').filter({hasText:'lowercase commit types'}).waitFor();
    assert.ok(await approve.isDisabled());
    await approval.getByRole('button',{name:'Cancel'}).click();
    // WHEN another commit arrives THEN the open form cannot overwrite it
    await field('Allowed title types').fill('docs');
    await call('/commit');
    await save.click();
    await approval.getByRole('alert').filter({hasText:'has changed in the meantime'}).waitFor();
    await approval.getByRole('button',{name:'Cancel'}).click();
    assert.equal(await file(),updated);

    // WHEN the delivery station is opened on a phone THEN the same form fits and names what a smaller mode removes
    for(const width of [390,320]) {
      await page.setViewportSize({width,height:844});
      await page.goto(origin+'/?fabrik=alpha&view=design');
      await page.locator('#coach-input:enabled').waitFor();
      await page.locator('#designer-hall [data-station="publish"]').first().press('Enter');
      await page.locator('#property-tab-delivery').click();
      await form.waitFor();
      await shot('mobile-'+width+'-top',field('After the checks'));
      await shot('mobile-'+width+'-middle',field('Instructions for the agent'));
      assert.ok(await page.locator('#designer-properties-values').evaluate(node=>node.scrollWidth<=node.clientWidth),'Overflow at '+width);
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Page overflow at '+width);
      await field('After the checks').selectOption('branch');
      await form.getByText('removes the agent’s instructions',{exact:false}).waitFor();
      await form.getByText('Saving removes these workflows.',{exact:false}).waitFor();
      await shot('mobile-'+width+'-bottom',save);
    }
    await save.click();
    await saved();
    const last=await file();
    assert.match(last,/mode: branch/);
    assert.doesNotMatch(last,/ci_failed|\bci:|instructions:|kind: agent\n        on:\n          pass: complete/);
    assert.deepEqual(errors,[]);
  } finally {await browser.close();server.stdin.end();}
  console.log('PASS delivery form: keyboard, explained limits, exact diff, cancel, refusal, stale revision and phones');
})().catch(error=>{console.error(error);process.exit(1);});

// Exercise the shipped Designer and Windmill adapter. Only the job responses
// are local. Use the same graph builder as the worker for each preview.
const assert = require('node:assert/strict');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const root = path.resolve(__dirname, '..');
const fixture = require('./native/fixture.cjs');

function graph(line = {}, rework = 3) {
  return JSON.parse(execFileSync(path.join(root,'.venv/bin/python'),['-c',`
import json, sys, yaml
from windmill_factory.line import configure
template = yaml.safe_load(open('factory.yaml'))
flow = configure(template, json.load(sys.stdin), template)
flow["limits"]["rework"] = int(sys.argv[1])
print(json.dumps(flow))
`,String(rework)],{input:JSON.stringify(line),cwd:root}));
}

const processChange={digest:'fixture-digest',scope:'startup',source:'/fixture/startup',branch:'refs/heads/main',base:'a'.repeat(40),diff:'+ reviewed process change',files:{'factory.yaml':'version: 1'}};
(async () => {
  const raw = graph();
  const factory = {
    id:'studio', name:'Studio', project_id:'atlas', configuration:raw,
    effective:graph({split_build:true}), commands:['npm run check'], contract_error:null
  };
  const blank = {id:'new',name:'Werkstatt',project_id:null,configuration:raw,effective:raw};
  const state = {
    factories:[factory,blank],factory:raw,stations:raw.stations,runs:[],chats:[],
    projects:[{id:'atlas',name:'Atlas',commands:['old action'],contract_error:'Old default'}],
    provider:{model:'standard'},model_providers:[{id:'demo',name:'Demo'}],
    windmill:{configured:true},project_registry:{connected:false}
  };
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined});
  try {
    const page = await browser.newPage({viewport:{width:1366,height:900},reducedMotion:'reduce'});
    page.setDefaultTimeout(12000);
    const errors = [], saves = [], previews = [], messages = [], models = [];
    let conflict = false, release, concurrent, coachSession;
    const slow = new Promise(resolve => { release = resolve; });
    page.on('pageerror',error => { console.error(error.message);errors.push(error.message);});
    await page.route('http://line.test/**', route => {
      const url = new URL(route.request().url());
      const file = url.pathname === '/' ? 'static/index.html' : url.pathname.slice(1);
      return file.startsWith('static/') ? route.fulfill({path:path.join(root,file)}) : route.abort();
    });
    await fixture.install(page, async route => {
      const request = route.request(), url = new URL(request.url());
      const send = json => route.fulfill({json});
      if (url.pathname === '/api/factory/config') {
        const owner = state.factories.find(f => f.id === url.searchParams.get('factory_id'));
        if (concurrent && request.method() === 'GET') return send({revision:'newer',effective:concurrent});
        let effective = owner.effective;
        if (request.method() === 'POST') {
          const value = request.postDataJSON();
          assert.equal(value.revision,'rev-'+owner.id);
          if(value.selection){
            if(value.preview)return send({process_change:processChange});
            Object.assign(effective.stations[value.stage],value.selection);
            return send({revision:'rev-'+owner.id});
          }
          effective = graph(value.line,value.rework);
          if (value.preview === true) {
            previews.push(value);
            if (previews.length === 1) await slow;
          } else {
            assert.equal(value.preview,false);
            if (conflict) return route.fulfill({status:409,json:{detail:'Revision changed'}});
            saves.push({id:owner.id,...value});
            owner.configuration = owner.effective = effective;
          }
        }
        return send({process_change:processChange,revision:'rev-'+owner.id,line:effective.line,effective,local_skills:[{id:'skills.codex.guide.abc',name:'guide',source:'.codex',size:50}],
          harness:{commands:owner.commands,packages:{'skills.audit':{tree:'abc123456789'}},resources:{'skills.audit':{path:'harness/audit'},'skills.ui':{path:'ui.md'},'policy.ui':{path:'policy.md'}},actions:{'scripts.lint':{argv:['lint']}}}});
      }
      if (url.pathname === '/api/factory/coach' && request.method() === 'POST') {
        messages.push(request.postDataJSON());
        const proposal=messages.length===2?{id:'trial',content:'version: 1',
          diff:Array.from({length:40},(_,i)=>'+ check_'+i+': '+('Run the project checks before delivery. '.repeat(3))).join('\n'),
          changes:[{title:'Project checks',before:'Use the standard checks.',after:'Run the project-specific test command before delivery.'}],
          interface_yaml:'version: 1',write_paths:[]}:null;
        const explanation=proposal?'\n\n'+('The repository has been analyzed. These changes add the project test command and preserve the approval before publication. Review the before and after values and the exact file changes below.\n\n').repeat(8):'';
        coachSession={id:'consultation',proposal,messages:[{role:'assistant',content:'Answer '+messages.length+explanation}]};
        return send(coachSession);
      }
      if(url.pathname==='/api/factory/coach/consultation/apply'){
        assert.equal(request.postDataJSON().proposal_id,'trial');
        coachSession={...coachSession,applied_revision:'saved',process_commit:'b'.repeat(40)};
        return send(coachSession);
      }
      if (url.pathname === '/api/factories/studio/stations/frontend/model') {
        const value = request.postDataJSON();
        if(value.preview)return send({process_change:processChange});
        models.push(value);
        Object.assign(factory.effective.stations.frontend,{model:value.model,provider_id:value.provider_id,effort:value.effort});
        return send({revision:'rev-studio'});
      }
      if (request.method() !== 'GET') {
        errors.push('Unexpected write '+url.pathname);
        return route.abort();
      }
      if (url.pathname === '/api/state') return send(state);
      if (url.pathname === '/api/health') return send({windmill:'connected'});
      if (['/api/factory/coach-models','/api/model-providers/demo/models'].includes(url.pathname)) return send({provider_id:'demo',provider_name:'Demo',models:['review-model']});
      return send(null);
    });
    await page.addInitScript(() => sessionStorage.setItem('factory-windmill-token','local-test'));
    const designer = id => page.goto('http://line.test/?fabrik='+id+'&view=design');
    const button = name => page.getByRole('button',{name,exact:true});
    const toggle = name => page.getByRole('switch',{name,exact:true});
    const dialog = page.getByRole('dialog',{name:'Edit line'});
    const scene = page.locator('#line-scene');
    const hall = page.locator('#designer-hall');
    const save = button('Apply line');
    const edit = async () => {
      await button('Edit line').click();
      await dialog.waitFor();
      await page.locator('#line-options:enabled').waitFor();
    };
    // GIVEN a project-defined split, WHEN inspecting its stations THEN the
    // resolved graph, model selector and factory-specific commands are shown.
    await page.goto('http://line.test/?factory=studio&view=design');
    await page.locator('#designer-line:enabled').waitFor();
    assert.deepEqual(Object.fromEntries(new URL(page.url()).searchParams), {fabrik:'studio',view:'design'});
    // GIVEN a renamed planning station WHEN opening its skills THEN the role controls Grilling.
    const original = factory.effective;
    factory.effective = structuredClone(original);
    const renamed = factory.effective;
    renamed.stations.brief = {...renamed.stations.specify,role:'specify'};
    delete renamed.stations.specify;
    renamed.start='brief';
    for (const station of Object.values(renamed.stations)) {
      for (const [outcome,to] of Object.entries(station.next||{})) {
        if (to==='specify') station.next[outcome]='brief';
      }
    }
    await designer('studio');
    await page.locator('#designer-line:enabled').waitFor();
    await hall.locator('a[href="#configure-brief"]').click();
    await page.locator('#property-tab-skills').click();
    await page.getByRole('checkbox',{name:/Grilling/}).waitFor();
    await page.keyboard.press('Escape');
    original.stations.frontend.model = 'portable-model';
    factory.effective = original;
    await designer('studio');
    await page.locator('#designer-line:enabled').waitFor();
    const frontend = async () => {
      await hall.getByRole('link',{name:'Implement frontend · Edit'}).click();
      await page.getByRole('tab',{name:'Task & model'}).click();
    };
    // A newer revision cannot be paired with an old station from /state.
    const changed = structuredClone(factory.effective);
    Object.assign(changed.stations.frontend,{provider_id:'demo',model:'other'});
    for (const newer of [changed,raw]) {
      concurrent = newer;
      await frontend();
      await page.locator('#station-model-message').getByText(/open the process again/).waitFor();
      assert.ok(await page.locator('#station-model-choice').isDisabled());
      assert.ok(await page.locator('#station-model-save').isDisabled());
      await page.keyboard.press('Escape');
    }
    assert.deepEqual(models,[]);
    concurrent = null;
    await frontend();
    await page.locator('#station-model-choice:enabled').waitFor();
    assert.equal(await page.locator('#station-model-choice').inputValue(),JSON.stringify([null,'portable-model']));
    assert.match(await page.locator('#station-model-choice').textContent(),/review-model/);
    // Select a local and project skill, then remove both on mobile.
    await page.locator('#property-tab-overview').click();
    await button('Choose skills →').click();
    const picker=page.locator('#property-panel-skills');
    assert.equal(await picker.getByText('Grilling').count(),0);
    await picker.getByRole('checkbox',{name:/guide/}).check();
    await picker.getByRole('checkbox',{name:/skills.ui/}).first().check();
    await picker.getByRole('checkbox',{name:/policy.ui/}).check();
    await picker.getByRole('group',{name:/Packages on demand/}).getByRole('checkbox',{name:/skills.audit/}).check();
    await picker.getByRole('group',{name:/Project actions/}).getByRole('checkbox',{name:/scripts.lint/}).check();
    await picker.getByRole('checkbox',{name:/scripts.lint/}).last().check();
    await button('Save selection').click();
    await page.getByRole('button',{name:'Approve and save in Git',exact:true}).click();
    await page.locator('#property-tab-overview').click();
    await page.locator('.block-input').getByText('guide · Codex · skills.ui').waitFor();
    await page.locator('.block-input').getByText('policy.ui',{exact:true}).waitFor();
    await page.locator('.block-output').getByText('scripts.lint',{exact:true}).waitFor();
    await page.keyboard.press('Escape');
    await page.setViewportSize({width:390,height:844});
    await frontend();
    await page.locator('#property-tab-skills').click();
    const local=picker.getByRole('checkbox',{name:/guide/});
    await local.waitFor();
    assert.ok(await local.isChecked());
    assert.ok(await picker.getByRole('group',{name:/Packages on demand/}).getByRole('checkbox',{name:/skills.audit/}).isChecked());
    assert.ok(await picker.getByRole('group',{name:/Project actions/}).getByRole('checkbox',{name:/scripts.lint/}).isChecked());
    assert.ok(await picker.evaluate(p=>p.scrollWidth<=p.clientWidth+1));
    await local.uncheck();
    await picker.getByRole('checkbox',{name:/skills.ui/}).first().uncheck();
    await button('Save selection').click();
    await page.getByRole('button',{name:'Approve and save in Git',exact:true}).click();
    await page.locator('#property-tab-overview').click();
    await page.locator('.block-input').getByText('None selected').waitFor();
    await page.keyboard.press('Escape');
    await page.setViewportSize({width:1366,height:900});

    await hall.locator('a[href="#configure-verify"]').click();
    await page.getByRole('tab',{name:'Script',exact:true}).click();
    await page.locator('#property-panel-execution').getByText('npm run check',{exact:true}).waitFor();
    await page.keyboard.press('Escape');

    // WHEN a slow preview arrives late THEN only the last selection can be
    // applied. Disabling both reviews must not even request a preview.
    await edit();
    assert.ok(await toggle('Split build').isChecked());
    assert.ok(await save.isDisabled());
    const waiting = page.waitForRequest(request => request.postData()?.includes('second_review'));
    await toggle('Second opinion').click();
    await waiting;
    await toggle('Plan review').click();
    await scene.locator('a[href="#configure-second_review"]').waitFor();
    const late = page.waitForResponse(async response => {
      if (!response.url().includes('/jobs_u/get/')) return false;
      const line = (await response.json()).result?.data?.line;
      return line?.plan_review && line.second_review;
    });
    release();
    await (await late).finished();
    assert.equal(await scene.locator('a[href="#configure-plan_review"]').count(),0);
    await toggle('Second opinion').click();
    await toggle('Code-Review').click();
    assert.ok(await save.isDisabled());
    await dialog.getByText(/Keep at least one review/).waitFor();
    await button('Cancel').click();
    assert.equal(saves.length,0);
    assert.ok(previews.every(p => p.line.review || p.line.second_review));
    assert.equal(await hall.locator('a[href="#configure-second_review"]').count(),0);

    // WHEN accepting a validated graph THEN all links, including both
    // reviews and the split build, belong to this Factory alone.
    await edit();
    await toggle('Second opinion').click();
    await button('One round fewer').click();
    await page.locator('#line-save:enabled').waitFor();
    assert.equal(await scene.locator('a').count(),10);
    await scene.locator('a[href="#configure-frontend"]').click();
    assert.match(await page.locator('#line-detail').innerText(),/frontend/i);
    assert.deepEqual(saves,[]);
    await save.click();
    await page.getByRole('button',{name:'Approve and save in Git',exact:true}).click();
    await dialog.waitFor({state:'hidden'});
    await hall.locator('a[href="#configure-second_review"]').waitFor();
    assert.deepEqual(saves,[{id:'studio',revision:'rev-studio',line:{plan_review:true,split_build:true,review:true,second_review:true},rework:2,preview:false,process_scope:'startup',process_digest:'fixture-digest'}]);
    assert.equal(await hall.locator('a').count(),10);
    assert.match(await page.locator('#line-rounds').textContent(),/2 rounds/);
    await frontend();
    await page.locator('#station-model-choice:enabled').selectOption({label:'review-model'});
    assert.equal(await page.getByRole('combobox',{name:'Thinking',exact:true}).inputValue(),'medium');
    await page.getByRole('combobox',{name:'Thinking',exact:true}).selectOption('high');
    await page.locator('#station-model-save').click();
    await page.getByRole('button',{name:'Approve and save in Git',exact:true}).click();
    await page.locator('#station-model-message').getByText(/Model saved/).waitFor();
    assert.deepEqual(models,[{provider_id:'demo',model:'review-model',effort:'high',revision:'rev-studio',process_scope:'startup',process_digest:'fixture-digest'}]);
    await page.keyboard.press('Escape');
    await button('Start a new order').click();
    await page.locator('#task').waitFor();
    assert.ok(await page.locator('#start').isEnabled());
    assert.equal(await page.locator('#stations [data-station]').count(),10);
    assert.ok(await page.locator('#factory-hall').getByRole('link',{name:'Second opinion'}).isVisible());

    // Removing the selected station must also update the embedded chat,
    // both for the existing conversation and a new one.
    await designer('studio');
    await page.locator('#designer-line:enabled').waitFor();
    await frontend();
    await page.locator('#station-model-choice:enabled').waitFor();
    assert.match(await page.locator('#coach-title').textContent(),/frontend/i);
    await page.keyboard.press('Escape');
    await edit();
    await toggle('Split build').click();
    await page.locator('#line-save:enabled').click();
    await page.getByRole('button',{name:'Approve and save in Git',exact:true}).click();
    await dialog.waitFor({state:'hidden'});
    await hall.locator('a[href="#configure-frontend"]').waitFor({state:'detached'});
    assert.equal(await page.locator('#designer-selection').textContent(),'Entire standard line');
    assert.match(await page.locator('#coach-title').textContent(),/^Studio /);
    assert.doesNotMatch(await page.locator('#coach-context').textContent(),/frontend/i);
    await page.locator('#designer-open-conversation').click();
    for (const n of [1,2]) {
      if (n === 2) {
        await page.locator('.coach-tools summary').click();
        await page.locator('#coach-new').click();
      }
      await page.locator('#coach-input').fill('Analyze '+n);
      await page.locator('#coach-send').click();
      await page.locator('#coach-messages').getByText('Answer '+n).waitFor();
      assert.equal(messages[n-1].factory_id,'studio');
      assert.equal(messages[n-1].stage,null);
      if(n===2){
        await page.getByText('For one order only',{exact:true}).click();
        await page.locator('#coach-task').fill('Work out a draft');
        assert.ok(await button('Start with proposal').isEnabled());
        assert.equal(await page.locator('#coach-interface').getAttribute('download'),'factory-interface.yaml');
        assert.ok(await button('Approve change and save in Git').isEnabled());
      }
    }

    // A long agent answer must not compress pending or saved changes into a tiny nested scroller.
    await page.getByText('For one order only',{exact:true}).click();
    await page.locator('.coach-tools summary').click();
    for(const saved of [false,true]){
      if(saved){
        await page.locator('#coach-apply').click();
        await page.locator('#coach-saved').waitFor();
        assert.equal(await page.locator('#coach-change-title').textContent(),'Applied changes');
      }
      for(const viewport of [{width:1614,height:1315},{width:390,height:844}]){
        await page.setViewportSize(viewport);
        const preview=page.locator('#coach-preview');
        const metrics=await preview.evaluate(el=>({height:el.clientHeight,content:el.scrollHeight,width:el.clientWidth,scrollWidth:el.scrollWidth}));
        assert.ok(metrics.height>500,'The full proposal keeps its reading height');
        assert.ok(metrics.content<=metrics.height+1,'No nested vertical preview scrollbar');
        assert.ok(metrics.scrollWidth<=metrics.width+1,'Long diff lines wrap inside the preview');
        assert.ok(await page.locator('#coach-diff').evaluate(el=>el.scrollHeight<=el.clientHeight+1),'The file diff uses the shared reading area');
        await page.locator('#coach-change-title').scrollIntoViewIfNeeded();
        assert.ok(await page.locator('#coach-change-title').isVisible());
        assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'No horizontal page overflow');
        if(process.env.PREVIEW_SCREENSHOTS){
          await page.screenshot({path:process.env.PREVIEW_SCREENSHOTS+'/'+(saved?'saved':'pending')+'-'+viewport.width+'.png'});
        }
        await page.locator(saved?'#coach-saved':'#coach-apply').scrollIntoViewIfNeeded();
        assert.ok(await page.locator('#coach-input').isVisible(),'The composer remains available');
      }
    }

    // GIVEN another Factory without a repository WHEN a concurrent editor
    // changes it THEN the stale editor cannot write, even on a narrow phone.
    await page.setViewportSize({width:360,height:800});
    await designer('new');
    await edit();
    assert.ok(!await toggle('Split build').isChecked());
    assert.equal(await scene.locator('a').count(),8);
    assert.ok(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth));
    const rounds = page.getByRole('spinbutton',{name:'Rework'});
    await rounds.fill('11');
    await dialog.getByText('Choose a whole number from 0 to 10.').waitFor();
    assert.ok(await save.isDisabled());
    await rounds.fill('3');
    await toggle('Split build').click();
    await page.locator('#line-save:enabled').waitFor();
    conflict = true;
    await save.click();
    await page.getByRole('button',{name:'Approve and save in Git',exact:true}).click();
    await dialog.getByText(/has changed in the meantime/).waitFor();
    assert.ok(await save.isDisabled());
    assert.ok(await toggle('Split build').isDisabled());
    await page.keyboard.press('Escape');
    assert.equal(saves.length,2);
    assert.deepEqual(errors,[]);
    console.log('PASS line editor: effective graph, stale models, chat selection, preview, approval, validation, cancel, save, conflict and mobile');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });

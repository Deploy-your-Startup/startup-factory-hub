// GIVEN one startup with several complete lines, exercise the shipped UI with resolved YAML.
const assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const {execFileSync}=require('node:child_process');
const path=require('node:path');
const fixture=require('./native/fixture.cjs');
const root=path.resolve(__dirname,'..'),origin='http://lines.test';
const [feature,bugfix]=JSON.parse(execFileSync(path.join(root,'.venv/bin/python'),['-c',`
import json, sys
sys.path[:0] = ["tests/native"]
from windmill_factory import contracts, core, line
from test_project_lines import BUGFIX, CALL, FEATURE, GATE
raw = "version: 1\\nworkflows:\\n" + FEATURE + CALL + BUGFIX + CALL + GATE
print(json.dumps([line.resolve_feature(contracts.overlay(raw, core.FLOW, name), core.FLOW) for name in ("feature", "bugfix")]))
`],{cwd:root,encoding:'utf8'}));

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined});
  try {
    for (const width of [1280,390]) {
      const page=await browser.newPage({viewport:{width,height:844},reducedMotion:'reduce'});
      page.setDefaultTimeout(8500);
      const errors=[],configs=[],orders=[];
      page.on('pageerror',error=>errors.push(error.message));
      const base={id:'factory',name:'Print shop',project_id:'repo',commands:[],station_commands:{},contract_error:null};
      const line=(workflow,flow)=>({...base,workflow,configuration:flow,effective:flow,process_revision:workflow});
      const broken={...base,workflow:'content',configuration:{stations:{}},effective:{stations:{}},contract_error:'content: Unknown target.'};
      const factory={...line('feature',feature),lines:[line('feature',feature),line('bugfix',bugfix),broken]};
      const summary={id:'old',factory_id:'factory',project_id:'repo',task:'Repair total',stage:'prove',state:'completed',created:1,
        configuration:{flow:{workflow_id:'bugfix',line_label:'Quick repair',stations:bugfix.stations}}};
      const state={factories:[factory],runs:[summary],projects:[{id:'repo',name:'Print shop',source:'demo',ref:'main'}],chats:[],factory:feature,
        stations:feature.stations,provider:{model:'fixture'},model_providers:[],project_registry:{connected:false},windmill:{configured:true}};
      await page.route('**/*',route=>{
        const url=new URL(route.request().url()),file=url.pathname==='/'?'/static/index.html':url.pathname;
        if(url.origin!==origin||!file.startsWith('/static/'))return route.abort();
        return route.fulfill({path:path.join(root,file)});
      });
      await fixture.install(page,route=>{
        const request=route.request(),url=new URL(request.url());
        if(url.pathname==='/api/runs'&&request.method()==='POST'){
          orders.push(request.postDataJSON());
          return route.fulfill({status:409,json:{detail:'Recorded by the fixture'}});
        }
        if(url.pathname==='/api/factory/config')configs.push(url.searchParams.get('workflow'));
        if(url.pathname==='/api/runs/old')return route.fulfill({json:{run:{...summary,messages:[],previous:{},sha:'a'.repeat(40),
          configuration:{flow:bugfix,provider:{model:'fixture'}}},steps:[]}});
        const data={'/api/state':state,'/api/health':{windmill:'connected'}};
        return route.fulfill({json:data[url.pathname]??null});
      });
      await page.addInitScript(()=>sessionStorage.setItem('factory-windmill-token','fixture'));

      // WHEN preparing an order THEN the feature line is preselected and every line is offered
      await page.goto(origin+'/?fabrik=factory&view=order');
      const composer=page.locator('#composer'),choice=composer.getByLabel('Production line');
      await choice.waitFor();
      assert.equal(await choice.inputValue(),'feature');
      assert.deepEqual(await choice.locator('option').allTextContents(),['Standard line','Quick repair','content · needs attention']);
      const hall=id=>page.locator('#factory-hall [data-station="'+id+'"]').first();
      await hall('implement').waitFor();
      await page.locator('#task').fill('Repair the total');
      await choice.selectOption('bugfix');
      await hall('fix').waitFor();
      assert.equal(await hall('implement').count(),0);
      assert.equal(await page.locator('#task').inputValue(),'Repair the total','Switching keeps the draft');
      await page.locator('#start').click();
      await page.waitForFunction(()=>!document.getElementById('toast').hidden);
      assert.equal(orders.length,1);
      assert.deepEqual([orders[0].workflow,orders[0].task],['bugfix','Repair the total']);
      // An invalid line explains itself and cannot start. Its neighbours stay available.
      await choice.selectOption('content');
      await composer.getByText('content: Unknown target.',{exact:false}).waitFor();
      assert.ok(await page.locator('#start').isDisabled());
      await choice.selectOption('bugfix');
      await page.waitForFunction(()=>!document.getElementById('start').disabled);
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Overflow at '+width);

      // WHEN editing THEN the designer shows and requests the chosen line, also after a reload
      await page.goto(origin+'/?fabrik=factory&view=design');
      const picker=page.locator('#designer-line-choice');
      await picker.waitFor();
      assert.equal(await picker.inputValue(),'bugfix');
      assert.equal(await page.locator('#designer-selection').innerText(),'Entire line · Quick repair');
      await page.locator('#designer-hall [data-station="fix"]').first().press('Enter');
      await page.locator('#designer-properties').waitFor();
      for(let wait=0;wait<50&&!configs.length;wait++)await page.waitForTimeout(100);
      assert.ok(configs.length&&configs.every(value=>value==='bugfix'),JSON.stringify(configs));
      await page.keyboard.press('Escape');
      await picker.selectOption('feature');
      await page.locator('#designer-hall [data-station="implement"]').first().waitFor();
      assert.equal(await page.locator('#designer-selection').innerText(),'Entire standard line');
      if(process.env.LINES_SHOTS)await page.screenshot({path:process.env.LINES_SHOTS+width+'.png'});

      // WHEN opening an older order THEN its own line is shown, not the current choice
      await page.goto(origin+'/?run=old');
      await hall('fix').waitFor();
      assert.ok(await composer.isHidden());

      // WHEN opening the overview THEN both lines and their shared delivery occur once
      await page.goto(origin+'/?fabrik=factory&view=runs');
      const nav=page.getByRole('navigation',{name:'Production lines'});
      await nav.locator('.production-line').first().waitFor();
      const ids=await nav.locator('.production-line').evaluateAll(nodes=>nodes.map(node=>node.dataset.line).sort());
      assert.deepEqual(ids,['feature','line:bugfix','workflow:gate']);
      assert.deepEqual(errors,[]);
      await page.close();
    }
  } finally {await browser.close();}
  console.log('PASS line choice, draft, order request, invalid neighbour, designer scope, older order and shared delivery on desktop and mobile');
})().catch(error=>{console.error(error);process.exitCode=1;});

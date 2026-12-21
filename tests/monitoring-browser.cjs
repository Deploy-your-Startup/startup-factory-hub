// GIVEN recorded orders with failed attempts and gaps in token receipts, check what the owner can conclude.
const assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const path=require('node:path');
const fs=require('node:fs');
const fixture=require('./native/fixture.cjs');
const root=path.resolve(__dirname,'..'),origin='http://monitoring.test';
const usage=(tokens,calls,measured=calls)=>({calls,measured,priced:measured,tokens,api_usd:tokens==null?null:tokens/1e6,
  input:tokens,cached:tokens==null?null:tokens/2,output:tokens==null?null:2000,reasoning:tokens==null?null:500});
const metric={mean:120,samples:2};
const summary={orders:3,attempts:5,completed:2,stopped:3,working:0,waiting:1,success_rate:.4,lead_time:metric,
  human_interventions:metric,human_wait:metric,processes:[]};
const report=(days,scope)=>({factory_id:scope,days,summary,comparisons:[],factories:[{id:'shop',name:'Print shop',...summary}],
  definitions:{tokens:'Unmeasured calls are never counted as zero.'},insights:{
  orders:3,closed:3,delivered:2,first_try:1,attempts:5,tokens_per_delivery:{mean:days?90000:150000,samples:1},
  usage:usage(1200000,20,16),stopped_usage:usage(300000,5,4),trials:{attempts:1,usage:usage(9000,1)},
  stops:[{stage:'old',label:'Old station',reason:'other',attempts:4,orders:2,run_id:'old-run',usage:usage(null,0)},{stage:'implement',label:'Build <b>shop</b>',reason:'turn_limit',attempts:3,orders:2,run_id:'stopped-run',usage:usage(300000,5,4)}],
  stations:[{id:'implement',label:'Build',usage:usage(900000,12,10),attempts:5,first_pass:2,visits:6,problems:{},retries:{}},
    {id:'review',label:'Review',usage:usage(null,4,0),attempts:2,first_pass:1,visits:3,problems:{},retries:{}}],
  models:[{model:'demo-model',usage:usage(1200000,20,16)}],
  versions:[{factory_id:'shop',line:'feature',version:'abcd1234',since:1766300000,attempts:5,completed:2,clean:1,tokens:{mean:null,samples:0}}],
  findings:[{factory_id:'shop',line:'feature',run_id:'plan-run',text:'2 planning stops across 2 orders.'}],
  weeks:[{week:'2025-12-15',orders:3,closed:3,delivered:2,first_try:1,attempts:5,tokens_per_delivery:{mean:150000,samples:1},usage:usage(1200000,20,16)}],
  costly_orders:[{id:'o',run_id:'costly-run',factory_id:'shop',title:'Add a search that explains empty results',created:1,
    outcome:'delivered',attempts:3,first_try:false,usage:usage(800000,9,8),total:null}],
}});

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined});
  try {
    for (const width of [1280,390,320]) {
      const page=await browser.newPage({viewport:{width,height:900},reducedMotion:'reduce'});
      page.setDefaultTimeout(8500);
      const errors=[],queries=[];
      let empty=false;
      page.on('pageerror',error=>errors.push(error.message));
      const flow={start:'implement',stations:{}};
      const state={factories:[{id:'shop',name:'Print shop',project_id:'repo',commands:[],station_commands:{},contract_error:null,configuration:flow,effective:flow}],
        runs:[],projects:[{id:'repo',name:'Print shop',source:'demo',ref:'main'}],chats:[],factory:flow,stations:{},provider:{model:'fixture'},
        model_providers:[],project_registry:{connected:false},windmill:{configured:true}};
      await page.route('**/*',route=>{
        const url=new URL(route.request().url()),file=url.pathname==='/'?'/static/index.html':url.pathname;
        if(url.origin!==origin||!file.startsWith('/static/'))return route.abort();
        return route.fulfill({path:path.join(root,file)});
      });
      await fixture.install(page,route=>{
        const url=new URL(route.request().url());
        if(url.pathname==='/api/monitoring'){
          queries.push(url.search);
          const data=report(url.searchParams.get('days'),url.searchParams.get('factory_id'));
          if(empty)Object.assign(data.insights,{orders:0,closed:0,delivered:0,first_try:0,attempts:0,usage:usage(null,0),
            stopped_usage:usage(null,0),tokens_per_delivery:{mean:null,samples:0},stops:[],stations:[],models:[],versions:[],
            findings:[],weeks:[],costly_orders:[],trials:{attempts:0,usage:usage(null,0)}});
          return route.fulfill({json:data});
        }
        const data={'/api/state':state,'/api/health':{windmill:'connected'}};
        return route.fulfill({json:data[url.pathname]??null});
      });
      await page.addInitScript(()=>sessionStorage.setItem('factory-windmill-token','fixture'));

      // WHEN opening monitoring THEN token totals state what is missing instead of looking complete
      await page.goto(origin+'/?view=monitoring');
      const cards=page.locator('#monitor-cards');
      const card=name=>cards.locator('article').filter({has:page.getByText(name,{exact:true})});
      await card('Tokens').waitFor();
      assert.match(await card('Tokens').innerText(),/1\.2M[\s\S]*16 \/ 20 calls measured/i);
      assert.match(await card('Tokens per delivered order').innerText(),/150K[\s\S]*1 \/ 2 orders fully measured/i);
      assert.match(await card('Delivered orders').innerText(),/2 \/ 3/);
      assert.match(await page.locator('#monitor-stations').innerText(),/Review\s+—\s+—/);

      // THEN the next improvement leads to its evidence, and labels stay text
      const next=page.getByRole('region',{name:'What to improve next'});
      assert.match(await next.innerText(),/Model call limit reached at Build <b>shop<\/b> stopped 3 attempts across 2 orders/);
      assert.match(await next.innerText(),/4 of 20 model calls have no token receipt/);
      assert.equal(await next.getByRole('link').first().getAttribute('href'),'?run=stopped-run');
      assert.equal(await page.locator('#monitor-orders a').getAttribute('href'),'?run=costly-run');
      assert.equal(await page.locator('#monitor-stops b').count(),0);
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Overflow at '+width);
      if(process.env.SCREENSHOTS){
        fs.mkdirSync(process.env.SCREENSHOTS,{recursive:true});
        await page.screenshot({path:path.join(process.env.SCREENSHOTS,'monitoring-'+width+'.png'),fullPage:true});
      }

      // WHEN narrowing the period and factory THEN both reach the server and survive together
      await page.getByLabel('Period').selectOption('7');
      await page.waitForFunction(()=>/90K/i.test(document.getElementById('monitor-cards').textContent));
      await page.locator('#monitor-scope').selectOption('shop');
      await page.waitForFunction(()=>location.search.includes('fabrik=shop'));
      await card('Tokens').waitFor();
      assert.deepEqual(Object.fromEntries(new URLSearchParams(queries.at(-1))),{factory_id:'shop',days:'7'});

      // WHEN nothing was recorded THEN empty sections disappear and unknown stays a dash
      empty=true;
      await page.locator('#monitor-refresh').click();
      await page.waitForFunction(()=>document.getElementById('monitor-stations-section').hidden);
      assert.match(await card('Tokens').innerText(),/—/);
      assert.ok(await next.isHidden());
      assert.deepEqual(errors,[]);
      await page.close();
    }
    console.log('Monitoring browser test passed');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});

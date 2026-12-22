const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined});
 try{
  for(const width of [390,1220]){
   const page=await browser.newPage({viewport:{width,height:820}});
   page.setDefaultTimeout(5000);
   await page.route('http://review.test/**',r=>{
    const name=new URL(r.request().url()).pathname;
    if(name==='/')return r.fulfill({contentType:'text/html',body:'<link rel="stylesheet" href="/product-review.css"><button id="process-product">Review</button>'});
    const file=['/product-review.js','/budgets.js','/run-usage.js','/run-diagnostics.js','/run-status.js','/product-review.css'].includes(name);
    return file?r.fulfill({contentType:name.endsWith('css')?'text/css':'text/javascript',body:fs.readFileSync('static'+name)}):r.abort();
   });
   await page.goto('http://review.test/');
   await page.evaluate(async()=>{
    const {initProductReview}=await import('/product-review.js');
    const run={id:'one',state:'completed',delivery:{title:'One evening',summary:'Test',sha:'a'.repeat(40)}};
    window.decisions=[];
    const api=async(url,value)=>{
     if(value){window.decisions.push(value);return {choice:value.action}}
     if(url.includes('&scene='))return 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=';
     return {items:[{type:'comparison',id:'evening',title:'Handy'},{type:'link',url:'https://demo.example.org/',title:'Change',status:'Open'},{type:'preview',url:'http://localhost:3000/'}],choices:{accept:'Approve',reject:'Discard'}};
    };
    initProductReview({api,getContext:()=>({state:{runs:[run]},detail:{run}}),refresh:async()=>{}});
    document.dispatchEvent(new CustomEvent('factory-review'));
   });
   await page.getByText('Before',{exact:true}).waitFor();
   assert.equal(await page.locator('figure img').count(),2);
   assert.equal(await page.getByText('Try it ↗').getAttribute('href'),'http://localhost:3000/');
   assert.ok(await page.locator('dialog').evaluate(el=>el.scrollWidth<=el.clientWidth));
   await page.getByText('Approve',{exact:true}).click();
   assert.deepEqual(await page.evaluate(()=>window.decisions),[]);
   await page.getByText('Confirm: Approve').click();
   assert.deepEqual(await page.evaluate(()=>window.decisions),[{action:'accept',digest:'a'.repeat(40),feedback:''}]);
   await page.close();
  }
 }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});

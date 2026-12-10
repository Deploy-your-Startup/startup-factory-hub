// Exercise the real native UI adapter while retaining presentation-only domain fixtures.
const fs=require('node:fs');const path=require('node:path');
const actions=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../../windmill/actions.json'),'utf8'));
exports.install=async function(page,handler){
 const jobs=new Map();let sequence=0;
 await page.route('**/factory-config.json',route=>route.fulfill({json:{workspace:'fixture',actions}}));
 await page.route('**/api/**',async route=>{
  const url=new URL(route.request().url());
  if(url.pathname.includes('/jobs_u/get/'))return route.fulfill({json:jobs.get(url.pathname.split('/').pop())});
  const action=url.pathname.split('/').pop(),definition=actions.find(r=>r.action===action);
  if(!definition)throw new Error('Unmocked native action: '+action);
  const payload=JSON.parse(route.request().postDataJSON().payload),used=new Set();
  let legacy='/api'+definition.path.replace(/\{(\w+)\}/g,(_,key)=>{used.add(key);return encodeURIComponent(payload[key]);});
  const query=new URLSearchParams(Object.entries(payload).filter(([key])=>key!=='value'&&!used.has(key)));
  if(query.size)legacy+='?'+query;
  const id='fixture-job-'+(++sequence);
  const request={url:()=>url.origin+legacy,method:()=>definition.method,postDataJSON:()=>payload.value};
  let result;
  await handler({request:()=>request,fulfill:async value=>{
   result={success:true,result:(value.status||200)>=400?{error:{status:value.status,detail:value.json?.detail||value.body}}:{data:value.json!==undefined?value.json:value.body}};
  },abort:async()=>{result={success:false,result:{}};}});
  jobs.set(id,result||{success:true,result:{data:{}}});
  return route.fulfill({json:id});
 });
};

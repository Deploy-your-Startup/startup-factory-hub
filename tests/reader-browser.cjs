// Exercise actual text selection, local annotations and explicit plan revision; no real jobs.
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),http=require('http');
const {execFileSync}=require('child_process');
const root=path.resolve(__dirname,'..');
const flow=JSON.parse(execFileSync(path.join(root,'.venv/bin/python'),['-c','import json,yaml; print(json.dumps(yaml.safe_load(open("windmill_factory/legacy-v1.yaml"))))'],{cwd:root,encoding:'utf8'}));
const run={id:'review',factory_id:'geldspur',order_id:'order',created:1,state:'awaiting_approval',stage:'approval',task:'Design password page',configuration:{flow,provider:{model:'fixture'}},human_request:{kind:'approval',station:'approval',questions:[],summary:'Please review the plan.'},base_sha:'a'.repeat(40),sha:'b'.repeat(40),approval_digest:'digest-v1',messages:[],spec_path:'openspec/test'};
const plan='# Design password page\n\n## Goal\n\nThe password page should be easy to read on mobile devices.\n\n## Implementation\n\n- Design the theme.\n- Check keyboard operation.\n\n<script>window.readerAttack=true</script><img src="https://example.invalid/leak" onerror="window.readerAttack=true">\n\n[Unsafe](javascript:alert(1))';
const server=http.createServer((req,res)=>{const file=req.url==='/'?'static/index.html':decodeURIComponent(req.url.split('?')[0]).slice(1),target=path.resolve(root,file);if(!target.startsWith(root+'/static/')){res.writeHead(404);res.end();return;}try{res.setHeader('Content-Type',({'.html':'text/html','.js':'text/javascript','.mjs':'text/javascript','.css':'text/css'})[path.extname(target)]||'application/octet-stream');res.end(fs.readFileSync(target));}catch{res.writeHead(404);res.end();}});
(async()=>{await new Promise(r=>server.listen(0,'127.0.0.1',r));const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||undefined,args:['--no-sandbox']});try{
 const page=await browser.newPage({viewport:{width:1473,height:955}}),errors=[],writes=[],external=[];let reject=true,filesFail=false,planContent=plan;
 page.on('pageerror',e=>errors.push(String(e)));page.on('request',req=>{if(new URL(req.url()).hostname!=='127.0.0.1')external.push(req.url());});
 await require('./native/fixture.cjs').install(page,route=>{const req=route.request(),url=new URL(req.url());let data={};
 if(req.method()!=='GET'){assert.equal(url.pathname,'/api/runs/review/decision');const body=req.postDataJSON();assert.ok(['revise','approve'].includes(body.action));assert.equal(body.digest,run.approval_digest);writes.push(body);return reject?route.fulfill({status:409,json:{detail:'Plan revision outdated'}}):route.fulfill({json:run});}
 if(url.pathname==='/api/state')data={factory:flow,factories:[{id:'geldspur',name:'GeldSpur',configuration:flow}],runs:[run],projects:[],model_providers:[],provider:null,windmill:{configured:true}};
 else if(url.pathname==='/api/health')data={windmill:'connected'};
 else if(url.pathname==='/api/runs/review')data={run,steps:[]};
 else if(url.pathname==='/api/runs/review/artifact')return route.fulfill({contentType:'text/plain',body:url.searchParams.get('path').endsWith('tasks.md')?'# Tasks\n\nAdd the tests.':planContent});
 else if(url.pathname==='/api/runs/review/files')return filesFail?route.fulfill({status:500,json:{detail:'File list not available'}}):route.fulfill({json:{files:['openspec/test/proposal.md','openspec/test/tasks.md']}});
 else if(url.pathname==='/api/runs/review/diff')return route.fulfill({contentType:'text/plain',body:'diff --git a/example b/example\n+A change'});
 else if(url.pathname==='/api/factory/coach')data=null;
 else if(url.pathname.includes('coach-models'))data={models:[]};
 return route.fulfill({json:data});});
 await page.addInitScript(()=>{sessionStorage.setItem('factory-windmill-token','reader-test');sessionStorage.setItem('factory-view','order');sessionStorage.setItem('factory-run','review');});
 await page.goto('http://127.0.0.1:'+server.address().port+'/');
 await page.locator('#attention-open').click();
 assert.ok(await page.locator('#chat-events').isHidden());assert.ok(await page.locator('#chat-feedback').isHidden());assert.ok(await page.locator('#chat-comment-notice').isHidden());
 await page.locator('#chat-revise').click();await page.waitForFunction(()=>document.activeElement?.id==='chat-feedback');assert.equal(writes.length,0);await page.locator('#chat-revise-cancel').click();
 await page.locator('#chat-diff').click();await page.locator('#reader-body').filter({hasText:'A change'}).waitFor();await page.locator('[data-close=reader]').click();
 filesFail=true;await page.locator('#chat-files').click();await page.locator('#run-files-error').filter({hasText:'File list not available'}).waitFor();await page.locator('[data-close=run-files]').click();filesFail=false;
 await page.locator('#chat-files').click();await page.locator('#run-files #chat-files-list button').first().waitFor();assert.equal(await page.locator('#process-chat #chat-files-list').count(),0);await page.locator('[data-close=run-files]').click();
 await page.getByRole('button',{name:'Open plan',exact:true}).click();
 await page.locator('#reader-markdown h1').waitFor();assert.equal(await page.locator('#reader-markdown h1').innerText(),'Design password page');
 assert.equal(await page.locator('#reader-markdown script,#reader-markdown img,#reader-markdown a[href]').count(),0);assert.equal(await page.evaluate(()=>window.readerAttack),undefined);
 async function selectParagraph(){const p=page.locator('#reader[open] #reader-markdown p').first();await p.waitFor();await p.scrollIntoViewIfNeeded();const box=await p.boundingBox();await page.mouse.move(box.x+1,box.y+13);await page.mouse.down();await page.mouse.move(box.x+box.width-1,box.y+box.height-2,{steps:20});await page.mouse.up();await page.locator('#reader-comment-form').waitFor({state:'visible'});await page.waitForFunction(()=>document.activeElement?.id==='reader-comment');}
 await selectParagraph();assert.equal(await page.locator('#reader-quote').textContent(),'The password page should be easy to read on mobile devices.');
 await page.waitForFunction(()=>document.activeElement?.id==='reader-comment');
 await page.keyboard.press('Enter');assert.ok(await page.locator('#reader-comment-form').isVisible());assert.equal(await page.locator('.reader-comment-card').count(),0);
 await page.keyboard.type('Please also check small displays with 320 pixels.');
 await page.keyboard.press('Shift+Enter');await page.keyboard.type('And comment without a mouse.');
 assert.equal(await page.locator('#reader-comment').inputValue(),'Please also check small displays with 320 pixels.\nAnd comment without a mouse.');
 await page.locator('#reader-comment').dispatchEvent('keydown',{key:'Enter',isComposing:true});assert.ok(await page.locator('#reader-comment-form').isVisible());
 await page.locator('#reader').screenshot({path:path.join(root,'.local/plan-comment-popover-desktop.png')});
 await page.keyboard.press('Enter');await page.locator('#reader-comment-form').waitFor({state:'hidden'});
 assert.ok((await page.locator('.reader-comment-card').textContent()).includes('\nAnd comment without a mouse.'));
 await page.locator('.reader-comment-card').waitFor();assert.equal(writes.length,0);assert.ok(await page.locator('#reader-markdown .r6o-span-highlight-layer').count()>0);
 await page.locator('.reader-comment-card').click();await page.locator('#reader-comment').fill('Please also check small displays and keyboard operation.');await page.getByRole('button',{name:'Save annotation'}).click();
 await page.locator('#reader').screenshot({path:path.join(root,'.local/plan-inline-review.png')});
 await page.locator('[data-close=reader]').click();
 assert.equal(await page.locator('#chat-plan-links .has-comments').count(),1);assert.ok((await page.locator('#chat-comment-notice').textContent()).includes('1 annotation'));assert.ok(await page.locator('#chat-approve').isDisabled());
 await page.locator('[data-close=process-chat]').click();await page.locator('#attention-open').click();assert.equal(await page.locator('#chat-plan-links .has-comments').count(),1);
 await page.getByRole('button',{name:'Open tasks',exact:true}).click();await page.locator('#reader-comment-count').filter({hasText:'1 annotation'}).waitFor();
 await selectParagraph();await page.locator('#reader-comment').fill('Also cover a failed attempt.');await page.getByRole('button',{name:'Save annotation'}).click();
 await page.locator('#reader-comment-count').filter({hasText:'2 annotations'}).waitFor();
 assert.equal(await page.locator('#chat-plan-links .has-comments').count(),2);assert.ok((await page.locator('#chat-comment-notice').textContent()).includes('2 files'));
 await page.locator('.reader-comment-card:not(:disabled)').click();await page.locator('#reader-comment-delete').click();await page.locator('#reader-comment-count').filter({hasText:'1 annotation'}).waitFor();
 assert.equal(await page.locator('#chat-plan-links .has-comments').count(),1);
 await selectParagraph();await page.locator('#reader-comment').fill('Also cover a failed attempt.');await page.getByRole('button',{name:'Save annotation'}).click();
 await page.locator('[data-close=reader]').click();await page.getByRole('button',{name:'Open plan',exact:true}).click();
 await page.locator('#reader-comment-count').filter({hasText:'2 annotations'}).waitFor();assert.ok(await page.locator('#reader-markdown .r6o-span-highlight-layer').count()>0);
 await page.locator('.reader-comment-card').filter({hasText:'keyboard operation.'}).click();assert.equal(await page.locator('#reader-comment').inputValue(),'Please also check small displays and keyboard operation.');await page.locator('#reader-comment-cancel').click();
 await page.locator('#reader-submit').click();await page.locator('#reader-error').filter({hasText:'Plan revision outdated'}).waitFor();assert.equal(writes.length,1);assert.equal(await page.locator('.reader-comment-card').count(),2);
 for(const width of [839,390,320]){
  await page.setViewportSize({width,height:854});assert.ok(await page.locator('#reader').evaluate(e=>e.scrollWidth<=e.clientWidth));
  await selectParagraph();await page.waitForFunction(()=>document.activeElement?.id==='reader-comment');
  const field=await page.locator('#reader-comment').boundingBox();assert.ok(field.y>=0&&field.y+field.height<=854,'Focused comment field must be in view');
  const popup=await page.locator('#reader-comment-form').boundingBox(),text=await page.locator('#reader-markdown p').first().boundingBox();
  assert.ok(popup.x>=0&&popup.x+popup.width<=width&&popup.y>=0&&popup.y+popup.height<=854,'Comment editor stays inside the viewport');
  const verticalGap=Math.max(0,popup.y-text.y-text.height,text.y-popup.y-popup.height);
  assert.ok(verticalGap<=12,'Comment editor stays next to the selected text');
  await page.locator('#reader').screenshot({path:path.join(root,'.local/plan-comment-popover-'+width+'.png')});
  await page.keyboard.press('End');await page.keyboard.type(' Type right away.');assert.ok((await page.locator('#reader-comment').inputValue()).endsWith(' Type right away.'));
  await page.locator('#reader-comment-cancel').click();
 }
 await page.locator('#reader').screenshot({path:path.join(root,'.local/plan-inline-mobile.png')});
 reject=false;await page.locator('#reader-submit').click();await page.locator('#reader').waitFor({state:'hidden'});
 assert.equal(writes.length,2);assert.ok(writes[1].feedback.includes('Passage: The password page should be easy to read on mobile devices.'));assert.ok(writes[1].feedback.includes('openspec/test/tasks.md'));assert.ok(writes[1].feedback.includes('Also cover a failed attempt.'));
 assert.equal(await page.evaluate(()=>Object.keys(sessionStorage).filter(k=>k.startsWith('factory-plan-review:')).length),0);
 await page.setViewportSize({width:1473,height:955});await page.locator('#factory-hall a[aria-label="Approval"]').click();await page.locator('#process-view').click();await page.getByRole('button',{name:'Open plan',exact:true}).click();await page.locator('#reader-markdown h1').waitFor();assert.ok(await page.locator('#reader-submit').isHidden());
 await page.locator('[data-close=reader]').click();await page.locator('[data-close=process-chat]').click();await page.locator('#attention-open').click();
 // Comments made through the file dialog update the approval and survive a rejected revision.
 await page.locator('#chat-files').click();await page.locator('#chat-files-list button').first().click();await page.locator('#reader-markdown h1').waitFor();
 await selectParagraph();await page.keyboard.type('Please check the contrast ratio.');await page.keyboard.press('Enter');await page.locator('#reader-comment-form').waitFor({state:'hidden'});
 await page.locator('[data-close=reader]').click();assert.equal(await page.locator('#chat-files-list .has-comments').count(),1);await page.locator('[data-close=run-files]').click();
 await page.reload();await page.locator('#attention-open').click();assert.equal(await page.locator('#chat-plan-links .has-comments').count(),1);assert.ok(await page.locator('#chat-approve').isDisabled());
 for(const width of [1473,390,320]){
  await page.setViewportSize({width,height:955});await page.locator('#chat-revise-options').click();assert.ok(await page.locator('#chat-revise-menu').isVisible());
  assert.ok(await page.locator('#process-chat').evaluate(e=>e.scrollWidth<=e.clientWidth),'Compact approval fits '+width);
  const menu=await page.locator('#chat-revise-menu').boundingBox();assert.ok(menu.x>=0&&menu.x+menu.width<=width,'Revision options fit '+width);
  await page.locator('#process-chat').screenshot({path:path.join(root,'.local/approval-comments-'+width+'.png')});
  await page.keyboard.press('Escape');assert.ok(await page.locator('#process-chat').isVisible());assert.ok(await page.locator('#chat-revise-menu').isHidden());
 }
 await page.locator('#chat-revise-options').click();await page.locator('#chat-revise-with-comment').click();await page.waitForFunction(()=>document.activeElement?.id==='chat-feedback');
 await page.locator('#chat-feedback').fill('Also explain the error message.');reject=true;await page.locator('#chat-revise-send').click();await page.locator('#chat-error').filter({hasText:'Plan revision outdated'}).waitFor();
 assert.equal(writes.length,3);assert.ok(writes[2].feedback.includes('Please check the contrast ratio.'));assert.ok(writes[2].feedback.includes('Also explain the error message.'));assert.equal(await page.locator('#chat-plan-links .has-comments').count(),1);assert.ok(await page.locator('#chat-approve').isDisabled());
 reject=false;await page.locator('#chat-revise-send').click();await page.locator('#process-chat').waitFor({state:'hidden'});assert.equal(writes.length,4);assert.equal(await page.evaluate(()=>sessionStorage.getItem('factory-plan-review:review:digest-v1')),null);
 // A plain revision sends the saved annotations without an extra comment field.
 await page.locator('#attention-open').click();await page.getByRole('button',{name:'Open plan',exact:true}).click();await selectParagraph();await page.keyboard.type('Send saved annotation only.');await page.keyboard.press('Enter');await page.locator('#reader-comment-form').waitFor({state:'hidden'});await page.locator('[data-close=reader]').click();
 await page.locator('#chat-revise').click();await page.locator('#process-chat').waitFor({state:'hidden'});assert.equal(writes.length,5);assert.ok(writes[4].feedback.includes('Send saved annotation only.'));
 // Drafts from another plan digest never mark or block the current approval.
 await page.locator('#attention-open').click();await page.getByRole('button',{name:'Open plan',exact:true}).click();await selectParagraph();await page.keyboard.type('Old plan revision.');await page.keyboard.press('Enter');await page.locator('#reader-comment-form').waitFor({state:'hidden'});await page.locator('[data-close=reader]').click();
 run.approval_digest='digest-v2';await page.reload();await page.locator('#attention-open').click();assert.equal(await page.locator('#chat-plan-links .has-comments').count(),0);assert.ok(await page.locator('#chat-comment-notice').isHidden());assert.ok(await page.locator('#chat-approve').isEnabled());
 // If content changes within a draft, reopening invalidates those stale annotations.
 await page.getByRole('button',{name:'Open plan',exact:true}).click();await selectParagraph();await page.keyboard.type('Is removed when the content changes.');await page.keyboard.press('Enter');await page.locator('#reader-comment-form').waitFor({state:'hidden'});await page.locator('[data-close=reader]').click();assert.equal(await page.locator('#chat-plan-links .has-comments').count(),1);
 planContent=plan+'\n\nNew paragraph.';await page.getByRole('button',{name:'Open plan',exact:true}).click();await page.locator('#reader-comment-count').filter({hasText:'0 annotations'}).waitFor();await page.locator('[data-close=reader]').click();assert.equal(await page.locator('#chat-plan-links .has-comments').count(),0);assert.ok(await page.locator('#chat-comment-notice').isHidden());assert.ok(await page.locator('#chat-approve').isEnabled());
 await page.locator('#chat-approve').click();await page.locator('#process-chat').waitFor({state:'hidden'});assert.equal(writes.length,6);assert.equal(writes[5].action,'approve');assert.equal(writes[5].feedback,'');
 run.artifact_store='local';run.plan_snapshot={files:['ticket.txt','cases/mobile/empty.md']};
 await page.reload();await page.locator('#attention-open').click();
 assert.deepEqual(await page.locator('#chat-plan-links button').allTextContents(),run.plan_snapshot.files);
 assert.equal(await page.locator('#chat-plan-links button').last().getAttribute('data-path'),run.spec_path+'/cases/mobile/empty.md');
 assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
 console.log('Approval and inline review passed: separate files/changes dialogs, file-load retry, document dots and combined counts, reload and deletion, compact revision dropdown, collected annotations plus optional feedback, failed decisions retain drafts, plain revision, safe approval, digest isolation, content invalidation; safe Markdown, anchored comments, Enter/Shift+Enter/IME, desktop/mobile; no real jobs.');
}finally{await browser.close();await new Promise(r=>server.close(r));}})().catch(e=>{console.error(e);process.exit(1)});

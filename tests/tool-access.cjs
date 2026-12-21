const assert=require('node:assert/strict');

exports.decisions=async(page,detail)=>{
 const original=detail.run,viewport=page.viewportSize();
 // GIVEN an actionable request and repeated denials WHEN reviewing it THEN the exact decision binding travels back.
 const request={id:'gate-one',digest:'a'.repeat(64),tool:'shell',preview:'npm run test\n  <b>literal</b> '+'x'.repeat(120),can_allow:true,can_remember:true};
 detail.run={...original,state:'needs_input',stage:'specify',human_request:{kind:'tool',station:'specify',step_id:'1',summary:'Check tool permission',questions:[]},
  tool_request:request,tool_events:Array.from({length:2},()=>({stage:'specify',tool:'shell',decision:'deny',preview:'npm run test'}))};
 const dialog=page.locator('#process-chat');
 await page.getByRole('button',{name:'Review tool →'}).click();
 assert.equal(await dialog.locator('.tool-preview').textContent(),request.preview);
 await dialog.locator('.tool-history summary').click();
 await dialog.getByText(/was denied 2 times/).waitFor();
 for(const width of [1440,390,320]){
  await page.setViewportSize({width,height:800});
  assert.ok(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth),'Tool request overflow at '+width);
 }
 await dialog.getByLabel('Instructions for the agent').fill('Use test data');
 await dialog.getByRole('button',{name:'Allow once'}).click();
 await dialog.waitFor({state:'hidden'});
 assert.deepEqual(detail.answer,{action:'tool_once',question_id:'gate-one',digest:request.digest,feedback:'Use test data'});
 // GIVEN a stale open dialog WHEN a different request arrives THEN stale approvals cannot be applied.
 await page.locator('#attention-open').click();
 detail.run.tool_request={...request,id:'gate-two',digest:'b'.repeat(64),can_allow:false,can_remember:false};
 await dialog.getByText(/no longer current/).waitFor();
 assert.ok(await dialog.getByRole('button',{name:'Allow once'}).isDisabled());
 await page.keyboard.press('Escape');
 await page.locator('#attention-open').click();
 assert.equal(await dialog.getByRole('button',{name:/^Allow/}).count(),0);
 await dialog.getByRole('button',{name:'Deny and continue'}).click();
 await dialog.waitFor({state:'hidden'});
 assert.equal(detail.answer.action,'tool_deny');
 assert.equal(detail.answer.question_id,'gate-two');
 delete detail.answer;
 detail.run=original;
 await page.setViewportSize(viewport);
};

exports.editor=async(page,read)=>{
 // GIVEN an open shell WHEN limiting tools THEN only the available actions can receive a rule.
 await page.getByRole('tab',{name:'Skills & inputs'}).click();
 const policy=page.locator('.tool-policy');
 const viewport=page.viewportSize();
 await policy.waitFor();
 for(const width of [1440,390,320]){
  await page.setViewportSize({width,height:800});
  assert.ok(await policy.evaluate(el=>el.scrollWidth<=el.clientWidth),'Tool editor overflow at '+width);
 }
 await page.setViewportSize(viewport);
 await policy.getByLabel('Shell').selectOption('ask');
 await page.locator('.skill-form input[value="checks.test"]').check();
 assert.equal(await policy.getByLabel('Shell').count(),0);
 await policy.getByLabel('checks.test').selectOption('ask');
 await policy.getByLabel('Unknown tool').selectOption('pause');
 await page.getByRole('button',{name:'Save selection'}).click();
 await page.getByRole('button',{name:'Approve and save in Git',exact:true}).click();
 await page.getByText(/Selection for Implement saved/).waitFor();
 assert.deepEqual(read().selection,{tools:['checks.test'],tool_policy:{'checks.test':'ask',unknown:'pause'}});
};

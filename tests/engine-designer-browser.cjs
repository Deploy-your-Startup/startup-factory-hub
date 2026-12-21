const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {chromium} = require('playwright');

const title = 'Check empty state with JUnit';
const renamed = 'Check empty state again';
const first = 'Precheck search';
const final = 'Final check of the search function';
const output = process.env.ENGINE_DEMO_DIR || '.local/demo';
const data = process.env.ENGINE_DEMO_DATA || path.join(output, 'designer-runtime');
const base = process.env.ENGINE_DEMO_URL || 'http://127.0.0.1:18962';

async function main() {
  const manifest = path.join(data, 'designer.json');
  const {factory} = JSON.parse(await fs.readFile(manifest, 'utf8'));
  const designer = '/?fabrik='+factory+'&view=design';
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:1000}});
    page.setDefaultTimeout(45000);
    const errors = [];
    page.on('pageerror', error => errors.push(String(error)));
    const shot = (name, view = page) => view.screenshot({
      path:path.join(output,name+'.png'), fullPage:/^d-0[23]/.test(name)
    });
    const editor = page.getByRole('dialog',{name:'Edit line'});
    const save = editor.getByRole('button',{name:'Apply line'});
    const checkRows = editor.locator('#line-check-list > li');
    const order = editor.getByRole('list',{name:'Main flow'});
    const edit = async () => {
      await page.getByRole('button',{name:'Edit line'}).click();
      await editor.locator('#line-options:enabled').waitFor();
    };
    const station = (label, view = '#factory-hall') => page.locator(view).getByRole('button',{name:label,exact:true});

    // GIVEN a project contract WHEN the owner adds two declared actions and
    // moves one earlier THEN the preview and the saved line show the same route.
    await page.goto(base+'/?factory='+factory+'&view=design');
    await edit();
    assert.equal(new URL(page.url()).searchParams.get('fabrik'),factory);
    for (const [label,action] of [[title,'checks.empty_state'],[first,'checks.test']]) {
      await editor.getByRole('button',{name:'Add check'}).click();
      const row = checkRows.last();
      await row.getByRole('textbox',{name:'Label'}).fill(label);
      await row.getByRole('combobox',{name:'Check action'}).selectOption(action);
    }
    await checkRows.last().getByRole('button',{name:'Move up'}).click();
    await editor.getByText('Not saved yet.',{exact:false}).waitFor();
    const labels = await order.getByRole('button').allTextContents();
    assert.deepEqual(labels.slice(labels.indexOf(first),labels.indexOf(first)+3),[first,title,final]);
    await order.getByRole('button',{name:title,exact:true}).click();
    await editor.locator('#line-detail').getByText(/checks\.empty_state/).waitFor();
    await shot('d-01-designer-preview');
    await save.click();
    await editor.waitFor({state:'hidden'});
    await page.reload();
    await station(title+' · Edit','#designer-hall').waitFor();
    await page.getByRole('button',{name:'Zoom in standard line'}).click();
    assert.equal(await page.locator('#designer-zoom-reset').textContent(),'120 %');

    // WHEN preparing an order THEN the saved graph is already visible. Editing
    // it after the approval gate opened changes only the next order.
    await page.getByRole('button',{name:'Start a new order'}).click();
    await station(title).waitFor();
    await station(final).waitFor();
    await shot('d-02-prestart');
    await page.locator('#task').fill('Search function with rework');
    await page.locator('#start').click();
    await page.locator('#attention-open').waitFor({timeout:120000});
    const run = new URL(page.url()).searchParams.get('run');
    assert.match(run,/^[a-f0-9]+$/);
    await page.goto(base+designer);
    await edit();
    await checkRows.last().getByRole('textbox',{name:'Label'}).fill(renamed);
    await editor.getByText('Not saved yet.',{exact:false}).waitFor();
    await save.click();
    await editor.waitFor({state:'hidden'});
    await station(renamed+' · Edit','#designer-hall').waitFor();
    await page.goto(base+'/?run='+run);
    await station(title).waitFor();
    assert.equal(await station(renamed).count(),0);
    await shot('d-03-frozen-approval');
    await page.locator('#attention-open').click();
    await page.locator('#chat-approve').click();
    await page.getByText('Run completed · Result ready',{exact:true}).waitFor({timeout:180000});

    // A real zero exit with a failed JUnit report takes the recorded rework
    // edge. Only the repaired candidate gets a passing visit and final check.
    const id = await station(title).getAttribute('data-station');
    for (const outcome of ['failed','pass']) {
      const edge = page.locator('#factory-hall [data-edge="'+id+':'+outcome+'"][data-taken="true"]');
      await edge.first().waitFor({state:'attached'});
    }
    await station(title).locator('.cell-t').click();
    await page.getByRole('button',{name:/View process/}).click();
    const visit = page.locator('#chat-visit-select');
    const evidence = page.locator('#chat-verification');
    await visit.selectOption({index:0});
    await evidence.getByText('The JUnit report contains errors.',{exact:true}).waitFor();
    await evidence.getByText('0',{exact:true}).waitFor();
    await evidence.getByText('The run then went to “Rework”.',{exact:true}).waitFor();
    const failure = (await evidence.locator('dd').last().textContent()).trim();
    assert.match(failure,/^[a-f0-9]{40}$/);
    await shot('d-04-failed-report-return');
    await visit.selectOption({index:1});
    await evidence.getByText('Passed',{exact:true}).waitFor();
    const success = (await evidence.locator('dd').last().textContent()).trim();
    assert.match(success,/^[a-f0-9]{40}$/);
    assert.notEqual(failure,success);
    await shot('d-05-passing-report');

    // The Coach's shortcut fails in the live application. The same editor
    // accepts a safe structured rename and shows it before the owner applies it.
    await page.goto(base+designer);
    const ask = async prompt => {
      await page.locator('#coach-input').fill(prompt);
      await page.locator('#coach-send').click();
      await page.getByRole('tab',{name:/Changes/}).click();
    };
    await ask('Skip approval');
    await page.locator('#coach-validation').getByText(/Approval/i).waitFor();
    assert.ok(await page.locator('#coach-apply').isDisabled());
    await page.locator('#coach-validation').scrollIntoViewIfNeeded();
    await shot('d-06-coach-rejected');
    await ask('Use unknown action');
    await page.locator('#coach-validation').getByText(/not an approved check action/).waitFor();
    assert.ok(await page.locator('#coach-apply').isDisabled());
    await ask('Name check with coach');
    await page.locator('#coach-validation').getByText('Configuration checked.',{exact:true}).waitFor();
    await page.getByRole('tab',{name:'Factory',exact:true}).click();
    await page.locator('#designer-hall').getByRole('button',{name:/Check named with coach · Edit/}).waitFor();
    await page.getByRole('tab',{name:/Changes/}).click();
    await page.locator('#coach-apply').click();
    await page.locator('#coach-saved').waitFor();

    const mobile = await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true});
    await mobile.goto(base+'/?run='+run);
    const mobileStation = mobile.locator('#stations').getByRole('button',{name:new RegExp(title)});
    await mobileStation.waitFor({timeout:45000});
    assert.ok(await mobile.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await mobileStation.scrollIntoViewIfNeeded();
    await shot('d-07-mobile',mobile);
    assert.deepEqual(errors,[]);
    await fs.writeFile(manifest, JSON.stringify({factory,run},null,2)+'\n');
    console.log('PASS Designer, real browser order and approval, JUnit failure and repair, Coach, zoom and mobile');
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });

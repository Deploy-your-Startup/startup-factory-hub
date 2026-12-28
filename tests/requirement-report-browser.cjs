const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const readline = require('node:readline');
const path = require('node:path');
const fs = require('node:fs/promises');

const root = path.resolve(__dirname, '..');
const python = process.env.FACTORY_TEST_PYTHON ||
  path.join(process.env.VIRTUAL_ENV || path.join(root,'.venv'),'bin','python');

async function demo() {
  const child = spawn(python, ['tests/native/requirement_demo.py'], {
    cwd:root, env:{...process.env,PYTHONPATH:root,TEST_LINE_REVIEW:'1'}, stdio:['ignore','pipe','inherit'], detached:true,
  });
  const reader = readline.createInterface({input:child.stdout});
  let file;
  try {
    for await (const line of reader) {
      if (line.startsWith('http://127.0.0.1:')) return {child, url:line, file};
      file = line;
    }
  } catch (error) {
    if (child.exitCode === null) process.kill(-child.pid, 'SIGTERM');
    throw error;
  }
  throw new Error('Demo process did not produce a URL.');
}

async function exercise(browser, url, evidence, width) {
  const page = await browser.newPage({viewport:{width,height:width < 500 ? 844 : 1000}, reducedMotion:'reduce'});
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  try {
    // GIVEN a real local run with a successful verification and two stored evaluations
    await page.goto(url);
    const engineer = page.getByRole('dialog', {name:'Factory Engineer'});
    await page.getByRole('button', {name:'Factory Engineer'}).click();
    await engineer.getByText('SEARCH-EMPTY', {exact:true}).waitFor();
    // WHEN the engineer clicks outside the modal, THEN focus returns to its opener.
    await page.mouse.click(2, 2);
    await engineer.waitFor({state:'hidden',timeout:2000});
    await page.getByRole('button', {name:'Factory Engineer'}).click();
    await engineer.getByText('SEARCH-EMPTY', {exact:true}).waitFor();
    await engineer.getByRole('heading', {name:'Across project orders'}).waitFor();
    await engineer.getByText('Benchmark results').click();
    assert.match(await engineer.innerText(), /min linked percent/);
    await engineer.getByText('Station details across this order').click();
    await engineer.getByText(/^implement · .* visits/).first().click();
    assert.match(await engineer.innerText(), /calls measured/);
    await engineer.getByText('Line versions · excluding trials').click();
    assert.ok(await engineer.locator('table').isHidden());
    await engineer.getByText('Compare run evidence and usage').click();
    assert.match(await engineer.innerText(), /1 \/ 2/);
    assert.match(await engineer.innerText(), /Order history/);
    assert.match(await engineer.innerText(), /Scenarios in passing JUnit tests/);
    assert.ok(await engineer.evaluate(el => el.scrollWidth <= el.clientWidth));
    await engineer.getByText('Benchmark results').scrollIntoViewIfNeeded();
    await page.screenshot({path:path.join(evidence, 'engineer-' + width + '.png')});
    await engineer.getByRole('button', {name:'Prepare agent request'}).click();
    await page.locator('#coach-input').waitFor();
    assert.match(await page.locator('#coach-input').inputValue(), /factory-interface.yaml/);
    await page.keyboard.press('Escape');
    // WHEN the owner asks for a conversation review THEN only a confirmed passage counts as a problem.
    await page.getByRole('button', {name:'Factory Engineer'}).click();
    await engineer.getByRole('button', {name:'Review conversation'}).click();
    assert.match(await page.locator('#coach-input').inputValue(), /recorded conversation/);
    await page.locator('#coach-send').click();
    const findings = page.getByRole('region', {name:'Conversation findings'});
    await findings.getByRole('heading', {name:'1 problem with a confirmed passage'}).waitFor();
    assert.equal(await findings.locator('blockquote').first().isVisible(), true);
    await findings.locator('summary').click();
    await findings.getByText('The cited passage was not found in the recording.').waitFor();
    assert.ok(await page.locator('#factory-coach').evaluate(el => el.scrollWidth <= el.clientWidth));
    const cause = page.getByRole('region', {name:'Cause'});
    await cause.getByText('Report for the Factory Hub').click();
    await cause.getByText('Nothing was sent.', {exact:false}).waitFor();
    assert.match(await cause.locator('pre').textContent(), /^# Answer is dropped\n[^]*Run `demo-search`/);
    assert.ok(await page.locator('#factory-coach').evaluate(el => el.scrollWidth <= el.clientWidth));
    await cause.scrollIntoViewIfNeeded();
    await page.screenshot({path:path.join(evidence, 'cause-' + width + '.png')});
    await findings.locator('h3').scrollIntoViewIfNeeded();
    await page.screenshot({path:path.join(evidence, 'conversation-' + width + '.png')});
    await page.keyboard.press('Escape');
    // WHEN the cause lies in the Hub THEN the owner gets a report and the line remembers the finding.
    await page.getByRole('button', {name:'Factory Engineer'}).click();
    await engineer.getByText(/^Earlier improvements of this line/).click();
    await engineer.getByText(/Factory Hub defect · Advice only/).first().waitFor();
    assert.ok(await engineer.evaluate(el => el.scrollWidth <= el.clientWidth));
    await engineer.locator('.engineer-memory').scrollIntoViewIfNeeded();
    await page.screenshot({path:path.join(evidence, 'memory-' + width + '.png')});
    await page.keyboard.press('Escape');
    const open = page.getByRole('button', {name:'Requirement evidence'});
    // WHEN the owner opens the report from the completed run
    await open.click();
    const dialog = page.getByRole('dialog', {name:'Requirement evidence'});
    await dialog.getByText('Synthetic sample data').waitFor();
    // THEN the separate view preserves the actual facts and both scenario verdicts.
    await dialog.getByText('Run data', {exact:true}).click();
    assert.equal(await dialog.getByText('checks.test · Exit code 0', {exact:true}).isVisible(), true);
    await dialog.getByText('Run data', {exact:true}).click();
    assert.equal(await dialog.getByText('Evaluation rule · 1 test assigned · 1 open · 0 contradictions · 0 unknown',
      {exact:true}).count(), 1);
    assert.equal(await dialog.getByRole('article').count(), 1);
    await dialog.getByText(/Other scenarios/).click();
    const match = dialog.getByRole('article').filter({hasText:'SEARCH-MATCH'});
    const empty = dialog.getByRole('article').filter({hasText:'SEARCH-EMPTY'});
    assert.equal(await match.getByText('Evaluation rule · Test assigned', {exact:true}).count(), 1);
    assert.equal(await match.getByText('fixture-verify / checks.test', {exact:true}).count(), 2);
    assert.match(await match.innerText(), /results\.xml · SEARCH-MATCH · PASSED/);
    assert.equal(await empty.getByText('Evaluation rule · Open', {exact:true}).count(), 1);
    assert.match(await empty.innerText(), /spec\.md:10/);
    assert.match(await match.innerText(), /test_search\.py:\d+/);
    const modelVerdict = match.getByText('Model verdict · Supported', {exact:true});
    assert.equal(await modelVerdict.count(), 1);
    assert.equal(await empty.getByText('Model verdict · Open', {exact:true}).count(), 1);
    assert.ok(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth));
    if (width < 500) await empty.scrollIntoViewIfNeeded();
    await page.screenshot({path:path.join(evidence, width < 500 ? 'report-mobile.png' : 'report-desktop.png')});
    await dialog.getByRole('combobox', {name:'Evaluation'}).selectOption({index:1});
    await modelVerdict.waitFor({state:'hidden'});
    await dialog.getByRole('button', {name:'Close'}).click();
    assert.equal(await dialog.isVisible(), false);
    assert.equal(await open.evaluate(el => el === document.activeElement), true);
    if (width > 500) {
      // A fresh model-free report is an independent write. Reopening retains earlier reports.
      await open.click();
      const calculate = dialog.getByRole('button', {name:'Evaluate locally now'});
      await calculate.click();
      await dialog.getByText('Local evaluation saved.').waitFor();
      assert.equal(await dialog.getByRole('option').count(), 3);
      assert.equal(await modelVerdict.isVisible(), false);
      await dialog.getByRole('button', {name:'Close'}).click();
      const endpoint = '**/jobs/run/p/f/factory/run_evaluations';
      const denied = await page.request.post(new URL('/api/w/requirement-demo/jobs/run/p/f/factory/run_evaluations', url).href,
        {data:{payload:JSON.stringify({run_id:'demo-search'})}});
      assert.equal(denied.status(), 401);
      await page.route(endpoint, route => route.abort());
      await open.click();
      await dialog.getByText('The evaluations are currently unavailable.').waitFor();
      await dialog.getByRole('button', {name:'Close'}).click();
      await page.unroute(endpoint);
      // A stopped run still exposes diagnosis while completed-only reports stay hidden.
      await page.evaluate(async () => {
        const {updateEngineer} = await import('/static/engineer.js');
        updateEngineer({id:'stopped-example',state:'stopped'}, async () => ({
          current:{state:'stopped',models:{},unresolved:[]}, findings:['Inspect the stop.']
        }));
      });
      await page.locator('#engineer-open').click();
      await engineer.getByText('Inspect the stop.').waitFor();
      assert.ok(await page.locator('#engineer-requirement-report').isHidden());
      assert.ok(await page.locator('#engineer-review-comparison').isHidden());
    }
    // GIVEN recurring planning stops WHEN previewing THEN the owner sees an unapplied Git diff.
    await page.goto(url.replace('demo-search', 'planning-1'));
    await page.locator('#engineer-open').click();
    await page.getByRole('button', {name:'Preview line improvements'}).click();
    await page.locator('#coach-change-state').filter({hasText:'Preview · not applied yet'}).waitFor();
    assert.match(await page.locator('#coach-yaml').textContent(), /stable finding IDs/);
    assert.ok(await page.locator('#coach-apply').isEnabled());
    assert.deepEqual(errors, []);
  } finally {
    await page.close();
  }
}

(async () => {
  const {child, url, file} = await demo();
  let browser;
  try {
    const evidence = path.resolve(root,'.local/demo');
    await fs.copyFile(file, path.join(evidence,'example-result.json'));
    browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
    const report = JSON.parse(await fs.readFile(file,'utf8'));
    assert.equal(report.facts.inventory_source, 'junit-scenario-ids');
    await exercise(browser, url, evidence, 390);
    await exercise(browser, url, evidence, 1440);
    console.log('PASS report entry, real saved judgments and provenance, history, focus, desktop and mobile');
  } finally {
    await browser?.close();
    if (child.exitCode === null) process.kill(-child.pid, 'SIGTERM');
  }
})().catch(error => { console.error(error); process.exitCode = 1; });

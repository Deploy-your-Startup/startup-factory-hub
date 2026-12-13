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
    cwd:root, env:{...process.env,PYTHONPATH:root}, stdio:['ignore','pipe','inherit'], detached:true,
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
    const open = page.getByRole('button', {name:'Anforderungsnachweise'});
    // WHEN the owner opens the report from the completed run
    await open.click();
    const dialog = page.getByRole('dialog', {name:'Anforderungsnachweise'});
    await dialog.getByText('Synthetische Beispieldaten').waitFor();
    // THEN the separate view preserves the actual facts and both scenario verdicts.
    await dialog.getByText('Laufdaten', {exact:true}).click();
    assert.equal(await dialog.getByText('checks.test · Exit-Code 0', {exact:true}).isVisible(), true);
    await dialog.getByText('Laufdaten', {exact:true}).click();
    assert.equal(await dialog.getByText('Bewertungsregel · 1 Test zugeordnet · 1 offen · 0 Widersprüche · 0 unbekannt',
      {exact:true}).count(), 1);
    const match = dialog.getByRole('article').filter({hasText:'SEARCH-MATCH'});
    const empty = dialog.getByRole('article').filter({hasText:'SEARCH-EMPTY'});
    assert.equal(await match.getByText('Bewertungsregel · Test zugeordnet', {exact:true}).count(), 1);
    assert.equal(await match.getByText('fixture-verify / checks.test', {exact:true}).count(), 2);
    assert.match(await match.innerText(), /results\.xml · SEARCH-MATCH · PASSED/);
    assert.equal(await empty.getByText('Bewertungsregel · Offen', {exact:true}).count(), 1);
    assert.match(await empty.innerText(), /spec\.md:10/);
    assert.match(await match.innerText(), /test_search\.py:\d+/);
    const modelVerdict = match.getByText('Modellurteil · Belegt', {exact:true});
    assert.equal(await modelVerdict.count(), 1);
    assert.equal(await empty.getByText('Modellurteil · Offen', {exact:true}).count(), 1);
    assert.ok(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth));
    if (width < 500) await empty.scrollIntoViewIfNeeded();
    await page.screenshot({path:path.join(evidence, width < 500 ? 'report-mobile.png' : 'report-desktop.png')});
    await dialog.getByRole('combobox', {name:'Auswertung'}).selectOption({index:1});
    await modelVerdict.waitFor({state:'hidden'});
    await dialog.getByRole('button', {name:'Schließen'}).click();
    assert.equal(await dialog.isVisible(), false);
    assert.equal(await open.evaluate(el => el === document.activeElement), true);
    if (width > 500) {
      // A fresh model-free report is an independent write. Reopening retains earlier reports.
      await open.click();
      const calculate = dialog.getByRole('button', {name:'Jetzt lokal auswerten'});
      await calculate.click();
      await dialog.getByText('Lokale Auswertung gespeichert.').waitFor();
      assert.equal(await dialog.getByRole('option').count(), 3);
      assert.equal(await modelVerdict.isVisible(), false);
      await dialog.getByRole('button', {name:'Schließen'}).click();
      const endpoint = '**/jobs/run/p/f/factory/run_evaluations';
      const denied = await page.request.post(new URL('/api/w/requirement-demo/jobs/run/p/f/factory/run_evaluations', url).href,
        {data:{payload:JSON.stringify({run_id:'demo-search'})}});
      assert.equal(denied.status(), 401);
      await page.route(endpoint, route => route.abort());
      await open.click();
      await dialog.getByText('Die Auswertungen sind gerade nicht verfügbar.').waitFor();
      await dialog.getByRole('button', {name:'Schließen'}).click();
      await page.unroute(endpoint);
    }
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

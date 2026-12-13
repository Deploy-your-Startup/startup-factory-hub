const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const readline = require('node:readline');
const path = require('node:path');
const fs = require('node:fs/promises');

const root = path.resolve(__dirname, '..');

async function demo() {
  const child = spawn(path.join(root,'.venv/bin/python'), ['tests/native/review_comparison_demo.py'], {
    cwd:root, env:{...process.env,PYTHONPATH:root}, stdio:['ignore','pipe','inherit'], detached:true,
  });
  const reader = readline.createInterface({input:child.stdout});
  let file;
  try {
    for await (const line of reader) {
      if (line.startsWith('http://127.0.0.1:')) return {child, url:line, file};
      file = line;
    }
    throw new Error('Review comparison demo did not produce a URL.');
  } catch (error) {
    if (child.exitCode === null) process.kill(-child.pid, 'SIGTERM');
    throw error;
  }
}

async function exercise(browser, url, evidence, width) {
  const mobile = width < 500;
  const page = await browser.newPage({viewport:{width,height:mobile ? 844 : 1000}, reducedMotion:'reduce'});
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  try {
    // GIVEN a completed search run from the real local server and the saved paired comparison
    await page.goto(url);
    await page.getByRole('button', {name:'Anforderungsnachweise'}).click();
    const baseline = page.getByRole('dialog', {name:'Anforderungsnachweise'});
    await baseline.locator('article').filter({hasText:'SEARCH-MATCH'})
      .getByRole('heading', {name:'Bewertungsregel · Test zugeordnet'}).waitFor();
    await baseline.locator('article').filter({hasText:'SEARCH-EMPTY'})
      .getByRole('heading', {name:'Bewertungsregel · Offen'}).waitFor();
    await baseline.getByRole('button', {name:'Schließen'}).click();
    const open = page.getByRole('button', {name:'Review-Varianten vergleichen'});
    // WHEN the owner opens the comparison and inspects actual scores and the independent probe
    await open.click();
    const dialog = page.getByRole('dialog', {name:'Review-Varianten vergleichen'});
    await dialog.getByText('Für echte Modelle liefert dieser Versuch keine empirische Aussage.', {exact:false}).waitFor();
    const behavior = dialog.getByRole('article', {name:'Fehlender Leerzustand'});
    const scoreOnly = dialog.getByRole('article', {name:'Schwache Prüfung für den Leerzustand'});
    const falseAlarm = dialog.getByRole('article', {name:'Leerzustand funktioniert bereits'});
    const unavailable = dialog.getByRole('article', {name:'Lokaler Modellausfall'});
    if (!mobile) {
      await page.screenshot({path:path.join(evidence, 'review-comparison-overview.png')});
    }

    // THEN the same live UI distinguishes better behavior, score only, false alarms and aborts.
    await behavior.getByText('Wiederholung 1 · Verhalten verbessert', {exact:true}).click();
    assert.match(await behavior.getByRole('region', {name:'Variante B'}).first().innerText(),
      /SEARCH-EMPTY · bestanden · Test zugeordnet/);
    await behavior.getByText('Wiederholung 1 · Verhalten verbessert', {exact:true}).click();

    await scoreOnly.getByText('Wiederholung 1 · Nur der Score steigt', {exact:true}).click();
    const scoreA = scoreOnly.getByRole('region', {name:'Variante A'}).first();
    const scoreB = scoreOnly.getByRole('region', {name:'Variante B'}).first();
    assert.match(await scoreA.innerText(), /1 \/ 2 mit JUnit-Markierung/);
    assert.match(await scoreB.innerText(), /2 \/ 2 mit JUnit-Markierung/);
    assert.match(await scoreB.innerText(), /SEARCH-EMPTY · fehlgeschlagen · Test zugeordnet/);
    assert.match(await scoreB.innerText(), /Kosten\s+unbekannt/);
    assert.match(await scoreB.innerText(), /Gesamtdauer\s+\d+,\d+ s/);
    assert.ok(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth));
    await scoreB.evaluate((el, block) => el.scrollIntoView({block}), mobile ? 'start' : 'end');
    await page.screenshot({path:path.join(evidence, mobile ? 'review-comparison-mobile.png' : 'review-comparison-desktop.png')});
    await scoreOnly.getByText('Wiederholung 1 · Nur der Score steigt', {exact:true}).click();

    await falseAlarm.getByText('Wiederholung 2 · Nur der Score steigt', {exact:true}).click();
    assert.match(await falseAlarm.getByRole('region', {name:'Variante B'}).last().innerText(), /Fehlalarme\s+1/);
    await unavailable.getByText('Wiederholung 1 · Vergleich abgebrochen', {exact:true}).click();
    assert.equal(await unavailable.getByText('Abbruch · Modellgegenstelle nicht verfügbar').filter({visible:true}).count(), 2);
    await dialog.getByRole('button', {name:'Schließen'}).click();
    assert.equal(await open.evaluate(el => el === document.activeElement), true);
    if (!mobile) {
      const endpoint = '/api/w/review-comparison-demo/jobs/run/p/f/factory/run_review_comparisons';
      const denied = await page.request.post(new URL(endpoint, url).href,
        {data:{payload:JSON.stringify({run_id:'demo-search'})}});
      assert.equal(denied.status(), 401);
    }
    // An old JUnit marker must never be presented as proof of the behavior.
    const legacy = JSON.parse(await fs.readFile(path.join(evidence,'review-comparison-result.json'), 'utf8'));
    delete legacy.candidate_revision;
    delete legacy.score_metric;
    legacy.rule.version = 1;
    const trial = legacy.tasks.find(task => task.id === 'score-only').pairs[0].arms.B;
    trial.judgments['SEARCH-EMPTY'].verdict = 'supported';
    await page.evaluate(async report => {
      const {updateReviewComparison} = await import('/static/review-comparison.js');
      updateReviewComparison({id:'historic',state:'completed'}, async () => [report]);
    }, legacy);
    await open.click();
    await dialog.getByText('Historischer Vergleich.', {exact:false}).waitFor();
    await scoreOnly.getByText('Wiederholung 1 · Nur der Score steigt', {exact:true}).click();
    assert.match(await scoreB.innerText(), /2 \/ 2 mit JUnit-Markierung/);
    assert.match(await scoreB.innerText(), /SEARCH-EMPTY · fehlgeschlagen · JUnit-Markierung vorhanden/);
    assert.doesNotMatch(await scoreB.innerText(), /belegt/);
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
    await fs.copyFile(file, path.join(evidence,'review-comparison-result.json'));
    browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
    await exercise(browser, url, evidence, 1440);
    await exercise(browser, url, evidence, 390);
    console.log('PASS real Factory comparison, score and held-out behavior, false alarm, abort, and access');
  } finally {
    await browser?.close();
    if (child.exitCode === null) process.kill(-child.pid, 'SIGTERM');
  }
})().catch(error => { console.error(error); process.exitCode = 1; });

const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require('playwright');

const local = process.env.ENGINE_SEARCH_LOCAL_DIR || path.resolve(__dirname, '../../.local/engine-search');
const base = new URL('http://127.0.0.1:' + (process.env.ENGINE_SEARCH_PORT || '18863'));
const station = 'Suchhinweis bei null Treffern prüfen';
const original = 'Leeren Zustand prüfen';
const verify = 'search_release_check';

async function visitProof(dialog, index, passed, screenshots) {
  const visits = dialog.getByRole('combobox', { name: 'Stationsbesuch auswählen' });
  await visits.selectOption({ index });
  const evidence = dialog.getByRole('region', { name: 'Prüfnachweise' });
  const image = path.join(screenshots, passed ? 'passed.png' : 'failed.png');
  const verdict = passed ? 'Bestanden' : 'Der JUnit-Bericht meldet Fehler.';
  await evidence.getByText(verdict, { exact: true }).waitFor();
  const text = await evidence.innerText();
  assert.match(text, /checks\.empty_state/);
  assert.match(text, /Exit-Code\s+0\b/);
  if (!passed) {
    await evidence.getByText('Danach ging der Lauf zu „Nacharbeit“.', { exact: true }).waitFor();
  }
  assert.ok(await dialog.locator('#chat-log').isHidden());
  assert.ok(await dialog.locator('#chat-result').isHidden());
  await dialog.screenshot({ path: image });
  const revision = text.match(/[a-f0-9]{40}/)?.[0];
  assert.ok(revision);
  return revision;
}

async function main() {
  const { paths, names } = JSON.parse(await fs.readFile(path.join(local, 'data/links.json'), 'utf8'));
  const screenshots = path.join(local, 'screenshots');
  await fs.mkdir(screenshots, { recursive: true, mode: 0o700 });
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    page.setDefaultTimeout(45000);
    const errors = [];
    const jobs = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('request', request => {
      const url = new URL(request.url());
      if (url.pathname.startsWith('/api/')) jobs.push(url);
    });

    // GIVEN the synthetic Hub WHEN following a factory from the board
    // THEN its designer, old attempt, current run and experiment share an overview.
    await page.goto(base.href);
    const board = page.getByRole('region', { name: 'Factory Hub' });
    const overview = page.locator('#factory-runs');
    const linkTo = (area, route) => area.locator('a[href="' + paths[route].slice(1) + '"]').first();
    await board.getByRole('link', { name: new RegExp(names.repair) }).click();
    await overview.waitFor();
    await page.screenshot({ path: path.join(screenshots, 'factory-overview.png') });
    await linkTo(overview, 'Prüfstation im Designer').click();
    const machine = page.locator('#designer-hall').getByRole('link', { name: station + ' bearbeiten' });
    await machine.waitFor();
    assert.equal(await machine.getAttribute('href'), '#configure-empty_state');
    await page.screenshot({ path: path.join(screenshots, 'designer.png') });
    await page.getByRole('button', { name: 'Linie bearbeiten' }).click();
    const editor = page.getByRole('dialog', { name: 'Linie bearbeiten' });
    const flow = editor.getByRole('list', { name: 'Hauptablauf' });
    await flow.getByRole('button', { name: station, exact: true }).click();
    await editor.locator('#line-detail').getByText(/checks\.empty_state/).waitFor();
    await editor.screenshot({ path: path.join(screenshots, 'designer-check.png') });
    await page.keyboard.press('Escape');

    await page.goBack();
    const prior = linkTo(overview, 'Früherer Versuch');
    assert.match(await prior.innerText(), /Versuch 1/);
    await prior.click();
    await page.locator('#factory-hall').getByRole('link', { name: original, exact: true }).waitFor();
    assert.equal(await page.locator('#factory-hall').getByRole('link', { name: station, exact: true }).count(), 0);
    await page.screenshot({ path: path.join(screenshots, 'previous-attempt.png') });

    await page.locator('#order-factory-link').click();
    const retry = linkTo(overview, 'Prüfstation und Nacharbeit');
    assert.match(await retry.innerText(), /Versuch 2/);
    await retry.click();
    const factory = page.locator('#factory-hall');
    const visited = factory.getByRole('link', { name: station, exact: true });
    await visited.waitFor();
    assert.equal(await factory.getByRole('link', { name: 'Suchfunktion abschließend prüfen', exact: true })
      .getAttribute('data-station'), verify);
    for (const outcome of ['failed', 'pass']) {
      await factory.locator('[data-edge="empty_state:' + outcome + '"][data-taken="true"]').first()
        .waitFor({ state: 'attached' });
    }
    assert.equal(await factory.getByRole('link', { name: 'Veröffentlichen', exact: true }).count(), 0);
    await page.screenshot({ path: path.join(screenshots, 'factory.png') });
    await visited.locator('.cell-t').click();
    await page.locator('#process-menu').getByRole('button', { name: /Prozess anschauen/ }).click();
    const dialog = page.getByRole('dialog', { name: station });
    const failed = await visitProof(dialog, 0, false, screenshots);
    const passed = await visitProof(dialog, 1, true, screenshots);
    assert.notEqual(failed, passed);
    await page.keyboard.press('Escape');

    const denied = await page.request.post(
      new URL('/api/w/factory-engine-search/jobs/run/p/f/factory/create_run_evaluation', base).href,
      { data: { payload: JSON.stringify({ run_id: new URL(page.url()).searchParams.get('run') }) } },
    );
    assert.equal(denied.status(), 401);
    await page.getByRole('button', { name: 'Anforderungsnachweise', exact: true }).click();
    const repaired = page.getByRole('dialog', { name: 'Anforderungsnachweise' });
    await repaired.getByRole('button', { name: 'Jetzt lokal auswerten' }).click();
    await repaired.getByText('Lokale Auswertung gespeichert.', { exact: true }).waitFor();
    await repaired.getByText('Laufdaten', { exact: true }).click();
    for (const [id, action, identifier] of [
      ['empty_state', 'checks.empty_state', 'SEARCH-EMPTY'],
      [verify, 'checks.test', 'SEARCH-MATCH'],
    ]) {
      const currentVisit = repaired.getByText(new RegExp('^' + id + ' · Prüfbesuch '));
      assert.match(await currentVisit.innerText(), new RegExp(passed));
      const evidence = repaired.locator('article').filter({ hasText: identifier });
      await evidence.getByRole('heading', { name: 'Bewertungsregel · Test zugeordnet' }).waitFor();
      assert.match(await evidence.innerText(), new RegExp(action.replace('.', '\\.')));
    }
    await repaired.screenshot({ path: path.join(screenshots, 'repaired-requirements.png') });
    await repaired.getByRole('button', { name: 'Schließen' }).click();
    await page.reload();
    await page.getByRole('button', { name: 'Anforderungsnachweise', exact: true }).click();
    await repaired.locator('article').filter({ hasText: 'SEARCH-EMPTY' })
      .getByRole('heading', { name: 'Bewertungsregel · Test zugeordnet' }).waitFor();
    await repaired.getByRole('button', { name: 'Schließen' }).click();

    await page.locator('#order-factory-link').click();
    await linkTo(overview, 'Produktexperiment entscheiden').click();
    const experiment = page.getByRole('region', { name: 'Produktexperiment' });
    const observations = experiment.locator('#experiment-measurements li');
    await observations.nth(1).waitFor();
    assert.match(await observations.nth(0).innerText(), /0 von 2 Versuchen mit Aktion · Zu wenige Daten/);
    assert.match(await observations.nth(1).innerText(), /3 von 10 Versuchen mit Aktion · Ziel erreicht/);
    await experiment.getByRole('button', { name: /Weitermachen und Lauf abschließen/ }).waitFor();
    await page.screenshot({ path: path.join(screenshots, 'experiment-decision.png') });

    // WHEN opening the completed proof run from the same Hub THEN the stored
    // reports show the same delivery revision and preserve the original run.
    await page.goto(base.href);
    await board.getByRole('link', { name: new RegExp(names.proof) }).click();
    await page.waitForURL(url => url.searchParams.has('fabrik') || url.searchParams.has('run'));
    if (new URL(page.url()).searchParams.has('fabrik')) {
      await linkTo(overview, 'Anforderungsnachweise').click();
    }
    await page.getByRole('button', { name: 'Anforderungsnachweise', exact: true }).click();
    const report = page.getByRole('dialog', { name: 'Anforderungsnachweise' });
    const match = report.locator('article').filter({ hasText: 'SEARCH-MATCH' });
    const empty = report.locator('article').filter({ hasText: 'SEARCH-EMPTY' });
    await match.getByRole('heading', { name: 'Bewertungsregel · Test zugeordnet' }).waitFor();
    await empty.getByRole('heading', { name: 'Bewertungsregel · Offen' }).waitFor();
    await report.getByText('Laufdaten', { exact: true }).click();
    await report.getByText('checks.test · Exit-Code 0', { exact: true }).waitFor();
    assert.match(await match.innerText(), /results\.xml/);
    assert.doesNotMatch(await empty.innerText(), /results\.xml/);
    const candidate = (await report.getByText(/^Ergebnis · /).innerText()).match(/[a-f0-9]{40}/)[0];
    await report.screenshot({ path: path.join(screenshots, 'requirements.png') });
    await report.getByRole('button', { name: 'Schließen' }).click();

    await page.getByRole('button', { name: 'Review-Varianten vergleichen' }).click();
    const comparison = page.getByRole('dialog', { name: 'Review-Varianten vergleichen' });
    await comparison.getByText('Versuchsaufbau und Review-Anweisungen', { exact: true }).click();
    const pinned = comparison.getByText(/^Lieferstand des Suchlaufs · /);
    assert.match(await pinned.innerText(), new RegExp(candidate));
    await comparison.getByText('Versuchsaufbau und Review-Anweisungen', { exact: true }).click();
    const behavior = comparison.getByRole('article', { name: 'Fehlender Leerzustand' });
    const scoreOnly = comparison.getByRole('article', { name: 'Schwache Prüfung für den Leerzustand' });
    const falseAlarm = comparison.getByRole('article', { name: 'Leerzustand funktioniert bereits' });
    const unavailable = comparison.getByRole('article', { name: 'Lokaler Modellausfall' });
    await behavior.getByText('Wiederholung 1 · Verhalten verbessert', { exact: true }).click();
    assert.match(await behavior.getByRole('region', { name: 'Variante B' }).first().innerText(),
      /SEARCH-EMPTY · bestanden · Test zugeordnet/);
    await behavior.getByText('Wiederholung 1 · Verhalten verbessert', { exact: true }).click();
    await scoreOnly.getByText('Wiederholung 1 · Nur der Score steigt', { exact: true }).click();
    const arm = scoreOnly.getByRole('region', { name: 'Variante B' }).first();
    assert.match(await arm.innerText(), /2 \/ 2 mit JUnit-Markierung/);
    assert.match(await arm.innerText(), /SEARCH-EMPTY · fehlgeschlagen · Test zugeordnet/);
    await comparison.screenshot({ path: path.join(screenshots, 'review-comparison.png') });
    await falseAlarm.getByText('Wiederholung 2 · Nur der Score steigt', { exact: true }).click();
    assert.match(await falseAlarm.getByRole('region', { name: 'Variante B' }).last().innerText(), /Fehlalarme\s+1/);
    await unavailable.getByText('Wiederholung 1 · Vergleich abgebrochen', { exact: true }).click();
    assert.equal(await unavailable.getByText('Abbruch · Modellgegenstelle nicht verfügbar').filter({ visible: true }).count(), 2);

    assert.equal(await page.evaluate(() => sessionStorage.getItem('factory-windmill-token')), null);
    assert.ok(jobs.some(url => url.pathname.endsWith('/run_evaluations')));
    assert.ok(jobs.some(url => url.pathname.endsWith('/create_run_evaluation')));
    assert.ok(jobs.some(url => url.pathname.endsWith('/run_review_comparisons')));
    assert.ok(jobs.every(url => url.origin === base.origin &&
      url.pathname.startsWith('/api/w/factory-engine-search/')));
    assert.deepEqual(errors, []);
    console.log('PASS one native Hub: designer, previous attempt, JUnit failure and rework, requirements, review comparison and experiment');
  } finally {
    await browser.close();
  }
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});

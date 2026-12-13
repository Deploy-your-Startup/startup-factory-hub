const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require('playwright');

const local = process.env.ENGINE_SEARCH_LOCAL_DIR || path.resolve(__dirname, '../../.local/engine-search');
const base = new URL('http://127.0.0.1:' + (process.env.ENGINE_SEARCH_PORT || '18863'));
const station = 'Leeren Zustand prüfen';

async function visitProof(page, dialog, index, exit, screenshots) {
  const visits = dialog.getByRole('combobox', { name: 'Stationsbesuch auswählen' });
  await visits.selectOption({ index });
  const evidence = dialog.getByRole('region', { name: 'Prüfnachweise' });
  const image = path.join(screenshots, exit === 0 ? 'passed.png' : 'failed.png');
  if (await evidence.isVisible()) {
    const verdict = exit === 0 ? 'Bestanden' : 'Der Prüfbefehl ist fehlgeschlagen.';
    await evidence.getByText(verdict, { exact: true }).waitFor();
    const text = await evidence.innerText();
    assert.match(text, /checks\.empty_state/);
    assert.match(text, new RegExp('Exit-Code\\s+' + exit + '\\b'));
    assert.ok(await dialog.locator('#chat-log').isHidden());
    assert.ok(await dialog.locator('#chat-result').isHidden());
    await dialog.screenshot({ path: image });
    const revision = text.match(/[a-f0-9]{40}/)?.[0];
    assert.ok(revision);
    return revision;
  }

  // Earlier Hub versions display the compact receipt from the same real visit in the reader.
  await dialog.getByRole('button', { name: /Stationsausgabe öffnen/ }).click();
  const body = page.locator('#reader-body').filter({ hasText: 'checks.empty_state' });
  await body.waitFor();
  const [check] = JSON.parse(await body.innerText()).checks;
  assert.equal(check.action, 'checks.empty_state');
  assert.equal(check.exit_code, exit);
  assert.match(check.revision, /^[a-f0-9]{40}$/);
  assert.ok(!Object.hasOwn(check, 'output'));
  await page.locator('#reader').screenshot({ path: image });
  await page.locator('[data-close=reader]').click();
  return check.revision;
}

async function main() {
  const { paths } = JSON.parse(await fs.readFile(path.join(local, 'data/links.json'), 'utf8'));
  const screenshots = path.join(local, 'screenshots');
  await fs.mkdir(screenshots, { recursive: true, mode: 0o700 });
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    const errors = [];
    const jobs = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('request', request => {
      const url = new URL(request.url());
      if (url.pathname.startsWith('/api/')) jobs.push(url);
    });

    await page.goto(new URL(paths['Prüfstation im Designer'], base).href);
    const machine = page.locator('#designer-hall').getByRole('link', { name: station + ' bearbeiten' });
    await machine.waitFor({ timeout: 30000 });
    assert.equal(await machine.getAttribute('href'), '#configure-empty_state');
    await page.screenshot({ path: path.join(screenshots, 'designer.png') });

    await page.goto(new URL(paths['Prüfstation und Nacharbeit'], base).href);
    const factory = page.locator('#factory-hall');
    const visited = factory.getByRole('link', { name: station, exact: true });
    await visited.waitFor({ timeout: 30000 });
    await page.screenshot({ path: path.join(screenshots, 'factory.png') });
    await visited.click();
    await page.locator('#process-menu').getByRole('button', { name: /Prozess anschauen/ }).click();
    const dialog = page.getByRole('dialog', { name: station });
    const failed = await visitProof(page, dialog, 0, 1, screenshots);
    const passed = await visitProof(page, dialog, 1, 0, screenshots);
    assert.notEqual(failed, passed);

    await page.goto(new URL(paths.Anforderungsnachweise, base).href);
    await page.getByRole('button', { name: 'Anforderungsnachweise', exact: true }).click({ timeout: 30000 });
    const report = page.getByRole('dialog', { name: 'Anforderungsnachweise' });
    const match = report.locator('article').filter({ hasText: 'SEARCH-MATCH' });
    const empty = report.locator('article').filter({ hasText: 'SEARCH-EMPTY' });
    await match.getByRole('heading', { name: 'Bewertungsregel · Belegt' }).waitFor();
    await empty.getByRole('heading', { name: 'Bewertungsregel · Offen' }).waitFor();
    await report.getByText('Laufdaten', { exact: true }).click();
    await report.getByText('checks.test · Exit-Code 0', { exact: true }).waitFor();
    assert.match(await match.innerText(), /results\.xml/);
    await report.screenshot({ path: path.join(screenshots, 'requirements.png') });

    if (paths['Produktexperiment entscheiden']) {
      await page.goto(new URL(paths['Produktexperiment entscheiden'], base).href);
      const experiment = page.getByRole('region', { name: 'Produktexperiment' });
      const observations = experiment.locator('#experiment-measurements li');
      await observations.nth(1).waitFor({ timeout: 30000 });
      assert.match(await observations.nth(0).innerText(), /0 von 2 Versuchen mit Aktion · Zu wenige Daten/);
      assert.match(await observations.nth(1).innerText(), /3 von 10 Versuchen mit Aktion · Ziel erreicht/);
      await experiment.getByRole('button', { name: /Weitermachen und Lauf abschließen/ }).waitFor();
      await page.screenshot({ path: path.join(screenshots, 'experiment-decision.png') });
    }

    assert.equal(await page.evaluate(() => sessionStorage.getItem('factory-windmill-token')), null);
    assert.ok(jobs.some(url => url.pathname.endsWith('/run_evaluations')));
    assert.ok(jobs.every(url => url.origin === base.origin &&
      url.pathname.startsWith('/api/w/factory-engine-search/')));
    assert.deepEqual(errors, []);
    console.log('PASS real Windmill UI: designer, failed/passed visits requirement report and available experiment decision');
  } finally {
    await browser.close();
  }
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});

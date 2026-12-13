const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require('playwright');

const local = path.resolve(__dirname, '../../.local/engine-search');
const base = new URL('http://127.0.0.1:' + (process.env.ENGINE_SEARCH_PORT || '18863'));
const station = 'Leeren Zustand prüfen';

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

    await page.goto(new URL(paths['Prüfstation im Designer'], base));
    const machine = page.locator('#designer-hall').getByRole('link', { name: station + ' bearbeiten' });
    await machine.waitFor({ timeout: 30000 });
    assert.equal(await machine.getAttribute('href'), '#configure-empty_state');
    await page.screenshot({ path: path.join(screenshots, 'designer.png') });

    await page.goto(new URL(paths['Prüfstation und Nacharbeit'], base));
    const factory = page.locator('#factory-hall');
    const visited = factory.getByRole('link', { name: station, exact: true });
    await visited.waitFor({ timeout: 30000 });
    await page.screenshot({ path: path.join(screenshots, 'factory.png') });
    await visited.click();
    await page.locator('#process-menu').getByRole('button', { name: /Prozess anschauen/ }).click();
    const dialog = page.getByRole('dialog', { name: station });
    const visits = dialog.getByRole('combobox', { name: 'Stationsbesuch auswählen' });
    const evidence = dialog.getByRole('region', { name: 'Prüfnachweise' });
    await visits.selectOption({ index: 0 });
    await evidence.getByText('Der Prüfbefehl ist fehlgeschlagen.', { exact: true }).waitFor();
    const failed = await evidence.innerText();
    assert.match(failed, /checks\.empty_state/);
    assert.match(failed, /Exit-Code\s+1\b/);
    assert.ok(await dialog.locator('#chat-log').isHidden());
    const failedRevision = failed.match(/[a-f0-9]{40}/)?.[0];
    assert.ok(failedRevision);
    await dialog.screenshot({ path: path.join(screenshots, 'failed.png') });

    await visits.selectOption({ index: 1 });
    await evidence.getByText('Bestanden', { exact: true }).waitFor();
    const passed = await evidence.innerText();
    assert.match(passed, /Exit-Code\s+0\b/);
    assert.match(passed, /[a-f0-9]{40}/);
    assert.ok(!passed.includes(failedRevision));
    assert.ok(await dialog.locator('#chat-result').isHidden());
    await dialog.screenshot({ path: path.join(screenshots, 'passed.png') });

    await page.goto(new URL(paths.Anforderungsnachweise, base));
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

    assert.equal(await page.evaluate(() => sessionStorage.getItem('factory-windmill-token')), null);
    assert.ok(jobs.some(url => url.pathname.endsWith('/run_evaluations')));
    assert.ok(jobs.every(url => url.origin === base.origin &&
      url.pathname.startsWith('/api/w/factory-engine-search/')));
    assert.deepEqual(errors, []);
    console.log('PASS real Windmill UI: designer, failed/passed visits and requirement report');
  } finally {
    await browser.close();
  }
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});

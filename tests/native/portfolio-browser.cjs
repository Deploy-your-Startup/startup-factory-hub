// Real authenticated surface after importing a portfolio with the pilot CLI.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(__dirname, '../..');
(async () => {
  const data = process.env.FACTORY_DATA || path.join(root, '.local/compose');
  const catalog = JSON.parse(fs.readFileSync(path.join(data, 'portfolio.json'), 'utf8'));
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH || undefined});
  try {
    const page = await browser.newPage({viewport: {width: 390, height: 844}});
    const errors = [];
    page.on('pageerror', err => errors.push(err.message));
    const token = fs.readFileSync(path.join(data, 'native-ui-token'), 'utf8').trim();
    await page.goto((process.env.FACTORY_LIVE_URL || 'http://127.0.0.1:8787') + '/#token=' + encodeURIComponent(token));
    await page.getByRole('button', {name: /^Ideenwerkstatt ·/}).click();
    assert.equal(await page.locator('#portfolio-idea-list li').count(), catalog.ideas.length);
    await page.getByRole('dialog').getByRole('button', {name: 'Schließen'}).click();
    await page.getByRole('button', {name: 'Ideenstrecke ansehen'}).click();
    assert.equal(await page.locator('#portfolio-hall .hall-station').count(), Object.keys(catalog.discovery.stations).length);
    await page.getByRole('dialog').getByRole('button', {name: 'Schließen'}).click();
    for (const hall of catalog.halls) {
      await page.getByRole('link', {name: hall.name + ' · Produktionsstrecke ansehen', exact:true}).click();
      assert.equal(await page.locator('#portfolio-line-title').textContent(), hall.name);
      assert.equal(await page.locator('#portfolio-hall .hall-station').count(), Object.keys(hall.line.stations).length);
      const link = page.locator('#portfolio-hall .hall-station').first();
      await link.focus();
      await link.press('Enter');
      assert.ok(await page.locator('#portfolio-station').textContent());
      await page.getByRole('dialog').getByRole('button', {name: 'Schließen'}).click();
    }
    assert.deepEqual(errors, []);
    console.log('PASS portfolio discovery, ideas and all imported production lines');
  } finally { await browser.close(); }
})().catch(err => {console.error(err); process.exitCode = 1;});

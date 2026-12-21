const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {chromium} = require('playwright');

async function main() {
  const output = process.env.ENGINE_DEMO_DIR || '.local/demo';
  const data = process.env.ENGINE_DEMO_DATA || path.join(output, 'runtime');
  const {factory, repair} = JSON.parse(await fs.readFile(path.join(data, 'engine-demo/routes.json'), 'utf8'));
  const base = process.env.ENGINE_DEMO_URL || 'http://127.0.0.1:8892';
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH || undefined});
  try {
    const page = await browser.newPage({viewport: {width: 1440, height: 1100}});
    const errors = [];
    page.on('pageerror', error => errors.push(String(error)));

    // GIVEN the real factory WHEN opening its designer THEN the declared machine is clickable.
    await page.goto(base + '/?fabrik=' + factory + '&view=design');
    const machine = page.locator('#designer-hall').getByRole('button', {name: 'Check empty state · Edit'});
    await machine.waitFor({timeout: 30000});
    await page.locator('#coach-input:enabled').waitFor({state: 'attached'});
    assert.equal(await machine.getAttribute('data-station'), 'empty_state');
    assert.equal(await machine.getAttribute('data-short'), 'Check empty …');
    await page.screenshot({path: path.join(output, 'preview.png'), fullPage: true});
    await page.locator('#designer-line:enabled').waitFor();
    await machine.press('Enter');
    await page.locator('#designer-properties-title').getByText('Check empty state',{exact:true}).waitFor();

    // WHEN opening the completed real run THEN both visits belong to the same machine.
    await page.goto(base + '/?run=' + repair);
    const visited = page.locator('#factory-hall').getByRole('button', {name: 'Check empty state'});
    await visited.waitFor({timeout: 30000});
    assert.equal(await visited.getAttribute('data-station'), 'empty_state');
    for (const outcome of ['failed', 'pass']) {
      await page.locator('#factory-hall [data-edge="empty_state:' + outcome + '"][data-taken="true"]').first().waitFor({state: 'attached'});
    }
    await page.screenshot({path: path.join(output, 'run.png'), fullPage: true});
    await visited.click();
    const menu = page.locator('#process-menu');
    // GIVEN a custom check, WHEN selecting the earlier visit, THEN follow its recorded edge.
    await menu.getByText('Taken · Successful', {exact:true}).waitFor();
    await menu.locator('#visit-choice').selectOption({index:0});
    await menu.getByText('Taken · Failed', {exact:true}).waitFor();
    assert.match(await menu.locator('#visit-in').innerText(), /Input revision/);
    assert.match(await menu.locator('#visit-out').innerText(), /checks.empty_state/);
    await menu.getByRole('tab', {name:'Settings'}).click();
    assert.ok(await menu.locator('#run-model').isHidden());
    await menu.getByRole('button', {name: /View process/}).click();
    const visits = page.locator('#chat-visit-select');
    await visits.waitFor();
    assert.match(await visits.locator('option').first().textContent(), /Visit 1 · Failed/);
    assert.match(await visits.locator('option').last().textContent(), /Visit 2 · Passed|Visit 2 · Done/);
    assert.equal(await visits.evaluate(el => el.selectedIndex), 0);
    const proof = page.locator('#chat-verification');
    await proof.getByRole('heading', {name:'checks.empty_state'}).waitFor();
    await proof.getByText('The check command failed.').waitFor();
    await proof.getByText('1', {exact:true}).waitFor();
    assert.match(await proof.textContent(), /Revision[a-f0-9]{40}/);
    assert.ok(await page.locator('#chat-result').isHidden());
    await page.screenshot({path: path.join(output, 'failed-visit.png'), fullPage: true});
    await visits.selectOption({index: 1});
    await proof.getByText('0', {exact: true}).waitFor();
    assert.deepEqual(errors, []);
    console.log('PASS real browser designer, clickable machine and failed/passed visits');
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });

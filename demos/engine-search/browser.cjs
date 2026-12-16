const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require('playwright');

const local = process.env.ENGINE_SEARCH_LOCAL_DIR || path.resolve(__dirname, '../../.local/engine-search');
const base = new URL('http://127.0.0.1:' + (process.env.ENGINE_SEARCH_PORT || '18863'));
const station = 'Check search hint with zero matches';
const original = 'Check empty state';
const verify = 'search_release_check';

async function visitProof(dialog, index, passed, screenshots) {
  const visits = dialog.getByRole('combobox', { name: 'Choose station visit' });
  await visits.selectOption({ index });
  const evidence = dialog.getByRole('region', { name: 'Check evidence' });
  const image = path.join(screenshots, passed ? 'passed.png' : 'failed.png');
  const verdict = passed ? 'Passed' : 'The JUnit report contains errors.';
  await evidence.getByText(verdict, { exact: true }).waitFor();
  const text = await evidence.innerText();
  assert.match(text, /checks\.empty_state/);
  assert.match(text, /Exit code\s+0\b/);
  if (!passed) {
    await evidence.getByText('The run then went to “Rework”.', { exact: true }).waitFor();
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
    await linkTo(overview, 'Check station in the designer').click();
    const machine = page.locator('#designer-hall').getByRole('link', { name: station + ' · Edit' });
    await machine.waitFor();
    assert.equal(await machine.getAttribute('href'), '#configure-empty_state');
    await page.screenshot({ path: path.join(screenshots, 'designer.png') });
    await page.getByRole('button', { name: 'Edit line' }).click();
    const editor = page.getByRole('dialog', { name: 'Edit line' });
    const flow = editor.getByRole('list', { name: 'Main flow' });
    await flow.getByRole('button', { name: station, exact: true }).click();
    await editor.locator('#line-detail').getByText(/checks\.empty_state/).waitFor();
    await editor.screenshot({ path: path.join(screenshots, 'designer-check.png') });
    await page.keyboard.press('Escape');

    await page.goBack();
    const prior = linkTo(overview, 'Earlier attempt');
    assert.match(await prior.innerText(), /Attempt 1/);
    await prior.click();
    await page.locator('#factory-hall').getByRole('link', { name: original, exact: true }).waitFor();
    assert.equal(await page.locator('#factory-hall').getByRole('link', { name: station, exact: true }).count(), 0);
    await page.screenshot({ path: path.join(screenshots, 'previous-attempt.png') });

    await page.locator('#order-factory-link').click();
    const retry = linkTo(overview, 'Check station and rework');
    assert.match(await retry.innerText(), /Attempt 2/);
    await retry.click();
    const factory = page.locator('#factory-hall');
    const visited = factory.getByRole('link', { name: station, exact: true });
    await visited.waitFor();
    assert.equal(await factory.getByRole('link', { name: 'Final check of the search function', exact: true })
      .getAttribute('data-station'), verify);
    for (const outcome of ['failed', 'pass']) {
      await factory.locator('[data-edge="empty_state:' + outcome + '"][data-taken="true"]').first()
        .waitFor({ state: 'attached' });
    }
    assert.equal(await factory.getByRole('link', { name: 'Publish', exact: true }).count(), 0);
    await page.screenshot({ path: path.join(screenshots, 'factory.png') });
    await visited.locator('.cell-t').click();
    await page.locator('#process-menu').getByRole('button', { name: /View process/ }).click();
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
    await page.getByRole('button', { name: 'Requirement evidence', exact: true }).click();
    const repaired = page.getByRole('dialog', { name: 'Requirement evidence' });
    await repaired.getByRole('button', { name: 'Evaluate locally now' }).click();
    await repaired.getByText('Local evaluation saved.', { exact: true }).waitFor();
    await repaired.getByText('Run data', { exact: true }).click();
    for (const [id, action, identifier] of [
      ['empty_state', 'checks.empty_state', 'SEARCH-EMPTY'],
      [verify, 'checks.test', 'SEARCH-MATCH'],
    ]) {
      const currentVisit = repaired.getByText(new RegExp('^' + id + ' · Check visit '));
      assert.match(await currentVisit.innerText(), new RegExp(passed));
      const evidence = repaired.locator('article').filter({ hasText: identifier });
      await evidence.getByRole('heading', { name: 'Evaluation rule · Test assigned' }).waitFor();
      assert.match(await evidence.innerText(), new RegExp(action.replace('.', '\\.')));
    }
    await repaired.screenshot({ path: path.join(screenshots, 'repaired-requirements.png') });
    await repaired.getByRole('button', { name: 'Close' }).click();
    await page.reload();
    await page.getByRole('button', { name: 'Requirement evidence', exact: true }).click();
    await repaired.locator('article').filter({ hasText: 'SEARCH-EMPTY' })
      .getByRole('heading', { name: 'Evaluation rule · Test assigned' }).waitFor();
    await repaired.getByRole('button', { name: 'Close' }).click();

    await page.locator('#order-factory-link').click();
    await linkTo(overview, 'Decide product experiment').click();
    const experiment = page.getByRole('region', { name: 'Product experiment' });
    const observations = experiment.locator('#experiment-measurements li');
    await observations.nth(1).waitFor();
    assert.match(await observations.nth(0).innerText(), /0 of 2 trials with the action · Not enough data/);
    assert.match(await observations.nth(1).innerText(), /3 of 10 trials with the action · Goal reached/);
    await experiment.getByRole('button', { name: /Continue and complete run/ }).waitFor();
    await page.screenshot({ path: path.join(screenshots, 'experiment-decision.png') });

    // WHEN opening the completed proof run from the same Hub THEN the stored
    // reports show the same delivery revision and preserve the original run.
    await page.goto(base.href);
    await board.getByRole('link', { name: new RegExp(names.proof) }).click();
    await page.waitForURL(url => url.searchParams.has('fabrik') || url.searchParams.has('run'));
    if (new URL(page.url()).searchParams.has('fabrik')) {
      await linkTo(overview, 'Requirement evidence').click();
    }
    await page.getByRole('button', { name: 'Requirement evidence', exact: true }).click();
    const report = page.getByRole('dialog', { name: 'Requirement evidence' });
    const match = report.locator('article').filter({ hasText: 'SEARCH-MATCH' });
    const empty = report.locator('article').filter({ hasText: 'SEARCH-EMPTY' });
    await match.getByRole('heading', { name: 'Evaluation rule · Test assigned' }).waitFor();
    await empty.getByRole('heading', { name: 'Evaluation rule · Open' }).waitFor();
    await report.getByText('Run data', { exact: true }).click();
    await report.getByText('checks.test · Exit code 0', { exact: true }).waitFor();
    assert.match(await match.innerText(), /results\.xml/);
    assert.doesNotMatch(await empty.innerText(), /results\.xml/);
    const candidate = (await report.getByText(/^Result · /).innerText()).match(/[a-f0-9]{40}/)[0];
    await report.screenshot({ path: path.join(screenshots, 'requirements.png') });
    await report.getByRole('button', { name: 'Close' }).click();

    await page.getByRole('button', { name: 'Compare review variants' }).click();
    const comparison = page.getByRole('dialog', { name: 'Compare review variants' });
    await comparison.getByText('Experiment setup and review instructions', { exact: true }).click();
    const pinned = comparison.getByText(/^Delivery revision of the search run · /);
    assert.match(await pinned.innerText(), new RegExp(candidate));
    await comparison.getByText('Experiment setup and review instructions', { exact: true }).click();
    const behavior = comparison.getByRole('article', { name: 'Missing empty state' });
    const scoreOnly = comparison.getByRole('article', { name: 'Weak check for the empty state' });
    const falseAlarm = comparison.getByRole('article', { name: 'Empty state already works' });
    const unavailable = comparison.getByRole('article', { name: 'Local model failure' });
    await behavior.getByText('Repetition 1 · Behavior improved', { exact: true }).click();
    assert.match(await behavior.getByRole('region', { name: 'Variant B' }).first().innerText(),
      /SEARCH-EMPTY · passed · Test assigned/);
    await behavior.getByText('Repetition 1 · Behavior improved', { exact: true }).click();
    await scoreOnly.getByText('Repetition 1 · Only the score increases', { exact: true }).click();
    const arm = scoreOnly.getByRole('region', { name: 'Variant B' }).first();
    assert.match(await arm.innerText(), /2 \/ 2 with JUnit marker/);
    assert.match(await arm.innerText(), /SEARCH-EMPTY · failed · Test assigned/);
    await comparison.screenshot({ path: path.join(screenshots, 'review-comparison.png') });
    await falseAlarm.getByText('Repetition 2 · Only the score increases', { exact: true }).click();
    assert.match(await falseAlarm.getByRole('region', { name: 'Variant B' }).last().innerText(), /False positives\s+1/);
    await unavailable.getByText('Repetition 1 · Comparison cancelled', { exact: true }).click();
    assert.equal(await unavailable.getByText('Cancelled · Model endpoint unavailable').filter({ visible: true }).count(), 2);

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

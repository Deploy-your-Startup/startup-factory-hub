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
    for (const hall of catalog.halls) {
      if (!(await page.locator('#workspace-drawer').isVisible())) await page.locator('#drawer-toggle').click();
      const edit = page.getByRole('button', {name: hall.name + ' · Edit factory', exact: true});
      await edit.waitFor({timeout: 15000});
      assert.equal(await edit.count(), 1);
      await edit.click();
      await page.locator('#designer-new-order').click();
      await page.locator('#task').waitFor();
      const connection = await page.locator('#composer-project').innerText();
      assert.ok(connection.startsWith('Order for ' + hall.name + ' · ' + hall.name), connection);
      await page.locator('.wordmark').click();
    }
    await page.getByRole('button', {name: /^Idea workshop ·/}).click();
    assert.equal(await page.locator('#portfolio-idea-list li').count(), catalog.ideas.length);
    const scroll = await page.locator('#portfolio-idea-list').evaluate(list => {
      const dialog = list.closest('dialog'), close = dialog.querySelector('button');
      const top = close.getBoundingClientRect().top, outside = window.scrollY;
      list.scrollTop = list.scrollHeight;
      return {fixed: close.getBoundingClientRect().top === top, outside: window.scrollY === outside,
              scrollable: list.scrollHeight > list.clientHeight, moved: list.scrollTop > 0,
              fits: list.scrollWidth <= list.clientWidth};
    });
    assert.ok(scroll.fixed && scroll.outside && scroll.fits);
    if (catalog.ideas.length > 30) assert.ok(scroll.scrollable && scroll.moved);
    await page.getByRole('dialog').getByRole('button', {name: 'Close'}).click();
    await page.getByRole('button', {name: 'View idea line'}).click();
    assert.equal(await page.locator('#portfolio-hall .hall-station').count(), Object.keys(catalog.discovery.stations).length);
    await page.getByRole('button', {name: '← All factories'}).click();
    assert.equal(await page.locator('#home-campus .campus-plot[data-project]').count(), catalog.halls.length);
    let lineAccessVerified = false;
    async function selectHall(name) {
      const plot = page.locator('#home-campus a.campus-plot[data-project=' + JSON.stringify(name) + ']');
      const target = await plot.getAttribute('href');
      await plot.click();
      if (target.endsWith('&view=runs')) {
        const overview = page.locator('#factory-runs');
        await overview.waitFor();
        assert.equal(await overview.locator('#runs-title').innerText(), name);
        const standard = overview.locator('#runs-edit');
        const experiment = overview.getByRole('link', {name: /^Product experiment/});
        const portfolio = overview.getByRole('link', {name: /^Portfolio line/});
        const research = overview.getByRole('link', {name: /^Idea development/});
        const offersResearch = await research.isVisible();
        const lines = await overview.locator('#production-lines .production-line:visible strong').allTextContents();
        assert.deepEqual(lines.sort(), [
          offersResearch ? 'Idea development' : 'Portfolio line', 'Product experiment', 'Standard line',
        ].sort());
        if (!lineAccessVerified) {
          await standard.click();
          await page.locator('#designer-title').filter({hasText: name}).waitFor();
          await page.goBack();
          await overview.waitFor();
          await experiment.click();
          await page.getByRole('region', {name: 'Product experiment'})
            .getByRole('button', {name: /^Start product experiment/}).waitFor();
          await page.goBack();
          await overview.waitFor();
          lineAccessVerified = true;
        }
        await (offersResearch ? overview.getByRole('button', {name: 'Review order', exact: true}) : portfolio)
          .click();
        return new URL(page.url()).search;
      }
      return target;
    }
    for (const hall of catalog.halls) {
      const boardUrl = page.url();
      const target = await selectHall(hall.name);
      if (target.startsWith('?lauf=')) {
        await page.locator('#portfolio-report[open]').waitFor();
        assert.equal(new URL(page.url()).search, target);
        await page.keyboard.press('Escape');
        await page.waitForURL(boardUrl);
        continue;
      }
      await page.waitForFunction(() => !document.querySelector('#home-page').hidden ? false :
        !document.querySelector('#portfolio-line').hidden || !!document.querySelector('main').dataset.runId);
      if (await page.locator('#portfolio-line').isHidden()) {
        const runId = await page.locator('main').getAttribute('data-run-id');
        assert.ok(runId);
        assert.equal(await page.locator('#factory-heading').textContent(), hall.name);
        await page.locator('.wordmark').click();
        continue;
      }
      await page.getByRole('heading', {name:hall.name, exact:true}).waitFor();
      assert.equal(await page.locator('dialog[open]').count(), 0);
      assert.ok(await page.locator('#home-page').isHidden());
      assert.equal(await page.locator('#portfolio-line-title').textContent(), hall.name);
      assert.equal(await page.locator('#portfolio-hall .hall-station').count(), Object.keys(hall.line.stations).length);
      if (hall.name === process.env.FACTORY_TEST_ORDER_PROJECT) {
        const latest = path.join(data, 'portfolio-latest', hall.name + '.json');
        const prior = fs.existsSync(latest) && JSON.parse(fs.readFileSync(latest)).job;
        await page.getByRole('button', {name:'Start run'}).click();
        await page.waitForFunction(() => /Windmill is starting|Windmill is executing/.test(document.querySelector('#portfolio-receipt').textContent));
        await page.waitForFunction(() => /Intake check passed|Plan review completed/.test(document.querySelector('#portfolio-receipt').textContent), null, {timeout:1860000});
        const receipt = JSON.parse(fs.readFileSync(latest));
        assert.notEqual(receipt.job, prior);
        assert.ok(['ready','passed','findings'].includes(receipt.outcome));
        assert.ok(fs.existsSync(path.join(data, 'portfolio-runs', receipt.job + '.json')));
      }
      await page.getByRole('button', {name:'Zoom in production line'}).click();
      assert.equal(await page.locator('#portfolio-zoom-reset').textContent(), '120 %');
      await page.getByRole('button', {name:'Fit production line'}).click();
      assert.ok(await page.locator('#portfolio-source').isHidden());
      const link = page.locator('#portfolio-hall .hall-station').first();
      await link.focus();
      await link.press('Enter');
      assert.ok(await page.locator('#portfolio-station').textContent());
      assert.ok(await page.locator('#portfolio-executor').textContent());
      assert.equal(await link.getAttribute('data-selected'), 'true');
      assert.equal(await page.locator('#portfolio-hall [data-selected=true]').count(), 1);
      await page.getByRole('button', {name: '← All factories'}).click();
    }
    if (process.env.FACTORY_TEST_STANDARD_PROJECT) {
      await selectHall(process.env.FACTORY_TEST_STANDARD_PROJECT);
      await page.locator('#portfolio-details summary').click();
      await page.getByRole('button', {name:'Design standard line'}).click();
      await page.locator('#designer-chat-host #coach-preview[aria-busy="false"]').waitFor({state:'attached'});
      await page.locator('#designer-home').click();
      await selectHall(process.env.FACTORY_TEST_STANDARD_PROJECT);
      await page.getByRole('button', {name:'New order on the standard line'}).click();
      await page.waitForFunction(() => document.activeElement?.id === 'task');
      assert.ok(await page.locator('#composer').isVisible());
      if (await page.locator('#composer-provider').isVisible()) {
        await page.locator('#composer-provider').click();
        await page.locator('#provider-dialog[open]').waitFor();
      }
    }
    if (process.env.FACTORY_TEST_REVIEW_JOB) {
      const job = process.env.FACTORY_TEST_REVIEW_JOB;
      const receipt = JSON.parse(fs.readFileSync(path.join(data, 'portfolio-runs', job + '.json')));
      const measured = receipt.assessment.usage;
      assert.equal(measured.total, measured.input + measured.output);
      assert.ok(measured.total > 0);
      await page.goto((process.env.FACTORY_LIVE_URL || 'http://127.0.0.1:8787') + '/?lauf=' + job);
      await page.locator('#report-stations button').first().waitFor();
      assert.ok(await page.locator('#report-metrics').isHidden());
      await page.getByText('Usage and run details').click();
      await page.locator('#report-metrics strong').first().waitFor();
      assert.equal(await page.locator('#report-metrics strong').first().textContent(), new Intl.NumberFormat('en-GB').format(measured.total));
      assert.ok((await page.locator('#report-stations').innerText()).includes(receipt.assessment.model));
      await page.locator('#report-stations').getByRole('button',{name:'Review order'}).click();
      await page.locator('#report-trace').getByRole('button',{name:'Order ↗',exact:true}).click();
      assert.ok((await page.locator('#reader-body').innerText()).trim().length > 0);
      await page.locator('#reader').press('Escape');
      await page.locator('#report-stations').getByRole('button',{name:/Plan review/}).click();
      await page.locator('#report-trace').getByRole('button',{name:'Station result ↗'}).click();
      assert.equal(JSON.parse(await page.locator('#reader-body').innerText()).assessment.usage.total, measured.total);
      await page.locator('#reader').press('Escape');
      assert.ok((await page.locator('#report-identity').textContent()).includes(job));
    }
    assert.ok(lineAccessVerified, 'A linked factory must expose all production lines');
    assert.deepEqual(errors, []);
    console.log('PASS portfolio discovery, ideas and all imported production lines');
  } finally { await browser.close(); }
})().catch(err => {console.error(err); process.exitCode = 1;});

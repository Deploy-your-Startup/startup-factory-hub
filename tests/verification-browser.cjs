// Render the public payloads of executed Hub visits through the real native UI adapter.
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const http = require('node:http');
const path = require('node:path');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const { install } = require('./native/fixture.cjs');

const root = path.resolve(__dirname, '..');
const demo = path.join(root, '.local/demo');
const reasons = {
  exit: 'Der Prüfbefehl ist fehlgeschlagen.',
  failed: 'Der JUnit-Bericht meldet Fehler.',
  invalid: 'Der JUnit-Bericht ist ungültig.',
  stale: 'Der JUnit-Bericht stammt aus einem früheren Schritt.',
  skipped: 'Der JUnit-Bericht enthält keine ausgeführten Tests.',
  missing: 'Der vereinbarte JUnit-Bericht fehlt.',
  mutated: 'Der Checkout weicht vom vorgesehenen Commit ab.',
  retry: 'Bestanden',
};

const contentTypes = {
  '.html': 'text/html', '.css': 'text/css', '.mjs': 'text/javascript',
  '.js': 'text/javascript', '.svg': 'image/svg+xml', '.png': 'image/png',
};

async function main() {
  const { state, runs } = JSON.parse(await fs.readFile(path.join(demo, 'verification.json'), 'utf8'));
  const server = http.createServer(async (req, res) => {
    const url = new URL(req.url, 'http://localhost');
    const file = path.join(root, url.pathname === '/' ? 'static/index.html' : url.pathname);
    if (!file.startsWith(path.join(root, 'static') + path.sep)) {
      res.writeHead(404).end();
      return;
    }
    try {
      const bytes = await fs.readFile(file);
      res.setHeader('Content-Type', contentTypes[path.extname(file)] || 'application/octet-stream');
      res.end(bytes);
    } catch {
      res.writeHead(404).end();
    }
  });
  const show = process.argv[2] === '--show';
  const cases = show ? [process.argv[3] || 'failed'] : Object.keys(reasons);
  let browser;
  try {
    await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
    browser = await chromium.launch({ headless: !show, executablePath: process.env.CHROMIUM_PATH, args: ['--no-sandbox'] });
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const details = Object.fromEntries(Object.values(runs).map(detail => [detail.run.id, detail]));
    await install(page, route => {
      const { pathname } = new URL(route.request().url());
      if (pathname === '/api/state') return route.fulfill({ json: state });
      if (pathname === '/api/health') return route.fulfill({ json: { windmill: 'connected' } });
      if (pathname.startsWith('/api/runs/')) return route.fulfill({ json: details[pathname.split('/')[3]] });
      return route.fulfill({ json: {} });
    });
    await page.addInitScript(() => sessionStorage.setItem('factory-windmill-token', 'local-verification-browser'));
    for (const name of cases) {
      const detail = runs[name];
      assert.ok(detail, 'Unknown demo case: ' + name);
      const visit = detail.steps.find(visit => visit.stage === 'verify');
      const [proof] = visit.result.checks;
      await page.goto('http://127.0.0.1:' + server.address().port + '/?run=' + detail.run.id);
      const station = page.getByRole('link', { name: detail.run.configuration.flow.stations.verify.label, exact: true });
      await station.click();
      await page.locator('#process-view').click();
      const dialog = page.getByRole('dialog', { name: detail.run.configuration.flow.stations.verify.label });
      const evidence = dialog.getByRole('region', { name: 'Prüfnachweise' });
      await evidence.getByText(reasons[name], { exact: true }).waitFor();
      const text = await evidence.innerText();
      assert.match(text, /checks\.test/);
      assert.match(text, new RegExp('Exit-Code\\s+' + (name === 'exit' ? '1' : '0')));
      assert.ok(text.includes('junit.xml') && text.includes(proof.revision));
      assert.ok(await dialog.locator('#chat-log').isHidden() && await dialog.locator('#chat-result').isHidden());
      assert.doesNotMatch(await dialog.innerText(), /DEMO-(PRIVATE|XML|UNFILTERED)/);
      if (name === 'retry') {
        const previous = runs.exit.steps.find(visit => visit.stage === 'verify').result.checks[0].revision;
        assert.ok(!text.includes(previous));
      } else {
        assert.match(text, /Prüfung korrigieren|neuen Versuch|erneut/);
      }
      if (!show) await dialog.screenshot({ path: path.join(demo, 'verification-' + name + '.png') });
      if (!show && name === 'failed') {
        await page.setViewportSize({ width: 320, height: 860 });
        assert.ok(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth));
        await dialog.screenshot({ path: path.join(demo, 'verification-failed-mobile.png') });
        await page.setViewportSize({ width: 1440, height: 1000 });
      }
    }
    assert.deepEqual(errors, []);
    if (show) await new Promise(resolve => browser.once('disconnected', resolve));
    else console.log('Verification detail passed for ' + cases.join(', '));
  } finally {
    await browser?.close();
    server.close();
  }
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});

// Run against a loopback-only Factory with local access enabled.
const assert = require('node:assert/strict');
const {chromium} = require('playwright');
const {spawn} = require('node:child_process');
const {once} = require('node:events');

(async () => {
  const local = process.env.FACTORY_LIVE_URL || 'http://127.0.0.1:8787';
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH || undefined});
  const normal = spawn(process.execPath, ['scripts/serve-ui.mjs'], {
    env: {...process.env, HOST:'127.0.0.1', PORT:'8877', FACTORY_LOCAL_UI_KEY_FILE:''}, stdio:['ignore','pipe','inherit']
  });
  try {
    await once(normal.stdout, 'data');
    const page = await browser.newPage();
    await page.goto('http://127.0.0.1:8877/');
    await page.locator('#auth-wall').waitFor({state:'visible'});
    await page.close();
    for (let visit = 0; visit < 2; visit++) {
      const session = await browser.newContext();
      const page = await session.newPage();
      await page.goto(local);
      await page.waitForFunction(() => document.getElementById('health')?.textContent.includes('Windmill verbunden'));
      assert.ok(await page.locator('#auth-wall').isHidden());
      assert.equal(await page.evaluate(() => sessionStorage.getItem('factory-windmill-token')), null);
      const restricted = await page.evaluate(async () => {
        const {workspace} = await (await fetch('/factory-config.json')).json();
        return (await fetch('/api/w/' + workspace + '/variables/list', {headers:{'X-Factory-Local':'1'}})).status;
      });
      assert.equal(restricted, 403);
      await session.close();
    }
    console.log('PASS passwordless Factory in two fresh sessions and normal login with local mode disabled');
  } finally { normal.kill(); await browser.close(); }
})().catch(err => {console.error(err); process.exitCode = 1;});

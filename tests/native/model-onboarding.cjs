const assert = require('node:assert/strict');
const {chromium} = require('playwright');

(async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH || undefined});
  try {
    const page = await browser.newPage();
    await page.goto((process.env.FACTORY_LIVE_URL || 'http://127.0.0.1:8787') + '/?setup=model');
    const picker = page.locator('#setup-provider');
    await picker.waitFor();
    assert.equal(await picker.inputValue(), '');
    assert.equal(await page.locator('#browser-login-start').isVisible(), false);
    for (const [provider, protocol] of [
      ['anthropic', 'anthropic'], ['openrouter', 'openai'], ['ollama', 'openai'], ['openai', 'responses'], ['custom', 'openai']
    ]) {
      await picker.selectOption(provider);
      assert.equal(await page.locator('#provider-form [name=protocol]').inputValue(), protocol);
      assert.ok(await page.locator('#provider-form [name=model]').isVisible());
    }
    assert.equal(await page.locator('#provider-form [name=base_url]').inputValue(), '');
    await picker.selectOption('chatgpt');
    assert.ok(await page.locator('#browser-login-start').isVisible());
    assert.equal(await page.locator('#provider-form').isVisible(), false);
    console.log('PASS provider-neutral onboarding and all connection choices');
  } finally { await browser.close(); }
})().catch(err => {console.error(err); process.exitCode = 1;});

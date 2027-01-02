const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const fixture = require('./native/fixture.cjs');

const root = path.resolve(__dirname, '..');
const origin = 'http://research.test';
const project = 'Garden';
const job = 'c9874124-681b-4cc7-99d7-951612f49fb4';
const pageUrl = origin + '/?fabrik=' + project + '&linie=ideen';
const failure = "Docker Sandboxes (sbx) is missing from the local worker's PATH.";
const [flow, research] = JSON.parse(execFileSync(path.join(root, '.venv/bin/python'), ['-c', `
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from windmill_factory import core, portfolio_runs
from windmill_factory.errors import ActionError
from windmill_factory.portfolio_storage import save

with TemporaryDirectory() as directory:
    core.DATA = Path(directory)
    save(core.DATA / "discovery-runs" / "${job}.json", {
        "job": "${job}", "project": "${project}", "outcome": "failed",
        "started": "2026-01-01T10:00:00Z", "finished": "2026-01-01T10:00:03Z",
        "error": ${JSON.stringify(failure)},
    })
    flow = yaml.safe_load(Path("windmill_factory/legacy-v1.yaml").read_text())
    try:
        report = portfolio_runs.report("${job}")
    except ActionError as error:
        report = {"error": error.detail, "status": error.status_code}
    print(json.dumps([flow, report]))
`], {cwd:root,encoding:'utf8'}));
const line = {entry:'research',spine:['research'],stations:{
  research:{label:'Find feature ideas',uses:'sprowi.discovery',crew:'ai',on:{}}
}};
const state = {
  factories:[],runs:[],projects:[],chats:[],factory:flow,stations:flow.stations,
  provider:null,model_providers:[],windmill:{configured:true},project_registry:{connected:false},
  portfolio:{ideas:[],discovery:line,discovery_runs:[{
    job,project,outcome:'failed',error:failure,started:'2026-01-01T10:00:00Z'
  }],halls:[{name:project,line,runs:[],receipt:null}]}
};

async function exercise(browser, viewport) {
  const page = await browser.newPage({viewport});
  page.setDefaultTimeout(7500);
  await page.route(origin+'/**', route => {
    const url = new URL(route.request().url());
    const file = url.pathname === '/' ? '/static/index.html' : url.pathname;
    return file.startsWith('/static/') ? route.fulfill({path:path.join(root,file)}) : route.abort();
  });
  await fixture.install(page, route => {
    const request = route.request();
    assert.equal(request.method(),'GET');
    const url = new URL(request.url());
    if (url.pathname === '/api/runs/portfolio-'+job) {
      return route.fulfill(research.status ? {status:research.status,json:{detail:research.error}} : {json:research});
    }
    return route.fulfill({json:url.pathname === '/api/state' ? state : {windmill:'connected'}});
  });
  await page.addInitScript(() => sessionStorage.setItem('factory-windmill-token','research-fixture'));
  await page.goto(pageUrl);
  await page.locator('#research-summary').click();
  await page.getByRole('link',{name:'View run',exact:true}).click();
  const report = page.getByRole('dialog',{name:'Idea development run'});
  await report.getByText('Research failed',{exact:true}).waitFor();
  assert.ok(await report.getByText(failure,{exact:true}).isVisible());
  assert.ok(await report.getByText('.factory-hub/sprowi/runs/_windmill/'+job+'/worker.log').isVisible());
  assert.ok(await report.evaluate(dialog => dialog.scrollWidth <= dialog.clientWidth));
  assert.equal(new URL(page.url()).search,'?lauf='+job);
  await page.reload();
  await report.getByText(failure,{exact:true}).waitFor();
  await page.goBack();
  await page.locator('#portfolio-line').waitFor();
  assert.equal(page.url(),pageUrl);
  await page.close();
}

(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined});
  try {
    for (const viewport of [{width:1366,height:900},{width:390,height:844}]) await exercise(browser,viewport);
    console.log('PASS research run report, desktop and mobile, reload and Back');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });

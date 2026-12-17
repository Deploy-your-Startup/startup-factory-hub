const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { chromium } = require("playwright");

const output = process.env.EXPERIMENT_DEMO_DIR || ".local/demo";
const base = process.env.EXPERIMENT_DEMO_URL || "http://127.0.0.1:18952";
const timeout = 60_000;

async function main() {
  const {name, url, scenario} = JSON.parse(await fs.readFile(path.join(output, "experiment.json"), "utf8"));
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
  const browserContext = await browser.newContext({viewport:{width:1280,height:1000}});
  const page = await browserContext.newPage();
  const errors = [];
  page.on("pageerror", error => errors.push(String(error)));
  const jobs = [];
  page.on("request", request => {
    const job = /\/jobs\/run\/p\/f\/factory\/(.+)$/.exec(new URL(request.url()).pathname);
    if (job) jobs.push(job[1]);
  });
  const demo = new URL(url, base);
  const title = scenario.hypothesis;
  const utcDate = new Date().toISOString().slice(0,10);
  const windowEnd = new Date(Date.now() - 86400000).toISOString().slice(0,10);
  const plan = page.locator("#experiment-plan");
  const observation = page.locator("#experiment-observation");
  const panel = page.getByRole("region", {name:"Product experiment"});
  const hall = page.locator("#factory-hall");
  const wait = locator => locator.waitFor({timeout});
  const shot = name => page.screenshot({path:path.join(output, name + ".png"), fullPage:true});

  async function start(hypothesis, minimum=scenario.minimum, target=scenario.target, windowStart=windowEnd) {
    await page.goto(demo.href);
    await wait(page.getByRole("heading", {name}));
    await page.locator('#runs-experiment').click();
    const open=page.locator('#floor-detail').getByRole('button',{name:'Open experiment'});
    if (await open.isVisible()) await open.click();
    await wait(hall.getByRole("link", {name:"Evaluate measurement"}));
    assert.equal(await hall.getByRole("link").count(), 3);
    await plan.getByLabel("Hypothesis").fill(hypothesis);
    await plan.getByLabel("Who takes part?").fill(scenario.audience);
    await plan.getByLabel("How do the trials work?").fill(scenario.distribution);
    await plan.getByLabel("Which action counts?").fill(scenario.event);
    await plan.getByLabel("Planned data source").fill(scenario.source);
    await plan.getByLabel("Minimum number of trials").fill(String(minimum));
    await plan.getByLabel("Target number of trials with the action").fill(String(target));
    await plan.getByLabel("Measurement start").fill(windowStart);
    await plan.getByLabel("Measurement end").fill(windowEnd);
    await plan.getByRole("button", {name:/^Start product experiment/}).click();
  }

  function native(path, value) {
    return page.evaluate(async ({path, value}) => {
      const {nativeApi} = await import("/static/windmill-api.js");
      try { return await nativeApi(path, value, ""); }
      catch (error) { return {status:error.status, message:error.message}; }
    }, {path, value});
  }

  async function observe(counts) {
    await observation.getByLabel("Observed trials").fill(String(counts.sampleSize));
    await observation.getByLabel("Trials with the action").fill(String(counts.eventCount));
    await observation.getByLabel("Date of the observation").fill(utcDate);
    await observation.getByRole("button", {name:/Evaluate observation/}).click();
  }

  try {
    // GIVEN a factory in the Hub WHEN its line is chosen THEN its preview and action form open.
    await page.goto(base);
    await wait(page.getByRole("heading", {name:"Factory Hub"}));
    await page.locator("#home-campus").getByRole("link", {name:new RegExp(name)}).click();
    await wait(page.getByRole("button", {name:/^Standard line/}));
    await shot("experiment-line-selection");

    // A reversed measurement window is rejected by the real start job.
    await start("Invalid experiment", 2, 3, utcDate);
    await wait(panel.getByRole("alert").filter({hasText:/measurement period ends before it starts/}));

    // An owner can stop a separate experiment before entering a measurement.
    await start("Cancel search trial", 8, 2);
    await wait(panel.getByRole("heading", {name:"Record observation"}));
    const aborted = new URL(page.url()).searchParams.get("run");
    await panel.getByRole("button", {name:"Cancel experiment"}).click();
    await wait(panel.getByText(/Owner decision · Experiment cancelled/));
    await wait(page.locator("#run-summary-title").filter({hasText:"Run stopped"}));
    await shot("experiment-aborted");

    // The full run retains an insufficient observation and accepts a new observation at the gate.
    await start(title);
    await wait(panel.getByRole("heading", {name:"Record observation"}));
    const completed = new URL(page.url()).searchParams.get("run");
    await shot("experiment-started");
    await observe({sampleSize:2,eventCount:3});
    await wait(panel.getByRole("alert").filter({hasText:/Each trial counts for at most one action/}));
    await observe(scenario.observations[0]);
    await wait(panel.getByText("Not enough data", {exact:true}));
    await wait(panel.getByRole("heading", {name:"Decide on continuing"}));
    assert.equal(await panel.getByRole("button", {name:/Continue and complete run/}).count(), 0);
    const pending = (await native("/runs/" + completed)).run.human_request;
    const early = await native("/runs/" + completed + "/decision", {action:"approve",digest:pending.digest});
    assert.equal(early.status, 409);
    assert.match(early.message, /observation that can be evaluated/);
    await shot("experiment-insufficient");

    await page.reload();
    await wait(panel.getByText("Not enough data", {exact:true}));
    await wait(observation.getByRole("button", {name:/Evaluate another observation/}));
    await observe(scenario.observations[1]);
    await wait(panel.getByText("Goal reached", {exact:true}));
    await wait(panel.getByRole("button", {name:/Continue and complete run/}));
    const stale = await native("/runs/" + completed + "/decision", {action:"approve",digest:pending.digest});
    assert.equal(stale.status, 409);
    assert.match(stale.message, /outdated/);
    await shot("experiment-evaluable");

    await panel.getByRole("button", {name:/Continue and complete run/}).click();
    await wait(page.locator("#run-summary-title").filter({hasText:"Run completed"}));
    await wait(panel.getByText(/Owner decision · Continue with the product/));
    await shot("experiment-completed");

    // The common floor opens both Windmill visits for the same measurement station.
    await hall.getByRole("link", {name:"Evaluate measurement"}).click();
    await page.locator("#process-menu").getByRole("button", {name:/View process/}).click();
    const visits = page.getByRole("combobox", {name:"Choose station visit"});
    await wait(visits);
    assert.deepEqual(await visits.locator("option").allTextContents(), ["Visit 1 · Passed", "Visit 2 · Passed"]);
    await visits.selectOption({index:0});
    await page.getByRole("button", {name:/Open station output/}).click();
    await wait(page.locator("#reader-body").filter({hasText:/inconclusive/}));
    await shot("experiment-visit");

    await page.setViewportSize({width:390,height:844});
    await page.reload();
    await wait(panel.getByText(/Owner decision · Continue with the product/));
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await shot("experiment-mobile");

    assert.deepEqual(errors, []);
    assert.ok(jobs.includes("start_experiment") && jobs.includes("decision"));
    assert.ok(!jobs.some(job => ["new_run", "publish", "deploy"].includes(job)));
    await fs.writeFile(path.join(output, "experiment-runs.json"), JSON.stringify({aborted,completed},null,2)+"\n");
    console.log("PASS real Hub with native Windmill jobs: line selection, invalid inputs, start, abort, reload, insufficient data, re-observe, decision, finish and visits");
  } catch (error) {
    await shot("experiment-browser-failed");
    console.error(await page.locator("#experiment-error").textContent(), await page.locator("#toast").textContent());
    throw error;
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });

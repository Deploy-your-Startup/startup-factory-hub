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
  const panel = page.getByRole("region", {name:"Produktexperiment"});
  const hall = page.locator("#factory-hall");
  const wait = locator => locator.waitFor({timeout});
  const shot = name => page.screenshot({path:path.join(output, name + ".png"), fullPage:true});

  async function start(hypothesis, minimum=scenario.minimum, target=scenario.target, windowStart=windowEnd) {
    await page.goto(demo.href);
    await wait(page.getByRole("heading", {name}));
    await page.getByRole("link", {name:/^Produktexperiment/}).click();
    await wait(hall.getByRole("link", {name:"Messung auswerten"}));
    assert.equal(await hall.getByRole("link").count(), 3);
    await plan.getByLabel("Hypothese").fill(hypothesis);
    await plan.getByLabel("Wer nimmt teil?").fill(scenario.audience);
    await plan.getByLabel("Wie finden die Versuche statt?").fill(scenario.distribution);
    await plan.getByLabel("Welche Aktion zählt?").fill(scenario.event);
    await plan.getByLabel("Geplante Datenquelle").fill(scenario.source);
    await plan.getByLabel("Mindestens so viele Versuche").fill(String(minimum));
    await plan.getByLabel("So viele Versuche mit Aktion sind das Ziel").fill(String(target));
    await plan.getByLabel("Messbeginn").fill(windowStart);
    await plan.getByLabel("Messende").fill(windowEnd);
    await plan.getByRole("button", {name:/^Produktexperiment starten/}).click();
  }

  function native(path, value) {
    return page.evaluate(async ({path, value}) => {
      const {nativeApi} = await import("/static/windmill-api.js");
      try { return await nativeApi(path, value, ""); }
      catch (error) { return {status:error.status, message:error.message}; }
    }, {path, value});
  }

  async function observe(counts) {
    await observation.getByLabel("Beobachtete Versuche").fill(String(counts.sampleSize));
    await observation.getByLabel("Versuche mit Aktion").fill(String(counts.eventCount));
    await observation.getByLabel("Datum der Beobachtung").fill(utcDate);
    await observation.getByRole("button", {name:/Beobachtung auswerten/}).click();
  }

  try {
    // GIVEN a factory in the Hub WHEN its line is chosen THEN its preview and action form open.
    await page.goto(base);
    await wait(page.getByRole("heading", {name:"Factory Hub"}));
    await page.locator("#home-campus").getByRole("link", {name:new RegExp(name)}).click();
    await wait(page.getByRole("link", {name:/^Standardlinie/}));
    await shot("experiment-line-selection");

    // A reversed measurement window is rejected by the real start job.
    await start("Ungültiges Experiment", 2, 3, utcDate);
    await wait(panel.getByRole("alert").filter({hasText:/Messzeitraums liegt vor dem Beginn/}));

    // An owner can stop a separate experiment before entering a measurement.
    await start("Suchversuch abbrechen", 8, 2);
    await wait(panel.getByRole("heading", {name:"Beobachtung erfassen"}));
    const aborted = new URL(page.url()).searchParams.get("run");
    await panel.getByRole("button", {name:"Experiment abbrechen"}).click();
    await wait(panel.getByText(/Owner-Entscheidung · Experiment abgebrochen/));
    await wait(page.locator("#run-summary-title").filter({hasText:"Lauf gestoppt"}));
    await shot("experiment-aborted");

    // The full run retains an insufficient observation and accepts a new observation at the gate.
    await start(title);
    await wait(panel.getByRole("heading", {name:"Beobachtung erfassen"}));
    const completed = new URL(page.url()).searchParams.get("run");
    await shot("experiment-started");
    await observe({sampleSize:2,eventCount:3});
    await wait(panel.getByRole("alert").filter({hasText:/Pro Versuch zählt höchstens eine Aktion/}));
    await observe(scenario.observations[0]);
    await wait(panel.getByText("Zu wenige Daten", {exact:true}));
    await wait(panel.getByRole("heading", {name:"Über Fortsetzung entscheiden"}));
    assert.equal(await panel.getByRole("button", {name:/Weitermachen und Lauf abschließen/}).count(), 0);
    const pending = (await native("/runs/" + completed)).run.human_request;
    const early = await native("/runs/" + completed + "/decision", {action:"approve",digest:pending.digest});
    assert.equal(early.status, 409);
    assert.match(early.message, /auswertbare Beobachtung/);
    await shot("experiment-insufficient");

    await page.reload();
    await wait(panel.getByText("Zu wenige Daten", {exact:true}));
    await wait(observation.getByRole("button", {name:/Weitere Beobachtung auswerten/}));
    await observe(scenario.observations[1]);
    await wait(panel.getByText("Ziel erreicht", {exact:true}));
    await wait(panel.getByRole("button", {name:/Weitermachen und Lauf abschließen/}));
    const stale = await native("/runs/" + completed + "/decision", {action:"approve",digest:pending.digest});
    assert.equal(stale.status, 409);
    assert.match(stale.message, /veraltet/);
    await shot("experiment-evaluable");

    await panel.getByRole("button", {name:/Weitermachen und Lauf abschließen/}).click();
    await wait(page.locator("#run-summary-title").filter({hasText:"Lauf abgeschlossen"}));
    await wait(panel.getByText(/Owner-Entscheidung · Mit dem Produkt weitermachen/));
    await shot("experiment-completed");

    // The common floor opens both Windmill visits for the same measurement station.
    await hall.getByRole("link", {name:"Messung auswerten"}).click();
    await page.locator("#process-menu").getByRole("button", {name:/Prozess anschauen/}).click();
    const visits = page.getByRole("combobox", {name:"Stationsbesuch auswählen"});
    await wait(visits);
    assert.deepEqual(await visits.locator("option").allTextContents(), ["Besuch 1 · Bestanden", "Besuch 2 · Bestanden"]);
    await visits.selectOption({index:0});
    await page.getByRole("button", {name:/Stationsausgabe öffnen/}).click();
    await wait(page.locator("#reader-body").filter({hasText:/inconclusive/}));
    await shot("experiment-visit");

    await page.setViewportSize({width:390,height:844});
    await page.reload();
    await wait(panel.getByText(/Owner-Entscheidung · Mit dem Produkt weitermachen/));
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

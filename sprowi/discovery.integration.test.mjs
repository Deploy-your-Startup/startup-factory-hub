import { test } from "node:test";
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";

// Real CLI, Git, persistence, patch policy, agent adapters, reviewer and verifier.
// Only Docker Sandboxes and paid model executables are local external stand-ins;
// this does not establish VM isolation, live credentials or model quality.
function fixture(engine = "claude", citation = "https://example.invalid/evidence") {
  const root = mkdtempSync(join(tmpdir(), "factory-discovery-test-"));
  const factory = join(root, "factory"); mkdirSync(factory);
  const bin = join(root, "bin"); mkdirSync(bin);
  const source = new URL("../", import.meta.url);
  cpSync(new URL("sprowi", source), join(factory, "sprowi"), { recursive: true, filter: (path) => !/\/(state|tasks|runs|experiments)(\/|$)/.test(path) });
  mkdirSync(join(factory, "scripts"));
  cpSync(new URL("check-ideas.mjs", import.meta.url), join(factory,"scripts/check-ideas.mjs"));
  writeFileSync(join(factory,"scripts/registry.sh"), '#!/bin/sh\nyq \'.projects[] | [.name,.repo] | @tsv\' projects.yaml\n', {mode:0o755});
  cpSync(join(factory,"sprowi"),join(factory,".factory-hub/sprowi"),{recursive:true});
  writeFileSync(join(factory, "projects.yaml"), "projects:\n  - name: board-club\n    repo: https://github.com/example-owner/board-club.git\ntooling: []\n");
  writeFileSync(join(factory, "VISION.md"), "Build a small web product, distribute it and learn from real use.\n");
  writeFileSync(join(factory, ".gitignore"), "/.factory-hub/sprowi/runs/\n/.factory-hub/sprowi/tasks/\n/.factory-hub/sprowi/discovery/state/\n/projects/\n");
  mkdirSync(join(factory, "projects/startups/board-club/docs"), { recursive: true });
  writeFileSync(join(factory, "projects/startups/board-club/docs/product.md"), "# board-club product\n\n## What it is\n\nFriends draw one board game a month.\n");
  const configPath = join(factory, ".factory-hub/sprowi/config.default.json");
  const config = JSON.parse(readFileSync(configPath, "utf8"));
  config.engine = engine;
  config.engines.codex.accountIdCommand = "printf synthetic-account";
  writeFileSync(configPath, JSON.stringify(config));
  writeFileSync(join(factory, ".factory-hub/sprowi/discovery/config.json"), JSON.stringify({
    timezone: "UTC", language: "English", rounds: 1, preferences: ["solo"], excludedIdeas: [],
    research: { hackerNews: false, storyLimit: 1, commentsPerStory: 0, urls: [] },
  }));
  const git = (...args) => {
    const result = spawnSync("git", ["-c", "user.name=Discovery integration", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false", ...args], { cwd: factory, encoding: "utf8" });
    assert.equal(result.status, 0, result.stderr); return result.stdout;
  };
  git("init", "-q"); git("config", "commit.gpgsign", "false");
  git("add", "-A"); git("commit", "-qm", "fixture");
  const executable = (name, text) => writeFileSync(join(bin, name), `#!${process.execPath}\n${text}`, { mode: 0o755 });
  executable("npm", `console.log(${JSON.stringify(root)});`);
  executable("sbx", `
import {existsSync,readFileSync,writeFileSync} from 'node:fs';
import {spawnSync} from 'node:child_process';
const args=process.argv.slice(2), stateFile=${JSON.stringify(join(root, "sandboxes.json"))};
const state=existsSync(stateFile)?JSON.parse(readFileSync(stateFile,'utf8')):{};
if(args[0]==='version'){console.log('local external boundary');process.exit(0);}
if(args[0]==='create'&&args.includes('--help')){console.log(existsSync(${JSON.stringify(join(root, "old-sbx"))})?'old create flags':'--skills string');process.exit(0);}
if(args[0]==='ls'){if(existsSync(${JSON.stringify(join(root, "deny-sbx"))})){console.error('synthetic login unavailable');process.exit(1);}console.log('[]');process.exit(0);}
if(args[0]==='env'&&args[1]==='create'){
 // Match the current external CLI: deprecated flags must not pass silently.
 if(args.includes('--auto-approve')){console.error('error: unknown flag: --auto-approve');process.exit(2);}
 if(!args.includes('--force')){console.error('non-interactive create requires --force');process.exit(2);}
 const values={};for(let i=0;i<args.length;i++)if(args[i]==='--env-arg'){const [k,...v]=args[++i].split('=');values[k]=v.join('=');}
 state[values.name]=values;writeFileSync(stateFile,JSON.stringify(state));process.exit(0);
}
if(args[0]==='env'&&args[1]==='rm')process.exit(0);
if(args[0]==='exec'){
 const values=state[args[3]];if(!values)process.exit(97);
 const result=spawnSync(args[4],args.slice(5),{cwd:args[2],stdio:'inherit',env:{...process.env,
 SPROWI_ENGINE:values.engine||'',SPROWI_CONFIG:values.config,SPROWI_INPUT_DIR:values.input,
 SPROWI_OUTPUT_DIR:values.output,SPROWI_WORKSPACE:values.workspace,ANTHROPIC_AUTH_TOKEN:'synthetic-placeholder',OPENAI_API_KEY:'synthetic-placeholder'}});
 process.exit(result.status??1);
}
process.exit(98);
`);
  const provider = `
import {mkdirSync,readFileSync,readdirSync,writeFileSync,appendFileSync,existsSync} from 'node:fs';
import {join} from 'node:path';
const prompt=process.argv.slice(2).find(v=>v.includes('BEGIN TASK DOCUMENT'))||'';
appendFileSync(${JSON.stringify(join(root, "prompts.log"))}, prompt+'\\n');
if(prompt.startsWith('Review')){
 const path=/write your verdict as JSON to (.+)\\nand nothing/.exec(prompt)[1];
 mkdirSync(join(path,'..'),{recursive:true});
 writeFileSync(path,JSON.stringify({pass:true,findings:[],scenarios:[]}));
}else{
 mkdirSync('ideas',{recursive:true});
 const used=readdirSync('ideas').map(n=>Number(n.slice(0,3))).filter(Number.isFinite);
 const reuse=existsSync(${JSON.stringify(join(root, "reuse-numbers"))}), base=reuse?0:Math.max(0,...used);
 const duplicate=existsSync(${JSON.stringify(join(root, "duplicate-rank"))});
 for(let i=1;i<=3;i++){
  const prefix=existsSync(${JSON.stringify(join(root, "title-prefix"))})?readFileSync(${JSON.stringify(join(root, "title-prefix"))},'utf8'):'Distinct customer problem';
  let text='# '+prefix+' '+i+'\\n';
  const headings=['Problem','Evidence','Distribution','Smallest test','Assumption','If validated','Why it might fail','Rationale'];
  if(!existsSync(${JSON.stringify(join(root, "paper-only"))}))headings.push('Web experiment');
  for(const h of headings){
   text+='\\n## '+h+'\\n\\n'+(h==='Web experiment'?'A small web app takes one input and returns a useful result. Use the supported Factory template and deploy with startup after owner approval, then share the URL through a permitted audience channel. Record core_action_completed for eligible visitors.':'If at least five of ten eligible visitors complete the core action in the web app within three days, test customer problem '+i+'. Source: '+${JSON.stringify(citation)})+'\\n';
  }
  if(!existsSync(${JSON.stringify(join(root, "no-personas"))}))text+='\\n## Personas\\n\\n- **User:** Operators who copy data by hand — today: spreadsheets — no because: habit — find them: a public operators forum\\n- **Buyer:** same as user — today: spreadsheets — no because: time — find them: the same forum\\n- **Payer:** nobody yet — today: free tools — no because: no budget — find them: not applicable\\n- **Verdict:** '+(existsSync(${JSON.stringify(join(root, "drop-verdict"))})?'drop':'test')+' — the user is reachable; the incumbent spreadsheet is the objection to test\\n';
  text+='\\n## Rank\\n\\n'+(duplicate?1:i)+'\\n';
  writeFileSync('ideas/'+String(base+i).padStart(3,'0')+'-customer-'+i+'.md',text);
 }
}

if(process.argv[1].endsWith('codex'))console.log(JSON.stringify({type:'turn.completed',usage:{input_tokens:40,output_tokens:20}}));
else{
 console.log(JSON.stringify({type:'assistant',message:{usage:{input_tokens:40,output_tokens:20}}}));
 console.log(JSON.stringify({type:'result',num_turns:1,total_cost_usd:0}));
}
`;
  executable("claude", provider); executable("codex", provider);
  const research = join(root, "research.json");
  writeFileSync(research, JSON.stringify({ sources: [{ url: "https://example.invalid/evidence", title: "A real fixture complaint", text: "Operators repeatedly enter the same data manually and ask how to avoid the duplicated work.", observedAt: "2026-01-01T09:00:00Z" }] }));
  // Filing commits the new ideas, so the owner's Git identity is part of the fixture.
  const env = { ...process.env, PATH: `${bin}:${process.env.PATH}`, GIT_CONFIG_GLOBAL: "/dev/null", GIT_CONFIG_NOSYSTEM: "1", TZ: "UTC", GIT_AUTHOR_NAME: "Discovery integration", GIT_AUTHOR_EMAIL: "test@example.invalid", GIT_COMMITTER_NAME: "Discovery integration", GIT_COMMITTER_EMAIL: "test@example.invalid" };
  for (const key of Object.keys(env)) if (key.startsWith("SPROWI_")) delete env[key];
  const invoke = (args, extra = {}) => new Promise((resolve) => {
    const child = spawn(process.execPath, ["--input-type=module", "-e", 'import {discoveryCommand} from "./sprowi/discovery.mjs";const [verb,...rest]=process.argv.slice(1); await discoveryCommand(verb==="ideas"?["run","--fresh",...rest]:rest,true)', "--", ...args], { cwd: factory, env: { ...env, ...extra } });
    let stdout = "", stderr = "";
    child.stdout.on("data", (chunk) => { stdout += chunk; }); child.stderr.on("data", (chunk) => { stderr += chunk; });
    const timeout = setTimeout(() => child.kill("SIGKILL"), 30000);
    child.on("close", (status) => { clearTimeout(timeout); resolve({ status, stdout, stderr }); });
  });
  const run = (args, extra) => invoke(["discover", ...args], extra);
  return { root, factory, research, env, run, ideas: (args = []) => invoke(["ideas", ...args]), git, close: () => rmSync(root, { recursive: true, force: true }) };
}

test("GIVEN a completed day WHEN asking for ideas for one startup THEN a fresh focused batch is filed into ideas/ beside the daily one", async () => {
  const f = fixture();
  try {
    const daily = await f.run(["run", "--date", "2026-01-01", "--research-file", f.research]);
    assert.equal(daily.status, 0, daily.stdout + daily.stderr);
    // The fake model repeats its titles; distinct titles stand in for new ideas.
    writeFileSync(join(f.root, "title-prefix"), "Board club problem");
    const result = await f.ideas(["--for", "board-club", "--date", "2026-01-01", "--research-file", f.research]);
    assert.equal(result.status, 0, result.stdout + result.stderr);
    const batch = JSON.parse(readFileSync(join(f.factory, ".factory-hub/sprowi/discovery/state/history/2026-01-01-2/batch.json"), "utf8"));
    assert.equal(batch.focus, "board-club");
    assert.deepEqual(batch.ideas.map((idea) => idea.filedAs), ["004-customer-1.md", "005-customer-2.md", "006-customer-3.md"]);
    assert.match(f.git("log", "-1", "--format=%s"), /Add startup discovery ideas 2026-01-01-2/);
    assert.equal(f.git("status", "--porcelain"), "");
    const prompts = readFileSync(join(f.root, "prompts.log"), "utf8");
    assert.match(prompts, /Focus: ideas for the existing startup board-club/);
    assert.match(prompts, /names a focus startup/);
    const unknown = await f.ideas(["--for", "no-such-startup", "--research-file", f.research]);
    assert.equal(unknown.status, 1);
    const feedback = await f.run(["feedback", "2026-01-01-2", "005-customer-2.md", "interesting", "--reason", "Club members asked for it"]);
    assert.equal(feedback.status, 0, feedback.stderr);
  } finally { f.close(); }
});

test("GIVEN proposals with no Web experiment WHEN discovery reviews and archives them THEN the host refuses a paper-only batch despite a passing model review", async () => {
  const f = fixture();
  try {
    writeFileSync(join(f.root, "paper-only"), "omit the web experiment");
    const result = await f.run(["run", "--date", "2026-01-01", "--research-file", f.research]);
    assert.equal(result.status, 1, result.stdout + result.stderr);
    assert.match(result.stderr, /missing or thin Web experiment/);
    assert.equal(existsSync(join(f.factory, ".factory-hub/sprowi/discovery/state/history/2026-01-01/batch.json")), false);
    assert.equal(existsSync(join(f.factory, "ideas")), false);
    const attempts = join(f.factory, ".factory-hub/sprowi/discovery/state/attempts");
    assert.equal(JSON.parse(readFileSync(join(attempts, readdirSync(attempts)[0], "attempt.json"), "utf8")).status, "failed");
  } finally { f.close(); }
});

for (const engine of ["claude", "codex"]) {
  test(`GIVEN ${engine} and current sbx create flags WHEN the real discovery CLI runs twice THEN one checked ranked batch is archived and filed into ideas/ once`, async () => {
    const f = fixture(engine);
    try {
      const first = await f.run(["run", "--date", "2026-01-01", "--research-file", f.research]);
      assert.equal(first.status, 0, first.stdout + first.stderr);
      const archive = join(f.factory, ".factory-hub/sprowi/discovery/state/history/2026-01-01");
      const batch = JSON.parse(readFileSync(join(archive, "batch.json"), "utf8"));
      assert.equal(batch.engine, engine); assert.equal(batch.status, "complete");
      assert.deepEqual(batch.ideas.map((idea) => idea.rank), [1, 2, 3]);
      for (const name of ["research.json", "result.patch", "result.json", "usage.json", "summary.md"]) assert.ok(existsSync(join(archive, name)));
      assert.equal(readdirSync(join(archive, "ideas")).length, 3);
      assert.deepEqual(readdirSync(join(f.factory, "ideas")).sort(), ["001-customer-1.md", "002-customer-2.md", "003-customer-3.md"]);
      assert.doesNotMatch(readFileSync(join(f.factory, "ideas/001-customer-1.md"), "utf8"), /## Rank/);
      assert.match(readFileSync(join(f.factory, "ideas/001-customer-1.md"), "utf8"), /## Personas\n\n- \*\*User:\*\*/);
      assert.equal(f.git("status", "--porcelain"), "", "Filed ideas are committed; inputs and results stay private and gitignored.");
      assert.match(f.git("log", "-1", "--format=%s"), /Add startup discovery ideas 2026-01-01/);
      const calls = readFileSync(join(f.root, "prompts.log"), "utf8");
      assert.match(calls, /- \*\*Verdict:\*\* test \| sharpen/);
      assert.match(calls, /NEW markets are allowed/); assert.match(calls, /Provided research is supplied evidence/);
      assert.match(calls, /## Web experiment/);
      assert.match(calls, /build, instrument and ship/);
      assert.match(calls, /Reject a paper\/PDF checklist/);
      assert.match(calls, /eligible audience and time anchor/);
      assert.match(calls, /"project": "board-club"/); assert.match(calls, /Friends draw one board game a month/);
      const again = await f.run(["run", "--date", "2026-01-01", "--research-file", f.research]);
      assert.equal(again.status, 0); assert.match(again.stdout, /Already complete/);
      assert.equal(readFileSync(join(f.root, "prompts.log"), "utf8"), calls);
      assert.equal(readdirSync(join(f.factory, "ideas")).length, 3, "A repeated date files nothing twice.");
      const decision = await f.run(["feedback", "2026-01-01", batch.ideas[0].file, "rejected", "--reason", "Cannot reach these customers"]);
      assert.equal(decision.status, 0, decision.stderr);
      const invalid = await f.run(["feedback", "2026-01-01", "../escape", "test", "--reason", "bad"]);
      assert.equal(invalid.status, 1); assert.match(invalid.stderr, /Unknown idea/);
      const next = await f.run(["run", "--date", "2026-01-02", "--research-file", f.research]);
      assert.equal(next.status, 1); assert.match(next.stderr, /same idea already exists/);
      const prompts = readFileSync(join(f.root, "prompts.log"), "utf8");
      assert.match(prompts, /Cannot reach these customers/); assert.match(prompts, /Distinct customer problem 1/);
      assert.equal(existsSync(join(f.factory, ".factory-hub/sprowi/discovery/state/run.lock")), false);
    } finally { f.close(); }
  });
}

test("GIVEN a hand-written idea WHEN a new batch completes THEN discovery files its ideas under the next free numbers", async () => {
  const f = fixture();
  try {
    // The fake model reuses numbers 001-003 and ignores the existing idea 005.
    writeFileSync(join(f.root, "reuse-numbers"), "ignore existing numbers");
    mkdirSync(join(f.factory, "ideas"));
    const hand = "# A hand-written idea\n" + ["Problem", "Smallest test", "Assumption"].map((h) => `\n## ${h}\n\nIf at least three club members use the shared calendar within a week, keep going.\n`).join("");
    writeFileSync(join(f.factory, "ideas/005-hand-written.md"), hand);
    f.git("add", "-A"); f.git("commit", "-qm", "hand-written idea");
    const result = await f.run(["run", "--date", "2026-01-01", "--research-file", f.research]);
    assert.equal(result.status, 0, result.stdout + result.stderr);
    assert.match(result.stdout, /DISCOVERY_IDEA 1 .*006-customer-1\.md/);
    assert.deepEqual(readdirSync(join(f.factory, "ideas")).sort(), ["005-hand-written.md", "006-customer-1.md", "007-customer-2.md", "008-customer-3.md"]);
    assert.equal(readFileSync(join(f.factory, "ideas/005-hand-written.md"), "utf8"), hand);
    const batch = JSON.parse(readFileSync(join(f.factory, ".factory-hub/sprowi/discovery/state/history/2026-01-01/batch.json"), "utf8"));
    assert.deepEqual(batch.ideas.map((idea) => idea.filedAs), ["006-customer-1.md", "007-customer-2.md", "008-customer-3.md"]);
    const decision = await f.run(["feedback", "2026-01-01", "007-customer-2.md", "interesting", "--reason", "Reachable through a club"]);
    assert.equal(decision.status, 0, decision.stderr);
  } finally { f.close(); }
});

test("GIVEN proposals without personas or with a drop verdict WHEN discovery archives them THEN the host refuses the batch", async () => {
  for (const flag of ["no-personas", "drop-verdict"]) {
    const f = fixture();
    try {
      writeFileSync(join(f.root, flag), flag);
      const result = await f.run(["run", "--date", "2026-01-01", "--research-file", f.research]);
      assert.equal(result.status, 1, result.stdout + result.stderr);
      assert.match(result.stderr, flag === "no-personas" ? /no `## Personas` section/ : /verdict is drop/);
      assert.equal(existsSync(join(f.factory, "ideas")), false);
    } finally { f.close(); }
  }
});

test("GIVEN a public source endpoint WHEN collecting research THEN retrieved text and source errors are archived and passed to the agent", async () => {
  const f = fixture();
  const server = createServer((_req, response) => response.end("<p>Owners complain about repeatedly copying the same information between incompatible tools.</p>"));
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  try {
    const configPath = join(f.factory, ".factory-hub/sprowi/discovery/config.json");
    const config = JSON.parse(readFileSync(configPath, "utf8"));
    const url = `http://127.0.0.1:${server.address().port}/complaint`;
    config.research.urls = [url, "http://127.0.0.1:1/unavailable"];
    writeFileSync(configPath, JSON.stringify(config)); f.git("add", "-A"); f.git("commit", "-qm", "source fixture");
    // The provider returns its fixed synthetic citation, so the host must reject
    // it even though the external reviewer reports pass.
    const result = await f.run(["run", "--date", "2026-01-01"]);
    assert.equal(result.status, 1); assert.match(result.stderr, /cite a supplied research URL/);
    const attempts = join(f.factory, ".factory-hub/sprowi/discovery/state/attempts");
    const report = JSON.parse(readFileSync(join(attempts, readdirSync(attempts)[0], "research.json"), "utf8"));
    assert.equal(report.mode, "fetched"); assert.equal(report.sources[0].url, url);
    assert.match(report.sources[0].text, /Owners complain/); assert.equal(report.errors.length, 1);
    assert.match(readFileSync(join(f.root, "prompts.log"), "utf8"), /Owners complain/);
  } finally { server.close(); f.close(); }
});

test("GIVEN denied sandbox access or invalid research WHEN discovery runs THEN it records failure without a completed batch or provider switch", async () => {
  const f = fixture();
  try {
    writeFileSync(join(f.root, "deny-sbx"), "denied");
    const denied = await f.run(["run", "--date", "2026-01-01", "--research-file", f.research]);
    assert.equal(denied.status, 1); assert.match(denied.stderr, /Sandboxes is not authenticated/);
    assert.equal(existsSync(join(f.root, "prompts.log")), false);
    const invalid = await f.run(["run", "--date", "../../escape"]);
    assert.equal(invalid.status, 1); assert.match(invalid.stderr, /real YYYY-MM-DD/);
    writeFileSync(f.research, JSON.stringify({ sources: [{ url: "file:///private", text: "invalid" }] }));
    const badSource = await f.run(["run", "--date", "2026-01-02", "--research-file", f.research]);
    assert.equal(badSource.status, 1); assert.match(badSource.stderr, /HTTP/);
    assert.equal(existsSync(join(f.factory, ".factory-hub/sprowi/discovery/state/history")), false);
    const attempts = join(f.factory, ".factory-hub/sprowi/discovery/state/attempts");
    assert.ok(readdirSync(attempts).every((name) => JSON.parse(readFileSync(join(attempts, name, "attempt.json"), "utf8")).status === "failed"));
  } finally { f.close(); }
});

test("GIVEN an old sbx without skills isolation WHEN discovery runs THEN it requests an upgrade before creating a sandbox", async () => {
  const f = fixture();
  try {
    writeFileSync(join(f.root, "old-sbx"), "unsupported");
    const result = await f.run(["run", "--date", "2026-01-01", "--research-file", f.research]);
    assert.equal(result.status, 1); assert.match(result.stderr, /lacks --skills=off support/);
    assert.match(result.stderr, /Do not remove sandboxOptions.skills: off/);
    assert.equal(existsSync(join(f.root, "sandboxes.json")), false);
    assert.equal(existsSync(join(f.root, "prompts.log")), false);
  } finally { f.close(); }
});

test("GIVEN duplicate ranks or concurrent execution WHEN discovery runs THEN invalid completion and parallel model runs are refused", async () => {
  const f = fixture();
  try {
    writeFileSync(join(f.root, "duplicate-rank"), "duplicate");
    const bad = await f.run(["run", "--date", "2026-01-01", "--research-file", f.research]);
    assert.equal(bad.status, 1); assert.match(bad.stderr, /each rank exactly once/);
    mkdirSync(join(f.factory, ".factory-hub/sprowi/discovery/state/run.lock"));
    const locked = await f.run(["run", "--date", "2026-01-02", "--research-file", f.research]);
    assert.equal(locked.status, 1); assert.match(locked.stderr, /already running/);
  } finally { f.close(); }
});

test("GIVEN a chosen engine WHEN previewing the schedule THEN a portable invocation is written without enabling a job", async () => {
  const f = fixture("codex");
  try {
    const preview = await f.run(["schedule", "--at", "09:17", "--timezone", "UTC"]);
    assert.equal(preview.status, 0, preview.stderr); assert.match(preview.stdout, /Nothing installed/);
    const xml = readFileSync(join(f.factory, ".factory-hub/sprowi/discovery/state/schedule.plist"), "utf8");
    assert.match(xml, /<string>codex<\/string>/); assert.match(xml, /<integer>9<\/integer>/); assert.match(xml, /<integer>17<\/integer>/);
    assert.match(xml, /<string>run<\/string>/); assert.doesNotMatch(xml, /token|secret|publish/i);
    assert.equal(existsSync(join(f.factory, ".factory-hub/sprowi/discovery/state/schedule.json")), false);
    const invalid = await f.run(["schedule", "--at", "25:00"]);
    assert.equal(invalid.status, 1); assert.match(invalid.stderr, /24-hour/);
    const zone = await f.run(["schedule", "--timezone", "Europe/Berlin"]);
    assert.equal(zone.status, 1); assert.match(zone.stderr, /machine timezone/);
  } finally { f.close(); }
});

test("GIVEN explicit schedule installation WHEN using the CLI THEN only its own LaunchAgent is enabled and conflicting replacements are refused", async () => {
  const f = fixture("claude");
  try {
    const home = join(f.root, "home"); mkdirSync(home);
    const serviceState = join(f.root, "launchctl-loaded");
    writeFileSync(join(f.root, "bin/launchctl"), `#!${process.execPath}\n
import {existsSync,writeFileSync} from 'node:fs';
if(process.argv[2]==='print')process.exit(existsSync(${JSON.stringify(serviceState)})?0:1);
if(process.argv[2]==='bootstrap'){writeFileSync(${JSON.stringify(serviceState)},'loaded');process.exit(0);}
process.exit(95);\n`, { mode: 0o755 });
    const result = await f.run(["schedule", "--at", "08:00", "--timezone", "UTC", "--install"], { HOME: home });
    if (process.platform !== "darwin") {
      assert.equal(result.status, 1); assert.match(result.stderr, /requires macOS/);
      assert.equal(existsSync(serviceState), false); return;
    }
    assert.equal(result.status, 0, result.stderr); assert.equal(readFileSync(serviceState, "utf8"), "loaded");
    const agents = join(home, "Library/LaunchAgents");
    assert.equal(readdirSync(agents).length, 1);
    const installed = join(agents, readdirSync(agents)[0]);
    const valid = spawnSync("plutil", ["-lint", installed], { encoding: "utf8" });
    assert.equal(valid.status, 0, valid.stderr);
    const again = await f.run(["schedule", "--at", "08:00", "--timezone", "UTC", "--install"], { HOME: home });
    assert.equal(again.status, 0, again.stderr);
    const conflict = await f.run(["schedule", "--at", "09:00", "--timezone", "UTC", "--install"], { HOME: home });
    assert.equal(conflict.status, 1); assert.match(conflict.stderr, /different schedule exists/);
    assert.match(readFileSync(installed, "utf8"), /<integer>8<\/integer>/);
  } finally { f.close(); }
});

// Set only for the disposable native test workspace, alongside the browser suite.
if (process.env.LINE_TEST_DATA) test("GIVEN a connected portfolio WHEN ordering on both lines THEN Windmill pins Git and Sprowi files focused ideas locally", async () => {
  const { chromium } = await import("playwright");
  const { once } = await import("node:events");
  const data = process.env.LINE_TEST_DATA;
  assert.ok(data.endsWith("/native-test") && !existsSync(join(data, "portfolio.json")));
  const source = createServer((_, res) => res.end("Club owners waste time repeatedly copying the same information between incompatible tools."));
  source.listen(0, "127.0.0.1");
  await once(source, "listening");
  const url = "http://127.0.0.1:" + source.address().port + "/complaint";
  const f = fixture("claude", url);
  const config = join(f.factory, ".factory-hub/sprowi/discovery/config.json");
  const settings = JSON.parse(readFileSync(config));
  settings.research.urls = [url];
  settings.publish = {enabled:true,repository:"example-owner/private"};
  writeFileSync(config, JSON.stringify(settings));
  writeFileSync(join(f.factory,"factory.yaml"), readFileSync("pilot/portfolio.yaml"));
  f.git("add","-A"); f.git("commit","-qm","Source");
  const repo = join(f.factory,"projects/startups/board-club");
  const git = (...args) => f.git("-C",repo,...args);
  git("init","-q"); git("add","-A"); git("commit","-qm","Project");
  const python = ".venv/bin/python", params = ["--hub", f.factory, "--data", data];
  const imported = spawnSync(python, ["scripts/portfolio-pilot.py", ...params, "import"], {encoding:"utf8"});
  assert.equal(imported.status,0,imported.stderr);
  const worker = spawn(python, ["scripts/portfolio-review-worker.py", ...params, "--line-orders"],
    {env:f.env,stdio:"inherit"});
  const ui = spawn(process.execPath, ["scripts/serve-ui.mjs"], {env:{...process.env,PORT:"8894",WM_WORKSPACE:"factory-native-test"}});
  await once(ui.stdout, "data");
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
  try {
    const page = await browser.newPage({viewport:{width:390,height:844}});
    page.on("pageerror", e => console.error(e.message));
    const token = readFileSync(join(data,"native-ui-token"),"utf8").trim();
    await page.addInitScript(t => sessionStorage.setItem("factory-windmill-token",t),token);
    const open = async path => {
      await page.goto("http://127.0.0.1:8894/?" + path);
      await page.locator("#line-new").click();
    };
    const start = () => page.getByRole("button",{name:"Auftrag starten"}).click();
    await open("fabrik=board-club&linie=portfolio");
    await page.getByRole("textbox",{name:"Titel",exact:true}).fill("Calendar");
    await page.getByLabel("Was soll sich ändern?").fill("   ");
    await start();
    assert.match(await page.locator("#line-error").innerText(),/ausfüllen/);
    await page.getByLabel("Was soll sich ändern?").fill("Show upcoming events");
    await start();
    await page.locator("#portfolio-receipt").filter({hasText:"Eingangsprüfung gestoppt"}).waitFor();
    const receipt = JSON.parse(readFileSync(join(data,"portfolio-latest/board-club.json")));
    assert.equal(receipt.revision,git("rev-parse","HEAD").trim());
    assert.match(receipt.findings.join(" "),/factory-interface/);
    // A second order runs against a new commit with a valid interface.
    writeFileSync(join(repo,"factory-interface.yaml"),"version: 1\nactions: {checks.test: {argv: [test]}}\nresources: {testing.review-policy: {path: policy.md}}\n");
    writeFileSync(join(repo,"policy.md"),"Check the calendar.");
    git("add","-A"); git("commit","-qm","Add checks");
    await page.locator("#line-new").click();
    await page.getByRole("textbox",{name:"Titel",exact:true}).fill("Calendar review");
    await page.getByLabel("Was soll sich ändern?").fill("Show upcoming events");
    await start();
    await page.locator("#portfolio-receipt").filter({hasText:"Planreview abgeschlossen"}).waitFor();
    await open("view=discovery");
    await page.locator("#line-dialog").getByLabel("Projektfokus").selectOption("board-club");
    await page.locator("#line-dialog").getByLabel(/Recherchewunsch/).fill("Find scheduling problems");
    await start();
    await page.getByRole("button",{name:"Ideen ansehen",exact:true}).click({timeout:60000});
    assert.equal(await page.locator("#portfolio-idea-list li").count(),3);
    assert.equal(await page.locator("#portfolio-idea-list small").filter({hasText:"board-club"}).count(),3);
    await page.keyboard.press("Escape");
    await page.reload();
    await page.locator("#research-summary").click();
    await page.getByRole("button",{name:"3 Ideen öffnen"}).click();
    await page.locator(".idea-content-wrap summary").first().click();
    assert.match(await page.locator(".idea-content").first().innerText(),/## Ziel\s+board-club/);
    const card = page.locator("#portfolio-idea-list li").first();
    await card.getByRole("button",{name:"Idee übernehmen"}).click();
    await card.getByRole("button",{name:"Neue Fabrik"}).click();
    await page.locator("#factory-settings-name").fill("Garden Demo");
    await page.locator("#factory-settings-save").click();
    await page.locator(".idea-journey.built").waitFor();
    assert.match(await page.locator("#task").inputValue(),/## Ziel\s+board-club/);
    assert.equal(await page.locator("#factory-settings[open]").count(),0);
    const prompts = readFileSync(join(f.root,"prompts.log"),"utf8");
    assert.match(prompts,/Find scheduling problems/);
    assert.match(prompts,/Focus: ideas for the existing startup board-club/);
    assert.match(f.git("log","-1","--format=%s"),/Add startup discovery ideas/);
    // GIVEN a project idea line WHEN a weekly order fires with the browser closed
    // THEN the same research worker delivers three new cards with the chosen model.
    writeFileSync(join(f.root,"title-prefix"),"Scheduled customer problem");
    await page.goto("http://127.0.0.1:8894/?fabrik=board-club&linie=ideen");
    await page.locator("#portfolio-timers").click();
    const timers = page.locator("#timers");
    await timers.getByText("＋ Zeitplan erstellen").click();
    await timers.getByLabel("Name des Zeitplans").fill("Club research");
    assert.equal(await timers.getByLabel("Projektfokus").inputValue(),"board-club");
    assert.ok(await timers.getByLabel("Projektfokus").isDisabled());
    await timers.getByLabel("Anbieter").selectOption("claude");
    await timers.getByLabel("Modell",{exact:true}).fill("claude-sonnet-5-5");
    await timers.getByLabel("Tokens").fill("10000");
    await timers.getByLabel(/API-Gegenwert/).fill("1");
    await timers.getByLabel(/Recherchewunsch/).fill("Research member invitations");
    const folder=join(data,"discovery-runs");
    const existing=new Set(readdirSync(folder));
    const slot = new Date(Date.now()+96000);
    await timers.getByLabel("Zeitzone").fill("UTC");
    await timers.getByLabel("Uhrzeit").fill(slot.toISOString().slice(11,16));
    const weekday=(slot.getUTCDay()+6)%7;
    for(let i=0;i<7;i++) if(i!==weekday)await timers.locator("#timer-days label").nth(i).click();
    assert.ok(await timers.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    await timers.getByText("Zeitplan speichern").click();
    await timers.getByText("Pausiert",{exact:true}).waitFor();
    await timers.getByText("Aktivieren",{exact:true}).click();
    await timers.getByText("Aktiv",{exact:true}).waitFor();
    await page.goto("http://127.0.0.1:8894/?fabrik=board-club&linie=portfolio");
    await page.locator("#portfolio-timers").click();
    await timers.getByText("＋ Zeitplan erstellen").click();
    await timers.getByLabel("Name des Zeitplans").fill("Calendar check");
    await timers.locator("[name=title]").fill("Timed calendar review");
    await timers.locator("[name=brief]").fill("Review monthly calendar events");
    await timers.getByLabel("Anbieter").selectOption("claude");
    await timers.getByLabel("Modell",{exact:true}).fill("claude-opus-5-5");
    await timers.getByLabel("Tokens").fill("5000");
    await timers.getByLabel("Zeitzone").fill("UTC");
    await timers.getByLabel("Uhrzeit").fill(slot.toISOString().slice(11,16));
    await timers.getByLabel("Automatisch starten").check();
    await timers.getByText("Zeitplan speichern").click();
    await timers.getByText("Aktiv",{exact:true}).waitFor();
    await page.close();
    let delivery;
    for(let i=0;i<125;i++){
      const name=readdirSync(folder).find(file=>file.endsWith(".json") && !existing.has(file));
      if(name)delivery=JSON.parse(readFileSync(join(folder,name)));
      if(delivery && delivery.outcome!=="running")break;
      await new Promise(resolve=>setTimeout(resolve,1000));
    }
    assert.equal(delivery?.outcome,"passed",JSON.stringify(delivery));
    assert.equal(delivery.project,"board-club");
    assert.equal(delivery.measurement.model,"claude-sonnet-5-5");
    assert.equal(delivery.outputs.length,3);
    assert.match(readFileSync(join(f.root,"prompts.log"),"utf8"),/Research member invitations/);
    // The host completes the review before the UI reconciles the native job.
    const latest=()=>JSON.parse(readFileSync(join(data,"portfolio-latest/board-club.json")));
    for(let i=0;i<45;i++){
      const row=latest();
      if(row.title==="Timed calendar review" &&
         existsSync(join(data,"portfolio-review/results",row.job+".json")))break;
      await new Promise(resolve=>setTimeout(resolve,1000));
    }
    assert.equal(latest().title,"Timed calendar review");
    const after=await browser.newPage({viewport:{width:390,height:844}});
    await after.addInitScript(t=>sessionStorage.setItem("factory-windmill-token",t),token);
    await after.goto("http://127.0.0.1:8894/?fabrik=board-club&linie=portfolio");
    await after.locator("#portfolio-receipt").filter({hasText:"Planreview abgeschlossen"}).waitFor();
    assert.equal(latest().outcome,"passed");
    assert.equal(latest().assessment.model,"claude-opus-5-5");
    await after.goto("http://127.0.0.1:8894/?fabrik=board-club&linie=ideen");
    await after.locator("#portfolio-timers").click();
    await after.getByRole("button",{name:"Pausieren",exact:true}).click();
    await after.getByRole("button",{name:"Bearbeiten",exact:true}).click();
    assert.equal(await after.locator("#timer-form [name=brief]").inputValue(),"Research member invitations");
    assert.equal(await after.locator("#timer-form [name=cost]").inputValue(),"1");
  } finally {
    await browser.close(); worker.kill(); ui.kill(); source.close(); f.close();
  }
});

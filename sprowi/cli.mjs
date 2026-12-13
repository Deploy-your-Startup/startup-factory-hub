import { spawnSync } from "node:child_process";
import {
  existsSync,
  mkdirSync,
  readFileSync,
  readdirSync,
  writeFileSync,
} from "node:fs";
import { join, resolve } from "node:path";
import { parseArgs } from "node:util";
import { ENGINES, hubRoot, loadConfig, readJson, registryProjects, resolveEngine, resolveProject, supportsSandboxSkillIsolation } from "./lib.mjs";
import { evaluateSelectedIdea, experimentDirectory, makeIdeaTask, selectIdea } from "./experiment.mjs";

const USAGE = "From the portfolio folder: <hub>/scripts/sprowi.sh discover [run|schedule|status|feedback|file] | ideas | select | new | evaluate | doctor";
const [command, ...rest] = process.argv.slice(2);

function fail(message) {
  console.error(message);
  process.exit(1);
}

function newTask(projectName, slug, experiment) {
  if (!/^[a-z0-9-]+$/.test(slug)) fail("Invalid slug");
  resolveProject(projectName);
  const ideaTask = experiment ? makeIdeaTask(experiment) : null;
  const root = join(hubRoot, ".factory-hub/sprowi/tasks", projectName);
  mkdirSync(root, { recursive: true });
  const existing = readdirSync(root).filter((entry) => /^\d{3}-/.test(entry));
  const number = String(existing.length + 1).padStart(3, "0");
  const directory = join(root, `${number}-${slug}`);
  if (existsSync(directory)) fail(`${directory} already exists.`);
  mkdirSync(directory);

  writeFileSync(
    join(directory, "task.md"),
    ideaTask ?? `# Task\n\n<One sentence that says what should be true afterwards.>\n\n## Details\n\n- \n\n## Out of scope\n\n- \n`,
  );
  writeFileSync(
    join(directory, "acceptance-tests.md"),
    experiment
      ? `# Acceptance tests\n\n- GIVEN a real test participant, WHEN they complete the primary action, THEN the action is recorded with a stable participant ID and timestamp.\n- GIVEN internal test traffic, WHEN the same action occurs, THEN it can be excluded from the KPI count.\n- GIVEN the recorded events, WHEN the measurement window ends, THEN the event count and sample size can be exported with a reproducible source.\n`
      : `# Acceptance tests\n\n## <Scenario name>\n\n- GIVEN <starting state>\n- WHEN <the action>\n- THEN <the observable outcome>\n`,
  );
  console.log(`${directory}\n\nUse task.md as the brief in Factory Hub.`);
}

function check(label, ok, hint) {
  console.log(`${ok ? "ok  " : "FAIL"} ${label}${ok || !hint ? "" : `\n     ${hint}`}`);
  return ok;
}

function doctor(engineName) {
  let healthy = true;
  healthy &= check(
    "docker",
    spawnSync("docker", ["version"], { stdio: "ignore" }).status === 0,
    "Start Docker Desktop 4.58 or newer.",
  );
  healthy &= check("sbx", spawnSync("sbx", ["version"], { stdio: "ignore" }).status === 0, "brew install sbx");
  healthy &= check("sbx supports isolated skills (--skills=off)", supportsSandboxSkillIsolation(), "brew upgrade --cask docker/tap/sbx (keep sandboxOptions.skills: off)");
  healthy &= check(
    "sbx is signed in",
    spawnSync("sbx", ["ls", "--json"], { stdio: "ignore" }).status === 0,
    "sbx login && sbx policy init balanced",
  );

  const defaults = readJson(join(hubRoot, ".factory-hub/sprowi/config.default.json"));
  for (const name of engineName ? [engineName] : ENGINES) {
    const engine = resolveEngine(defaults, name);
    const { service, command } = engine.credential;
    healthy &= command
      ? check(
          `credential for ${name} (from its own command)`,
          spawnSync("bash", ["-lc", command], { stdio: "ignore" }).status === 0,
          `The command failed. For codex this reads ~/.codex/auth.json — run \`codex\` once and sign in.`,
        )
      : check(
          `credential ${service} (engine ${name})`,
          spawnSync("security", ["find-generic-password", "-s", service, "-w"], { stdio: "ignore" }).status === 0,
          `security add-generic-password -U -a "$USER" -s ${service} -T "" -w`,
        );
  }

  healthy &= check("gh", spawnSync("gh", ["auth", "status"], { stdio: "ignore" }).status === 0, "gh auth login");

  process.exit(healthy ? 0 : 1);
}

// --- dispatch -------------------------------------------------------------

try {
  if (command === "discover") {
    const { discoveryCommand } = await import("./discovery.mjs");
    await discoveryCommand(rest);
  } else if (command === "new") {
    const { values, positionals } = parseArgs({ args: rest, options: { experiment: { type: "string" } }, allowPositionals: true });
    if (positionals.length !== 2) fail(USAGE);
    newTask(positionals[0], positionals[1], values.experiment);
  } else if (command === "select") {
    if (rest.length !== 2) fail(USAGE);
    const directory = selectIdea(rest[0], rest[1]);
    console.log(`Selected ${rest[0]} in ${directory}. Complete experiment.json before creating an implementation task.`);
  } else if (command === "evaluate") {
    if (rest.length !== 1) fail(USAGE);
    const result = evaluateSelectedIdea(rest[0]);
    console.log(JSON.stringify({ experiment: experimentDirectory(rest[0]), ...result }, null, 2));
  } else if (command === "doctor") {
    doctor(parseArgs({args: rest, options: {engine:{type:"string"}}}).values.engine);
  } else if (command === "ideas") {
    const { discoveryCommand } = await import("./discovery.mjs");
    await discoveryCommand(["run", "--fresh", ...rest]);
  } else {
    console.log(USAGE);
    process.exit(command ? 1 : 0);
  }
} catch (error) {
  fail(error.message);
}

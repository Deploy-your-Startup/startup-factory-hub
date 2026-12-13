// Review only the registered brief at its admitted commit. Never run a feature loop.
import {readFileSync, writeFileSync} from "node:fs";
import {join} from "node:path";
import {runStation} from "../sprowi/run-local.mjs";
const [, directory, staged, project, , engine, model] = process.argv.slice(2);
const order = JSON.parse(readFileSync(staged, "utf8"));
const line = order.line;
const station = line.stations[line.stations[line.entry].on.ready.to];
if (station.uses !== "sprowi.plan-review") throw new Error("Unexpected station");
writeFileSync(join(directory, "task.md"), order.inputs.brief, {flag:"wx"});
writeFileSync(join(directory, "review.md"), "Assess feasibility, missing acceptance criteria and risks in this plan. No implementation is expected.", {flag:"wx"});
const result = await runStation({
  projectName:project, taskDirectory:directory, reviewRevision:order.inputs.revision,
  engineName:order.settings?.engine || engine || station.engine || undefined,
  model:order.settings?.model || (order.settings?.engine ? undefined : model || station.model || undefined),
  budget:order.settings?.budget,
  outputDirectory:join(directory,"sandbox-output")
});
if (!result.verdict) throw new Error("Missing verdict");
writeFileSync(join(directory,"assessment.json"),JSON.stringify({
  engine:result.engine, outcome:result.verdict.pass?"passed":"findings", findings:result.verdict.findings
}),{flag:"wx"});

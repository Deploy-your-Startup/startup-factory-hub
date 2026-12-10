// Execute exactly one Windmill station using the owner's trusted Sprowi installation.
import {mkdirSync, readFileSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const [hub, directory, staged, project, job, engineOverride, modelOverride] = process.argv.slice(2);
const moduleAt = name => import(pathToFileURL(join(hub, 'sprowi', name + '.mjs')));
const {prepareFeature, openBrief} = await moduleAt('factory-feature');
const {openSession} = await moduleAt('run-session');
const {tuneStation} = await moduleAt('factory-settings');
const {openSkills} = await moduleAt('factory-skills');
const order = JSON.parse(readFileSync(staged, 'utf8'));
const definition = order.line, revision = order.inputs.revision;
const station = definition.stations[definition.stations[definition.entry].on.ready.to];
if (station.uses !== 'sprowi.plan-review') throw new Error('Unsupported review station');
const task = join(hub, 'sprowi/tasks', project, job);
mkdirSync(task, {recursive:true, mode:0o700});
writeFileSync(join(task, 'task.md'), order.inputs.brief, {flag:'wx', mode:0o600});
const overrides = {};
if (engineOverride) overrides.engine = engineOverride;
if (modelOverride) overrides.model = modelOverride;
const brief = prepareFeature({for:project, task:job, workflow:'feature', startupRevision:revision,
  definition, budget:definition.budget, overrides}, directory);
const {config, taskDirectory} = openBrief(brief, directory, definition.budget);
const {engine} = tuneStation(config, overrides, station, openSkills(brief, directory, station));
const session = openSession({projectName:project, config, taskDirectory, expectedRevision:revision,
  outputDirectory:join(directory, "sandbox-output")});
try {
  session.prepareAgent(engine);
  const result = session.reviewPlan(engine, 'review');
  const verdict = result.verdict;
  const report = {outcome:verdict ? (verdict.pass ? 'passed':'findings') : 'failed',
    engine:engine.name, model:engine.model, findings:verdict?.findings || []};
  if (!verdict) report.error = 'Sprowi hat kein gültiges Planreview zurückgegeben.';
  writeFileSync(join(directory, 'assessment.json'), JSON.stringify(report), {mode:0o600});
} finally { session.close(); }

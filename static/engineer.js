import {openEngineer} from './coach-ui.js';

const byId = id => document.getElementById(id);
const dialog = byId('engineer');
const open = byId('engineer-open');
const body = byId('engineer-body');
const status = byId('engineer-status');
let selected, pending;

function node(tag, text) {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
}

function render(run, {current, previous, findings, trial, history}) {
  const metrics = node('table', '');
  const header = metrics.insertRow();
  header.append(node('th', 'Run evidence'));
  if (previous) header.append(node('th', 'Previous'));
  header.append(node('th', 'Current'));
  function row(label, read) {
    const tr = metrics.insertRow();
    tr.append(node('th', label));
    for (const sample of [previous, current].filter(Boolean)) {
      tr.insertCell().textContent = read(sample) ?? 'Unknown';
    }
  }
  const seconds = value => value == null ? null : Math.round(value) + ' s';
  const dollars = value => value == null ? null : '$' + value.toFixed(4);
  row('Outcome', r => r.state);
  row('Scenarios in passing JUnit tests', r => r.total && r.marked != null ? r.marked + ' / ' + r.total : null);
  row('Assigned tests', r => r.total ? r.assigned + ' / ' + r.total : null);
  row('Rework rounds', r => r.rework);
  row('Policy denials', r => r.policy_denials);
  row('Owner denials', r => r.owner_denials);
  row('Human decisions', r => r.interventions);
  row('Human wait', r => seconds(r.wait));
  row('Duration', r => seconds(r.duration));
  row('Tokens', r => r.total_tokens);
  row('Reported cost', r => dollars(r.reported_usd));
  row('Estimated API cost', r => dollars(r.api_usd));
  const setup = node('details', '');
  setup.append(node('summary', 'Revisions and models'));
  for (const r of [previous, current].filter(Boolean)) {
    setup.append(node('h4', 'Run ' + r.id), node('p', 'Result · ' + (r.revision || 'Unknown')),
      node('p', 'Base · ' + (r.base || 'Unknown')),
      node('p', 'Harness · ' + (r.harness || 'Unknown')),
      node('p', 'Configuration · ' + r.configuration));
    for (const [stage, model] of Object.entries(r.models)) setup.append(node('p', stage + ' · ' + (model || 'Unknown')));
  }
  const diagnosis = node('article', '');
  diagnosis.append(node('h3', 'Suggested change'));
  for (const finding of findings) diagnosis.append(node('p', finding));
  if (current.unresolved.length) diagnosis.append(node('code', current.unresolved.join(' · ')));
  if (current.issue) diagnosis.append(node('p', current.issue));
  const draft = node('button', 'Prepare agent request →');
  draft.className = 'primary';
  draft.onclick = () => {
    dialog.close();
    openEngineer(run, findings);
  };
  diagnosis.append(node('p', 'Review the request before sending. Model usage may incur costs. Git changes require approval.'), draft);
  body.append(diagnosis);
  if (history) {
    const stopped = Object.values(history.stops).reduce((sum, n) => sum + n, 0);
    body.append(node('h3', history.partial ? 'Partial attempt history' : 'Order history'),
      node('p', history.attempts + ' attempts · ' + stopped + ' stopped · ' +
        (history.decisions ?? 'Unknown') + ' human decisions'));
  }
  const evidence = node('details', '');
  evidence.append(node('summary', 'Compare run evidence and usage'), metrics, node('p', 'Test assignment alone does not prove correct behavior.'),
    node('p', previous && trial ? 'Same task and base. Plans and scenario sets may differ. This is a separate trial.' :
      previous ? 'Same task, plan and base. Historical attempts may differ in several settings.' :
      'No comparable completed predecessor for this task, plan and base.'));
  body.append(evidence, setup);
}

export function updateEngineer(run, api) {
  const id = ['completed', 'stopped'].includes(run?.state) && run.configuration?.flow?.storage !== 'records'
    && !run.id.startsWith('portfolio-') ? run.id : null;
  open.hidden = !id;
  for (const name of ['requirement-report', 'review-comparison']) {
    byId('engineer-' + name).hidden = run?.state !== 'completed';
  }
  if (selected === id) return;
  selected = id;
  pending = null;
  if (dialog.open) dialog.close();
  open.onclick = async () => {
    const request = pending = Symbol();
    body.replaceChildren();
    status.textContent = 'Checking local evidence …';
    dialog.showModal();
    try {
      const report = await api('/runs/' + encodeURIComponent(id) + '/engineer');
      if (request !== pending || !dialog.open) return;
      status.textContent = run.example ? 'Synthetic sample data' : 'Local analysis · No model call';
      render(run, report);
    } catch {
      if (request === pending) status.textContent = 'Run evidence unavailable. Reopen to try again.';
    }
  };
}
for (const name of ['requirement-report', 'review-comparison']) {
  byId('engineer-' + name).onclick = () => {
    dialog.close();
    byId(name + '-open').click();
  };
}

import {openConversationReview, openEngineer, openLineReview} from './coach-ui.js';
import {renderMemory} from './engineer-cause.js';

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

function details(title) {
  const section = node('details', '');
  section.append(node('summary', title));
  return section;
}

const counts = items => Object.entries(items).map(([key, n]) => key + ' × ' + n).join(', ');
const value = number => number == null ? 'Unknown' : Number(number.toFixed(4)).toLocaleString('en-GB');
function usageText(data) {
  if (!data.measured) return data.calls ? '0 / ' + data.calls + ' calls measured · Tokens unknown' : 'No recorded model calls';
  const tokens = data.total == null ? 'Partial · ' + value(data.known_tokens) + ' known' : value(data.total);
  return data.measured + ' / ' + data.calls + ' calls measured · ' + tokens + ' tokens';
}

function breakdown(title, data) {
  const section = details(title);
  section.append(node('p', data.completed + ' / ' + data.attempts + ' attempts completed · ' +
    data.first_pass + ' / ' + data.first_attempts + ' initial attempts passed without rework'),
    node('p', usageText(data)), node('p', 'Estimated API cost (USD) · ' + value(data.api_usd) +
      ' · Reported (USD) · ' + value(data.reported_usd)),
    node('p', 'Rework · ' + value(data.rework) + ' · Human decisions · ' + value(data.interventions)));
  for (const [name, metric] of Object.entries(data.scores || {})) {
    section.append(node('p', name.replaceAll('_', ' ') + ' · ' + metric.threshold + ' · ' +
      metric.passed + ' passed out of ' + metric.measured + ' measured attempts'));
  }
  if (data.successful_orders) {
    for (const [key, metric] of Object.entries(data.per_success)) {
      section.append(node('p', (key === 'total' ? 'Tokens' : key === 'api_usd' ? 'API USD' : 'Reported USD') +
        ' per successful order · ' + value(metric.mean) + ' · ' + metric.samples + ' / ' +
        data.successful_orders + ' measured'));
    }
  }
  if (data.missing_visits) section.append(node('p', 'Some visit records are missing.'));
  if (counts(data.stops)) section.append(node('p', 'Stopped at · ' + counts(data.stops)));
  for (const [stage, s] of Object.entries(data.stations)) {
    const visit = details(stage + ' · ' + s.visits + ' visits · ' + s.calls + ' calls');
    visit.append(node('p', s.first_pass + ' / ' + s.attempts + ' passed on first visit · ' +
      value(s.visit_seconds) + ' s at station'), node('p', usageText(s)), node('p', 'Model time · ' + value(s.seconds) +
      ' s · Estimated API cost (USD) · ' + value(s.api_usd)));
    for (const [label, items] of [['Outcomes', s.outcomes], ['Problems', s.problems], ['Retries', s.retries],
        ['Call issues', s.call_issues], ['Requested models', s.requested], ['Reported models', s.reported],
        ['Legacy model records', s.legacy_models]]) {
      if (counts(items)) visit.append(node('p', label + ' · ' + counts(items)));
    }
    if (s.continuation.calls || s.retry_wait) visit.append(node('p', 'Retry wait · ' + value(s.retry_wait) +
      ' s · Resumed work · ' + usageText(s.continuation) + ' · ' + value(s.continuation.seconds) + ' s'));
    section.append(visit);
  }
  return section;
}

function scores(report) {
  const section = details('Benchmark results');
  const status = item => item.pass == null ? 'Unknown' : (item.pass ? 'Pass' : 'Miss') +
    ' (' + (typeof item.value === 'number' ? value(item.value) : item.value) + ')';
  const label = key => key.replaceAll('_', ' ');
  for (const [name, task] of Object.entries(report.tasks)) {
    section.append(node('p', name + (task.selected ? ' · Selected task' : '') +
      ' · ' + task.attempts + ' attempts · ' + task.trials + ' trials'));
    if (task.run) {
      const pair = details((task.trials ? 'Latest trial ' : 'Latest attempt ') + task.run);
      if (task.source) pair.append(node('p', 'Source ' + task.source +
        (task.comparable ? ' · Matched' : ' · Separate evidence only')));
      for (const [key, row] of Object.entries(task.scores)) {
        pair.append(node('p', label(key) + ' · ' + (task.baseline ? status(task.baseline[key]) + ' → ' : '') + status(row)));
      }
      section.append(pair);
    }
  }
  for (const [key, row] of Object.entries(report.current)) {
    section.append(node('p', label(key) + (row.threshold == null ? '' : ' · ' + row.threshold) +
      ' · ' + (report.previous ? status(report.previous[key]) + ' → ' : '') + status(row)));
  }
  if (report.comparable) {
    section.append(node('p', 'Change from baseline · ' + Object.entries(report.changes)
      .map(([k, v]) => k.replaceAll('_', ' ') + ' ' + (v > 0 ? '+' : '') + value(v)).join(' · ')));
  } else section.append(node('p', 'No matched task, base, plan and evidence for a direct comparison.'));
  section.append(node('p', 'Advisory only. Review assertions and run a separate trial before adopting a change.'));
  return section;
}

function render(run, {current, previous, findings, trial, history, order, versions, benchmark, memory, line_review: line}, api) {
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
  const conversation = node('article', '');
  const review = node('button', 'Review conversation →');
  review.onclick = () => {
    dialog.close();
    openConversationReview(run);
  };
  conversation.append(node('h3', 'Conversation'),
    node('p', 'An agent reads the questions, answers and recorded sessions of this run and checks them against ' +
      'fixed rules. Every confirmed problem shows its exact passage. Model usage may incur costs. ' +
      'You choose the model before sending.'), review);
  if (line) {
    const section = node('article', '');
    section.append(node('h3', 'Across project orders'),
      node('p', line.successful + ' of ' + line.orders + ' orders completed · ' + line.clean +
        ' of ' + line.completed + ' successful attempts without rework. Standalone orders only. Trials excluded.'));
    if (line.scheduled) {
      const checkpoint = details('Automatic review · ' + line.scheduled.orders + ' orders');
      checkpoint.append(node('p', line.scheduled.findings.join(' ') || 'No recurring issue found.'));
      section.append(checkpoint);
    }
    for (const finding of line.findings) section.append(node('p', finding));
    if (line.available) {
      const prepare = node('button', 'Preview line improvements');
      prepare.onclick = async () => {
        prepare.disabled = true;
        status.textContent = 'Validating against the current project …';
        const request = pending;
        try {
          const saved = await api('/factory/coach', {line_review:true, factory_id:run.factory_id,
            run_id:run.id, message:'Review recurring findings across orders'});
          if (request !== pending || !dialog.open) return;
          dialog.close();
          await openLineReview(run, saved);
        } catch (error) {
          if (request === pending) status.textContent = error.message;
        } finally { prepare.disabled = false; }
      };
      section.append(node('p', 'Uses local evidence. No model call or Git change.'), prepare);
    }
    body.append(section);
  }
  body.append(diagnosis, conversation);
  if (memory?.length) body.append(renderMemory(memory));
  if (history) {
    const stopped = Object.values(history.stops).reduce((sum, n) => sum + n, 0);
    body.append(node('h3', history.partial ? 'Partial attempt history' : 'Order history'),
      node('p', history.attempts + (history.attempts === 1 ? ' attempt · ' : ' attempts · ') + stopped + ' stopped · ' +
        (history.decisions ?? 'Unknown') + ' human decisions'));
  }
  const evidence = node('details', '');
  evidence.append(node('summary', 'Compare run evidence and usage'), metrics, node('p', 'Test assignment alone does not prove correct behavior.'),
    node('p', previous && trial ? 'Same task and base. Plans and scenario sets may differ. This is a separate trial.' :
      previous ? 'Same task, plan and base. Historical attempts may differ in several settings.' :
      'No comparable completed predecessor for this task, plan and base.'));
  if (current.usage) body.append(node('p', usageText(current.usage)));
  if (benchmark) body.append(scores(benchmark));
  if (order) body.append(breakdown('Station details across this order', order));
  if (versions && Object.keys(versions).length) {
    const lines = details('Line versions · excluding trials');
    for (const [id, data] of Object.entries(versions)) {
      lines.append(breakdown(id.slice(0, 12) + (id === current.configuration ? ' · Current' : '') +
        ' · ' + data.attempts + ' attempts', data));
    }
    body.append(lines);
  }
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
      render(run, report, api);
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

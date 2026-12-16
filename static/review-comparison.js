const dialog = document.getElementById('review-comparison');
const open = document.getElementById('review-comparison-open');
const status = document.getElementById('review-comparison-status');
const content = document.getElementById('review-comparison-content');
const history = document.getElementById('review-comparison-history');
const select = history.querySelector('select');
const date = new Intl.DateTimeFormat('en-GB', {dateStyle:'medium', timeStyle:'medium'});
const number = new Intl.NumberFormat('en-GB', {minimumFractionDigits:2, maximumFractionDigits:2});
const verdicts = {supported:'Evidence supported', linked:'Test assigned', open:'Evidence open',
  contradiction:'Contradiction', unknown:'Evidence unknown'};
const results = {
  behavior_improved:'Behavior improved',
  score_only:'Only the score increases',
  no_improvement:'No gain measured',
  incomplete:'Comparison cancelled',
};
const aborts = {
  model_unavailable:'Model endpoint unavailable',
  model_timeout:'Model endpoint timed out',
  review_limit:'Review limit reached',
  invalid_review:'Invalid review response',
  no_repair:'No rework planned for the finding',
  check_failed:'Project check failed',
};
let runId, loading;

function element(tag, value) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  return node;
}

function details(label, className = '') {
  const node = element('details');
  node.className = className;
  node.append(element('summary', label));
  return node;
}

function revision(label, sha) {
  const node = element('p', label + ' · ');
  node.append(element('code', sha));
  return node;
}

function settings(report) {
  const node = details('Experiment setup and review instructions');
  const limits = report.limits;
  node.append(
    element('p', report.repeats + ' repetitions per variant and task. The order alternates for each pair.'),
    element('p', 'Per trial: ' + limits.review_calls + ' review calls, at most ' +
      limits.rework_rounds + ' rework rounds, ' + limits.output_tokens + ' output tokens per review, ' +
      limits.review_timeout_s + ' s per model call and ' + limits.check_timeout_s + ' s per check.'),
    revision('Git base', report.base_revision),
    revision('Approved plan', report.approved_revision),
    ...(report.candidate_revision ? [revision('Delivery revision of the search run', report.candidate_revision)] : []),
    revision('SHA-256 of the held-out test', report.heldout_sha256),
    element('h4', 'A · Existing instruction'), element('pre', report.prompts.A),
    element('h4', 'B · Instruction with scenario IDs'), element('pre', report.prompts.B),
    element('h4', 'Shared response format'), element('pre', report.review_contract),
  );
  return node;
}

function armResult(arm, total, markerScore) {
  const node = element('section');
  node.className = 'comparison-arm';
  node.setAttribute('aria-label', 'Variant ' + arm.arm);
  node.append(element('h4', 'Variant ' + arm.arm));
  if (arm.abort) node.append(element('p', 'Cancelled · ' + aborts[arm.abort]));
  const metrics = element('dl');
  metrics.className = 'comparison-metrics';
  for (const [label, value] of [
    ['Score', arm.score + ' / ' + total + (markerScore ? ' with JUnit marker' : ' supported')],
    ['Confirmed findings', arm.confirmed_gaps],
    ['False positives', arm.false_alarms],
    ['Unresolved findings', arm.unknown_findings],
    ['Rework rounds', arm.rework_rounds],
    ['Model calls', arm.review_calls],
    ['Total duration', number.format(arm.duration_s) + ' s'],
    ['Of which evaluation', number.format(arm.scorer_s * 1000) + ' ms'],
    ['Tokens', arm.tokens ?? 'unknown'],
    ['Cost', arm.cost_eur === null ? 'unknown' : number.format(arm.cost_eur) + ' €'],
  ]) metrics.append(element('dt', label), element('dd', value));
  const outcomes = element('ul');
  for (const [scenario, behavior] of Object.entries(arm.behavior)) {
    const probe = element('span', behavior === null ? 'unknown' : behavior ? 'passed' : 'failed');
    probe.dataset.result = String(behavior);
    const item = element('li', scenario + ' · ');
    const verdict = arm.judgments[scenario].verdict;
    item.append(probe, ' · ' + (markerScore && verdict === 'supported' ? 'JUnit marker present' : verdicts[verdict]));
    outcomes.append(item);
  }
  node.append(metrics, element('p', 'Held-out behavioral test'), outcomes);
  const receipts = details('Git revisions and check evidence');
  receipts.append(revision('Start', arm.start_revision), revision('Result', arm.final_revision));
  const checks = element('ul');
  for (const check of arm.checks) {
    checks.append(element('li', check.action + ' · Exit ' + (check.exit_code ?? 'unknown') +
      ' · ' + (check.scenario_ids?.join(', ') || 'no scenario IDs') +
      ' · ' + number.format(check.duration_s) + ' s'));
  }
  for (const review of arm.review) {
    const findings = review.findings.map(row => row.scenario_id + ' (' +
      (row.kind === 'behavior_gap' ? 'Behavioral finding' : 'Test evidence missing') + ')');
    checks.append(element('li', 'Review · ' + number.format(review.duration_s) + ' s · ' +
      ({pass:'passed', revise:'Rework', unavailable:'without a verdict'})[review.status] +
      (findings.length ? ' · ' + findings.join(', ') : '') +
      (review.evidence.length ? ' · JUnit marker for ' + review.evidence.join(', ') : '')));
  }
  receipts.append(checks);
  node.append(receipts);
  return node;
}

function render(report) {
  const historical = report.rule.id === 'requirement-evidence' && report.rule.version === 1;
  const markerScore = historical || report.score_metric === 'passed-junit-scenario-ids';
  content.replaceChildren(
    element('p', 'Reproducible demo with synthetic search tasks and a local model endpoint. ' +
      'This experiment provides no empirical evidence about real models.'),
    element('p', 'Model ' + report.model + ' · Evaluation rule ' + report.rule.id + ' v' + report.rule.version),
    element('p', 'You decide whether to adopt an instruction.'),
  );
  if (!report.candidate_revision) content.append(element('p',
    'Historical comparison. The delivery revision was checked through the starting revisions of the regular trials.'));
  if (markerScore) content.append(element('p',
    'The score counts scenario IDs in passed JUnit tests. The separate behavioral test checks the requirements.'));
  content.append(settings(report));
  for (const task of report.tasks) {
    const card = element('article');
    const heading = element('h3', task.title);
    heading.id = 'comparison-task-' + task.id;
    card.setAttribute('aria-labelledby', heading.id);
    card.append(heading);
    const counts = new Map();
    for (const pair of task.pairs) counts.set(pair.result, (counts.get(pair.result) || 0) + 1);
    card.append(element('p', Array.from(counts, ([key, count]) =>
      results[key] + ' · ' + count + '/' + task.pairs.length).join(' · ')));
    for (const pair of task.pairs) {
      const row = details('Repetition ' + pair.repeat + ' · ' + results[pair.result], 'comparison-pair');
      const arms = element('div');
      arms.className = 'comparison-arms';
      arms.append(
        armResult(pair.arms.A, report.scenarios.length, markerScore),
        armResult(pair.arms.B, report.scenarios.length, markerScore),
      );
      row.append(arms);
      card.append(row);
    }
    content.append(card);
  }
}

export function updateReviewComparison(run, api) {
  const next = run?.state === 'completed' && !run.id.startsWith('portfolio-') ? run.id : null;
  open.hidden = !next;
  if (runId === next) return;
  if (dialog.open) dialog.close();
  runId = next;
  open.onclick = async () => {
    const attempt = Symbol();
    loading = attempt;
    content.replaceChildren();
    select.replaceChildren();
    select.onchange = null;
    history.hidden = true;
    status.textContent = 'Loading comparisons …';
    dialog.showModal();
    try {
      const reports = await api('/runs/' + encodeURIComponent(runId) + '/review-comparisons');
      if (loading !== attempt || !dialog.open) return;
      status.textContent = reports.length ? '' : 'There is no local comparison for this run yet.';
      if (!reports.length) return;
      for (const report of reports) {
        const option = element('option', date.format(new Date(report.created)) + ' · ' + report.id.slice(0, 8));
        option.value = report.id;
        select.append(option);
      }
      history.hidden = reports.length === 1;
      select.onchange = () => render(reports.find(report => report.id === select.value));
      render(reports[0]);
    } catch {
      if (loading === attempt && dialog.open) status.textContent = 'The comparisons are currently unavailable.';
    }
  };
}

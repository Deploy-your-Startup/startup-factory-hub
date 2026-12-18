const dialog = document.getElementById('requirement-report');
const open = document.getElementById('requirement-report-open');
const evaluate = document.getElementById('requirement-evaluate');
const status = document.getElementById('requirement-report-status');
const content = document.getElementById('requirement-report-content');
const history = document.getElementById('requirement-report-history');
const select = history.querySelector('select');
const labels = {linked:'Test assigned', supported:'Supported', open:'Open', contradiction:'Contradiction', unknown:'Unknown'};
const date = new Intl.DateTimeFormat('en-GB', {dateStyle:'medium', timeStyle:'medium'});
let runId, loading;
dialog.addEventListener('close', () => { if (!dialog.open) loading = null; });

function element(tag, value) {
  const node = document.createElement(tag);
  node.textContent = value;
  return node;
}

function source(ref) {
  const node = element('code', ref.path + ':' + ref.line);
  node.title = ref.revision;
  return node;
}

function assessment(title, value) {
  const section = element('section', '');
  const heading = element('h4', title + ' · ' + labels[value.verdict]);
  heading.dataset.verdict = value.verdict;
  section.append(heading, element('p', value.reason));
  if (value.evidence.length) {
    const list = element('ul', '');
    for (const ref of value.evidence) {
      const row = element('li', '');
      if (ref.path) {
        row.append(source(ref), ' · ' + ref.test + (ref.report_path ? '' : ' · ' + ref.outcome));
      }
      if (ref.report_path) {
        if (ref.path) row.append(' · ');
        if (ref.station) row.append(ref.station + ' · ');
        row.append(element('code', ref.step_id + ' / ' + ref.action),
          ' · ' + ref.report_path + ' · ' + ref.scenario_id + ' · ' + ref.outcome);
      }
      list.append(row);
    }
    section.append(list);
  }
  return section;
}

function render(report) {
  content.replaceChildren();
  if (report.example) {
    const example = element('p', 'Synthetic sample data');
    example.className = 'hint';
    content.append(example);
  }
  const facts = element('details', '');
  facts.append(element('summary', 'Run data'),
    element('p', 'Run ' + report.run_id + ' · Rule ' + report.rule.id + ' v' + report.rule.version));
  for (const [label, revision] of [['Result', report.revision], ['Approval', report.approved_revision]]) {
    const value = element('p', label + ' · ');
    value.append(element('code', revision || 'unknown'));
    facts.append(value);
  }
  if (report.facts.diff_files !== null) {
    facts.append(element('p', report.facts.diff_files + ' changed files compared with the base revision'));
  }
  if (report.facts.check_visits?.length) {
    for (const visit of report.facts.check_visits) {
      facts.append(element('p', visit.station + ' · Check visit ' + visit.step_id + ' · ' + visit.revision));
    }
  } else if (report.facts.step_id) facts.append(element('p', 'Check visit ' + report.facts.step_id));
  if (report.facts.checks.length) {
    const list = element('ul', '');
    for (const check of report.facts.checks) {
      list.append(element('li', check.action + ' · Exit code ' + check.exit_code));
    }
    facts.append(list);
  }
  content.append(facts);
  for (const issue of new Set([report.issue, report.facts.evidence_issue])) {
    if (issue) content.append(element('p', issue));
  }
  for (const [key, counts] of Object.entries(report.counts)) {
    const labelsAndCounts = Object.keys(labels)
      .filter(verdict => verdict in counts && !(key === 'rule' && 'linked' in counts && verdict === 'supported' && !counts[verdict]))
      .map(verdict => {
        const total = counts[verdict];
        if (verdict === 'linked') return total + (total === 1 ? ' test assigned' : ' tests assigned');
        if (verdict === 'contradiction') return total + (total === 1 ? ' contradiction' : ' contradictions');
        return total + ' ' + labels[verdict].toLowerCase();
      });
    content.append(element('p', (key === 'rule' ? 'Evaluation rule' : 'Model ' + report.model) +
      ' · ' + labelsAndCounts.join(' · ')));
  }
  if (report.scenarios.length) {
    content.append(element('p', 'The assignment leads to the test. Whether it covers the expected behavior can be judged from its assertions or with an independent behavioral test.'));
  }
  const resolved = element('details', '');
  const summary = element('summary', '');
  resolved.append(summary);
  const attention = new Set(['open', 'unknown', 'contradiction']);
  for (const scenario of report.scenarios) {
    const card = element('article', '');
    const plan = element('p', 'Approved plan · ');
    plan.append(source(scenario.plan));
    card.append(element('h3', scenario.id + ' · ' + scenario.title), plan,
      assessment('Evaluation rule', scenario.rule));
    if (scenario.model) card.append(assessment('Model verdict', scenario.model));
    const review = [scenario.rule, scenario.model].some(item => item && attention.has(item.verdict));
    (review ? content : resolved).append(card);
  }
  if (resolved.childElementCount > 1) {
    summary.textContent = 'Other scenarios · ' + (resolved.childElementCount - 1);
    content.append(resolved);
  }
}

export function updateRequirementReport(run, api) {
  const next = run?.state === 'completed' && run.configuration?.flow?.storage !== 'records' && !run.id.startsWith('portfolio-') ? run.id : null;
  open.hidden = !next;
  if (next === runId) return;
  if (dialog.open) dialog.close();
  runId = next;
  open.onclick = async () => {
    const requested = runId, attempt = Symbol();
    loading = attempt;
    content.replaceChildren();
    history.hidden = true;
    select.replaceChildren();
    select.onchange = null;
    evaluate.disabled = true;
    evaluate.onclick = null;
    status.textContent = 'Loading evaluations …';
    dialog.showModal();
    try {
      const reports = await api('/runs/' + encodeURIComponent(requested) + '/evaluations');
      if (loading !== attempt || !dialog.open) return;
      status.textContent = reports.length ? '' : 'There is no local evaluation for this run yet.';
      function addReport(report, first = false) {
        const option = element('option', date.format(new Date(report.created)) +
          ' · ' + (report.model || 'Evaluation rule') + ' · ' + report.id.slice(0, 8));
        option.value = report.id;
        if (first) select.prepend(option);
        else select.append(option);
      }
      for (const report of reports) addReport(report);
      history.hidden = reports.length < 2;
      select.onchange = () => render(reports.find(report => report.id === select.value));
      if (reports.length) render(reports[0]);
      evaluate.disabled = false;
      evaluate.onclick = async () => {
        if (loading !== attempt || evaluate.disabled) return;
        evaluate.disabled = true;
        status.textContent = 'Evaluating check evidence …';
        try {
          const report = await api('/runs/' + encodeURIComponent(requested) + '/evaluations', {});
          if (loading !== attempt || !dialog.open) return;
          reports.unshift(report);
          addReport(report, true);
          history.hidden = reports.length < 2;
          select.value = report.id;
          render(report);
          status.textContent = 'Local evaluation saved.';
        } catch {
          if (loading === attempt && dialog.open) status.textContent = 'Evaluation failed. Open the history again to check what was saved.';
        } finally {
          if (loading === attempt) evaluate.disabled = false;
        }
      };
    } catch {
      if (loading === attempt && dialog.open) status.textContent = 'The evaluations are currently unavailable.';
    }
  };
}

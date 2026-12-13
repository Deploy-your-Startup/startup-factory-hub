const dialog = document.getElementById('requirement-report');
const open = document.getElementById('requirement-report-open');
const status = document.getElementById('requirement-report-status');
const content = document.getElementById('requirement-report-content');
const history = document.getElementById('requirement-report-history');
const select = history.querySelector('select');
const labels = {supported:'Belegt', open:'Offen', contradiction:'Widerspruch', unknown:'Unbekannt'};
const date = new Intl.DateTimeFormat('de-DE', {dateStyle:'medium', timeStyle:'medium'});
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
        row.append(source(ref), ' · ' + ref.test + ' · ' + ref.outcome);
      } else {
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
    const example = element('p', 'Synthetische Beispieldaten');
    example.className = 'hint';
    content.append(example);
  }
  const facts = element('details', '');
  facts.append(element('summary', 'Laufdaten'),
    element('p', 'Lauf ' + report.run_id + ' · Regel ' + report.rule.id + ' v' + report.rule.version));
  for (const [label, revision] of [['Ergebnis', report.revision], ['Freigabe', report.approved_revision]]) {
    const value = element('p', label + ' · ');
    value.append(element('code', revision || 'unbekannt'));
    facts.append(value);
  }
  if (report.facts.diff_files !== null) {
    facts.append(element('p', report.facts.diff_files + ' geänderte Dateien gegenüber der Basisrevision'));
  }
  if (report.facts.step_id) facts.append(element('p', 'Prüfbesuch ' + report.facts.step_id));
  if (report.facts.checks.length) {
    const list = element('ul', '');
    for (const check of report.facts.checks) {
      list.append(element('li', check.action + ' · Exit-Code ' + check.exit_code));
    }
    facts.append(list);
  }
  content.append(facts);
  if (report.issue) content.append(element('p', report.issue));
  for (const [key, counts] of Object.entries(report.counts)) {
    const labelsAndCounts = Object.keys(labels).map(verdict => counts[verdict] + ' ' + labels[verdict]);
    content.append(element('p', (key === 'rule' ? 'Bewertungsregel' : 'Modell ' + report.model) +
      ' · ' + labelsAndCounts.join(' · ')));
  }
  content.append(element('p', 'Ein fehlender Testbeleg lässt das tatsächliche Verhalten offen.'));
  for (const scenario of report.scenarios) {
    const card = element('article', '');
    const plan = element('p', 'Freigegebener Plan · ');
    plan.append(source(scenario.plan));
    card.append(element('h3', scenario.id + ' · ' + scenario.title), plan,
      assessment('Bewertungsregel', scenario.rule));
    if (scenario.model) card.append(assessment('Modellurteil', scenario.model));
    content.append(card);
  }
}

export function updateRequirementReport(run, api) {
  const next = run?.state === 'completed' && !run.id.startsWith('portfolio-') ? run.id : null;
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
    status.textContent = 'Auswertungen werden geladen …';
    dialog.showModal();
    try {
      const reports = await api('/runs/' + encodeURIComponent(requested) + '/evaluations');
      if (loading !== attempt || !dialog.open) return;
      status.textContent = reports.length ? '' : 'Für diesen Lauf liegt noch keine lokale Auswertung vor.';
      if (!reports.length) return;
      for (const report of reports) {
        const option = element('option', date.format(new Date(report.created)) +
          ' · ' + (report.model || 'Bewertungsregel') + ' · ' + report.id.slice(0, 8));
        option.value = report.id;
        select.append(option);
      }
      history.hidden = reports.length === 1;
      select.onchange = () => render(reports.find(report => report.id === select.value));
      render(reports[0]);
    } catch {
      if (loading === attempt && dialog.open) status.textContent = 'Die Auswertungen sind gerade nicht verfügbar.';
    }
  };
}

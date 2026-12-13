const dialog = document.getElementById('review-comparison');
const open = document.getElementById('review-comparison-open');
const status = document.getElementById('review-comparison-status');
const content = document.getElementById('review-comparison-content');
const history = document.getElementById('review-comparison-history');
const select = history.querySelector('select');
const date = new Intl.DateTimeFormat('de-DE', {dateStyle:'medium', timeStyle:'medium'});
const number = new Intl.NumberFormat('de-DE', {minimumFractionDigits:2, maximumFractionDigits:2});
const verdicts = {supported:'Nachweis belegt', linked:'Test zugeordnet', open:'Nachweis offen',
  contradiction:'Widerspruch', unknown:'Nachweis unbekannt'};
const results = {
  behavior_improved:'Verhalten verbessert',
  score_only:'Nur der Score steigt',
  no_improvement:'Kein Gewinn gemessen',
  incomplete:'Vergleich abgebrochen',
};
const aborts = {
  model_unavailable:'Modellgegenstelle nicht verfügbar',
  model_timeout:'Zeitlimit der Modellgegenstelle erreicht',
  review_limit:'Review-Limit erreicht',
  invalid_review:'Ungültige Review-Antwort',
  no_repair:'Keine vorgesehene Nacharbeit für den Befund',
  check_failed:'Projektprüfung fehlgeschlagen',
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
  const node = details('Versuchsaufbau und Review-Anweisungen');
  const limits = report.limits;
  node.append(
    element('p', report.repeats + ' Wiederholungen je Variante und Aufgabe. Die Reihenfolge wechselt je Paar.'),
    element('p', 'Je Versuch: ' + limits.review_calls + ' Review-Aufrufe, höchstens ' +
      limits.rework_rounds + ' Nacharbeit, ' + limits.output_tokens + ' Ausgabetokens je Review, ' +
      limits.review_timeout_s + ' s je Modellaufruf und ' + limits.check_timeout_s + ' s je Prüfung.'),
    revision('Git-Basis', report.base_revision),
    revision('Freigegebener Plan', report.approved_revision),
    ...(report.candidate_revision ? [revision('Lieferstand des Suchlaufs', report.candidate_revision)] : []),
    revision('SHA-256 des zurückgehaltenen Tests', report.heldout_sha256),
    element('h4', 'A · Bestehende Anweisung'), element('pre', report.prompts.A),
    element('h4', 'B · Anweisung mit Szenario-IDs'), element('pre', report.prompts.B),
    element('h4', 'Gemeinsames Antwortformat'), element('pre', report.review_contract),
  );
  return node;
}

function armResult(arm, total, markerScore) {
  const node = element('section');
  node.className = 'comparison-arm';
  node.setAttribute('aria-label', 'Variante ' + arm.arm);
  node.append(element('h4', 'Variante ' + arm.arm));
  if (arm.abort) node.append(element('p', 'Abbruch · ' + aborts[arm.abort]));
  const metrics = element('dl');
  metrics.className = 'comparison-metrics';
  for (const [label, value] of [
    ['Score', arm.score + ' / ' + total + (markerScore ? ' mit JUnit-Markierung' : ' belegt')],
    ['Bestätigte Befunde', arm.confirmed_gaps],
    ['Fehlalarme', arm.false_alarms],
    ['Ungeklärte Befunde', arm.unknown_findings],
    ['Nacharbeiten', arm.rework_rounds],
    ['Modellaufrufe', arm.review_calls],
    ['Gesamtdauer', number.format(arm.duration_s) + ' s'],
    ['Davon Bewertung', number.format(arm.scorer_s * 1000) + ' ms'],
    ['Tokens', arm.tokens ?? 'unbekannt'],
    ['Kosten', arm.cost_eur === null ? 'unbekannt' : number.format(arm.cost_eur) + ' €'],
  ]) metrics.append(element('dt', label), element('dd', value));
  const outcomes = element('ul');
  for (const [scenario, behavior] of Object.entries(arm.behavior)) {
    const probe = element('span', behavior === null ? 'unbekannt' : behavior ? 'bestanden' : 'fehlgeschlagen');
    probe.dataset.result = String(behavior);
    const item = element('li', scenario + ' · ');
    const verdict = arm.judgments[scenario].verdict;
    item.append(probe, ' · ' + (markerScore && verdict === 'supported' ? 'JUnit-Markierung vorhanden' : verdicts[verdict]));
    outcomes.append(item);
  }
  node.append(metrics, element('p', 'Zurückgehaltener Verhaltenstest'), outcomes);
  const receipts = details('Git-Stände und Prüfnachweise');
  receipts.append(revision('Start', arm.start_revision), revision('Ergebnis', arm.final_revision));
  const checks = element('ul');
  for (const check of arm.checks) {
    checks.append(element('li', check.action + ' · Exit ' + (check.exit_code ?? 'unbekannt') +
      ' · ' + (check.scenario_ids?.join(', ') || 'keine Szenario-IDs') +
      ' · ' + number.format(check.duration_s) + ' s'));
  }
  for (const review of arm.review) {
    const findings = review.findings.map(row => row.scenario_id + ' (' +
      (row.kind === 'behavior_gap' ? 'Verhaltensbefund' : 'Testbeleg fehlt') + ')');
    checks.append(element('li', 'Review · ' + number.format(review.duration_s) + ' s · ' +
      ({pass:'bestanden', revise:'Nacharbeit', unavailable:'ohne Urteil'})[review.status] +
      (findings.length ? ' · ' + findings.join(', ') : '') +
      (review.evidence.length ? ' · JUnit-Markierung für ' + review.evidence.join(', ') : '')));
  }
  receipts.append(checks);
  node.append(receipts);
  return node;
}

function render(report) {
  const historical = report.rule.id === 'requirement-evidence' && report.rule.version === 1;
  const markerScore = historical || report.score_metric === 'passed-junit-scenario-ids';
  content.replaceChildren(
    element('p', 'Reproduzierbare Demo mit synthetischen Suchaufgaben und lokaler Modellgegenstelle. ' +
      'Für echte Modelle liefert dieser Versuch keine empirische Aussage.'),
    element('p', 'Modell ' + report.model + ' · Bewertungsregel ' + report.rule.id + ' v' + report.rule.version),
    element('p', 'Über die Übernahme einer Anweisung entscheidest du.'),
  );
  if (!report.candidate_revision) content.append(element('p',
    'Historischer Vergleich. Der Lieferstand wurde über die Startstände der regulären Versuche geprüft.'));
  if (markerScore) content.append(element('p',
    'Der Score zählt Szenario-IDs in bestandenen JUnit-Tests. Der separate Verhaltenstest prüft die Anforderungen.'));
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
      const row = details('Wiederholung ' + pair.repeat + ' · ' + results[pair.result], 'comparison-pair');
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
    status.textContent = 'Vergleiche werden geladen …';
    dialog.showModal();
    try {
      const reports = await api('/runs/' + encodeURIComponent(runId) + '/review-comparisons');
      if (loading !== attempt || !dialog.open) return;
      status.textContent = reports.length ? '' : 'Für diesen Lauf liegt noch kein lokaler Vergleich vor.';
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
      if (loading === attempt && dialog.open) status.textContent = 'Die Vergleiche sind gerade nicht verfügbar.';
    }
  };
}

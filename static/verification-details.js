const outcomes = {
  passed: 'Bestanden',
  exit_nonzero: 'Der Prüfbefehl ist fehlgeschlagen.',
  timeout: 'Das Zeitlimit des Prüfbefehls wurde erreicht.',
  command_unavailable: 'Der Prüfbefehl konnte nicht gestartet werden.',
  revision_changed: 'Der Checkout weicht vom vorgesehenen Commit ab.',
  report_missing: 'Der vereinbarte JUnit-Bericht fehlt.',
  report_stale: 'Der JUnit-Bericht stammt aus einem früheren Schritt.',
  report_invalid: 'Der JUnit-Bericht ist ungültig.',
  report_failed: 'Der JUnit-Bericht meldet Fehler.',
  report_no_tests: 'Der JUnit-Bericht enthält keine ausgeführten Tests.',
};

const reports = {
  not_required: 'Kein Bericht vereinbart',
  not_checked: 'Nicht ausgewertet',
  missing: 'Fehlt',
  stale: 'Veraltet',
  invalid: 'Ungültig',
  failed: 'Fehlgeschlagene Tests',
  no_tests: 'Keine ausgeführten Tests',
  passed: 'Gültig',
};

function text(tag, value) {
  const element = document.createElement(tag);
  element.textContent = value;
  return element;
}

function reportText(check) {
  const state = reports[check.report_status] || 'Historischer Nachweis';
  const counts = check.report;
  const summary = Number.isInteger(counts?.tests) && Number.isInteger(counts?.skipped)
    ? ' · ' + (counts.tests - counts.skipped) + ' ausgeführt · ' + counts.skipped + ' übersprungen' : '';
  return [check.report_path, state + summary].filter(Boolean).join(' · ');
}

export function renderVerification(host, visit, next) {
  const result = visit?.result;
  const checks = result?.checks || result?.hooks || [];
  const block = result?.verification_block === 'checkout_changed';
  host.hidden = !checks.length && !block;
  host.replaceChildren();
  if (host.hidden) return;
  for (const check of checks) {
    const row = document.createElement('article');
    const verdict = outcomes[check.outcome] || (check.exit_code === 0 ? 'Bestanden' : 'Fehlgeschlagen');
    const fields = document.createElement('dl');
    const revision = check.revision || result.delivery?.sha || visit.input_sha || 'Nicht erfasst';
    const exit = check.outcome
      ? (Number.isInteger(check.exit_code) ? String(check.exit_code)
        : check.outcome === 'timeout' ? 'Kein Prozesscode · Zeitlimit' : 'Nicht ausgeführt')
      : 'Historisch nicht eindeutig erfasst';
    for (const [title, value] of [['Exit-Code', exit], ['Bericht', reportText(check)], ['Stand', revision]]) {
      fields.append(text('dt', title), text('dd', value));
    }
    row.append(text('h4', check.action), text('p', verdict), fields);
    host.append(row);
  }
  if (block) host.append(text('p', 'Die Prüfung hat Dateien im Liefercheckout verändert.'));
  if (result.status === 'failed') {
    host.append(text('p', next || 'Prüfung korrigieren und am neuen Stand erneut ausführen.'));
  }
}

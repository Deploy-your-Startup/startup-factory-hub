const outcomes = {
  passed: 'Passed',
  exit_nonzero: 'The check command failed.',
  timeout: 'The check command reached its time limit.',
  command_unavailable: 'The check command could not be started.',
  revision_changed: 'The checkout differs from the intended commit.',
  report_missing: 'The agreed JUnit report is missing.',
  report_stale: 'The JUnit report comes from an earlier step.',
  report_invalid: 'The JUnit report is invalid.',
  report_failed: 'The JUnit report contains errors.',
  report_no_tests: 'The JUnit report contains no executed tests.',
};

const reports = {
  not_required: 'No report agreed',
  not_checked: 'Not evaluated',
  missing: 'Missing',
  stale: 'Outdated',
  invalid: 'Invalid',
  failed: 'Failed tests',
  no_tests: 'No executed tests',
  passed: 'Valid',
};

function text(tag, value) {
  const element = document.createElement(tag);
  element.textContent = value;
  return element;
}

function reportText(check) {
  const state = reports[check.report_status] || 'Historical evidence';
  const counts = check.report;
  const summary = Number.isInteger(counts?.tests) && Number.isInteger(counts?.skipped)
    ? ' · ' + (counts.tests - counts.skipped) + ' executed · ' + counts.skipped + ' skipped' : '';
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
    const verdict = outcomes[check.outcome] || (check.exit_code === 0 ? 'Passed' : 'Failed');
    const fields = document.createElement('dl');
    const revision = check.revision || result.delivery?.sha || visit.input_sha || 'Not recorded';
    const exit = check.outcome
      ? (Number.isInteger(check.exit_code) ? String(check.exit_code)
        : check.outcome === 'timeout' ? 'No exit code · Time limit' : 'Not executed')
      : 'Not clearly recorded historically';
    for (const [title, value] of [['Exit code', exit], ['Report', reportText(check)], ['Revision', revision]]) {
      fields.append(text('dt', title), text('dd', value));
    }
    row.append(text('h4', check.action), text('p', verdict), fields);
    host.append(row);
  }
  if (block) host.append(text('p', 'The check changed files in the delivery checkout.'));
  if (result.status === 'failed') {
    host.append(text('p', next || 'Fix the check and run it again on the new revision.'));
  }
}

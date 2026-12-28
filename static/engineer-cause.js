// The Hub has already looked up the evidence. This view never upgrades a cause.
const CAUSES = {line:'Gap in this line', hub:'Factory Hub defect', product:'Product defect', outage:'Outage', unknown:'Cause not established'};
const STATUS = {adopted:'Adopted', proposed:'Not adopted', rejected:'Proposal rejected', advice:'Advice only'};

function node(tag, text, name) {
  const el = document.createElement(tag);
  el.textContent = text;
  if (name) el.className = name;
  return el;
}

function reference(item, stations) {
  if (item.hub_path) return item.hub_path;
  return 'Run ' + item.run_id + (item.station ? ' · ' + (stations?.[item.station]?.label || item.station) : '');
}

export function renderDiagnosis(diagnosis, stations) {
  const section = node('section', '', 'engineer-cause');
  section.setAttribute('aria-label', 'Cause');
  section.append(node('h3', 'Cause · ' + diagnosis.title));
  if (diagnosis.unconfirmed) {
    section.append(node('p', 'The agent named “' + CAUSES[diagnosis.unconfirmed] + '”, but the Hub found no matching run evidence.'));
  }
  if (diagnosis.explanation) section.append(node('p', diagnosis.explanation));
  if (diagnosis.evidence.length) {
    section.append(node('small', 'Evidence · ' + diagnosis.evidence.map(item => reference(item, stations)).join(' · ')));
  }
  if (diagnosis.report) {
    const report = node('details', '');
    const copy = node('button', 'Copy report');
    const state = node('span', '');
    state.setAttribute('role', 'status');
    copy.type = 'button';
    copy.onclick = async () => {
      try {
        await navigator.clipboard.writeText(diagnosis.report);
        state.textContent = 'Copied.';
      } catch {
        state.textContent = 'Copying is blocked. Select the text instead.';
      }
    };
    report.append(node('summary', 'Report for the Factory Hub'),
      node('p', 'Nothing was sent. Hub issues are public. Remove private details before you share it.'),
      node('pre', diagnosis.report), copy, state);
    section.append(report);
  }
  return section;
}

function result(run) {
  return run.state + (run.stopped_at ? ' at ' + run.stopped_at : '') +
    (run.rework == null ? '' : ' · ' + run.rework + ' rework');
}

export function renderMemory(entries) {
  const section = node('details', '', 'engineer-memory');
  section.append(node('summary', 'Earlier improvements of this line · ' + entries.length));
  for (const entry of entries) {
    const card = node('article', '');
    card.append(node('h4', new Date(entry.time * 1000).toLocaleDateString('en-GB') + (entry.cause ? ' · ' + CAUSES[entry.cause] : ' · Local review') +
      ' · ' + STATUS[entry.status] + (entry.commit ? ' · ' + entry.commit.slice(0, 12) : '')), node('p', entry.finding));
    if (entry.changes.length) card.append(node('p', 'Change · ' + entry.changes.join(', ')));
    if (entry.trials.length) {
      card.append(node('p', 'Original · ' + (entry.source ? result(entry.source) : 'Run deleted')));
      for (const trial of entry.trials) card.append(node('p', 'Trial ' + trial.run_id + ' · ' + result(trial)));
    } else if (entry.proposal_id) card.append(node('p', 'No trial'));
    section.append(card);
  }
  section.append(node('p', 'Deleting the chat removes its entry.'));
  return section;
}

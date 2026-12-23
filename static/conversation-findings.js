// The Hub has already looked up every quote. This view never upgrades a verdict.
const VERDICTS = {pass:'Met', fail:'Problem', unknown:'Unclear', not_applicable:'Not applicable'};

function node(tag, text, name) {
  const el = document.createElement(tag);
  el.textContent = text;
  if (name) el.className = name;
  return el;
}

function row(finding, stations) {
  const card = node('article', '', 'conversation-finding ' + finding.verdict);
  card.append(node('h4', VERDICTS[finding.verdict] + ' · ' + finding.title));
  if (finding.explanation) card.append(node('p', finding.explanation));
  if (finding.unconfirmed) card.append(node('p', 'The cited passage was not found in the recording.'));
  if (finding.quote) {
    const place = stations?.[finding.station]?.label || finding.station || 'Order';
    card.append(node('blockquote', finding.quote),
      node('small', place + (finding.event == null ? ' · Conversation' : ' · Session entry ' + (finding.event + 1))));
  }
  return card;
}

export function renderFindings(findings, stations) {
  const section = node('section', '', 'conversation-findings');
  section.setAttribute('aria-label', 'Conversation findings');
  const problems = findings.filter(f => f.verdict === 'fail');
  const others = findings.filter(f => f.verdict !== 'fail');
  section.append(node('h3', problems.length ? problems.length + (problems.length === 1 ? ' problem' : ' problems') + ' with a confirmed passage'
    : 'No confirmed problem'), ...problems.map(f => row(f, stations)));
  if (others.length) {
    const more = document.createElement('details');
    const count = kind => others.filter(f => f.verdict === kind).length;
    more.append(node('summary', count('pass') + ' met · ' + count('unknown') + ' unclear · ' +
      count('not_applicable') + ' not applicable'), ...others.map(f => row(f, stations)));
    section.append(more);
  }
  return section;
}

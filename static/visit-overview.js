import {outcomes, routeCard} from './process-properties.js';

const el = id => document.getElementById(id);
const tabs = [...el('visit-tabs').children];
let pinned, settingsKey;
function activate(tab) {
  for (const item of tabs) {
    item.setAttribute('aria-selected', String(item === tab));
    item.tabIndex = item === tab ? 0 : -1;
    el(item.getAttribute('aria-controls')).hidden = item !== tab;
  }
  el('visit-panels').scrollTop = 0;
}
for (const tab of tabs) {
  tab.onclick = () => activate(tab);
  tab.onkeydown = event => {
    if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
    event.preventDefault();
    const next = event.key === 'Home' ? tabs[0] : event.key === 'End' ? tabs.at(-1) : tabs.find(t => t !== tab);
    activate(next);
    next.focus();
  };
}

export function resetOverview(refresh) {
  pinned = null;
  activate(tabs[0]);
  el('visit-choice').onchange = event => {
    pinned = event.target.value;
    refresh();
  };
}

export function pinnedVisit() { return pinned; }

function line(text) {
  const item = document.createElement('span');
  item.textContent = text;
  return item;
}

function excerpt(value) {
  return value.length > 150 ? value.slice(0,147) + '…' : value;
}

export function renderOverview(detail, stage, label) {
  const run = detail?.run;
  const flow = run?.configuration?.flow;
  const station = flow?.stations?.[stage] || {};
  const visits = detail?.steps?.filter(step => step.stage === stage) || [];
  const visit = visits.find(step => step.id === pinned) || visits.at(-1);
  const picker = el('visit-choice');
  el('visit-picker').hidden = visits.length < 2;
  const signature = JSON.stringify(visits.map(v => [v.id,v.state,v.result?.status]));
  if (picker.dataset.signature !== signature) {
    picker.dataset.signature = signature;
    picker.replaceChildren(...visits.map((v,i) =>
      new Option('Visit ' + (i+1) + ' · ' + (v.result?.status || v.state),v.id)));
  }
  picker.value = visit?.id || '';
  el('visit-name').textContent = label(stage);
  el('visit-kind').textContent = [station.number,station.kind].filter(v => v != null).join(' / ');
  const input = el('visit-in'), output = el('visit-out'), info = el('visit-info');
  input.replaceChildren();
  output.replaceChildren();
  info.replaceChildren();
  const transitions = run?.transitions || [];
  const index = visit ? transitions.findIndex(t => t.visit_id === visit.id && t.source === stage) : -1;
  const actual = transitions[index];
  const before = index > 0 ? transitions[index-1] :
    index < 0 && run?.stage === stage && (!visit || run.step === visit.id) ? transitions.at(-1) : null;
  const name = key => flow?.stations?.[key]?.label || key;
  if (before?.target === stage) input.append(routeCard('Handoff from',name(before.source)));
  if (visit?.input_sha) input.append(routeCard('Input revision', visit.input_sha.slice(0,12)));
  if (run?.task) input.append(routeCard('Order',excerpt(run.task)));
  if (!input.children.length) input.append(routeCard('No recorded input','No visit data available'));
  if (visit?.output_sha) output.append(routeCard('Output revision',visit.output_sha.slice(0,12)));
  if (actual) {
    const taken = routeCard('Taken · ' + (outcomes[actual.outcome] || actual.outcome),name(actual.target));
    taken.classList.add('taken-route');
    output.append(taken);
  }
  const routes = Object.entries(station.next || {}).filter(([key,target]) =>
    key !== actual?.outcome || target !== actual?.target);
  if (routes.length) {
    const labels = routes.map(([key,target]) => (outcomes[key] || key) + ' → ' + name(target));
    const card = routeCard('Configured routes',labels[0]);
    card.append(...labels.slice(1).map(line));
    output.append(card);
  }
  if (!actual) output.prepend(routeCard('Result',outcomes[visit?.result?.status] || visit?.result?.status || visit?.state || 'No recorded output'));
  const result = visit?.result;
  const checks = result?.checks || result?.hooks || [];
  if (Array.isArray(checks) && checks.length) {
    const failed = checks.filter(c => c.outcome ? c.outcome !== 'passed' : c.exit_code !== 0);
    output.prepend(routeCard('Checks · ' + checks.length, failed.length ?
      failed.length + (failed.length === 1 ? ' needs attention · ' : ' need attention · ') + (failed[0].action || failed[0].outcome || 'Check') : 'All passed'));
  }
  const findings = el('visit-findings');
  const items = Array.isArray(result?.findings) ? result.findings : [];
  const messages = items.map(item => typeof item === 'string' ? item : item?.problem).filter(Boolean);
  findings.replaceChildren();
  if (messages.length) findings.append(line('Findings · ' + messages.length + ' · ' + excerpt(messages[0])));
  if (visit) info.append(line('Visit ' + (visits.indexOf(visit)+1) + ' of ' + visits.length));
  if (visit?.model_settings?.model) info.append(line(visit.model_settings.model));
  if (visit?.finished && visit.started) info.append(line(Math.max(0,Math.round(visit.finished-visit.started)) + ' s'));
  const options = el('visit-options');
  const settings = [['Station type',station.kind],['Instructions',station.instructions],
    ['Checks',station.checks],['Available actions',station.tools],['Project files',station.inputs],
    ['Before',station.before],['After',station.after]];
  const key = JSON.stringify(settings);
  if (settingsKey !== key) {
    settingsKey = key;
    options.replaceChildren();
    for (const [title,value] of settings) {
      const text = Array.isArray(value) ? value.filter(v => typeof v === 'string').join(' · ') : value;
      if (typeof text !== 'string' || !text) continue;
      const section = document.createElement('section');
      const heading = document.createElement('strong');
      heading.textContent = title;
      const body = document.createElement('pre');
      body.className = 'block-code';
      body.textContent = text;
      section.append(heading,body);
      options.append(section);
    }
  }
  return visit;
}

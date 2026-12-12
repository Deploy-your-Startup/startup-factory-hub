import {hallActivity, labelOf} from './portfolio-ui.js';
import {navigatePlot, plotHref} from './board-navigation.js';

const $ = id => document.getElementById(id);
const states = {
  needs_input:['waiting','Antwort nötig'], awaiting_approval:['waiting','Freigabe nötig'],
  running:['running','Arbeitet'], queued:['queued','In Warteschlange'],
  completed:['passed','Ergebnis bereit'], stopped:['interrupted','Gestoppt']
};
const groups = ['Du bist dran', 'In Arbeit', 'Verlauf'];
const date = new Intl.DateTimeFormat('de-DE',{day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit'});
const newest = (a,b) => b.created-a.created || (b.runId || b.job).localeCompare(a.runId || a.job);

function group(item) {
  if (item.previous) return 2;
  if (item.status === 'waiting') return 0;
  if (item.status === 'running' || item.status === 'queued') return 1;
  return 2;
}

// Attempts belong to their original order. Only its newest attempt counts
// toward the work in progress, but all attempts retain individual links.
export function nativeEntries(factory, runs) {
  const orders = new Map();
  const entries = runs.map(run => {
    const [status, statusLabel] = states[run.state] || ['pending',run.state];
    const stage = run.configuration?.flow?.stations?.[run.stage] || factory.effective?.stations?.[run.stage] || factory.configuration?.stations?.[run.stage];
    return {runId:run.id, order:run.order_id || run.id, title:run.task, created:run.created*1000 || 0,
      status, statusLabel, stageId:run.stage, stage:stage?.label || run.stage};
  }).sort(newest);
  for (const entry of entries) {
    const attempts = orders.get(entry.order) || [];
    entry.previous = attempts.length > 0;
    attempts.push(entry);
    orders.set(entry.order,attempts);
  }
  for (const attempts of orders.values()) {
    if (attempts.length > 1) attempts.forEach((entry,index) => {entry.attempt = attempts.length-index;});
  }
  return entries;
}

export function portfolioEntries(hall) {
  // The current receipt and history frequently refer to the very same job.
  const jobs = new Map((hall.runs || []).map(run => [run.job,run]));
  if (hall.receipt?.job) jobs.set(hall.receipt.job, {...jobs.get(hall.receipt.job),...hall.receipt});
  const entries = [];
  for (const [job,run] of jobs) {
    if (!job) continue;
    const current = job === hall.receipt?.job;
    const activity = hallActivity(hall.line,run);
    const station = hall.line.stations[activity.stage];
    entries.push({job, title:run.title || 'Portfolio-Lauf', created:Date.parse(run.started) || 0,
      previous:!current, status:activity.status, statusLabel:activity.statusLabel,
      stage:station ? labelOf(station) : null});
  }
  return entries;
}

export function prepareEntries(plot) {
  plot.entries.sort((a,b) => group(a)-group(b) || newest(a,b));
  plot.openCount = plot.entries.filter(entry => group(entry)<2).length;
}

function node(tag, className, value) {
  const element = document.createElement(tag);
  element.className = className;
  if (value) element.textContent = value;
  return element;
}

function runLink(entry) {
  const link = node('a','run-link');
  link.href = plotHref(entry);
  link.dataset.state = entry.status;
  const copy = node('span','run-copy');
  copy.append(node('strong','',entry.title || 'Auftrag'));
  const details = [entry.attempt && 'Versuch '+entry.attempt,
    entry.stage !== entry.statusLabel && entry.stage,
    entry.created && date.format(entry.created), (entry.runId || entry.job).slice(0,8)];
  copy.append(node('small','',details.filter(Boolean).join(' · ')));
  link.append(copy,node('span','run-status',entry.statusLabel),node('span','run-arrow','→'));
  link.onclick = event => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey || event.button) return;
    event.preventDefault();
    history.replaceState({...history.state, selectedRun:link.getAttribute('href')}, '');
    navigatePlot(entry);
  };
  return link;
}

let last;
export function renderRunOverview(plot, hooks, entering = false) {
  const page = $('factory-runs');
  if (page.hidden || !plot) return;
  const signature = JSON.stringify([plot.id,plot.factoryId,plot.label,plot.entries]);
  const focused = page.contains(document.activeElement) && document.activeElement.getAttribute('href');
  if (signature !== last) {
    last = signature;
    const id = plot.portfolio ? plot.factoryId : plot.id;
    $('runs-title').textContent = plot.label;
    const total = plot.entries.length;
    $('runs-count').textContent = total + (total === 1 ? ' Lauf' : ' Läufe') + ' · ' + plot.openCount+' offen';
    $('runs-home').onclick = hooks.openHome;
    $('runs-designer').hidden = $('runs-order').hidden = !id;
    $('runs-designer').onclick = () => hooks.openDesigner(id);
    $('runs-order').onclick = () => hooks.openOrder(id);
    $('runs-hall').hidden = !plot.portfolio;
    $('runs-hall').onclick = () => navigatePlot({...plot, entries:[],runId:null,nativeRun:null,job:null});
    const sections = [];
    groups.forEach((title,index) => {
      const entries = plot.entries.filter(entry => group(entry) === index);
      if (!entries.length) return;
      const section = node('section','run-group');
      const heading = node('h2','',title);
      heading.append(node('span','',String(entries.length)));
      section.append(heading,...entries.map(runLink));
      sections.push(section);
    });
    if (!total) sections.push(node('p','hint','Für diese Factory gibt es noch keine Läufe.'));
    $('runs-content').replaceChildren(...sections);
  }
  const href = entering ? history.state?.selectedRun : focused;
  const selected = href && [...page.querySelectorAll('a')].find(link => link.getAttribute('href') === href);
  if (selected) selected.focus({preventScroll:!entering});
  else if (entering) $('runs-title').focus({preventScroll:true});
}

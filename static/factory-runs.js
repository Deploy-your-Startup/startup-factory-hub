import {floorModel,showFloor} from './floor-overview.js';
import {releaseStatus} from './run-status.js';
import {isExperimentRun} from './product-experiment.js';
import {startResearch} from './idea-catalog.js';
import {hallActivity, labelOf, portfolioScene} from './portfolio-ui.js';
import {factoryHref, ideasHref, navigatePlot, plotHref, portfolioHref} from './board-navigation.js';
import {standardScene, linePreview} from './factory-view.js';

const $ = id => document.getElementById(id);
const states = {
  budget_paused:['waiting','Budgetfreigabe nötig'], needs_input:['waiting','Antwort nötig'], awaiting_approval:['waiting','Freigabe nötig'],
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
    const [status, statusLabel] = releaseStatus(run) || states[run.state] || ['pending',run.state];
    const stage = run.configuration?.flow?.stations?.[run.stage] || factory.effective?.stations?.[run.stage] || factory.configuration?.stations?.[run.stage];
    const experiment = isExperimentRun(run);
    const linked = Boolean(run.run_inputs?.length);
    const lineLabel = experiment || linked ? run.configuration?.flow?.line_label : 'Standardlinie';
    return {runId:run.id, experiment, linked, lineLabel, order:run.order_id || run.id, title:run.task, created:run.created*1000 || 0,
      status, statusLabel:experiment&&run.human_request?'Entscheidung nötig':statusLabel, stageId:run.stage, stage:stage?.label || run.stage};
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
      stageId:activity.stage, stage:station ? labelOf(station) : null});
  }
  return entries;
}

export function prepareEntries(plot) {
  plot.entries.sort((a,b) => group(a)-group(b) || newest(a,b));
  // Keep the line selection reachable even when one run is open.
  plot.overview = plot.entries.length>1 || Boolean(plot.experimentLine || plot.integrationLine) || Boolean(!plot.entries.length && plot.portfolio && plot.factoryId);
  plot.openCount = plot.entries.filter(entry => group(entry)<2).length;
}

function node(tag, className, value) {
  const element = document.createElement(tag);
  element.className = className;
  if (value) element.textContent = value;
  return element;
}

function runLink(entry, multipleLines) {
  const link = node('a','run-link');
  link.href = plotHref(entry);
  link.dataset.state = entry.status;
  const copy = node('span','run-copy');
  copy.append(node('strong','',entry.title || 'Auftrag'));
  const details = [entry.linked ? entry.lineLabel || 'Integrationslinie' : multipleLines && (entry.lineLabel || 'Portfoliolinie'),entry.attempt && 'Versuch '+entry.attempt,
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

function lineLink(link, href, name, scene, entries, open) {
  link.hidden = !href;
  if (!href) return;
  const live = entries.filter(entry => group(entry)<2);
  const count = scene?.stations.size || 0;
  link.href = href;
  const info = node('span','line-copy');
  info.append(node('strong','',name),node('small','',count+(count===1?' Station':' Stationen')+' · '+
    (live.length ? live.length+' offen' : 'Keine offenen Läufe')));
  link.replaceChildren();
  if (scene?.entry) link.append(linePreview(scene));
  link.append(info,node('span','run-arrow','→'));
  link.onclick = event => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey || event.button) return;
    event.preventDefault();
    history.replaceState({...history.state,selectedRun:href},'');
    open();
  };
}

let last;
export function renderRunOverview(plot, hooks, entering = false) {
  const page = $('factory-runs');
  if (page.hidden || !plot) return;
  const id = plot.portfolio ? plot.factoryId : plot.id;
  const factory = id && hooks.getContext().state.factories.find(f => f.id===id);
  const flow = factory?.effective?.stations ? factory.effective : factory?.configuration;
  const portfolio = hooks.getContext().state.portfolio;
  const research = plot.portfolio && portfolio?.discovery && portfolio.halls.find(h=>h.name===plot.label)?.research?.enabled!==false;
  const ideaRuns = research ? (portfolio.discovery_runs || []).filter(r=>r.project===plot.label) : [];
  const integrations = plot.entries.filter(entry => entry.linked);
  const active = integrations.find(entry => group(entry)<2);
  const snapshot = active && hooks.getContext().state.runs.find(run => run.id===active.runId)?.configuration?.flow;
  const integration = snapshot || plot.integrationLine;
  const runs=hooks.getContext().state.runs.filter(run=>run.factory_id===id);
  const receipts=runs.map(r=>[r.id,r.release_decision?.steps]);
  const signature = JSON.stringify([receipts,integration,research,ideaRuns,plot.id,plot.factoryId,plot.label,plot.entries,plot.portfolioLine,flow,plot.experimentLine]);
  const focused = page.contains(document.activeElement) && document.activeElement.getAttribute('href');
  if (signature !== last) {
    last = signature;
    $('runs-title').textContent = plot.label;
    const total = plot.entries.length;
    $('runs-home').onclick = hooks.openHome;
    $('runs-ideas').hidden = !plot.portfolio || hooks.getContext().state.portfolio?.halls.find(h=>h.name===plot.label)?.research?.enabled===false;
    $('runs-ideas').onclick = () => startResearch(plot.label);
    $('runs-order').hidden = !id;
    $('runs-order').onclick = () => hooks.openOrder(id);
    lineLink($('runs-designer'),id && factoryHref(id,'design'),'Standardlinie',flow?.stations && standardScene(flow),
      plot.entries.filter(e=>e.runId&&!e.experiment&&!e.linked),()=>hooks.openDesigner(id));
    const integrationHref = active ? plotHref(active) : factoryHref(id,'design');
    lineLink($('runs-integration'),integration && integrationHref,integration?.line_label,
      integration && standardScene(integration),integrations,async () => {
        if (active) return navigatePlot(active);
        await hooks.openDesigner(id);
        if (hooks.getContext().activeFactoryId===id && hooks.getContext().viewMode==='design') $('designer-links').click();
      });
    const experiment = plot.experimentLine;
    lineLink($('runs-experiment'),id && experiment && factoryHref(id,'experiment'),experiment?.line_label,
      experiment && standardScene(experiment),plot.entries.filter(e=>e.experiment),()=>hooks.openExperiment(id));
    const lineTarget = {...plot,overview:false,runId:null,nativeRun:null,job:null};
    if (research) {
      lineLink($('runs-hall'),ideasHref(plot.label),'Ideenentwicklung',portfolioScene(portfolio.discovery),
        ideaRuns.map(r=>({status:r.outcome})),()=>navigatePlot({...lineTarget,ideas:true}));
    } else {
      lineLink($('runs-hall'),plot.portfolio && portfolioHref(plot.label),'Portfoliolinie',plot.portfolioLine && portfolioScene(plot.portfolioLine),
        plot.entries.filter(e=>e.job),()=>navigatePlot(lineTarget));
    }
    const plan=floorModel({flow:id?flow:null,integration:plot.integrationLine || snapshot,
      experiment:id?experiment:null,extra:research?portfolio.discovery:plot.portfolioLine,
      entries:plot.entries,runs,ideas:ideaRuns,research,manual:factory?.integration_trigger});
    showFloor(plan,id || plot.label);
    const lineCount = plan.lines.length;
    const multipleLines = lineCount > 1;
    $('runs-count').textContent = lineCount + (multipleLines?' Produktionslinien':' Produktionslinie')+' · '+total + (total === 1 ? ' Lauf' : ' Läufe') + ' · ' + plot.openCount+' offen';
    $('runs-review').hidden = !research;
    $('runs-review').onclick = () => navigatePlot(lineTarget);
    const sections = [];
    groups.forEach((title,index) => {
      const entries = plot.entries.filter(entry => group(entry) === index);
      if (!entries.length) return;
      const section = node('section','run-group');
      const heading = node('h2','',title);
      heading.append(node('span','',String(entries.length)));
      section.append(heading,...entries.map(entry=>runLink(entry,multipleLines)));
      sections.push(section);
    });
    if (!total) sections.push(node('p','hint',multipleLines ?
      'Öffne eine Linie, um dort einen Auftrag zu erstellen.' :
      'Für diese Fabrik gibt es noch keine Läufe.'));
    $('runs-content').replaceChildren(...sections);
  }
  const href = entering ? history.state?.selectedRun : focused;
  const selected = href && [...page.querySelectorAll('a')].find(link => link.getAttribute('href') === href);
  if (selected) selected.focus({preventScroll:!entering});
  else if (entering) $('runs-title').focus({preventScroll:true});
}

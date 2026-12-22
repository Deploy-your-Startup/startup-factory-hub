import {isOpen,runAction} from './run-actions.js';
import {floorModel,showFloor} from './floor-overview.js';
import {FEATURE,lineName,runLine} from './factory-lines.js';
import {releaseStatus} from './run-status.js';
import {isExperimentRun} from './product-experiment.js';
import {startResearch} from './idea-catalog.js';
import {hallActivity, labelOf} from './portfolio-ui.js';
import {factoryHref, ideasHref, navigatePlot, plotHref, portfolioHref} from './board-navigation.js';
import {sceneOf} from './floor-scene.js';
import {linePreview} from './factory-view.js';

const $ = id => document.getElementById(id);
const states = {
  budget_paused:['waiting','Budget approval needed'], needs_input:['waiting','Answer needed'], awaiting_approval:['waiting','Approval needed'],
  running:['running','Working'], queued:['queued','Queued'],
  completed:['passed','Result ready'], stopped:['interrupted','Stopped']
};
const groups = ['Your turn', 'Stopped orders and deliveries', 'In progress', 'History'];
const date = new Intl.DateTimeFormat('en-GB',{day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit'});
const newest = (a,b) => b.created-a.created || (b.runId || b.job).localeCompare(a.runId || a.job);

function group(item) {
  if (item.previous) return 3;
  if (item.status === 'interrupted') return 1;
  if (item.status === 'waiting') return 0;
  if (item.status === 'running' || item.status === 'queued') return 2;
  return 3;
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
    const lineLabel = run.configuration?.flow?.line_label || (!experiment && !linked ? 'Standard line' : null);
    const first = run.human_request?.questions?.[0];
    const question = typeof first==='string' ? first : first?.question || run.human_request?.summary;
    return {question,archived:run.archived && status==="interrupted",runId:run.id, workflow:runLine(run), experiment, linked, lineLabel, order:run.order_id || run.id, title:run.task, created:run.created*1000 || 0,
      status, statusLabel:experiment&&run.human_request?'Decision needed':statusLabel, stageId:run.stage, stage:stage?.label || run.stage};
  }).sort(newest);
  for (const entry of entries) {
    const attempts = orders.get(entry.order) || [];
    entry.previous = attempts.length > 0 || Boolean(entry.archived);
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
    entries.push({job, title:run.title || 'Portfolio run', created:Date.parse(run.started) || 0,
      previous:!current, status:activity.status, statusLabel:activity.statusLabel,
      stageId:activity.stage, stage:station ? labelOf(station) : null});
  }
  return entries;
}

export function prepareEntries(plot) {
  plot.entries.sort((a,b) => group(a)-group(b) || newest(a,b));
  // Keep the line selection reachable even when one run is open.
  plot.overview = plot.entries.length>1 || Boolean(plot.experimentLine || plot.integrationLine) || Boolean(!plot.entries.length && plot.portfolio && plot.factoryId);
  plot.openCount = plot.entries.filter(isOpen).length;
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
  copy.append(node('strong','',entry.title || 'Order'));
  const details = [entry.archived && 'Archived',entry.linked ? entry.lineLabel || 'Integration line' : multipleLines && (entry.lineLabel || 'Portfolio line'),entry.attempt && 'Attempt '+entry.attempt,
    entry.stage !== entry.statusLabel && entry.stage,
    entry.created && date.format(entry.created), (entry.runId || entry.job).slice(0,8)];
  copy.append(node('small','',details.filter(Boolean).join(' · ')));
  if (entry.question && group(entry)===0) copy.append(node('span','run-question',entry.question));
  link.append(copy,node('span','run-status',entry.statusLabel+' · '+runAction(entry)),node('span','run-arrow','→'));
  link.onclick = event => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey || event.button) return;
    event.preventDefault();
    history.replaceState({...history.state, selectedRun:link.getAttribute('href')}, '');
    navigatePlot(entry);
  };
  return link;
}

function runRow(entry, multipleLines, hooks) {
  const link = runLink(entry,multipleLines);
  if (!entry.runId || group(entry)!==1) return link;
  const row = node('div','stopped-order');
  const more = node('button','quiet order-more','•••');
  more.type = 'button';
  more.setAttribute('aria-label','Order actions');
  const menu = node('div','stopped-order-menu');
  menu.popover = 'auto';
  more.popoverTargetElement = menu;
  if (!CSS.supports('anchor-scope: --order-more')) {
    menu.onbeforetoggle = event => {
      if (event.newState!=='open') return;
      const rect = more.getBoundingClientRect();
      menu.style.right = document.documentElement.clientWidth-rect.right+'px';
      menu.style.top = Math.min(rect.bottom,window.innerHeight-60)+'px';
    };
  }
  const archive = node('button','quiet','Archive order');
  archive.autofocus = true;
  archive.type = 'button';
  archive.onclick = async () => {
    archive.disabled = true;
    try {
      await hooks.archiveOrder(entry.runId);
      hooks.toast('Order archived. All attempts are in History.');
    } catch (error) {
      hooks.toast(error.message);
      archive.disabled = false;
    }
  };
  menu.append(archive);
  row.append(link,more,menu);
  return row;
}

function lineCard(line, settings, explore) {
  const active=line.items.filter(isOpen);
  const single=active.length===1 && active[0];
  const target=single ? {href:plotHref(single),open:()=>navigatePlot(single)} :
    !line.items.length && ['experiment','ideas'].includes(line.id) ? settings : null;
  const link = node(target?'a':'button','production-line');
  link.dataset.line = line.id;
  const count = line.stations.length;
  const info = node('span','line-copy');
  info.append(node('strong','',line.label),node('small','',count+(count===1?' station':' stations')+' · '+
    (line.active ? line.active+' open' : 'No open runs')));
  const scene = sceneOf(line);
  if (scene.entry) link.append(linePreview(scene));
  link.append(info,node('span','run-arrow','→'));
  if (settings) link.id=line.link;
  if (!target) {
    link.type='button';
    link.onclick=()=>explore(line.id);
    return link;
  }
  link.href=target.href;
  link.onclick = event => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey || event.button) return;
    event.preventDefault();
    history.replaceState({...history.state,selectedRun:target.href},'');
    target.open();
  };
  return link;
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
  const active = integrations.find(isOpen);
  const snapshot = active && hooks.getContext().state.runs.find(run => run.id===active.runId)?.configuration?.flow;
  const integration = plot.integrationLine || snapshot;
  const runs=hooks.getContext().state.runs.filter(run=>run.factory_id===id);
  const receipts=runs.map(r=>[r.id,r.release_decision?.steps]);
  const feature = factory?.workflow===undefined || factory.workflow===FEATURE;
  const lines = (factory?.lines || (feature || !factory ? [] : [factory])).filter(line=>line.workflow!==FEATURE)
    .map(line=>({id:'line:'+line.workflow,workflow:line.workflow,label:lineName(line),flow:line.effective}));
  const signature = JSON.stringify([lines,receipts,integration,factory?.integration_trigger,research,research && portfolio.discovery,ideaRuns,plot.id,plot.factoryId,plot.label,plot.entries,plot.portfolioLine,flow,plot.experimentLine]);
  const focused = page.contains(document.activeElement) && document.activeElement.getAttribute('href');
  if (signature !== last) {
    last = signature;
    $('runs-title').textContent = plot.label;
    const total = plot.entries.length;
    $('runs-home').onclick = hooks.openHome;
    $('runs-ideas').hidden = !plot.portfolio || hooks.getContext().state.portfolio?.halls.find(h=>h.name===plot.label)?.research?.enabled===false;
    $('runs-ideas').onclick = () => startResearch(plot.label);
    $('runs-edit').hidden = !id;
    $('runs-edit').onclick = () => hooks.openDesigner(id);
    $('runs-order').hidden = !id;
    $('runs-order').onclick = () => hooks.openOrder(id);
    const lineTarget = {...plot,overview:false,runId:null,nativeRun:null,job:null};
    const targets = {
      feature:{href:factoryHref(id,'design'),open:()=>hooks.openDesigner(id,factory?.lines?FEATURE:undefined)},
      ...Object.fromEntries(lines.map(line=>[line.id,{href:factoryHref(id,'design'),open:()=>hooks.openDesigner(id,line.workflow)}])),
      integration:{href:factoryHref(id,'design'),open:async()=>{
        await hooks.openDesigner(id);
        if (hooks.getContext().activeFactoryId===id && hooks.getContext().viewMode==='design') $('designer-links').click();
      }},
      experiment:{href:factoryHref(id,'experiment'),open:()=>hooks.openExperiment(id)},
      ideas:research ? {href:ideasHref(plot.label),open:()=>navigatePlot({...lineTarget,ideas:true})}
        : {href:portfolioHref(plot.label),open:()=>navigatePlot(lineTarget)}
    };
    const plan=floorModel({flow:id&&feature?flow:null,lines,integration,
      experiment:id?plot.experimentLine:null,extra:research?portfolio.discovery:plot.portfolioLine,
      entries:plot.entries,runs,ideas:ideaRuns,research,manual:factory?.integration_trigger});
    const explore = showFloor(plan,id || plot.label,targets);
    $('runs-attention').replaceChildren();
    $('production-lines').replaceChildren(...plan.lines.map(line=>lineCard(line,targets[line.id],explore)));
    const lineCount = plan.lines.length;
    const multipleLines = lineCount > 1;
    $('runs-count').textContent = lineCount + (multipleLines?' production lines':' production line')+' · '+total + (total === 1 ? ' run' : ' runs') + ' · ' + plot.openCount+' open';
    $('runs-review').hidden = !research;
    $('runs-review').onclick = () => navigatePlot(lineTarget);
    const sections = [];
    groups.forEach((title,index) => {
      const entries = plot.entries.filter(entry => group(entry) === index);
      if (!entries.length) return;
      const section = node('section','run-group');
      const heading = node('h2','',title);
      heading.append(node('span','',String(entries.length)));
      section.append(heading,...entries.map(entry=>runRow(entry,multipleLines,hooks)));
      if (index < 2) $('runs-attention').append(section);
      else sections.push(section);
    });
    if (!sections.length && total) sections.push(node('p','hint','All open requests are above the map.'));
    if (!total) sections.push(node('p','hint',multipleLines ?
      'Open a line to create an order there.' :
      'There are no runs for this factory yet.'));
    $('runs-content').replaceChildren(...sections);
  }
  const href = entering ? history.state?.selectedRun : focused;
  const selected = href && [...page.querySelectorAll('a')].find(link => link.getAttribute('href') === href);
  if (selected) selected.focus({preventScroll:!entering});
  else if (entering) $('runs-title').focus({preventScroll:true});
}

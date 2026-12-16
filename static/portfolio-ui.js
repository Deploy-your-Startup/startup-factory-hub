import {lifecycleButtons} from './factory-lifecycle.js';
import {money} from './run-usage.js';
import {renderHallScene} from './vendor/dys/hall.mjs';
import {bindHallZoom} from './factory-view.js';
import {openIdeas, showResearch, startResearch} from './idea-catalog.js';

const element = id => document.getElementById(id);
const escape = text => String(text).replace(/[&<>"']/g, char => '&#' + char.charCodeAt(0) + ';');
let current;
let activeHall = null, researchProject = '';
export const scheduleLine = () => activeHall ? {line:'portfolio',target:activeHall} : {line:'discovery',target:researchProject};
export const visiblePortfolioHall = () => element('portfolio-line').hidden ? null : (activeHall || researchProject);
const starting = new Set();

const labels = new Map([
  ['Check the brief and factory interface','Auftrag prüfen'], ['Review the plan','Planreview'],
  ['Approve the brief','Freigabe'], ['Build the change','Bauen'], ['Run checks and prove scenarios','Prüfen'],
  ['Review the change','Review'], ['Verified patch ready','Übergabe'], ['Rework','Nacharbeit'], ['Stop','Stopp'],
  ['Research','Recherche'], ['Build and review ideas','Ideen entwickeln'], ['Choose an idea','Idee auswählen']
]);
export const labelOf = station => labels.get(station.label) || station.label;
const captions = new Map([
  ['Check the brief and factory interface', 'Auftrag'], ['Build and review ideas', 'Ideen'],
  ['Choose an idea', 'Auswahl']
]);
function shortOf(station) {
  const label = captions.get(station.label) || labelOf(station);
  return label.length <= 10 ? label : label.slice(0, 9) + '…';
}
let activeStation, sceneSignature, setZoom;

// A hall only works while its Windmill job is active. Human handoffs stay lit.
export function hallActivity(line, receipt) {
  const {stations, entry} = line;
  if (!receipt) return {status:'pending', statusLabel:'Bereit'};
  const review = stations[entry].on.ready?.to;
  if (receipt.outcome === 'running') {
    const stage = receipt.active_review ? review : entry;
    return {status:'running', statusLabel:stations[stage] ? labelOf(stations[stage]) : 'Arbeitet', stage};
  }
  if (['failed','error'].includes(receipt.outcome) || receipt.assessment?.outcome === 'failed') {
    return {status:'interrupted', statusLabel:'Gestoppt', stage:receipt.station};
  }
  if (stations[receipt.next]?.crew === 'human') {
    return {status:'waiting', statusLabel:'Freigabe nötig', stage:receipt.next};
  }
  return {status:'passed', statusLabel:'Ergebnis bereit', stage:receipt.station};
}

function orderStatus(hall) {
  const receipt = hall.receipt, running = receipt?.outcome === 'running';
  element('portfolio-order').hidden = !hall.order && !receipt;
  element('portfolio-start').hidden = !hall.order;
  element('portfolio-start').disabled = starting.has(hall.name) || running;
  element('portfolio-order-title').textContent = hall.order?.title || 'Letzter Lauf';
  const revision = hall.order?.revision || receipt?.revision;
  element('portfolio-order-revision').textContent = revision?.slice(0,8) || '';
  element('portfolio-version').hidden = !revision;
  element('portfolio-check-row').hidden = !receipt?.checks?.length;
  element('portfolio-checks').textContent = (receipt?.checks || []).join(' · ');
  element('portfolio-job-row').hidden = !receipt?.job;
  element('portfolio-job').textContent = receipt?.job || '';
  const latest = element('portfolio-latest-link');
  latest.hidden = !receipt;
  if (receipt) latest.href = '?lauf=' + encodeURIComponent(receipt.job);
  const history = element('portfolio-history');
  history.hidden = !hall.runs?.length;
  const list = history.querySelector('ul');
  if (list.dataset.jobs !== JSON.stringify(hall.runs || [])) {
    list.dataset.jobs = JSON.stringify(hall.runs || []);
    list.replaceChildren(...(hall.runs || []).map(run => {
      const row = document.createElement('li'), a = document.createElement('a');
      a.href = '?lauf=' + encodeURIComponent(run.job);
      a.textContent = (run.title || hall.name) + ' · ' + run.job.slice(0,8);
      row.append(a);
      return row;
    }));
  }
  const next = hall.line.stations[receipt?.next];
  element('portfolio-limit').textContent = '';
  let status = 'Bereit zum Start';
  if (starting.has(hall.name)) status = 'Windmill startet den Lauf …';
  else if (running) status = receipt.active_review ? 'Sprowi prüft den Plan …' : 'Windmill führt den Auftrag aus …';
  else if (receipt?.assessment) status = receipt.assessment.outcome === 'failed'
    ? 'Planreview gestoppt · Details im Lauf' : 'Planreview abgeschlossen · ' + (next ? labelOf(next) : 'Ergebnis liegt vor');
  else if (receipt?.outcome === 'ready') status = next?.uses === 'sprowi.plan-review'
    ? 'Eingangsprüfung bestanden · Dieser Lauf endete vor dem Planreview.'
    : 'Eingangsprüfung bestanden' + (next ? ' · Nächste Station: ' + labelOf(next) : '');
  else if (receipt) status = ['Lauf an der Eingangsprüfung gestoppt', ...receipt.findings].join(' · ');
  element('portfolio-receipt').textContent = status;
}

export function portfolioScene(line, receipt) {
  const stations = new Map(Object.entries(line.stations).map(([id, s], index) =>
    [id, {...s, id, index: index + 1, role: s.uses === 'factory.stop' ? 'stop' : s.uses === 'factory.handoff' ? 'handoff' : 'station'}]));
  const spine = line.spine.map(id => stations.get(id)), edges = new Map();
  for (const from of stations.values()) {
    for (const [outcome, edge] of Object.entries(from.on)) {
      const key = from.id + ':' + outcome;
      edges.set(key, {key, source: from, target: stations.get(edge.to)});
    }
  }
  const travelled = new Set(receipt ? [receipt.station + ':' + receipt.outcome] : []);
  return {stations, spine, edges, travelled, entry: stations.get(line.entry), shortOf};
}

function renderLine(title, line, receipt) {
  const signature = JSON.stringify([title, line, receipt?.job, receipt?.outcome, receipt?.active_review, receipt?.next]);
  if (signature === sceneSignature) return;
  sceneSignature = signature;
  const scene = portfolioScene(line, receipt);
  const {stations} = scene;
  const hall = element('portfolio-hall');
  const focusSite = hall.contains(document.activeElement) ? document.activeElement?.dataset.site : null;
  const activity = hallActivity(line, receipt);
  const position = stations.get(activity.stage) || scene.entry;
  const selection = stations.get(activeStation) || position;
  const rendered = renderHallScene(scene, {
    html: escape, labelOf, shortOf, hrefOf: s => '#portfolio-station-' + s.index,
    stateOf: s => {
      if (s.id === activity.stage && ['running','waiting'].includes(activity.status)) return activity.status;
      if ((receipt?.active_review || receipt?.assessment) && s.id === line.entry) return 'passed';
      return receipt?.station === s.id ? ({ready:'passed', passed:'passed', findings:'findings', running:'running'}[receipt.outcome] || 'failed') : 'pending';
    },
    selected: position, workpiece: 'plan', parts: [], working: activity.status === 'running', live: activity.status === 'running', name: title, sign: 'Startup Factory'
  });
  hall.innerHTML = rendered.markup;
  if (activity.status !== 'running') hall.querySelector('.pallet')?.remove();
  hall.querySelector('.sign')?.remove();
  hall.style.setProperty('--scene-ratio', rendered.ratio);
  const links = [...hall.querySelectorAll('a[data-site]')];
  function select(station) {
    element('portfolio-station').textContent = labelOf(station);
    const trace = element('portfolio-station-trace');
    const review = line.stations[line.entry].on.ready?.to;
    const visited = receipt && (station.id === line.entry || (station.id === review && (receipt.assessment || receipt.active_review)));
    trace.hidden = !visited;
    if (visited) trace.href = '?lauf=' + encodeURIComponent(receipt.job) + '&schritt=' + (station.id === line.entry ? 'prepare' : 'plan_review');
    const executor = element('portfolio-executor');
    if (station.crew === 'ai' || station.crew === 'pair') {
      executor.textContent = ['Vorgesehen', station.engine, station.model || 'Modell nicht angegeben'].filter(Boolean).join(' · ');
    } else {
      executor.textContent = station.crew === 'human' ? 'Freigabe durch dich' : 'Automatisch · ohne KI-Modell';
    }
    const targets = Object.entries(station.on).map(([result, edge]) => result + ' → ' + labelOf(stations.get(edge.to)));
    element('portfolio-transitions').textContent = [station.uses, ...targets].join(' · ');
    for (const link of links) link.dataset.selected = String(Number(link.dataset.site) === station.index);
  }
  for (const link of links) {
    const station = [...stations.values()][Number(link.dataset.site) - 1];
    link.onclick = event => {event.preventDefault(); activeStation = station.id; select(station);};
  }
  select(selection);
  if (focusSite) links.find(link => link.dataset.site===focusSite)?.focus({preventScroll:true});
}

const messages = new Map();
const lineKey = () => activeHall ?? 'discovery:'+researchProject;
let submitOrder;

function lineStatus() {
  const discovery = activeHall === null;
  const pending = starting.has(activeHall) || (discovery && current.discovery_runs?.some(r=>r.outcome==='running'));
  element('research-history').hidden = !discovery;
  element('hall-ideas').hidden = discovery || current.halls.find(h=>h.name===activeHall)?.research?.enabled===false;
  element('hall-ideas').onclick = () => startResearch(activeHall);
  const hall = current.halls.find(item => item.name === activeHall);
  element('line-new').disabled = (discovery && current.research?.enabled===false && !current.halls.some(h=>h.research?.enabled!==false)) || pending || hall?.receipt?.outcome === 'running';
  const status = element('order-feedback');
  status.textContent = pending ? (discovery ? 'Sprowi recherchiert und prüft Ideen …' : 'Auftrag wird vorbereitet …')
    : messages.get(lineKey()) || (discovery ? 'Sprowi recherchiert neue Ideen für dein Portfolio oder ein einzelnes Projekt. Du entscheidest, welche du weiterverfolgst.' : '');
  status.hidden = !status.textContent;
  element('line-results').hidden = !discovery || !current.ideas.some(i=>!researchProject || i.target===researchProject);
  if (researchProject && !pending && !messages.has(lineKey())) {
    status.textContent = 'Sprowi entwickelt Feature-Ideen für '+researchProject+'. Wähle anschließend eine Idee für die Standardlinie aus.';
  }
}

function composeOrder() {
  const project = activeHall, discovery = project === null, key = lineKey();
  const dialog = element('line-dialog'), form = element('line-form');
  const title = element('brief-title'), brief = element('line-brief'), focus = element('line-focus');
  const error = element('line-error');
  form.reset();
  error.textContent = '';
  element('line-heading').textContent = discovery ? 'Neue Ideen finden' : 'Portfoliolinie · '+project;
  element('line-info').textContent = discovery
    ? 'Sprowi recherchiert, bewertet Vorschläge und speichert die Ideenkarten als lokalen Git-Commit. Es wird nichts gepusht. Modellkosten können anfallen.'
    : 'Die Linie prüft deinen Auftrag am letzten lokalen Commit. Je nach Playbook folgt ein KI-Planreview. Dabei können Modellkosten anfallen.';
  element('line-focus-label').hidden = !discovery;
  focus.replaceChildren(new Option('Neue Startups · Gesamtes Portfolio',''), ...current.halls.filter(h=>h.research?.enabled!==false).map(h => new Option(h.name,h.name)));
  focus.options[0].disabled = current.research?.enabled===false;
  if (focus.options[0].disabled) focus.selectedIndex=focus.options.length>1 ? 1 : -1;
  let previous = '';
  focus.onchange = () => {
    const defaults = (current.halls.find(h=>h.name===focus.value) || current).research?.focus || '';
    if (!brief.value || brief.value===previous) brief.value=defaults;
    previous=defaults;
  };
  focus.disabled = !!researchProject;
  if (researchProject) focus.value=researchProject;
  if (discovery) focus.onchange();
  element('brief-title-label').hidden = discovery;
  title.required = brief.required = !discovery;
  brief.maxLength = discovery ? 2000 : 8000;
  element('line-prompt').textContent = discovery ? 'Recherchewunsch (optional)' : 'Was soll sich ändern?';
  form.onsubmit = async event => {
    event.preventDefault();
    if (starting.has(project)) return;
    if (!discovery && (!title.value.trim() || !brief.value.trim())) {
      error.textContent = 'Bitte Titel und Auftrag ausfüllen.';
      return;
    }
    const value = discovery ? {line:'discovery',project:focus.value,brief:brief.value.trim()}
      : {line:'portfolio',project,title:title.value.trim(),brief:brief.value.trim()};
    starting.add(project);
    element('portfolio-start').disabled = true;
    messages.delete(key);
    dialog.close();
    lineStatus();
    try {
      const result = await submitOrder(value);
      if (discovery) {
        const run = current?.discovery_runs?.find(r=>r.job===result.job);
        messages.set(key, 'Recherche abgeschlossen · '+(run ? run.outputs.length+' neue Ideen' : result.ideas+' Ideen in der Ideenwerkstatt'));
        element('research-history').open = true;
      }
    } catch (e) {
      messages.set(key, e.message);
      if (lineKey() === key && !element('portfolio-line').hidden && !dialog.open) {
        error.textContent = e.message;
        dialog.showModal();
      }
    } finally {
      starting.delete(project);
      if (current && activeHall === project) {
        lineStatus();
        const hall = current.halls.find(item => item.name === project);
        if (hall) orderStatus(hall);
      }
    }
  };
  dialog.showModal();
  (discovery ? focus : title).focus();
}

function showLine(title, line, source, receipt) {
  element('line-new').onclick = composeOrder;
  element('line-results').onclick = () => {
    element('portfolio-ideas').click();
    if (researchProject) {
      element('idea-filter').value=researchProject;
      element('idea-filter').onchange();
    }
  };
  lineStatus();
  activeStation = null;
  sceneSignature = '';
  element('portfolio-line-title').textContent = title;
  element('portfolio-settings').hidden = !activeHall;
  element('portfolio-factory-link').hidden = !activeHall;
  element('portfolio-line-kind').textContent = (activeHall ? 'Portfoliolinie' : 'Ideenlinie')+' · '+Object.keys(line.stations).length+' Stationen';
  element('portfolio-source').textContent = source;
  element('portfolio-details').open = false;
  for (const id of ['portfolio-native-run','portfolio-order','portfolio-standard-order','portfolio-version','portfolio-check-row','portfolio-job-row','portfolio-designer','portfolio-history','portfolio-latest-link']) element(id).hidden = true;
  element('portfolio-limit').textContent = '';
  setZoom ||= bindHallZoom('portfolio', value => {
    const hall = element('portfolio-hall');
    hall.style.width = value+'%';
    hall.style.setProperty('--hall-zoom', value/100);
  });
  setZoom(100);
  element('portfolio-viewport').scrollTo(0,0);
  renderLine(title, line, receipt);
  element('portfolio-line-title').focus({preventScroll:true});
}

export function portfolioPlots(portfolio, openView, startLineOrder) {
  submitOrder = startLineOrder;
  current = portfolio;
  if (current && !element("portfolio-line").hidden) lineStatus();
  const viewed = portfolio?.halls.find(hall => hall.name === activeHall);
  if (viewed && !element('portfolio-line').hidden) {orderStatus(viewed); renderLine(viewed.name, viewed.line, viewed.receipt);}
  element('portfolio-workshop').hidden = !portfolio;
  if (!portfolio) return [];
  showResearch(portfolio,researchProject);
  const count = portfolio.ideas.length === 1 ? '1 Idee' : portfolio.ideas.length + ' Ideen';
  element('portfolio-ideas').textContent = 'Ideenwerkstatt · ' + count;
  element('portfolio-ideas').onclick = () => {

    const unassigned = portfolio.ideas.filter(idea => !idea.target).length;
    element('portfolio-idea-count').textContent = count + (unassigned ? ' · ' + unassigned + ' ohne Zuordnung' : '');
    const last = portfolio.last_discovery_usage;
    if (last?.usage) {
      element('portfolio-idea-count').textContent += ' · Letzte Recherche · ' +
        last.usage.total.toLocaleString('de-DE') + ' Tokens · API-Gegenwert ' + money(last.costs.api_eur);
    }
    openIdeas(portfolio);
  };
  element('portfolio-discovery').onclick = () => {
    activeHall = null;
    researchProject = '';
    showResearch(current);
    openView({discovery:true});
    showLine('Ideenwerkstatt', portfolio.discovery, 'Portfolio · discovery');
  };
  return portfolio.halls.map(hall => {
    const activity = hallActivity(hall.line, hall.receipt);
    // Windmill can return the stations object in a different order than the line.
    const stages = [...new Set([hall.line.entry, ...hall.line.spine, ...Object.keys(hall.line.stations)])];
    return {
      id:'portfolio:' + hall.name, label:hall.name, portfolio:true,
      ...activity, orders:hall.runs?.length || 0, job:hall.receipt?.job, title:hall.receipt?.title,
      labels:stages.map(id => labelOf(hall.line.stations[id])),
      stations:stages.map(id => id === activity.stage ? activity.status : 'pending')
    };
  });
}

export function openPortfolioHall(name, startOrder, openOrder, openDesigner, ideas=false) {
  researchProject = ideas ? name : '';
  if (ideas) {
    activeHall = null;
    showLine('Ideenentwicklung · '+name, current.discovery, 'Projekt · discovery');
    element('portfolio-factory-link').hidden=false;
    showResearch(current,name);
    return;
  }
  activeHall = name;
  const hall = current.halls.find(item => item.name === name);
  showLine(name, hall.line, hall.source + ' · factory.yaml · feature', hall.receipt);
  element('portfolio-settings').onclick = openDesigner || (() => {
    element('portfolio-properties-title').textContent = name;
    lifecycleButtons(element('portfolio-actions'), {name,id:'portfolio:'+name});
    element('portfolio-properties').showModal();
  });
  orderStatus(hall);
  const standard = element('portfolio-standard-order');
  standard.hidden = !openOrder;
  standard.onclick = openOrder;
  element('portfolio-designer').hidden = !openDesigner;
  element('portfolio-designer').onclick = openDesigner;
  element('portfolio-start').onclick = async () => {
    if (!hall.order || starting.has(name)) return;
    element('line-new').disabled = true;
    starting.add(name);
    orderStatus(hall);
    try {
      const receipt = await startOrder(name, hall.order.key);
      const updated = current.halls.find(item => item.name === name);
      if (updated) updated.receipt = receipt;
      starting.delete(name);
      if (updated && activeHall === name) {
        activeStation = null;
        orderStatus(updated);
        renderLine(updated.name, updated.line, receipt);
      }
    } catch (error) {
      starting.delete(name);
      if (activeHall === name) {
        orderStatus(hall);
        element('portfolio-receipt').textContent = error.message;
      }
    } finally {
      if (activeHall === name) lineStatus();
    }
  };
}

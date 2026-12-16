import {money} from './run-usage.js';
import {showReader} from './reader-ui.js';
import {labelOf} from './portfolio-ui.js';

const el = id => document.getElementById(id);
const number = new Intl.NumberFormat('de-DE');
function node(tag, value) {
  const item = document.createElement(tag);
  item.textContent = value;
  return item;
}

const stepNames = {prepare:'Auftrag prüfen', plan_review:'Planreview', route_ready:'Übergabe', route_failed:'Übergabe'};
const inputNames = {brief:'Auftrag', interface:'Factory-Interface', resources:'Ressourcen', receipt:'Eingangsprüfung', request:'Review-Auftrag', edges:'Ausgänge'};
let selectedStep;
function traceView(run, step) {
  const host = el('report-trace');
  host.replaceChildren();
  if (!step) return;
  const section = (cls, title) => {
    const part = node('section','');
    part.className = cls;
    part.append(node('h3', title));
    host.append(part);
    return part;
  };
  const file = (parent, title, value) => {
    const btn = node('button', title + ' ↗');
    btn.className = 'block-route';
    btn.onclick = () => showReader(title, typeof value === 'string' ? value : JSON.stringify(value, null, 2));
    parent.append(btn);
  };
  host.className = 'process-blueprint';
  const inputs = section('block-input','In');
  for (const [key,label] of Object.entries(inputNames)) {
    if (step.inputs[key] != null) file(inputs, label, step.inputs[key]);
  }
  if (step.id === 'plan_review') {
    const brief = run.steps.find(s => s.id === 'prepare')?.inputs.brief;
    if (brief) file(inputs, 'Zugehöriger Auftrag', brief);
  }
  file(inputs, 'Eingabedaten', step.inputs);
  const center = node('section','');
  center.className = 'station-block';
  const head = node('div','');
  head.className = 'station-block-head';
  head.append(node('h3',stepNames[step.id]), node('span', step.success == null ? 'In Arbeit' :
    step.success && !['failed','error'].includes(step.output?.outcome) ? 'Abgeschlossen' : 'Gestoppt'));
  center.append(head);
  const meta = node('div','');
  meta.className = 'station-block-body';
  if (step.id === 'plan_review') meta.append(node('strong', run.assessment?.model || 'Sprowi'));
  else meta.append(node('strong','Windmill'));
  if (step.duration_ms != null) meta.append(node('small', number.format(Math.round(step.duration_ms / 1000)) + ' s in Windmill'));
  center.append(meta);
  host.append(center);
  const outputs = section('block-output','Out');
  if (step.output == null) outputs.append(node('p','Ausgabe steht aus'));
  else {
    if (step.output.assessment) file(outputs, 'Planreview', step.output.assessment);
    file(outputs, 'Stationsergebnis', step.output);
  }
}

function render(run) {
  const review = run.assessment;
  const next = labelOf({label:run.next_label || run.next});
  el('report-title').textContent = run.title || 'Lauf der Fabrik';
  el('report-project').textContent = run.project;
  el('report-status').textContent = run.outcome === 'running' ? (run.active_review ? 'Sprowi prüft den Plan …' : 'Windmill führt den Lauf aus …')
    : review ? (review.outcome === 'failed' ? 'Planreview gestoppt' : 'Planreview abgeschlossen · Nächste Station: ' + next)
    : (run.outcome === 'ready' ? 'Eingangsprüfung bestanden' : 'Lauf gestoppt');
  el('report-identity').textContent = 'Windmill ' + run.job + ' · Git ' + run.revision.slice(0,12);
  const metrics = el('report-metrics');
  metrics.replaceChildren();
  function metric(label, value) {
    const cell = node('div', '');
    cell.append(node('small', label), node('strong', value));
    metrics.append(cell);
  }
  if (review) {
    const usage = review.usage;
    metric('Tokens gesamt', usage ? number.format(usage.total) : 'Nicht gemeldet');
    if (usage) {
      metric('Eingabe', number.format(usage.input));
      metric('Davon aus Cache', number.format(usage.cached));
      metric('Ausgabe', number.format(usage.output));
    }
    if (review.credits != null) metric('AI-Credits', number.format(review.credits));
    if (review.costs) {
      metric('API-Gegenwert', money(review.costs.api_eur));
      if (review.costs.reported_usd != null) metric('Gemeldet', money(review.costs.reported_eur));
      metric('Wechselkurs vom ' + review.pricing.fx_date, '1 € = ' + review.pricing.usd_per_eur + ' USD');
    }
    const seconds = Math.round((Date.parse(review.finished) - Date.parse(review.started)) / 1000);
    if (Number.isFinite(seconds)) metric('Review-Dauer', number.format(seconds) + ' s');
  }
  el('report-stations-title').hidden = false;
  const visits = el('report-stations');
  visits.replaceChildren(node('li', 'Eingangsprüfung · ' + (review || run.active_review || run.outcome === 'ready' ? 'bestanden' :
    run.outcome === 'running' ? 'Lauf aktiv' : 'gestoppt')));
  if (run.active_review) visits.append(node('li', 'Planreview läuft'));
  if (review) {
    visits.append(node('li', ['Planreview', review.model, review.outcome === 'failed' ? 'gestoppt' :
      review.outcome === 'findings' ? 'offene Punkte' : 'bestanden'].filter(Boolean).join(' · ')));
    visits.append(node('li', 'Übergabe an ' + next));
  }
  const steps = run.steps || [];
  if (steps.length) {
    visits.replaceChildren();
    const current = steps.find(s => s.id === selectedStep) || steps.at(-1);
    for (const step of steps) {
      const row = node('li',''), button = node('button', stepNames[step.id]);
      if (step.id === 'plan_review' && review?.model) button.append(node('small', review.model));
      button.setAttribute('aria-pressed',String(step === current));
      button.onclick = () => {
        selectedStep = step.id;
        const url = new URL(location.href);
        url.searchParams.set('schritt', selectedStep);
        history.replaceState(history.state,'',url);
        for (const other of visits.querySelectorAll('button')) other.setAttribute('aria-pressed',String(other === button));
        traceView(run,step);
      };
      row.append(button);
      visits.append(row);
    }
    traceView(run,current);
  } else {
    el('report-trace').replaceChildren(node('p','Für diesen Lauf sind derzeit keine Stationsdaten verfügbar.'));
    el('report-trace').className = '';
  }
  const findings = el('report-findings');
  findings.replaceChildren();
  if (review?.error) findings.append(node('p', review.error));
  if (review?.findings?.length) {
    findings.append(node('h3', 'Offene Punkte aus dem Review'));
    for (const finding of review.findings) {
      const row = node('article', '');
      row.append(node('strong', finding.problem), node('p', finding.fix));
      if (finding.file) row.append(node('small', finding.file));
      findings.append(row);
    }
  } else if (!review) {
    for (const finding of run.findings || []) findings.append(node('p', finding));
  }
}

export function initPortfolioReport(api) {
  const dialog = el('portfolio-report');
  let generation = 0;
  dialog.addEventListener('close', () => { if (!dialog.open) generation++; });
  return function open(url) {
    const job = url.searchParams.get('lauf');
    const generationId = ++generation;
    if (dialog.open && el('reader').open) el('reader').close();
    if (!job) {
      if (dialog.open) dialog.close();
      return;
    }
    selectedStep = url.searchParams.get('schritt');
    for (const id of ['report-stations','report-trace','report-findings','report-metrics','report-identity','report-project']) el(id).replaceChildren();
    el('report-title').textContent = 'Laufauswertung';
    el('report-status').textContent = 'Lauf wird geladen …';
    async function load() {
      if (generation !== generationId) return;
      if (!document.querySelector('main').hidden && el('auth-wall').hidden) {
        if (!dialog.open) dialog.showModal();
        try {
          const run = await api('/runs/portfolio-' + encodeURIComponent(job));
          if (generation !== generationId) return;
          render(run);
          if (run.outcome !== 'running') return;
        } catch (error) {
          if (generation !== generationId) return;
          el('report-status').textContent = error.message;
          if (error.status === 404) return;
        }
      }
      setTimeout(load,1500);
    }
    load();
  };
}

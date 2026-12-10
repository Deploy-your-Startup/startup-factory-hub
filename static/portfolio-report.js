import {labelOf} from './portfolio-ui.js';

const el = id => document.getElementById(id);
const number = new Intl.NumberFormat('de-DE');
function node(tag, value) {
  const item = document.createElement(tag);
  item.textContent = value;
  return item;
}

function render(run) {
  const review = run.assessment;
  const next = labelOf({label:run.next_label || run.next});
  el('report-title').textContent = run.title || 'Factory-Lauf';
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
  const job = new URLSearchParams(location.search).get('lauf');
  if (!job) return;
  const dialog = el('portfolio-report');
  let done = false;
  async function load() {
    if (done) return;
    if (!document.querySelector('main').hidden && el('auth-wall').hidden) {
      if (!dialog.open) dialog.showModal();
      try {
        const run = await api('/runs/portfolio-' + encodeURIComponent(job));
        if (done) return;
        render(run);
        if (run.outcome !== 'running') return;
      } catch (error) {
        el('report-status').textContent = error.message;
        if (error.status === 404) return;
      }
    }
    if (!done) setTimeout(load, 1500);
  }
  dialog.addEventListener('close', () => {
    done = true;
    const url = new URL(location.href);
    url.searchParams.delete('lauf');
    history.replaceState(null, '', url);
  });
  el('report-status').textContent = 'Lauf wird geladen …';
  load();
}

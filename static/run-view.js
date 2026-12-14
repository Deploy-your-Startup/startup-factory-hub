import {outcomeLabel, showReleaseSteps} from './release-routes.js';
import {plotHref, factoryHref} from './board-navigation.js';

const page = document.getElementById('factory-page');
const title = document.getElementById('order-title');
const toggle = document.getElementById('toggle-task');
const fullscreen = document.getElementById('run-fullscreen');
let currentRun;
let releaseSignature;
const releaseTargets = {complete:'Ergebnis abgeschlossen', integration:'An Integrationslinie', stop:'Auslieferung gestoppt'};

function expandTask(expanded) {
  title.classList.toggle('expanded', expanded);
  toggle.setAttribute('aria-expanded', String(expanded));
  toggle.textContent = expanded ? 'Weniger anzeigen' : 'Mehr anzeigen';
}

toggle.onclick = () => expandTask(!title.classList.contains('expanded'));
function measureTask() {
  toggle.hidden = !currentRun || (!title.classList.contains('expanded') && title.scrollHeight <= title.clientHeight + 1);
}
new ResizeObserver(measureTask).observe(title);

function focusLine(active) {
  document.body.classList.toggle('line-fullscreen', active);
  fullscreen.textContent = active ? '⛶ Vollbild beenden' : '⛶ Vollbild';
}

function leaveFullscreen() {
  focusLine(false);
  if (document.fullscreenElement === document.documentElement) document.exitFullscreen();
}

fullscreen.onclick = async () => {
  if (document.body.classList.contains('line-fullscreen')) return leaveFullscreen();
  focusLine(true);
  window.scrollTo({top: 0, behavior: 'instant'});
  // Keep the viewport layout when the browser disallows native fullscreen.
  try { await document.documentElement.requestFullscreen?.(); } catch {}
};
document.addEventListener('fullscreenchange', () => {
  if (!document.fullscreenElement) focusLine(false);
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && document.body.classList.contains('line-fullscreen') &&
      !document.querySelector('dialog:modal')) leaveFullscreen();
});
new MutationObserver(() => {
  if (page.hidden && document.body.classList.contains('line-fullscreen')) leaveFullscreen();
}).observe(page, {attributes:true, attributeFilter:['hidden']});

function bindRunLink(link, runId, selectRun) {
  link.href = plotHref({runId});
  link.onclick = event => {
    if (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    selectRun(runId);
  };
}

function renderInputs(inputs, selectRun) {
  const section = document.getElementById('run-inputs');
  section.hidden = !inputs.length;
  document.getElementById('run-inputs-list').replaceChildren(...inputs.map(source => {
    const item = document.createElement('li');
    const link = document.createElement('a');
    bindRunLink(link, source.run_id, selectRun);
    link.textContent = source.title;
    const hashes = document.createElement('small');
    for (const [label, sha] of [['Stand', source.sha], ['Basis', source.base_sha]]) {
      if (!sha) continue;
      const field = document.createElement('span');
      field.textContent = label + ' ';
      const code = document.createElement('code');
      code.textContent = sha.slice(0, 12);
      code.title = sha;
      field.append(code);
      hashes.append(field, ' ');
    }
    link.append(hashes);
    item.append(link);
    return item;
  }));
}

function renderReleaseDecision(run, selectRun, runs) {
  const section = document.getElementById('run-release-decision');
  const decision = run?.release_decision;
  section.hidden = !decision;
  const signature = JSON.stringify([run?.id, decision]);
  if (!decision || signature === releaseSignature) return;
  releaseSignature = signature;
  section.dataset.target = decision.target;
  document.getElementById('run-release-route').textContent =
    outcomeLabel(decision.outcome, decision.steps?.at(-1)?.uses) + ' · ' + (releaseTargets[decision.target] || decision.target);
  showReleaseSteps(decision);
  const selection = document.getElementById('run-release-selection');
  selection.hidden = !decision.selection_required || !run.factory_id;
  if (!selection.hidden) selection.querySelector('a').href = factoryHref(run.factory_id, 'design');
  document.getElementById('run-release-summary').textContent = decision.summary;
  const integration = document.getElementById('run-release-integration');
  integration.hidden = !decision.run_id;
  if (decision.run_id) bindRunLink(integration, decision.run_id, selectRun);
  const conflicts = document.getElementById('run-release-conflicts');
  conflicts.hidden = !decision.conflicts?.length;
  conflicts.querySelector('ul').replaceChildren(...(decision.conflicts || []).map(path => {
    const item = document.createElement('li');
    const code = document.createElement('code');
    code.textContent = path;
    item.append(code);
    return item;
  }));
  const partners = document.getElementById('run-release-partners');
  partners.hidden = !decision.partners?.length;
  partners.querySelector('ul').replaceChildren(...(decision.partners || []).map(id => {
    const item = document.createElement('li');
    const link = document.createElement('a');
    link.textContent = runs.find(other => other.id === id)?.task || 'Lauf ' + id.slice(0, 12);
    bindRunLink(link, id, selectRun);
    item.append(link);
    return item;
  }));
}

export function updateRunView(run, selectRun, runs) {
  const id = run?.id;
  if (id !== currentRun) {
    if (document.body.classList.contains('line-fullscreen')) leaveFullscreen();
    currentRun = id;
    document.getElementById('run-details').open = false;
    expandTask(false);
    page.classList.toggle('existing-run', Boolean(id));
    measureTask();
    renderInputs(run?.run_inputs || [], selectRun);
  }
  renderReleaseDecision(run, selectRun, runs);
  document.getElementById('run-line').textContent = document.getElementById('line-title').textContent;
}

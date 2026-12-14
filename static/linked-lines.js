import {plotHref} from './board-navigation.js';

const $ = id => document.getElementById(id);
const policyOutcomes = {clean:'Konfliktfrei', conflict:'Konflikt erkannt', failed:'Prüfung fehlgeschlagen'};
const policyTargets = {complete:'Ergebnis abschließen', integration:'Integrationslauf starten', stop:'Auslieferung stoppen'};

function showReleasePolicy(policy) {
  $('linked-lines-release-policy').hidden = !policy;
  $('release-policy-routes').replaceChildren(...Object.entries(policy?.next || {}).map(([outcome, target]) => {
    const row = document.createElement('div');
    const label = document.createElement('dt');
    label.textContent = policyOutcomes[outcome] || outcome;
    const route = document.createElement('dd');
    route.textContent = policyTargets[target] || target;
    row.append(label, route);
    return row;
  }));
}

function sourceOption(source) {
  const item = document.createElement('li');
  const label = document.createElement('label');
  const choice = document.createElement('input');
  choice.type = 'checkbox';
  choice.value = source.run_id;
  const copy = document.createElement('span');
  const title = document.createElement('strong');
  title.textContent = source.title;
  const sha = document.createElement('code');
  sha.textContent = source.sha.slice(0, 12);
  sha.title = source.sha;
  copy.append(title, sha);
  label.append(choice, copy);
  item.append(label);
  return item;
}

export function initLinkedLines({api, getContext, selectRun, toast}) {
  const dialog = $('linked-lines');
  const settings = $('linked-lines-settings');
  const enabled = $('linked-lines-enabled');
  const automatic = $('linked-lines-automatic');
  const save = $('linked-lines-save');
  const startForm = $('linked-lines-start-form');
  const list = $('linked-lines-list');
  const reload = $('linked-lines-reload');
  const latest = $('linked-lines-latest');
  const status = $('linked-lines-status');
  const error = $('linked-lines-error');
  let session;

  const active = request => session === request && dialog.open;
  const selected = () => [...list.querySelectorAll('input:checked')].map(input => input.value);
  const changes = () => ({enabled: enabled.checked, automatic: enabled.checked && automatic.checked});
  const dirty = () => Boolean(session.config && !session.config.release_check) &&
    (session.config.enabled !== enabled.checked || session.config.automatic !== changes().automatic);

  function syncControls() {
    const {config, busy, stale} = session;
    $('linked-lines-options').disabled = settings.hidden || busy || stale;
    automatic.disabled = !enabled.checked;
    save.disabled = !dirty() || busy || stale;
    const count = selected().length;
    const enough = (config?.eligible.length || 0) >= 2;
    $('linked-lines-picker').disabled = busy || dirty() || !enough;
    $('linked-lines-start').disabled = busy || dirty() || count !== 2;
    $('linked-lines-selection').textContent = enough
      ? count === 2 ? 'Zwei Ergebnisse ausgewählt.' : 'Wähle genau zwei Ergebnisse.'
      : 'Für einen Integrationslauf brauchst du zwei geprüfte Ergebnisse.';
    reload.hidden = Boolean(config?.available && !config.enabled && !stale && !error.textContent);
    reload.disabled = busy;
  }

  function showConfig(config) {
    session.config = config;
    session.stale = false;
    showReleasePolicy(config?.release_check);
    settings.hidden = !config?.available || Boolean(config.release_check);
    startForm.hidden = !config?.available || !config.enabled;
    enabled.checked = Boolean(config?.enabled);
    automatic.checked = Boolean(config?.automatic);
    list.replaceChildren(...(config?.eligible || []).map(sourceOption));
    latest.hidden = !config?.last_run_id;
    if (config?.last_run_id) latest.href = plotHref({runId: config.last_run_id});
  }

  async function load() {
    const request = session;
    request.busy = true;
    status.textContent = 'Verknüpfung wird geladen …';
    error.textContent = '';
    syncControls();
    try {
      const config = await api(request.path);
      if (!active(request)) return;
      showConfig(config);
      status.textContent = config.available ? '' : 'Verbinde zuerst ein Repository mit dieser Fabrik.';
      error.textContent = config.error || '';
    } catch (failure) {
      if (!active(request)) return;
      status.textContent = '';
      error.textContent = failure.message;
    } finally {
      if (active(request)) {
        request.busy = false;
        syncControls();
      }
    }
  }

  $('designer-links').onclick = () => {
    const {factory} = getContext();
    if (!factory) return;
    session = {path: '/factories/' + encodeURIComponent(factory.id) + '/links'};
    $('linked-lines-factory').textContent = factory.name;
    showConfig(null);
    dialog.showModal();
    load();
  };
  settings.onchange = startForm.onchange = syncControls;
  reload.onclick = load;
  settings.onsubmit = async event => {
    event.preventDefault();
    if (save.disabled) return;
    const request = session;
    request.busy = true;
    status.textContent = 'Einstellungen werden gespeichert …';
    error.textContent = '';
    syncControls();
    try {
      const config = await api(request.path, {revision: request.config.revision, ...changes()});
      if (!active(request)) return;
      showConfig(config);
      status.textContent = 'Einstellungen gespeichert.';
      error.textContent = config.error || '';
    } catch (failure) {
      if (!active(request)) return;
      request.stale = failure.status === 409;
      status.textContent = '';
      error.textContent = failure.message;
    } finally {
      if (active(request)) {
        request.busy = false;
        syncControls();
      }
    }
  };
  startForm.onsubmit = async event => {
    event.preventDefault();
    if ($('linked-lines-start').disabled) return;
    const request = session;
    request.busy = true;
    status.textContent = 'Integrationslauf wird gestartet …';
    error.textContent = '';
    syncControls();
    try {
      const run = await api(request.path + '/start', {run_ids: selected()});
      if (active(request)) {
        dialog.close();
        await selectRun(run.id);
      } else {
        toast('Integrationslauf gestartet.');
      }
    } catch (failure) {
      if (!active(request)) return;
      status.textContent = '';
      error.textContent = failure.message;
    } finally {
      if (active(request)) {
        request.busy = false;
        syncControls();
      }
    }
  };
  latest.onclick = event => {
    if (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    const runId = session.config.last_run_id;
    dialog.close();
    selectRun(runId);
  };
  return () => { if (dialog.open) dialog.close(); };
}

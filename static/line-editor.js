import {renderConfigurationHall} from './factory-view.js';

const $ = id => document.getElementById(id);
const keys = ['plan_review', 'split_build', 'review', 'second_review'];

// Show the server's resolved graph, including inherited project settings.
// Selecting a preview station only inspects it. Model edits use the designer.
function showGraph(config, base, name) {
  const {effective:flow, harness, contract_error:error} = config;
  const hall = $('line-scene'), detail = $('line-detail');
  const changed = config !== base;
  const route = $('line-route');
  route.replaceChildren();
  $('line-count').textContent = Object.keys(flow.stations).length+' Stationen';
  $('line-preview-state').textContent = changed ? 'Vorschau' : 'Aktuelle Linie';
  $('line-contract').hidden = !error;
  $('line-contract').textContent = error ? 'Vor dem nächsten Auftrag prüfen · '+error : '';
  detail.textContent = 'Wähle eine Station, um ihre Aufgabe und ihr Modell zu sehen.';
  function inspect(id) {
    const station = flow.stations[id];
    for (const link of hall.querySelectorAll('a')) link.dataset.selected = String(link.getAttribute('href') === '#configure-'+id);
    for (const step of route.children) step.firstChild.setAttribute('aria-pressed',String(step.dataset.id === id));
    const description = station.kind === 'agent' ? station.model || 'Workspace-Standard' :
      id === 'verify' ? (harness?.commands || []).join(' · ') || 'Keine Prüfkommandos hinterlegt' :
      station.kind === 'human' ? 'Deine Entscheidung' : 'Windmill-Worker';
    detail.textContent = station.number+' · '+station.label+' · '+description;
  }
  renderConfigurationHall(hall,flow,name,null,inspect);
  for (const link of hall.querySelectorAll('a')) {
    const id = link.getAttribute('href').slice('#configure-'.length);
    const previous = base.effective.stations[id];
    link.dataset.changed = String(!previous || previous.label !== flow.stations[id].label);
    const label = link.dataset.label+' ansehen';
    link.setAttribute('aria-label',label);
    link.querySelector('title').textContent = label;
    if (link.classList.contains('branch')) continue;
    const step = document.createElement('li'), button = document.createElement('button');
    step.dataset.id = id;
    button.type = 'button';
    button.title = label;
    button.setAttribute('aria-pressed','false');
    button.textContent = link.dataset.short;
    button.onclick = () => inspect(id);
    step.append(button);
    route.append(step);
  }
}

export function initLineEditor({getContext, api, refresh, toast}) {
  const dialog = $('line-editor'), controls = $('line-options'), rounds = $('line-rework');
  const save = $('line-save'), status = $('line-status'), trigger = $('designer-line');
  const [less, more] = controls.querySelectorAll('button');
  const switches = keys.map(name => controls.querySelector('[name="'+name+'"]'));
  const closeButtons = dialog.querySelectorAll('[data-close]');
  let session;

  function message(text, error = false) {
    status.dataset.error = String(error);
    status.textContent = text;
  }

  function current(edit) {
    return session === edit && dialog.open && getContext().factory?.id === edit.id;
  }

  function values() {
    return {
      line:Object.fromEntries(switches.map(input => [input.name,input.checked])),
      rework:rounds.valueAsNumber
    };
  }

  function lock(edit, text) {
    edit.request++;
    controls.disabled = save.disabled = true;
    message(text+' Öffne den Editor erneut.',true);
  }

  function failed(edit, error) {
    if (error.status === 409) lock(edit,'Die Factory wurde inzwischen geändert.');
    else message(error.message,true);
  }

  async function preview() {
    const edit = session;
    if (!edit || controls.disabled) return;
    const request = ++edit.request;
    const {line,rework} = values();
    less.disabled = rework <= 0;
    more.disabled = rework >= 10;
    save.disabled = true;
    edit.proposal = null;
    $('line-preview-state').textContent = 'Letzter gültiger Stand';
    if (!line.review && !line.second_review) return message('Lass mindestens ein Review aktiv.',true);
    if (!rounds.validity.valid) return message('Wähle eine ganze Zahl von 0 bis 10.',true);
    const base = edit.config;
    if (keys.every(key => line[key] === base.line[key]) && rework === edit.initialRounds) {
      showGraph(base,base,edit.name);
      return message('Die Änderungen gelten nur für neue Aufträge und Versuche.');
    }
    message('Vorschau wird geprüft …');
    const proposal = {revision:base.revision,line,rework};
    try {
      const result = await api(edit.url,{...proposal,preview:true});
      if (!current(edit) || request !== edit.request) return;
      showGraph(result,base,edit.name);
      edit.proposal = proposal;
      save.disabled = false;
      message('Noch nicht gespeichert. Laufende Aufträge behalten ihre bisherige Linie.');
    } catch (error) {
      if (current(edit) && request === edit.request) failed(edit,error);
    }
  }

  trigger.onclick = async () => {
    const factory = getContext().factory;
    const edit = session = {
      id:factory.id, name:factory.name, raw:factory.configuration, effective:factory.effective,
      project:factory.project_id, request:0,
      url:'/factory/config?factory_id='+encodeURIComponent(factory.id)
    };
    $('line-owner').textContent = factory.name;
    controls.disabled = save.disabled = true;
    for (const input of switches) input.checked = false;
    rounds.value = '';
    $('line-scene').replaceChildren();
    $('line-route').replaceChildren();
    $('line-count').textContent = $('line-detail').textContent = '';
    $('line-contract').hidden = true;
    $('line-preview-state').textContent = 'Aktuelle Linie';
    message('Linie wird geladen …');
    dialog.showModal();
    try {
      const config = await api(edit.url);
      if (!current(edit) || edit.request) return;
      edit.config = config;
      for (const input of switches) input.checked = config.line[input.name];
      rounds.value = edit.initialRounds = config.effective.limits.rework;
      controls.disabled = false;
      preview();
    } catch (error) {
      if (current(edit)) failed(edit,error);
    }
  };

  controls.oninput = preview;
  less.onclick = () => { rounds.stepDown(); preview(); };
  more.onclick = () => { rounds.stepUp(); preview(); };
  dialog.oncancel = event => { if (session?.saving) event.preventDefault(); };

  save.onclick = async () => {
    const edit = session;
    if (!edit?.proposal || !current(edit) || save.disabled) return;
    edit.saving = controls.disabled = save.disabled = true;
    for (const button of closeButtons) button.disabled = true;
    message('Linie wird gespeichert …');
    try {
      await api(edit.url,{...edit.proposal,preview:false});
      if (!current(edit)) return;
      dialog.close();
      await refresh();
      toast('Linie für '+edit.name+' übernommen.');
    } catch (error) {
      if (!current(edit)) return;
      controls.disabled = false;
      failed(edit,error);
    } finally {
      edit.saving = false;
      for (const button of closeButtons) button.disabled = false;
    }
  };

  return (factory, blocked, equal) => {
    trigger.disabled = !!blocked;
    trigger.title = blocked || '';
    if (!dialog.open) return;
    if (!factory || session.id !== factory.id) return dialog.close();
    if (!session.saving && (blocked || factory.project_id !== session.project ||
      !equal(session.raw,factory.configuration) || !equal(session.effective,factory.effective))) {
      lock(session,blocked || 'Die Factory wurde inzwischen geändert.');
    }
  };
}

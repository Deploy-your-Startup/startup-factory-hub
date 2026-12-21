import {configHref} from './factory-lines.js';
import {renderConfigurationHall} from './factory-view.js';

const $ = id => document.getElementById(id);
const keys = ['plan_review', 'split_build', 'review', 'second_review'];
const node = (tag, text) => Object.assign(document.createElement(tag), {textContent:text});
const additionalChecks = flow => Object.entries(flow.stations)
  .filter(([,station]) => station.role === 'check')
  .sort(([,a],[,b]) => a.number-b.number)
  .map(([id,{label,checks}]) => ({id,label,checks:checks || []}));

// Show the server's resolved graph, including inherited project settings.
// Selecting a preview station only inspects it. Model edits use the designer.
function showGraph(config, base, name) {
  const {effective:flow, harness, contract_error:error} = config;
  const hall = $('line-scene'), detail = $('line-detail');
  const changed = config !== base;
  const route = $('line-route');
  route.replaceChildren();
  $('line-count').textContent = Object.keys(flow.stations).length+' stations';
  $('line-preview-state').textContent = changed ? 'Preview' : 'Current line';
  $('line-contract').hidden = !error;
  $('line-contract').textContent = error ? 'Review before the next order · '+error : '';
  detail.textContent = 'Choose a station to see what it does.';
  function inspect(id) {
    const station = flow.stations[id];
    if(!station)return;
    for (const link of hall.querySelectorAll('[data-station]')) link.dataset.selected = String(link.dataset.station === id);
    for (const step of route.children) step.firstChild.setAttribute('aria-pressed',String(step.dataset.id === id));
    const description = station.kind === 'agent' ? station.model || 'Workspace default' :
      station.checks?.length ? [...(station.setup || []), ...station.checks].join(' · ') :
      id === 'verify' && harness?.commands?.length ? harness.commands.join(' · ') :
      station.kind === 'human' ? 'Your decision' : 'Windmill-Worker';
    detail.textContent = station.number+' · '+station.label+' · '+description;
  }
  renderConfigurationHall(hall,flow,name,null,inspect);
  for (const link of hall.querySelectorAll('[data-station]')) {
    const id = link.dataset.station;
    const previous = base.effective.stations[id];
    const station = flow.stations[id];
    link.dataset.changed = String(!previous || previous.label !== station.label ||
      previous.number !== station.number || String(previous.checks) !== String(station.checks));
    const label = link.dataset.label+' · View';
    link.setAttribute('aria-label',label);
    link.querySelector('title')?.replaceChildren(document.createTextNode(label));
    if (link.classList.contains('branch')) continue;
    const step = document.createElement('li'), button = document.createElement('button');
    step.dataset.id = id;
    button.type = 'button';
    button.title = label;
    button.setAttribute('aria-pressed','false');
    button.textContent = station.display?.short || station.label;
    button.onclick = () => inspect(id);
    step.append(button);
    route.append(step);
  }
}

export function initLineEditor({getContext, api, refresh, toast}) {
  const dialog = $('line-editor'), controls = $('line-options'), rounds = $('line-rework');
  const save = $('line-save'), status = $('line-status'), trigger = $('designer-line');
  const [less, more] = controls.querySelectorAll('.line-limit button');
  const list = $('line-check-list'), add = $('line-add-check');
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


  function renderChecks(focus) {
    const {actions, checks, inherited} = session;
    list.replaceChildren(...checks.map((check,index) => {
      const row = node('li','');
      row.dataset.station = check.id;
      const name = Object.assign(node('input',''), {value:check.label, maxLength:100, required:true});
      const nameLabel = node('label','Label');
      nameLabel.append(name);
      name.oninput = () => { check.label = name.value; };
      const action = node('select',''), actionLabel = node('label','Check action');
      const available = check.checks.length === 1 && actions.includes(check.checks[0]);
      action.append(new Option(check.checks.join(' · ') || 'Choose action', '',
        false, !available), ...actions.map(id => new Option(id,id,false,available && check.checks[0]===id)));
      action.options[0].disabled = true;
      action.disabled = inherited.has(check.id);
      action.oninput = () => { check.checks = [action.value]; };
      actionLabel.append(action);
      const buttons = node('div','');
      buttons.className = 'line-check-order';
      for (const [offset,title] of [[-1,'Move up'],[1,'Move down']]) {
        const button = Object.assign(node('button',title), {type:'button'});
        const target = index + offset;
        button.disabled = target < 0 || target >= checks.length;
        button.onclick = () => {
          [checks[index],checks[target]] = [checks[target],checks[index]];
          renderChecks(check.id);
          preview();
        };
        buttons.append(button);
      }
      if (!action.disabled) {
        const remove = Object.assign(node('button','Remove'), {type:'button'});
        remove.onclick = () => {
          checks.splice(index,1);
          renderChecks(checks[index]?.id || checks[index-1]?.id);
          if (!checks.length) add.focus();
          preview();
        };
        buttons.append(remove);
      }
      row.append(nameLabel,actionLabel,buttons);
      return row;
    }));
    add.disabled = !actions.length || checks.length >= 64;
    $('line-checks-hint').textContent = actions.length
      ? 'These stations run before the final mandatory check.'
      : 'No check actions are available in the connected project.';
    if (focus) [...list.children].find(row => row.dataset.station === focus)?.querySelector('input').focus();
  }

  function lock(edit, text) {
    edit.request++;
    controls.disabled = save.disabled = true;
    message(text+' Open the editor again.',true);
  }

  function failed(edit, error) {
    if (error.status === 409) lock(edit,'The factory has changed in the meantime.');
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
    $('line-preview-state').textContent = 'Last valid state';
    if (!edit.config.effective.explicit && !line.review && !line.second_review) return message('Keep at least one review active.',true);
    if (!rounds.validity.valid) return message('Choose a whole number from 0 to 10.',true);
    const base = edit.config;
    const checksChanged = Boolean(base.stale_inherited_checks?.length) || JSON.stringify(edit.checks) !== edit.initialChecks;
    if (edit.checks.some(check => !check.label.trim() || !check.checks.length)) {
      return message('Give every additional check a label and choose an action.',true);
    }
    const optionsChanged = keys.some(key => line[key] !== base.line[key]) || rework !== edit.initialRounds;
    if (!optionsChanged && !checksChanged) {
      showGraph(base,base,edit.name);
      return message(base.effective.explicit ? 'Edit stations and routes in factory.yaml. The rework limit applies to new attempts.' : 'The changes apply to new orders and attempts only.');
    }
    message('Checking preview …');
    const proposal = {
      revision:base.revision,
      ...(optionsChanged ? {line,rework} : {}),
      ...(checksChanged ? {additional_checks:structuredClone(edit.checks)} : {})
    };
    try {
      const result = await api(edit.url,{...proposal,preview:true});
      if (!current(edit) || request !== edit.request) return;
      showGraph(result,base,edit.name);
      edit.proposal = proposal;
      save.disabled = false;
      const stale = base.stale_inherited_checks || [];
      message(stale.length
        ? 'Saving removes the references to '+stale.join(', ')+' from the draft.'
        : 'Not saved yet. Running orders keep their previous line.');
    } catch (error) {
      if (current(edit) && request === edit.request) failed(edit,error);
    }
  }

  trigger.onclick = async () => {
    const factory = getContext().factory;
    const edit = session = {
      id:factory.id, name:factory.name, raw:factory.configuration, effective:factory.effective,
      project:factory.project_id, request:0,
      url:configHref(factory)
    };
    $('line-owner').textContent = factory.name;
    controls.disabled = save.disabled = true;
    for (const input of switches) input.checked = false;
    rounds.value = '';
    $('line-scene').replaceChildren();
    $('line-route').replaceChildren();
    list.replaceChildren();
    add.disabled = true;
    $('line-count').textContent = $('line-detail').textContent = '';
    $('line-contract').hidden = true;
    $('line-preview-state').textContent = 'Current line';
    message('Loading line …');
    dialog.showModal();
    try {
      const config = await api(edit.url);
      if (!current(edit) || edit.request) return;
      edit.config = config;
      edit.checks = additionalChecks(config.effective);
      edit.initialChecks = JSON.stringify(edit.checks);
      edit.actions = config.harness?.check_catalog || [];
      edit.inherited = new Set(config.harness?.inherited_checks || []);
      renderChecks();
      const explicit = Boolean(config.effective.explicit);
      for (const input of switches) {
        input.checked = config.line[input.name];
        input.closest('label').hidden = explicit;
      }
      $('line-checks').hidden = explicit;
      rounds.value = edit.initialRounds = config.effective.limits.rework;
      controls.disabled = false;
      preview();
    } catch (error) {
      if (current(edit)) failed(edit,error);
    }
  };

  add.onclick = () => {
    const edit = session;
    const id = 'check_'+Array.from(crypto.getRandomValues(new Uint8Array(12)), byte => byte.toString(16).padStart(2,'0')).join('');
    edit.checks.push({id,label:'',checks:[]});
    renderChecks(id);
    preview();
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
    message('Saving line …');
    try {
      await api(edit.url,{...edit.proposal,preview:false});
      if (!current(edit)) return;
      dialog.close();
      await refresh();
      toast('Line for '+edit.name+' applied.');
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
      lock(session,blocked || 'The factory has changed in the meantime.');
    }
  };
}

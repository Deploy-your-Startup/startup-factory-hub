import {money} from './run-usage.js';

const $ = id => document.getElementById(id);
const units = {max_tokens:'Tokens', max_cost:'euros'};
function node(tag, text = '', cls = '') {
  const item = document.createElement(tag);
  item.textContent = text;
  item.className = cls;
  return item;
}

function amount(key) {
  const input = node('input');
  input.type = 'number';
  input.min = key === 'max_cost' ? '0.000001' : '1';
  input.max = key === 'max_cost' ? '1000000000' : '1000000000000';
  input.step = key === 'max_cost' ? 'any' : '1';
  input.inputMode = key === 'max_cost' ? 'decimal' : 'numeric';
  input.dataset.key = key;
  return input;
}

function fields(scope, title, defaults, editing = false) {
  const row = node('div', '', 'budget-fields');
  row.dataset.scope = scope;
  row.append(node('strong',title));
  for (const [key, unit] of Object.entries(units)) {
    const label = node('label',unit);
    const input = amount(key);
    input.setAttribute('aria-label',title+' · '+unit);
    input.placeholder = editing ? 'Inherit' : String(defaults?.[key] ?? 'No limit');
    if (editing) input.value = defaults?.[key] ?? '';
    label.append(input);
    row.append(label);
  }
  return row;
}

function values(row) {
  return Object.fromEntries([...row.querySelectorAll('input')].filter(i => i.value !== '')
    .map(i => [i.dataset.key,i.valueAsNumber]));
}

export function showOrderLimits(owner, flow, panel = $('order-budget')) {
  const scopes = [['run','Entire run',flow.limits?.budget]];
  for (const [key,s] of Object.entries(flow.stations)) {
    if (s.kind === 'agent') scopes.push([key,s.label,s.budget]);
  }
  const signature = JSON.stringify([owner,scopes]);
  if (panel.dataset.owner === signature) return;
  panel.dataset.owner = signature;
  panel.open = false;
  panel.querySelector('summary').textContent = scopes.some(([, ,budget])=>budget?.max_tokens || budget?.max_cost)
    ? 'Budgets for this run · defaults active' : 'Budgets for this run · optional';
  panel.querySelector('div').replaceChildren(...scopes.map(args=>fields(...args)));
}

export function orderLimits(panel = $('order-budget')) {
  const result = {};
  for (const row of panel.querySelectorAll('[data-scope]')) {
    if (![...row.querySelectorAll('input')].every(i => i.reportValidity())) throw new Error('Please check the limits.');
    const limits = values(row);
    if (Object.keys(limits).length) result[row.dataset.scope] = limits;
  }
  return result;
}

export function designLimits(panel, stage, config, pending, save) {
  const defaults = (stage ? config.effective.stations[stage] : config.effective.limits).budget;
  const row = fields(stage || 'run',stage ? 'Station budget' : 'Run budget',defaults,true);
  const button = node('button','Save budget','quiet');
  button.type = 'button';
  button.disabled = pending;
  const note = node('p','Applies to new runs. Empty fields inherit higher-level defaults. The run pauses when a limit is reached.','hint');
  button.onclick = async () => {
    if (![...row.querySelectorAll('input')].every(i => i.reportValidity())) return;
    button.disabled = true;
    try {
      const limits = values(row);
      if (Object.keys(limits).length && defaults?.warn_at_percent) limits.warn_at_percent = defaults.warn_at_percent;
      await save(limits);
    } catch (error) {
      note.textContent = error.message;
      button.disabled = false;
    }
  };
  panel.append(row,note,button);
}

export function showPause(detail, api, refresh) {
  const form = $('budget-pause'), run = detail?.run;
  form.hidden = run?.state !== 'budget_paused';
  if (form.hidden) {
    delete form.dataset.gate;
    form.replaceChildren();
    return;
  }
  if (form.dataset.gate === run.gate_job_id) return;
  form.dataset.gate = run.gate_job_id;
  const limits = detail.usage.limits.filter(row=>row.reached);
  form.replaceChildren(node('strong','Run paused · Budget approval needed'),
    node('p','Previous calls still count. New limits apply to this run only.','hint'));
  const inputs = [];
  for (const row of limits) {
    const title = row.scope === 'run' ? 'Entire run' : run.configuration.flow.stations[row.scope].label;
    const fmt = row.key === 'max_cost' ? n=>money(n) : n=>n.toLocaleString('en-GB')+' tokens';
    const label = node('label',title+' · '+fmt(row.spent)+' of '+fmt(row.limit));
    const input = amount(row.key);
    input.required = true;
    if (row.missing) {
      input.type = 'checkbox';
      label.append(input,' Measurement incomplete. Lift this limit for the rest of the run.');
    } else {
      input.placeholder = 'New limit in '+units[row.key];
      input.setAttribute('aria-label',title+' · New limit in '+units[row.key]);
      input.oninput = () => input.setCustomValidity(input.valueAsNumber <= row.spent ? 'Please approve more than has been used.' : '');
      label.append(input);
    }
    inputs.push([row,input]);
    form.append(label);
  }
  const resume = node('button','Approve budget and continue','primary');
  resume.type = 'submit';
  const stop = node('button','End run','quiet');
  stop.type = 'button';
  const note = node('p','','hint');
  note.setAttribute('role','status');
  form.append(resume,stop,note);
  async function send(action) {
    const budgets = {};
    for (const [row,input] of inputs) (budgets[row.scope] ??= {})[row.key] = row.missing ? null : input.valueAsNumber;
    resume.disabled = stop.disabled = true;
    try {
      await api('/runs/'+run.id+'/decision',{action,question_id:run.gate_job_id,...(action==='extend_budget'?{budgets}:{})});
      note.textContent = 'Decision saved.';
      await refresh(true);
    } catch (error) {
      note.textContent = error.message;
      resume.disabled = stop.disabled = false;
    }
  }
  form.onsubmit = event => {event.preventDefault(); send('extend_budget');};
  stop.onclick = () => send('stop');
}

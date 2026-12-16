const $ = id => document.getElementById(id);
let hooks, signature;

function button(label, action, style='quiet') {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = style;
  b.textContent = label;
  b.onclick = action;
  return b;
}

export function lifecycleButtons(container, factory) {
  container.replaceChildren(
    button('Archive', () => confirmChange(factory, 'archive')),
    button('Delete permanently', () => confirmChange(factory, 'delete'), 'danger')
  );
}

function confirmChange({id,name,registry,project_id}, op) {
  const dialog = $('factory-change'), form = $('factory-change-form');
  const submit = $('factory-change-confirm'), cancel = $('factory-change-cancel');
  const input = $('factory-change-name'), error = $('factory-change-error');
  const deleting = op === 'delete', restoring = op === 'restore';
  const label = deleting ? 'Delete permanently' : restoring ? 'Restore' : 'Archive';
  const state = hooks.getContext().state;
  const listed = registry?.active || id.startsWith('portfolio:') || (project_id && state.portfolio);
  const target = registry?.name || state.projects.find(p=>p.id===project_id)?.name || name;
  $('factory-change-title').textContent = label+' – '+name;
  $('factory-change-summary').textContent = (restoring ?
    'The factory appears in the Hub again. An archived project entry is restored in projects.yaml.' :
    (listed ? '“'+target+'” will be removed from projects.yaml. ' : '') +
    (deleting ? 'The factory and its standard runs will be permanently deleted from the Hub.' :
      'The factory disappears from the Hub. You can restore it in the project registry.')) +
    ' The repository, project folder and deployments are kept.';
  $('factory-change-label').hidden = !deleting;
  $('factory-change-prompt').textContent = 'Type “'+name+'” to confirm';
  input.value = '';
  input.required = deleting;
  submit.textContent = label;
  submit.className = deleting ? 'danger' : 'primary';
  submit.disabled = deleting;
  input.oninput = () => { submit.disabled = input.value !== name; };
  error.textContent = '';
  cancel.onclick = () => dialog.close();
  form.onsubmit = async event => {
    event.preventDefault();
    if (submit.disabled || (deleting && input.value !== name)) return;
    submit.disabled = cancel.disabled = input.disabled = true;
    dialog.oncancel = e=>e.preventDefault();
    try {
      await hooks.api('/factory-lifecycle',{id,name,op});
      dialog.close();
      const parent = [$('designer-properties'),$('portfolio-properties')].find(dialog=>dialog.open);
      if (parent) {
        parent.close();
        hooks.openHome();
      }
      await hooks.refresh();
      hooks.toast(restoring ? 'Factory restored.' : deleting ? 'Factory deleted.' : 'Factory archived.');
    } catch (e) { error.textContent = e.message; }
    finally { submit.disabled = cancel.disabled = input.disabled = false; dialog.oncancel = null; }
  };
  dialog.showModal();
  (deleting ? input : cancel).focus();
}

export function updateLifecycle(state) {
  const entries = state.factories.slice();
  for (const hall of state.portfolio?.halls || []) {
    if (!entries.some(f=>f.registry?.name===hall.name || state.projects.find(p=>p.id===f.project_id)?.name===hall.name))
      entries.push({name:hall.name,id:'portfolio:'+hall.name});
  }
  const next = JSON.stringify([entries.map(f=>[f.id,f.name,f.project_id,f.registry]), state.archives]);
  if (signature === next) return;
  signature = next;
  const list = $('factory-management');
  list.replaceChildren();
  for (const f of [...entries,...(state.archives||[])]) {
    const row = document.createElement('div'), label = document.createElement('strong');
    row.append(label);
    if (entries.includes(f)) {
      label.textContent = f.name;
      const controls = document.createElement('div');
      lifecycleButtons(controls,f);
      row.append(controls);
    } else {
      label.textContent = f.name+' · Archive';
      row.append(button('Restore',()=>confirmChange(f,'restore')));
    }
    list.append(row);
  }
}

export function initLifecycle(value) { hooks = value; }

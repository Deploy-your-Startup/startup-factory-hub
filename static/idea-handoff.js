// The imported portfolio contains only the title, file name and a suggested target.
// Sending an idea prepares the normal in-memory order draft. Only its form starts a run.
const $ = id => document.getElementById(id);
let hooks;
export function initIdeaHandoff(value) { hooks = value; }

function node(tag, text) {
  const el = document.createElement(tag);
  el.textContent = text;
  if (tag === 'button') el.type = 'button';
  return el;
}

function active(factory) {
  return !factory.registry?.imported || factory.registry.active;
}

function brief(idea) {
  return idea.title + '\n\nQuelle: ideas/' + idea.file;
}

export function checkIdea(idea) {
  const ideas = hooks.getContext().state.portfolio?.ideas;
  if (!idea.file || !idea.title ||
      !ideas?.some(item => item.file === idea.file && item.title === idea.title && item.target === idea.target)) {
    throw new Error('Die Idee hat sich geändert. Bitte öffne die Ideenwerkstatt erneut.');
  }
  if (brief(idea).length > $('task').maxLength) throw new Error('Die Idee ist zu lang für einen Auftrag.');
}

function checkDestination(factory) {
  const {factories, projects} = hooks.getContext().state;
  const current = factories.find(item => item.id === factory.id);
  if (!current || !active(current) || factory.project_id !== current.project_id || factory.name !== current.name ||
      (factory.project_id && !projects.some(project => project.id === factory.project_id))) {
    throw new Error('Die Factory hat sich geändert. Bitte wähle das Ziel erneut.');
  }
}

export async function prepareIdeaOrder(factory, idea, draft = '') {
  const task = $('task');
  const excerpt = brief(idea);
  const value = draft.includes(excerpt) ? draft : [draft, excerpt].filter(Boolean).join('\n\n');
  if (value.length > task.maxLength) throw new Error('Der Entwurf ist zu lang. Bitte kürze ihn vor der Übergabe.');
  if (!await hooks.openOrder(factory.id) || task.value !== draft) {
    throw new Error('Der Entwurf konnte nicht übernommen werden. Bitte prüfe die Factory.');
  }
  checkIdea(idea);
  checkDestination(factory);
  task.value = value;
  task.dispatchEvent(new Event('input', {bubbles:true}));
  hooks.toast('Idee als Entwurf übernommen. Prüfe den Auftrag vor dem Start.');
}

export function ideaRow(idea) {
  const row = node('li', '');
  const title = node('div', idea.title);
  if (idea.target) title.append(node('small', idea.target === 'new-startup' ? 'Neues Startup' : idea.target));
  const toggle = node('button', 'Idee übernehmen');
  toggle.setAttribute('aria-expanded', 'false');
  row.append(title, toggle);
  toggle.onclick = () => {
    const expanded = toggle.getAttribute('aria-expanded') === 'true';
    toggle.setAttribute('aria-expanded', String(!expanded));
    if (expanded) row.lastElementChild.remove();
    else row.append(destinations(idea));
  };
  return row;
}

function destinations(idea) {
  const panel = node('div', '');
  panel.className = 'idea-destinations';
  const {factories, projects} = hooks.getContext().state;
  const projectNames = new Map(projects.map(p => [p.id, p.name]));
  const connected = factories.filter(f => active(f) && projectNames.has(f.project_id));
  const dialog = $('portfolio-ideas-dialog');
  const error = node('div', '');
  error.setAttribute('role', 'alert');
  const select = node('select', '');
  const label = node('label', 'Ziel-Factory');
  label.append(select);
  select.add(new Option('Factory wählen …', ''));
  const suggested = [];
  for (const factory of connected) {
    const project = projectNames.get(factory.project_id);
    select.add(new Option(factory.name === project ? project : factory.name + ' · ' + project, factory.id));
    if (project === idea.target && idea.target !== 'new-startup') suggested.push(factory.id);
  }
  if (suggested.length === 1) select.value = suggested[0];
  const send = node('button', 'Auftrag vorbereiten');
  send.className = 'primary';
  const create = node('button', 'Neue Factory');
  let draft;
  select.onchange = () => {
    draft = hooks.orderDrafts.get(select.value) || '';
    send.textContent = draft ? 'An Entwurf anhängen' : 'Auftrag vorbereiten';
    send.disabled = !select.value;
    error.textContent = '';
  };
  select.onchange();
  function choose(factory) {
    if (!hooks.canNavigate()) return;
    try {
      checkIdea(idea);
      if (factory) checkDestination(factory);
    } catch (e) {
      error.textContent = e.message;
      return;
    }
    dialog.close();
    if (factory) prepareIdeaOrder(factory, idea, draft).catch(error => hooks.toast(error.message));
    else hooks.openNewFactory({idea});
  }
  send.onclick = () => choose(connected.find(f => f.id === select.value));
  create.onclick = () => choose(null);
  if (connected.length) panel.append(label, send);
  else panel.append(node('small', 'Noch keine Factory mit verbundenem Repository.'));
  panel.append(create, error);
  return panel;
}

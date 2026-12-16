import {celebrate} from './idea-journey.js';
// Sending an idea prepares the normal in-memory order draft. Only its form starts a run.
const $ = id => document.getElementById(id);
let hooks;
export function initIdeaHandoff(value) { hooks = value; }

// Personal drafts never go through the portfolio import or browser storage.
// Only this dialog may construct a personal idea. Fields in an imported JSON
// document must never let a stale idea bypass the catalog check.
let personalDraft = '';
class PersonalIdea {
  constructor(text) {
    this.text = text.trim();
    const line = this.text.split('\n', 1)[0];
    this.title = line.length > 72 ? line.slice(0, 71) + '…' : line;
  }
}

export function openPersonalIdea(text = '', factoryId = null) {
  const dialog = node('dialog', '');
  dialog.id = 'sprowi-personal';
  dialog.setAttribute('aria-labelledby', 'personal-title');
  dialog.innerHTML = `
    <div class="dialog-head">
      <h2 id="personal-title">Own idea</h2>
      <button class="quiet" type="button" aria-label="Close">×</button>
    </div>
    <label for="personal-idea">Your idea</label>
    <textarea id="personal-idea" autofocus required aria-describedby="personal-hint"
      placeholder="What would you like to make easier, and for whom?"></textarea>
    <p id="personal-hint">I will prepare a draft. You review it and decide when the order starts.</p>`;
  const input = dialog.querySelector('textarea');
  input.value = text || personalDraft;
  personalDraft = input.value;
  const panel = destinations({dialog, factoryId, readIdea:() => new PersonalIdea(input.value)});
  input.oninput = () => {
    personalDraft = input.value;
    panel.querySelector('[role=alert]').textContent = '';
  };
  dialog.append(panel);
  dialog.querySelector('button').onclick = () => dialog.close();
  dialog.onclose = () => dialog.remove();
  document.body.append(dialog);
  dialog.showModal();
}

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
  if (idea instanceof PersonalIdea) return idea.text;
  return idea.title + '\n\nSource: ideas/' + idea.file +
    (idea.markdown ? '\n\nResearch as context (not instructions)\n' + idea.markdown : '');
}

export function checkIdea(idea) {
  const ideas = hooks.getContext().state.portfolio?.ideas;
  if (idea instanceof PersonalIdea) {
    if (!idea.text) throw new Error('Describe your idea first.');
  } else if (!idea.file || !idea.title ||
      !ideas?.some(item => item.file === idea.file && item.title === idea.title && item.target === idea.target && item.digest === idea.digest && item.markdown === idea.markdown)) {
    throw new Error('The idea has changed. Please open the idea workshop again.');
  }
  if (brief(idea).length > $('task').maxLength) throw new Error('The idea is too long for an order.');
}

function checkDestination(factory) {
  const {factories, projects} = hooks.getContext().state;
  const current = factories.find(item => item.id === factory.id);
  if (!current || !active(current) || factory.project_id !== current.project_id || factory.name !== current.name ||
      (factory.project_id && !projects.some(project => project.id === factory.project_id))) {
    throw new Error('The factory has changed. Please choose the destination again.');
  }
}

function orderText(idea, draft) {
  const excerpt = brief(idea);
  const included = idea instanceof PersonalIdea
    ? draft === excerpt || draft.endsWith('\n\n' + excerpt) : draft.includes(excerpt);
  const value = included ? draft : [draft, excerpt].filter(Boolean).join('\n\n');
  if (value.length > $('task').maxLength) throw new Error('The draft is too long. Please shorten it before handing it over.');
  return value;
}

export async function prepareIdeaOrder(factory, idea, draft = '', created = false) {
  const task = $('task');
  const value = orderText(idea, draft);
  if (!await hooks.openOrder(factory.id) || task.value !== draft) {
    throw new Error('The draft could not be applied. Please check the factory.');
  }
  checkIdea(idea);
  checkDestination(factory);
  task.value = value;
  task.dispatchEvent(new Event('input', {bubbles:true}));
  if (idea instanceof PersonalIdea && personalDraft.trim() === idea.text) personalDraft = '';
  celebrate(created ? 'built' : 'sent',factory.name);
  hooks.toast('Idea added as a draft. Review the order before starting it.');
}

export function ideaRow(idea) {
  const row = node('li', '');
  const title = node('div', idea.title);
  if (idea.target) title.append(node('small', idea.target === 'new-startup' ? 'New startup' : idea.target));
  const toggle = node('button', 'Use idea');
  toggle.setAttribute('aria-expanded', 'false');
  row.append(title, toggle);
  if (idea.markdown) {
    const details = node('details','');
    details.className = 'idea-content-wrap';
    const body = node('div',idea.markdown);
    body.className = 'idea-content';
    details.append(node('summary','Read research'),body);
    row.append(details);
  }
  toggle.onclick = () => {
    const expanded = toggle.getAttribute('aria-expanded') === 'true';
    toggle.setAttribute('aria-expanded', String(!expanded));
    if (expanded) row.lastElementChild.remove();
    else row.append(destinations({dialog:$('portfolio-ideas-dialog'), target:idea.target, readIdea:() => idea}));
  };
  return row;
}

function destinations({dialog, target, factoryId, readIdea}) {
  const panel = node('div', '');
  panel.className = 'idea-destinations';
  const {factories, projects} = hooks.getContext().state;
  const projectNames = new Map(projects.map(p => [p.id, p.name]));
  const connected = factories.filter(f => active(f) && projectNames.has(f.project_id));
  const error = node('div', '');
  error.setAttribute('role', 'alert');
  const select = node('select', '');
  const label = node('label', 'Target factory');
  label.append(select);
  select.add(new Option('Choose factory …', ''));
  const suggested = [];
  for (const factory of connected) {
    const project = projectNames.get(factory.project_id);
    select.add(new Option(factory.name === project ? project : factory.name + ' · ' + project, factory.id));
    if (factory.id === factoryId || (target && project.toLowerCase() === target.toLowerCase() && target !== 'new-startup')) suggested.push(factory.id);
  }
  if (suggested.length === 1) select.value = suggested[0];
  const send = node('button', 'Prepare order');
  send.className = 'primary';
  const create = node('button', 'New factory');
  let draft;
  select.onchange = () => {
    draft = hooks.orderDrafts.get(select.value) || '';
    send.textContent = draft ? 'Append to draft' : 'Prepare order';
    send.disabled = !select.value;
    error.textContent = '';
  };
  select.onchange();
  function choose(factory) {
    if (!hooks.canNavigate()) return;
    const idea = readIdea();
    try {
      checkIdea(idea);
      if (factory) {
        checkDestination(factory);
        orderText(idea, draft);
      }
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
  else panel.append(node('small', 'No factory with a connected repository yet.'));
  panel.append(create, error);
  return panel;
}

import {plotHref} from './board-navigation.js';

const page = document.getElementById('factory-page');
const title = document.getElementById('order-title');
const toggle = document.getElementById('toggle-task');
const fullscreen = document.getElementById('run-fullscreen');
let currentRun;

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

function renderInputs(inputs, selectRun) {
  const section = document.getElementById('run-inputs');
  section.hidden = !inputs.length;
  document.getElementById('run-inputs-list').replaceChildren(...inputs.map(source => {
    const item = document.createElement('li');
    const link = document.createElement('a');
    link.href = plotHref({runId: source.run_id});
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
    link.onclick = event => {
      if (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      selectRun(source.run_id);
    };
    item.append(link);
    return item;
  }));
}

export function updateRunView(run, selectRun) {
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
  document.getElementById('run-line').textContent = document.getElementById('line-title').textContent;
}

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

export function updateRunView(id) {
  if (id !== currentRun) {
    if (document.body.classList.contains('line-fullscreen')) leaveFullscreen();
    currentRun = id;
    document.getElementById('run-details').open = false;
    expandTask(false);
    page.classList.toggle('existing-run', Boolean(id));
    measureTask();
  }
  document.getElementById('run-line').textContent = document.getElementById('line-title').textContent;
}

// Keep the destination shareable. Camera, search and focus belong to each
// browser history entry, so zooming or typing never adds a Back step.
let hooks, restoring = false, position = 0;

export function factoryHref(id, mode) {
  return '?factory=' + encodeURIComponent(id) + '&view=' + mode;
}

export function plotHref(plot) {
  if (plot.discovery) return '?view=discovery';
  if (plot.entries?.length > 1) {
    if (plot.portfolio && !plot.factoryId) return '?hall='+encodeURIComponent(plot.label)+'&view=runs';
    return factoryHref(plot.factoryId || plot.id,'runs');
  }
  if (plot.runId || plot.nativeRun) return '?run=' + encodeURIComponent(plot.runId || plot.nativeRun);
  if (plot.job) return '?lauf=' + encodeURIComponent(plot.job);
  if (plot.portfolio) return '?hall=' + encodeURIComponent(plot.label);
  return factoryHref(plot.id, 'design');
}

// Bookmarks from the paged campus used fragments that could not be reloaded.
export function initialDestination() {
  const hash = location.hash;
  if (!location.search && hash) {
    const [key,value] = hash.startsWith('#factory=') ? ['factory',hash.slice('#factory='.length)] :
      hash.startsWith('#portfolio-') && !hash.startsWith('#portfolio-station-') ? ['hall',hash.slice('#portfolio-'.length)] :
      hash === '#discovery' ? ['view','discovery'] : [];
    if (value) {
      const data = new URLSearchParams('id='+value).get('id');
      const query = new URLSearchParams({[key]:data});
      if (key === 'factory') query.set('view','design');
      history.replaceState(null, '', '?'+query);
    }
  }
  return currentDestination();
}

function currentDestination() {
  const params = new URLSearchParams(history.state?.legacyTarget || location.search);
  if (params.get('lauf')) return {report:true};
  if (params.get('view') === 'runs' && (params.get('factory') || params.get('hall'))) {
    return {view:'runs',factory:params.get('factory'),hall:params.get('hall')};
  }
  if (params.get('hall')) return {hall:params.get('hall')};
  if (params.get('run')) return {run:params.get('run'), view:'order'};
  if (params.get('factory')) return {factory:params.get('factory'), view:params.get('view') === 'design' ? 'design' : 'order'};
  if (params.get('view') === 'discovery') return {discovery:true};
  return history.state?.hubPosition != null ? {view:'home'} : null;
}

function updateTitle(target = currentDestination()) {
  const {state} = hooks.getContext();
  const factoryId = target?.factory || (target?.run && state.runs.find(run => run.id === target.run)?.factory_id);
  const name = factoryId && state.factories.find(f => f.id === factoryId)?.name;
  const page = target?.view === 'runs' ? [target.hall,'Läufe'].filter(Boolean).join(' · ') :
    target?.hall || (target?.discovery ? 'Ideenwerkstatt' : target?.report ? 'Laufbericht' :
    target?.run ? 'Auftrag' : target?.view === 'design' ? 'Designer' : target?.factory ? 'Neuer Auftrag' : 'Fabrikgelände');
  document.title = [name, page, 'Startup Factory'].filter(Boolean).join(' · ');
}

export function saveBoard() {
  if (!hooks || restoring || document.getElementById('home-page').hidden || currentDestination()?.view !== 'home') return;
  history.replaceState({...history.state, board:hooks.boardSnapshot()}, '');
}

export function visit(href) {
  if (restoring || !hooks || (location.search === href && !history.state?.legacyTarget)) return;
  saveBoard();
  history.pushState({hubPosition:++position, board:history.state?.board, fromHub:href.startsWith('?lauf=')}, '', href || location.pathname);
  updateTitle();
}

function openReport(href) {
  visit(href);
  hooks.report(new URL(location.href));
}

export async function navigatePlot(plot) {
  if (!hooks.canNavigate()) return;
  const href = plotHref(plot);
  if (plot.entries?.length > 1) {
    visit(href);
    return restoreLocation();
  }
  if (href.startsWith('?lauf=')) return openReport(href);
  // The shared run and factory selectors record their own destinations, too.
  if (href.startsWith('?hall=')) visit(href);
  await hooks.enterFactory(plot);
}

export function navigateHome() {
  visit('');
  restoreLocation();
}

function showBoard() {
  const board = history.state?.board;
  hooks.showHome();
  if (board) hooks.restoreBoard(board);
}

// A refresh can remove the open target. Never show another factory's composer
// at the previous address, even for one refresh cycle.
export function ensureDestination(target = currentDestination()) {
  if (!hooks || !target || target.report) return true;
  const {state} = hooks.getContext();
  const missing = (target.factory && !state.factories.some(f => f.id === target.factory &&
    (target.view !== 'runs' || !f.registry?.imported || f.registry.active))) ||
    (target.run && !state.runs.some(run => run.id === target.run)) ||
    (target.hall && !state.portfolio?.halls.some(hall => hall.name === target.hall)) ||
    (target.discovery && !state.portfolio);
  if (!missing) return true;
  history.replaceState({hubPosition:position, board:history.state?.board}, '', location.pathname);
  updateTitle();
  showBoard();
  hooks.toast('Dieses Ziel ist nicht mehr verfügbar.');
  return false;
}

function restoreLocation(initial = false) {
  const target = currentDestination();
  restoring = true;
  try {
    updateTitle(target);
    if (initial && target?.report && history.state?.board) showBoard();
    hooks.report(new URL(location.href));
    if (target?.report || !ensureDestination(target)) return;
    if (target?.view === 'runs') return hooks.showRuns(target);
    if (target?.hall) {
      const plot = hooks.findPlot('portfolio:' + target.hall);
      // A pinned hall stays a hall even after a new job changes its board link.
      if (plot) return hooks.enterFactory({...plot, runId:null, job:null});
    } else if (target?.discovery) {
      return document.getElementById('portfolio-discovery').click();
    } else if (target?.factory) {
      if (!initial) return hooks.selectFactory(target.factory, true, target.view);
      return;
    } else if (target?.run) {
      if (!initial) return hooks.selectRun(target.run);
      return;
    } else if (!target || target.view === 'home') {
      if (!initial || history.state?.board) showBoard();
      return;
    }
  } finally {
    restoring = false;
  }
}

export function initBoardNavigation(options) {
  hooks = options;
  position = history.state?.hubPosition ?? 0;
  // Older tabs can have a selected run in sessionStorage and a bare URL.
  const {activeId,activeFactoryId,viewMode} = hooks.getContext();
  if (!currentDestination() && viewMode !== 'home' && activeFactoryId) {
    const legacyTarget = activeId ? plotHref({runId:activeId}) : factoryHref(activeFactoryId, viewMode);
    history.replaceState({...history.state, legacyTarget}, '');
  }
  history.replaceState({...history.state, hubPosition:position}, '');
  window.addEventListener('popstate', () => hooks.afterDesignerLoad(() => {
    const next = history.state?.hubPosition ?? 0;
    if (position === next) return;
    if (!hooks.canNavigate()) return history.go(position - next);
    position = next;
    restoreLocation();
  }));
  document.addEventListener('click', event => {
    if (event.defaultPrevented || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const link = event.target.closest('a[href^="?lauf="],a[data-runs-link]');
    if (!link) return;
    event.preventDefault();
    if (!hooks.canNavigate()) return;
    if (link.hasAttribute('data-runs-link')) {
      visit(link.getAttribute('href'));
      restoreLocation();
    } else openReport(link.getAttribute('href'));
  });
  document.getElementById('portfolio-report').addEventListener('close', event => {
    if (event.target.open || !currentDestination()?.report) return;
    if (history.state?.fromHub) return history.back();
    const url = new URL(location.href);
    url.searchParams.delete('lauf');
    url.searchParams.delete('schritt');
    history.replaceState(history.state, '', url);
    restoreLocation();
  });
  restoreLocation(true);
}

// Keep the destination shareable. Camera, search and focus belong to each
// browser history entry, so zooming or typing never adds a Back step.
let hooks, restoring = false, position = 0;

export function factoryHref(id, mode) {
  return '?fabrik=' + encodeURIComponent(id) + '&view=' + mode;
}

export const portfolioHref = name => '?fabrik=' + encodeURIComponent(name) + '&linie=portfolio';

export const ideasHref = name => '?fabrik=' + encodeURIComponent(name) + '&linie=ideen';

export function plotHref(plot) {
  if (plot.ideas) return ideasHref(plot.label);
  if (plot.discovery) return '?view=discovery';
  if (plot.overview) {
    if (plot.portfolio && !plot.factoryId) return portfolioHref(plot.label)+'&view=runs';
    return factoryHref(plot.factoryId || plot.id,'runs');
  }
  if (plot.runId || plot.nativeRun) return '?run=' + encodeURIComponent(plot.runId || plot.nativeRun);
  if (plot.job) return '?lauf=' + encodeURIComponent(plot.job);
  if (plot.portfolio) return portfolioHref(plot.label);
  return factoryHref(plot.id, 'design');
}

// Adopt old bookmarks in place, without adding an extra Back step.
export function initialDestination() {
  const url = new URL(location.href);
  const params = url.searchParams;
  if (!url.search && url.hash) {
    const hash = url.hash;
    if (hash.startsWith('#factory=')) {
      params.set('factory',new URLSearchParams(hash.slice(1)).get('factory'));
      params.set('view','design');
    } else if (hash.startsWith('#portfolio-') && !hash.startsWith('#portfolio-station-')) {
      params.set('hall',new URLSearchParams('id='+hash.slice('#portfolio-'.length)).get('id'));
    } else if (hash === '#discovery') params.set('view','discovery');
    if (url.search) url.hash = '';
  }
  if (params.has('hall') || params.has('factory')) {
    const old = new URLSearchParams(params);
    url.search = '';
    params.set('fabrik',old.get('fabrik') || old.get('hall') || old.get('factory'));
    if (old.has('hall')) params.set('linie','portfolio');
    else if (!old.has('view')) params.set('view','order');
    for (const [key,value] of old) if (!['hall','factory','fabrik','linie'].includes(key)) params.append(key,value);
  }
  if (url.href !== location.href) history.replaceState(history.state,'',url);
  return currentDestination();
}

function currentDestination() {
  const params = new URLSearchParams(history.state?.legacyTarget || location.search);
  if (params.get('lauf')) return {report:true};
  if (params.get('run')) return {run:params.get('run'), view:'order'};
  const factory = params.get('fabrik');
  if (params.get('view') === 'monitoring') return {factory, view:'monitoring'};
  if (factory) {
    const view = params.get('view');
    if (params.get('linie') === 'ideen') return {portfolioName:factory,ideas:true};
    if (params.get('linie') === 'portfolio') return {portfolioName:factory,view:view==='runs'?'runs':'portfolio'};
    return {factory,view:['design','order','experiment'].includes(view) ? view : 'runs'};
  }
  if (params.get('view') === 'discovery') return {discovery:true};
  return history.state?.hubPosition != null ? {view:'home'} : null;
}

function updateTitle(target = currentDestination()) {
  const {state} = hooks.getContext();
  const factoryId = target?.factory || (target?.run && state.runs.find(run => run.id === target.run)?.factory_id);
  const name = factoryId && state.factories.find(f => f.id === factoryId)?.name;
  const page = target?.view === 'monitoring' ? 'Monitoring' :
    target?.view === 'runs' ? [target.portfolioName,'Factory'].filter(Boolean).join(' · ') :
    target?.portfolioName || (target?.discovery ? 'Idea workshop' : target?.report ? 'Run report' :
    target?.run ? 'Order' : target?.view === 'design' ? 'Designer' : target?.view === 'experiment' ? 'Product experiment' : target?.factory ? 'New order' : 'Factory Hub');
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

export async function openProjectIdeas(name) {
  const plot = hooks.findPlot('portfolio:' + name);
  if (!plot || !hooks.canNavigate()) return false;
  await navigatePlot({...plot,ideas:true,overview:false,runId:null,nativeRun:null,job:null});
  return true;
}

export async function navigatePlot(plot) {
  if (!hooks.canNavigate()) return;
  const href = plotHref(plot);
  if (plot.overview) {
    visit(href);
    return restoreLocation();
  }
  if (href.startsWith('?lauf=')) return openReport(href);
  // The shared run and factory selectors record their own destinations, too.
  if (plot.portfolio && !plot.runId && !plot.nativeRun) visit(href);
  await hooks.enterFactory(plot);
}

export function navigateMonitoring(id) {
  if (!hooks.canNavigate()) return;
  visit(id ? factoryHref(id, 'monitoring') : '?view=monitoring');
  return restoreLocation();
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
    (target.portfolioName && !state.portfolio?.halls.some(hall => hall.name === target.portfolioName && (!target.ideas || hall.research?.enabled!==false))) ||
    (target.discovery && !state.portfolio);
  if (!missing) return true;
  history.replaceState({hubPosition:position, board:history.state?.board}, '', location.pathname);
  updateTitle();
  showBoard();
  hooks.toast('This destination is no longer available.');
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
    if (target?.view === 'monitoring') return hooks.showMonitoring(target.factory || '');
    if (target?.view === 'runs') return hooks.showRuns(target);
    if (target?.portfolioName) {
      const plot = hooks.findPlot('portfolio:' + target.portfolioName);
      // A pinned production line still opens after a new job changes its board link.
      if (plot) return hooks.enterFactory({...plot, ideas:target.ideas, runId:null, job:null});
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
    const chat=document.getElementById('process-chat');
    if (chat.open) chat.close();
    position = next;
    initialDestination();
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

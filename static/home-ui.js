import {isOpen} from './run-actions.js';
import {nativeEntries, portfolioEntries, prepareEntries, renderRunOverview} from './factory-runs.js';
import {createBoard} from './factory-board.js';
import {factoryHref, plotHref, portfolioHref, navigatePlot, saveBoard} from './board-navigation.js';
import {openPortfolioHall, portfolioPlots, visiblePortfolioHall} from './portfolio-ui.js';

const $=id=>document.getElementById(id);
let hooks, board, signature='', opening=0;
const activeDestinations = new Map();
export const activeDestination = factoryId => activeDestinations.get(factoryId);
export const findPlot = id => board.find(id);
export const boardSnapshot = () => board.snapshot();
export const restoreBoard = snapshot => board.restore(snapshot);

const factories = new Map();
let selectedOverview;
export function showRuns(target) {
 selectedOverview = target.factory || 'portfolio:'+target.portfolioName;
 const plot = factories.get(selectedOverview);
 if (!plot) {
  hooks.toast('This factory is no longer available.');
  queueMicrotask(hooks.openHome);
  return;
 }
 hooks.openOverview(plot.portfolio ? plot.factoryId : plot.id);
 renderRunOverview(plot,hooks,true);
}

function workshop(factory,runs){
 const entries = nativeEntries(factory,runs);
 const latest = entries.filter(entry => !entry.previous);
 const run = latest.find(r => r.status === 'waiting') || latest.find(r => ['running','queued'].includes(r.status)) || latest[0];
 const status = run?.status === 'queued' ? 'pending' : run?.status || 'pending';
 const statusLabel = run?.statusLabel || (factory.project_id?'Ready':'Connect repository');
 const snapshot=run && runs.find(item=>item.id===run.runId)?.configuration?.flow;
 const stages=Object.entries(snapshot?.stations||factory.effective?.stations||factory.configuration?.stations||{}).sort(([,a],[,b])=>a.number-b.number);
 const stations=stages.map(([id])=>id===run?.stageId?status:'pending');
 const labels=stages.map(([id,stage])=>stage.label||id);
 return {label:factory.name,status,statusLabel,stations,labels,id:factory.id,runId:run?.runId,
  active:!!run && ['queued','running','waiting'].includes(run.status),entries,integrationLine:factory.integration_line,experimentLine:hooks.getContext().state.experiment_line};
}

// The line URL identifies the hall. Resolve its current run from the latest
// state, both when opening the line and when another tab starts a new attempt.
function updatePortfolioShortcut(){
 const hall = visiblePortfolioHall();
 if (!hall) return;
 const run = factories.get('portfolio:'+hall)?.nativeRun;
 const shortcut = $('portfolio-native-run');
 shortcut.hidden = !run;
 shortcut.onclick = run ? () => hooks.openRun(run) : null;
}

export function updateHomeUi(){
 const {state,activeFactoryId}=hooks.getContext();if(!state)return;
 const visibleFactories = state.factories.filter(f => !f.registry?.imported || f.registry.active);
 const imported = portfolioPlots(state.portfolio, hooks.openPortfolioView, hooks.startLineOrder), linked = new Set();
 const halls = new Map(state.portfolio?.halls.map(hall=>[hall.name,hall]));
 for (const plot of imported) {
  const hall = halls.get(plot.label);
  plot.portfolioLine = hall.line;
  plot.entries = portfolioEntries(hall);
  const matches = visibleFactories.filter(factory => {
   const project = state.projects.find(item => item.id === factory.project_id);
   return project?.name.toLowerCase() === plot.label.toLowerCase();
  });
  if (matches.length === 1) {
   plot.factoryId = matches[0].id;
   const native = workshop(matches[0], state.runs.filter(run => run.factory_id === plot.factoryId));
   plot.entries.push(...native.entries);
   plot.experimentLine = native.experimentLine;
   plot.integrationLine = native.integrationLine;
   if (native.runId && (plot.status === 'pending' || (native.active && plot.status !== 'running' && (native.status !== 'pending' || plot.status !== 'waiting')))) {
    plot.nativeRun = native.runId;
    plot.runId = native.runId;
    plot.active = native.active;
    plot.status = native.status;
    plot.statusLabel = native.statusLabel;
    plot.stations = native.stations;
    plot.labels = native.labels;
   }
   linked.add(plot.factoryId);
  } else if (!plot.job && plot.status === 'pending') {
   plot.statusLabel = matches.length > 1 ? 'Several factories' : 'Connect repository';
  }
 }
 const works = [...imported, ...visibleFactories.filter(f => !linked.has(f.id))
  .map(f => workshop(f, state.runs.filter(r => r.factory_id === f.id)))];
 activeDestinations.clear();
 factories.clear();
 for (const plot of works) {
  prepareEntries(plot);
  factories.set(plot.id,plot);
  if (plot.factoryId) factories.set(plot.factoryId,plot);
  if (plot.overview) {
   activeDestinations.set(plot.factoryId||plot.id,{href:plotHref(plot),overview:true,empty:!plot.entries.length});
   continue;
  }
  if (plot.factoryId && plot.job && !plot.nativeRun) activeDestinations.set(plot.factoryId, {href:plotHref(plot)});
  else if (plot.runId && plot.active) activeDestinations.set(plot.factoryId||plot.id, {run:plot.runId});
 }

 const selected = factories.get(activeFactoryId);
 const shortcut=$('designer-runs');
 const open=selected?.entries.filter(isOpen) || [];
 shortcut.hidden=!open.length;
 shortcut.textContent=open.length===1?'Open run →':'View open runs ('+open.length+')';
 shortcut.onclick=()=>navigatePlot(open.length===1?open[0]:{...selected,overview:true});
 for (const id of ['order-factory-link','designer-factory-link']) {
  const link=$(id);
  link.hidden=!selected;
  if (selected) {
   link.href=factoryHref(activeFactoryId,'runs');
   link.textContent='Go to factory · '+selected.label;
  }
 }
 // A linked standard line can change without changing its portfolio plot.
 if (selectedOverview) renderRunOverview(factories.get(selectedOverview),hooks);
 updatePortfolioShortcut();
 board.setIdeas(Boolean(state.portfolio?.ideas?.length));
 const next = JSON.stringify([works,state.portfolio?.ideas?.length]);
 if (next === signature) return;
 signature = next;
 $('home-count').textContent = works.length + (works.length === 1 ? ' factory' : ' factories');
 $('home-empty').hidden = works.length > 0;
 board.setPlots(works);
}

export async function enterFactory(plot){
 if (!hooks.canNavigate()) return;
 const request=++opening;
 $('home-page').setAttribute('aria-busy','true');
 try {
  if (plot.runId) await hooks.openRun(plot.runId);
  else if (plot.portfolio) {
   hooks.openPortfolioView();
   const parent = $('portfolio-factory-link');
   parent.href = plot.factoryId ? factoryHref(plot.factoryId,'runs') : portfolioHref(plot.label)+'&view=runs';
   parent.textContent = 'Go to factory · '+plot.label;
   openPortfolioHall(plot.label, hooks.startPortfolioOrder,
     plot.factoryId ? () => hooks.openOrder(plot.factoryId) : null,
     plot.factoryId ? () => hooks.openDesigner(plot.factoryId) : null, plot.ideas);
   updatePortfolioShortcut();
  } else await hooks.openDesigner(plot.id);
  const title=$(plot.runId?'order-title':plot.portfolio?'portfolio-line-title':'designer-title');
  if (!$('process-chat').open && request===opening && !title.closest('[hidden]')) title.focus({preventScroll:true});
 } catch (error) {
  hooks.toast(error.message||'The factory could not be opened.');
 } finally {
  if (request===opening) $('home-page').removeAttribute('aria-busy');
 }
}

export function initHomeUi(value){
 hooks=value;
 board=createBoard({plotHref, navigatePlot, saveBoard, toast:hooks.toast});
 $('portfolio-back').onclick=hooks.openHome;
 $('home-new-factory').onclick=()=>{if(hooks.getContext().state)hooks.newFactory();};
}

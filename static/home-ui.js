import {createBoard} from './factory-board.js';
import {plotHref, navigatePlot, saveBoard} from './board-navigation.js';
import {openPortfolioHall, portfolioPlots} from './portfolio-ui.js';

const $=id=>document.getElementById(id);
let hooks, board, signature='', opening=0;
const activeDestinations = new Map();
export const activeDestination = factoryId => activeDestinations.get(factoryId);
export const findPlot = id => board.find(id);
export const boardSnapshot = () => board.snapshot();
export const restoreBoard = snapshot => board.restore(snapshot);

const states={running:['running','Arbeitet'],queued:['pending','In Warteschlange'],needs_input:['waiting','Antwort nötig'],awaiting_approval:['waiting','Freigabe nötig'],completed:['passed','Ergebnis bereit'],stopped:['interrupted','Gestoppt']};

function workshop(factory,runs){
 const orders=new Map();
 for(const run of [...runs].sort((a,b)=>a.created-b.created))orders.set(run.order_id||run.id,run);
 const latest=[...orders.values()].sort((a,b)=>b.created-a.created);
 // Show a waiting decision before running work; old attempts never mask their successors.
 const run=latest.find(r=>['needs_input','awaiting_approval'].includes(r.state))||latest.find(r=>['running','queued'].includes(r.state))||latest[0];
 const [status,statusLabel]=states[run?.state]||['pending',factory.project_id?'Bereit':'Repository verbinden'];
 const stages=Object.entries(run?.configuration?.flow?.stations||factory.effective?.stations||factory.configuration?.stations||{}).sort(([,a],[,b])=>a.number-b.number);
 const stations=stages.map(([id])=>id===run?.stage?status:'pending');
 const labels=stages.map(([id,stage])=>stage.label||id);
 return {label:factory.name,status,statusLabel,stations,labels,id:factory.id,runId:run?.id||null,active:!!run && ['queued','running','needs_input','awaiting_approval'].includes(run.state),orders:orders.size};
}

export function updateHomeUi(){
 const {state}=hooks.getContext();if(!state)return;
 const visibleFactories = state.factories.filter(f => !f.registry?.imported || f.registry.active);
 const imported = portfolioPlots(state.portfolio, hooks.openPortfolioView), linked = new Set();
 for (const plot of imported) {
  const matches = visibleFactories.filter(factory => {
   const project = state.projects.find(item => item.id === factory.project_id);
   return project?.name.toLowerCase() === plot.label.toLowerCase();
  });
  if (matches.length === 1) {
   plot.factoryId = matches[0].id;
   const native = workshop(matches[0], state.runs.filter(run => run.factory_id === plot.factoryId));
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
   plot.statusLabel = matches.length > 1 ? 'Mehrere Factories' : 'Repository verbinden';
  }
 }
 const works = [...imported, ...visibleFactories.filter(f => !linked.has(f.id))
  .map(f => workshop(f, state.runs.filter(r => r.factory_id === f.id)))];
 activeDestinations.clear();
 for (const plot of works) {
  if (plot.factoryId && plot.job && !plot.nativeRun) activeDestinations.set(plot.factoryId, {href:plotHref(plot)});
  else if (plot.runId && plot.active) activeDestinations.set(plot.factoryId||plot.id, {run:plot.runId});
 }

 board.setIdeas(Boolean(state.portfolio?.ideas?.length));
 const next = JSON.stringify(works);
 if (next === signature) return;
 signature = next;
 $('home-count').textContent = works.length + (works.length === 1 ? ' Factory' : ' Factories');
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
   openPortfolioHall(plot.label, hooks.startPortfolioOrder,
     plot.factoryId ? () => hooks.openOrder(plot.factoryId) : null,
     plot.factoryId ? () => hooks.openDesigner(plot.factoryId) : null);
   const native = $('portfolio-native-run');
   native.hidden = !plot.nativeRun;
   native.onclick = () => hooks.openRun(plot.nativeRun);
  } else await hooks.openDesigner(plot.id);
  const title=$(plot.runId?'order-title':plot.portfolio?'portfolio-line-title':'designer-title');
  if (request===opening && !title.closest('[hidden]')) title.focus({preventScroll:true});
 } catch (error) {
  hooks.toast(error.message||'Die Factory konnte nicht geöffnet werden.');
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

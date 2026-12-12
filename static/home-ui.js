import {renderFactoryFloor} from './vendor/dys/hall.mjs';
import {createFloorGuide} from './sprowi-guide.js';

import {openPortfolioHall, portfolioPlots} from './portfolio-ui.js';

const $=id=>document.getElementById(id);
const escape=value=>String(value??'').replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
let hooks,guide,signature='',opening=false;
let overflow=false, sector=0;
const sectorSize = 6;
let hallOrder = [];
const activeDestinations = new Map();
export const activeDestination = factoryId => activeDestinations.get(factoryId);
function priority(plot) {
 return ({running:0,waiting:1,interrupted:2})[plot.status] ?? 3;
}
const states={running:['running','Arbeitet'],queued:['pending','In Warteschlange'],needs_input:['waiting','Antwort nötig'],awaiting_approval:['waiting','Freigabe nötig'],completed:['passed','Ergebnis bereit'],stopped:['interrupted','Gestoppt']};

function workshop(factory,runs){
 const orders=new Map();
 for(const run of [...runs].sort((a,b)=>a.created-b.created))orders.set(run.order_id||run.id,run);
 const latest=[...orders.values()].sort((a,b)=>b.created-a.created);
 // Show a waiting decision before running work; old attempts never mask their successors.
 const run=latest.find(r=>['needs_input','awaiting_approval'].includes(r.state))||latest.find(r=>['running','queued'].includes(r.state))||latest[0];
 const [status,statusLabel]=states[run?.state]||['pending',factory.project_id?'Bereit':'Repository verbinden'];
 const stations=Object.keys(factory.configuration?.stations||{}).map(id=>id===run?.stage?status:'pending');
 return {label:factory.name,status,statusLabel,stations,href:'#factory='+encodeURIComponent(factory.id),id:factory.id,runId:run?.id||null,active:!!run && ['queued','running','needs_input','awaiting_approval'].includes(run.state),orders:orders.size};
}

export function updateHomeUi(){
 const {state}=hooks.getContext();if(!state||opening)return;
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
   }
   linked.add(plot.factoryId);
  } else if (!plot.job && plot.status === 'pending') {
   plot.statusLabel = matches.length > 1 ? 'Mehrere Factories' : 'Repository verbinden';
  }
 }
 for(const plot of imported){
  if(plot.job && !plot.nativeRun) plot.href='?lauf='+encodeURIComponent(plot.job);
 }
 const works = [...imported, ...visibleFactories.filter(f => !linked.has(f.id))
  .map(f => workshop(f, state.runs.filter(r => r.factory_id === f.id)))];
 activeDestinations.clear();
 for (const plot of works) {
  if (plot.portfolio && plot.href.startsWith('?lauf=')) activeDestinations.set(plot.factoryId, {href:plot.href});
  else if (plot.runId && plot.active) activeDestinations.set(plot.factoryId||plot.id, {run:plot.runId});
 }
 // Put work needing attention at the entrance on arrival. Polling keeps each hall in place.
 if (!hallOrder.length) hallOrder = [...works].sort((a,b)=>priority(a)-priority(b)).map(plot=>plot.id);
 const placement = id => hallOrder.includes(id) ? hallOrder.indexOf(id) : hallOrder.length;
 works.sort((a,b)=>placement(a.id)-placement(b.id));
 const discovery = state.portfolio ? [{id:'discovery', discovery:true, label:'Ideenwerkstatt',
  ideaCount:state.portfolio.ideas.length, status:'pending', statusLabel:state.portfolio.ideas.length+' Ideen', stations:Object.keys(state.portfolio.discovery.stations).map(()=>'pending'), href:'#discovery'}] : [];
 const allPlots = [...discovery, ...works, {label:'Neue Factory',status:'setup',statusLabel:'Freier Platz',stations:[],href:'#new-factory'}];
 const sectors = Math.ceil(allPlots.length / sectorSize);
 sector = Math.min(sector, sectors - 1);
 const next=JSON.stringify([sector,allPlots]);if(next===signature)return;signature=next;
 $('home-count').textContent=visibleFactories.length+' '+(visibleFactories.length===1?'Factory':'Factories');
 $('home-empty').hidden=works.length>0;
 $('home-sectors').hidden=sectors === 1;
 $('home-sector').textContent='Gelände '+(sector+1)+' / '+sectors;
 $('home-prev').disabled=sector===0;
 $('home-next').disabled=sector+1===sectors;
 const plots=allPlots.slice(sector*sectorSize,(sector+1)*sectorSize);
 const host=$('home-campus'),focused=host.contains(document.activeElement)?document.activeElement?.getAttribute('href'):null;
 host.innerHTML=renderFactoryFloor(plots,{html:escape,title:'Dein Fabrikgelände'});
 const svg=host.querySelector('svg');svg.setAttribute('aria-label','Deine Factories · Fabrik auswählen');
 svg.style.minWidth=Math.max(660,Math.ceil(plots.length/2)*220)+'px';
 for(const [index,link] of [...host.querySelectorAll('.campus-plot')].entries()){
  const plot=plots[index];link.setAttribute('tabindex','0');link.dataset.empty=String(!plot.id);
  if(plot.discovery){link.setAttribute('aria-label','Ideenwerkstatt · '+plot.statusLabel);}
  else if(plot.portfolio){link.dataset.project=plot.label;link.setAttribute('aria-label',plot.label+' · '+plot.statusLabel);}
  else if(plot.id){link.dataset.factoryId=plot.id;link.setAttribute('aria-label',plot.label+' · '+plot.statusLabel+(plot.runId?' · Aktuellen Lauf öffnen':' · Factory konfigurieren'));link.querySelector('title').textContent=plot.label+' · '+plot.orders+' Aufträge · '+plot.statusLabel;}
  else{link.setAttribute('role','button');link.setAttribute('aria-label','Neue Factory anlegen');}
  link.addEventListener('click',event=>{if(plot.href.startsWith('?lauf='))return;event.preventDefault();if(!opening){if(plot.discovery) $('portfolio-discovery').click(); else if(plot.id) enterFactory(plot,link); else hooks.newFactory();}});
  link.addEventListener('keydown',event=>{if(event.key===' '){event.preventDefault();link.dispatchEvent(new MouseEvent('click',{bubbles:true}));}});
 }
 const activity = $('home-activity');
 activity.replaceChildren();
 for (const [index, plot] of allPlots.entries()) {
  if (!['running','waiting','interrupted'].includes(plot.status)) continue;
  const report = plot.job && !plot.nativeRun;
  const button = document.createElement(report ? 'a' : 'button');
  button.className = 'quiet'; button.dataset.state = plot.status;
  button.textContent = plot.label + ' · ' + (plot.status === 'running' && plot.statusLabel !== 'Arbeitet' ? 'Arbeitet · ' : '') + plot.statusLabel;
  if (report) {
    button.href = '?lauf=' + encodeURIComponent(plot.job);
    if (plot.title) button.append(document.createTextNode(' · ' + plot.title));
  } else button.onclick = () => {
    if (plot.nativeRun) return hooks.openRun(plot.nativeRun);
    sector = Math.floor(index / sectorSize);
    updateHomeUi();
    enterFactory(plot, host.querySelectorAll('.campus-plot')[index % sectorSize]);
  };
  activity.append(button);
 }
 guide.update(allPlots, sector, sectorSize);
 if(focused)[...host.querySelectorAll('a')].find(a=>a.getAttribute('href')===focused)?.focus({preventScroll:true});
}

async function enterFactory(plot,link){
 if(opening||!hooks.canNavigate())return;
 opening=true;$('home-page').setAttribute('aria-busy','true');
 const regions=[document.querySelector('main'),document.querySelector('header')];
 const inertBefore=regions.map(element=>element.inert);regions.forEach(element=>element.inert=true);
 const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
 let layer;
 try{
  if(!reduced){
   const svg=$('home-campus').querySelector('svg'),bounds=svg.getBoundingClientRect(),tile=link.querySelector('.plate').getBoundingClientRect();
   layer=document.createElement('div');layer.className='home-zoom-layer';layer.setAttribute('aria-hidden','true');layer.inert=true;
   const clone=svg.cloneNode(true);clone.style.cssText=`position:absolute;left:${bounds.left}px;top:${bounds.top}px;width:${bounds.width}px;height:${bounds.height}px;max-width:none;min-width:0;margin:0;`;
   const cx=tile.left+tile.width/2,cy=tile.top+tile.height/2;
   clone.style.transformOrigin=`${cx-bounds.left}px ${cy-bounds.top}px`;
   layer.append(clone);document.body.append(layer);
   const scale=Math.min(5,innerWidth*.7/tile.width);
   await clone.animate([{transform:'none'},{transform:`translate(${innerWidth/2-cx}px,${innerHeight*.47-cy}px) scale(${scale})`}],{duration:560,easing:'cubic-bezier(.4,0,.15,1)',fill:'forwards'}).finished;
  }
  if(plot.runId)await hooks.openRun(plot.runId);
  else if(plot.portfolio){
   hooks.openPortfolioView();
   openPortfolioHall(plot.label, hooks.startPortfolioOrder,
     plot.factoryId ? () => hooks.openOrder(plot.factoryId) : null,
     plot.factoryId ? () => hooks.openDesigner(plot.factoryId) : null);
   const native = $('portfolio-native-run');
   native.hidden = !plot.nativeRun;
   native.onclick = () => hooks.openRun(plot.nativeRun);
  }else await hooks.openDesigner(plot.id);
  if(!reduced){
   const hall=$(plot.runId?'factory-hall':plot.portfolio?'portfolio-hall':'designer-hall');
   hall.animate([{opacity:.25,transform:'scale(.88)'},{opacity:1,transform:'scale(1)'}],{duration:420,easing:'cubic-bezier(.22,.74,.24,1)'});
   await layer.animate([{opacity:1},{opacity:0}],{duration:300,fill:'forwards'}).finished;
  }
 }catch(error){hooks.toast(error.message||'Die Factory konnte nicht geöffnet werden.');}
 finally{
  layer?.remove();regions.forEach((element,index)=>element.inert=inertBefore[index]);
  opening=false;$('home-page').removeAttribute('aria-busy');updateHomeUi();
  $(plot.runId?'order-title':plot.portfolio?'portfolio-line-title':'designer-title').focus({preventScroll:true});
 }
}

export function initHomeUi(value){
 hooks=value;
 guide=createFloorGuide($('home-campus'), next=>{
  if(sector!==next){sector=next;updateHomeUi();}
 });
 $('home-prev').onclick=()=>{sector--;updateHomeUi();};
 $('home-next').onclick=()=>{sector++;updateHomeUi();};
 $('portfolio-back').onclick=hooks.openHome;$('home-new-factory').onclick=()=>{if(hooks.getContext().state)hooks.newFactory();};
 new ResizeObserver(()=>{
  const host=$('home-campus');if(!host.clientWidth)return;
  const needsPan=host.scrollWidth>host.clientWidth+1;
  $('home-pan-hint').hidden=!needsPan;
  if(needsPan&&!overflow){
   const first=host.querySelector('.campus-plot .plate')?.getBoundingClientRect(),bounds=host.getBoundingClientRect();
   if(first)host.scrollLeft+=first.left+first.width/2-bounds.left-bounds.width/2;
  }
  overflow=needsPan;
 }).observe($('home-campus'));
}

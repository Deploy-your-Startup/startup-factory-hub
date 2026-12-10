import {renderFactoryFloor} from './vendor/dys/hall.mjs';

import {openPortfolioHall, portfolioPlots} from './portfolio-ui.js';

const $=id=>document.getElementById(id);
const escape=value=>String(value??'').replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
let hooks,signature='',opening=false;
let overflow=false;
const states={running:['running','Arbeitet'],queued:['pending','In Warteschlange'],needs_input:['waiting','Antwort nötig'],awaiting_approval:['waiting','Freigabe nötig'],completed:['passed','Ergebnis bereit'],stopped:['interrupted','Gestoppt']};

function workshop(factory,runs){
 const orders=new Map();
 for(const run of [...runs].sort((a,b)=>a.created-b.created))orders.set(run.order_id||run.id,run);
 const latest=[...orders.values()].sort((a,b)=>b.created-a.created);
 // Show a waiting decision before running work; old attempts never mask their successors.
 const run=latest.find(r=>['needs_input','awaiting_approval'].includes(r.state))||latest.find(r=>['running','queued'].includes(r.state))||latest[0];
 const [status,statusLabel]=states[run?.state]||['pending',factory.project_id?'Bereit':'Repository verbinden'];
 const stations=Object.keys(factory.configuration?.stations||{}).map(id=>id===run?.stage?status:'pending');
 return {label:factory.name,status,statusLabel,stations,href:'#factory='+encodeURIComponent(factory.id),id:factory.id,runId:run?.id||null,orders:orders.size};
}

export function updateHomeUi(){
 const {state}=hooks.getContext();if(!state||opening)return;
 const imported = portfolioPlots(state.portfolio, hooks.openPortfolioView), linked = new Set();
 for (const plot of imported) {
  const matches = state.factories.filter(factory => {
   const project = state.projects.find(item => item.id === factory.project_id);
   return project?.name.toLowerCase() === plot.label.toLowerCase();
  });
  if (matches.length === 1) {
   plot.factoryId = matches[0].id;
   linked.add(plot.factoryId);
  }
 }
 const works = [...imported, ...state.factories.filter(f => !linked.has(f.id))
  .map(f => workshop(f, state.runs.filter(r => r.factory_id === f.id)))];
 const next=JSON.stringify(works);if(next===signature)return;signature=next;
 $('home-count').textContent=works.length+' '+(works.length===1?'Factory':'Factories');
 $('home-empty').hidden=works.length>0;
 const plots=[...works];
 // Keep the original six-plot skyline; free plots are explicit creation actions.
 while(plots.length<Math.max(6,works.length+1))plots.push({label:'Neue Factory',status:'setup',statusLabel:'Freier Platz',stations:[],href:'#new-factory'});
 const host=$('home-campus'),focused=host.contains(document.activeElement)?document.activeElement?.getAttribute('href'):null;
 host.innerHTML=renderFactoryFloor(plots,{html:escape,title:'Dein Fabrikgelände'});
 const svg=host.querySelector('svg');svg.setAttribute('aria-label','Deine Factories · Fabrik auswählen');
 svg.style.minWidth=Math.max(660,Math.ceil(plots.length/2)*220)+'px';
 for(const [index,link] of [...host.querySelectorAll('.campus-plot')].entries()){
  const plot=plots[index];link.setAttribute('tabindex','0');link.dataset.empty=String(!plot.id);
  if(plot.portfolio){link.setAttribute('aria-label',plot.label+' · Produktionsstrecke ansehen');}
  else if(plot.id){link.dataset.factoryId=plot.id;link.setAttribute('aria-label',plot.label+' · '+plot.statusLabel+(plot.runId?' · Aktuellen Lauf öffnen':' · Factory konfigurieren'));link.querySelector('title').textContent=plot.label+' · '+plot.orders+' Aufträge · '+plot.statusLabel;}
  else{link.setAttribute('role','button');link.setAttribute('aria-label','Neue Factory anlegen');}
  link.addEventListener('click',event=>{event.preventDefault();if(!opening){plot.id?enterFactory(plot,link):hooks.newFactory();}});
  link.addEventListener('keydown',event=>{if(event.key===' '){event.preventDefault();link.dispatchEvent(new MouseEvent('click',{bubbles:true}));}});
 }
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
  if(plot.portfolio){
   hooks.openPortfolioView();
   openPortfolioHall(plot.label, hooks.startPortfolioOrder,
     plot.factoryId ? () => hooks.openOrder(plot.factoryId) : null,
     plot.factoryId ? () => hooks.openDesigner(plot.factoryId) : null);
  }else if(plot.runId)await hooks.openRun(plot.runId);else await hooks.openDesigner(plot.id);
  if(!reduced){
   const hall=$(plot.portfolio?'portfolio-hall':plot.runId?'factory-hall':'designer-hall');
   hall.animate([{opacity:.25,transform:'scale(.88)'},{opacity:1,transform:'scale(1)'}],{duration:420,easing:'cubic-bezier(.22,.74,.24,1)'});
   await layer.animate([{opacity:1},{opacity:0}],{duration:300,fill:'forwards'}).finished;
  }
 }catch(error){hooks.toast(error.message||'Die Factory konnte nicht geöffnet werden.');}
 finally{
  layer?.remove();regions.forEach((element,index)=>element.inert=inertBefore[index]);
  opening=false;$('home-page').removeAttribute('aria-busy');updateHomeUi();
  $(plot.portfolio?'portfolio-line-title':plot.runId?'order-title':'designer-title').focus({preventScroll:true});
 }
}

export function initHomeUi(value){
 hooks=value;$('portfolio-back').onclick=hooks.openHome;$('home-new-factory').onclick=()=>{if(hooks.getContext().state)hooks.newFactory();};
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

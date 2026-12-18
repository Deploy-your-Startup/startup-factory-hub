import {arrangeTopDownHall} from './topdown-hall.js';
import {stationStatus,stationLabels,stoppedAt} from './run-status.js';
export {stationStatus} from './run-status.js';
import { crewIcon, renderHallScene } from './vendor/dys/hall.mjs';
import { rocketStyle } from './vendor/dys/rocket.mjs';

const $ = id => document.getElementById(id);
const style = document.createElement('style');style.textContent=rocketStyle;document.head.append(style);
const escape = value => String(value??'').replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const crew = {agent:'ai',human:'human',script:'machine'};
const crewNames = {human:'Human',ai:'KI',pair:'Human + AI',machine:'Machine'};
function showCrew(container,scene){
 const key=container.parentElement.querySelector('.crew-key');
 if(!key)return;
 const active=new Set([...scene.stations.values()].map(s=>s.crew));
 key.innerHTML=Object.entries(crewNames).filter(([id])=>active.has(id))
  .map(([id,label])=>`<li>${crewIcon(id)}${label}</li>`).join('');
}
// Saved attempts from before the engine have no display metadata.
const legacyDisplay = {
 specify:['draft','Brief','think'],plan_review:['scan','Plan review','scan'],approval:['stamp','Approval','stamp'],
 implement:['build','Build','build',['base','core','top']],frontend:['build','Frontend','build',['top']],
 verify:['flask','Check','scan',['fins']],review:['lens','Review','scan',['nose']],
 second_review:['shield','2nd opinion','scan',['nose']],result:['launch','Handoff'],rework:['wrench','Rework','inspect'],
 stop:['stop','Stop'],feedback:['package','Feedback']
};
function stationDisplay(id,station,flow){
 if(station.display)return station.display;
 const [icon,short,work,parts]=legacyDisplay[id]||[];
 if(id==='implement'&&flow.stations.frontend)return {icon,short:'Backend',work,parts:['base','core']};
 return {icon,short:short||station.label,work,parts:parts||[]};
}


function floorLabel(station){
 const label=station.display.short||station.label;
 const chars=Array.from(label);
 const maxLength=12;
 if(chars.length<=maxLength)return label;
 const prefix=chars.slice(0,maxLength).join('');
 if(chars[maxLength]===' ')return prefix;
 const lastSpace=prefix.lastIndexOf(' ');
 return lastSpace>=8?prefix.slice(0,lastSpace):chars.slice(0,maxLength-1).join('')+'…';
}
let lastHall='';
const put = (id,value)=>{$(id).textContent=value;};
export function bindHallZoom(prefix, resize) {
 let zoom = 100;
 const set = value => {
  zoom = Math.max(70, Math.min(180, value));
  resize(zoom);
  $(prefix+'-zoom-reset').textContent = zoom+' %';
  $(prefix+'-zoom-out').disabled = zoom===70;
  $(prefix+'-zoom-in').disabled = zoom===180;
 };
 $(prefix+'-zoom-out').onclick = () => set(zoom-20);
 $(prefix+'-zoom-in').onclick = () => set(zoom+20);
 $(prefix+'-zoom-reset').onclick = () => set(100);
 return set;
}

export function standardScene(flow,detail){
 const stations=new Map(Object.entries(flow.stations).sort(([,a],[,b])=>a.number-b.number).map(([id,s])=>{
  const display=stationDisplay(id,s,flow),role=s.role||id;
  return [id,{...s,id,index:s.number,display,crew:s.crew||crew[s.kind],role:role==='result'?'handoff':role==='stop'?'stop':'station',look:{icon:display.icon},on:Object.fromEntries(Object.entries(s.next||{}).map(([outcome,to])=>[outcome,{to}]))}];
 }));
 const spine=[],seen=new Set();let id=flow.start;
 while(stations.has(id)&&!seen.has(id)){
  seen.add(id);const s=stations.get(id);spine.push(s);id=s.next?.[s.advance]||s.next?.pass||s.next?.approve;
 }
 const edges=new Map();
 for(const s of stations.values())for(const [outcome,to] of Object.entries(s.next||{}))if(stations.has(to)){
  const key=s.id+':'+outcome;edges.set(key,{key,source:s,target:stations.get(to)});
 }
 const travelled=new Set(),steps=detail?.steps||[];
 if(Array.isArray(detail?.run.transitions)){
  for(const t of detail.run.transitions){
   const key=t.source+':'+t.outcome;
   if(edges.get(key)?.target.id===t.target)travelled.add(key);
  }
 }else{
  for(let i=1;i<steps.length;i++)for(const e of edges.values())if(e.source.id===steps[i-1].stage&&e.target.id===steps[i].stage)travelled.add(e.key);
  if(detail?.run.approved_sha){
   const gate=spine.find(s=>(flow.stations[s.id].role||s.id)==='approval');
   if(gate)for(const edge of edges.values()){
    if(edge.target===gate || (edge.source===gate && edge.key===gate.id+':approve'))travelled.add(edge.key);
   }
  }
 }
 return {stations,spine,edges,travelled,shortOf:floorLabel,entry:stations.get(flow.start)};
}
// A line card is a single link. Keep the original geometry without nested
// station controls, motion or the status of an arbitrary run.
export function linePreview(scene) {
 const {markup} = renderHallScene(scene, {
  html:escape, labelOf:s=>s.label, shortOf:scene.shortOf, hrefOf:()=>'', stateOf:()=>'pending', workpiece:'plan'
 });
 const template = document.createElement('template');
 template.innerHTML = markup;
 const svg = template.content.querySelector('.hall-svg');
 svg.setAttribute('aria-hidden','true');
 svg.querySelectorAll('.sign,.star,.steam,title').forEach(item=>item.remove());
 for (const link of svg.querySelectorAll('a')) link.replaceWith(...link.childNodes);
 return svg;
}

export function renderFactoryView({state,detail,flow=detail?.run.configuration?.flow||state.factory,selectedStation,onStation,onFactory}){
 const run=detail?.run;
 if(!flow)return;
 const factory=state.factories?.find(f=>f.id===document.querySelector('main').dataset.factoryId);
 const project=state.projects.find(p=>p.id===(run?.project_id||factory?.project_id));
 const name=project?.name||(flow.storage==='records'?factory?.name:null)||'Your next startup';
 const active=selectedStation||stoppedAt(detail)||run?.human_request?.station||run?.stage;
 const stage=flow.stations[active]?active:flow.start;
 put('line-title',(flow.line_label||'Standard line')+' · '+Object.keys(flow.stations).length+' stations.');
 put('hall-selection-label',flow.stations[stage].label+' · '+(flow.stations[stage].crew==='pair'?'Human + AI':{agent:'KI',script:'Automatic step',human:'Your decision'}[flow.stations[stage].kind]));
 put('line-rounds',flow.limits.rework===0?'Off':flow.limits.rework===1?'1 round':flow.limits.rework+' rounds');
 const scene=standardScene(flow,detail);
 const liveStage=stoppedAt(detail)||run?.human_request?.station||run?.stage||flow.start;
 const hs=JSON.stringify([flow,detail?.steps.map(s=>[s.id,s.state,s.result?.status]),run?.state,run?.approved_sha,run?.resume_verify,run?.human_request,run?.transitions?.length,liveStage,stage,name]);
 if(hs!==lastHall){
  lastHall=hs;const focus=$('factory-hall').contains(document.activeElement)?document.activeElement?.getAttribute('href'):null;
  const requirements=new Map();
  for(const s of scene.stations.values())for(const part of s.display.parts||[]){
   if(!requirements.has(part))requirements.set(part,[]);
   requirements.get(part).push(s.id);
  }
  // Verification retries inherit the candidate, not another visit to Build.
  const inherited=run?.resume_verify&&!detail.steps.some(step=>
   (flow.stations[step.stage]?.role||step.stage)==='rework');
  const assembled=id=>{
   const station=flow.stations[id];
   return stationStatus(id,detail)==='passed'||
    (inherited&&['implement','frontend'].includes(station.role||id));
  };
  const parts=[...requirements].filter(([,ids])=>ids.every(assembled)).map(([part])=>part);
  const rendered=renderHallScene(scene,{html:escape,labelOf:s=>s.label,shortOf:scene.shortOf,stateOf:s=>stationStatus(s.id,detail),workOf:s=>s.display?.work||'none',selected:scene.stations.get(liveStage),hrefOf:s=>'#station-'+s.number,workpiece:run?.state==='stopped'?'halt':'plan',parts,working:run?.state==='running',flight:false,live:!!run,name,sign:'Startup Factory'});
  $('factory-hall').style.setProperty('--scene-ratio',rendered.ratio);
  $('factory-hall').innerHTML=rendered.markup;
  if(flow.storage==='records')$('factory-hall').querySelector('.pallet')?.remove();
  showCrew($('factory-hall'),scene);
  const sign=$('factory-hall').querySelector('.sign');sign.removeAttribute('aria-hidden');sign.setAttribute('role','button');sign.setAttribute('tabindex','0');sign.setAttribute('aria-label','Open factory configuration');sign.onclick=()=>onFactory();sign.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();onFactory();}};
  for(const a of $('factory-hall').querySelectorAll('a')){const key=[...scene.stations.values()].find(s=>s.index===Number(a.dataset.site))?.id;a.dataset.station=key;a.dataset.selected=String(key===stage);a.querySelector('title').textContent=flow.stations[key].label+' · '+stationLabels[stationStatus(key,detail)];a.setAttribute('aria-label',flow.stations[key].label);if(run?.human_request?.station===key){a.dataset.needsHuman='true';const lamp=a.querySelector('.lamp');const badge=document.createElementNS('http://www.w3.org/2000/svg','g');badge.setAttribute('class','hall-human-badge');badge.setAttribute('aria-label','Human needed');badge.setAttribute('transform',`translate(${Number(lamp.getAttribute('cx'))+18} ${Number(lamp.getAttribute('cy'))-22})`);badge.innerHTML='<circle r="15"/><circle class="person" cy="-4" r="3"/><path class="person" d="M-6 7v-2a6 6 0 0 1 12 0v2"/>';a.append(badge);}a.onclick=e=>{e.preventDefault();onStation(key);};}
  if(focus)[...$('factory-hall').querySelectorAll('a')].find(a=>a.getAttribute('href')===focus)?.focus();
 }
}

export function renderConfigurationHall(container,flow,name,selected,onStation,topDown=false,globalChanged=false){
 const scene=standardScene(flow,null);
 const rendered=renderHallScene(scene,{html:escape,labelOf:s=>s.label,shortOf:scene.shortOf,stateOf:()=> 'pending',workOf:()=> 'none',selected:scene.stations.get(selected),hrefOf:s=>'#configure-'+s.id,workpiece:'plan',parts:[],working:false,flight:false,live:false,name,sign:'Design standard line'});
 container.style.setProperty('--scene-ratio',rendered.ratio);container.innerHTML=rendered.markup;
 container.querySelector('.pallet')?.remove();
 showCrew(container,scene);
 if(topDown)arrangeTopDownHall(container,scene);
 else container.querySelector('.sign')?.remove();
 container.dataset.globalChanged=String(globalChanged);
 if(globalChanged){
  const shell=container.querySelector('svg > g');shell.classList.add('factory-shell');shell.removeAttribute('aria-hidden');shell.setAttribute('role','button');shell.setAttribute('tabindex','0');shell.setAttribute('aria-label','Factory properties · Changes proposed');
  const title=document.createElementNS('http://www.w3.org/2000/svg','title');title.textContent='Shared properties changed · Open details';shell.prepend(title);
  shell.onclick=()=>onStation(null);shell.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();onStation(null);}};
 }
 for(const a of container.querySelectorAll('a')){const station=[...scene.stations.values()].find(s=>s.index===Number(a.dataset.site));a.dataset.selected=String(station.id===selected);a.dataset.short=scene.shortOf(station);a.setAttribute('aria-label',station.label+' · Edit');a.querySelector('title').textContent=station.label+' · Edit in chat';a.onclick=e=>{e.preventDefault();onStation(station.id);};}
}

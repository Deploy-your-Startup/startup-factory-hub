import {arrangeTopDownHall} from './topdown-hall.js';
import {stationStatus,stationLabels,stoppedAt} from './run-status.js';
export {stationStatus} from './run-status.js';
import { crewIcon, renderHallScene } from './vendor/dys/hall.mjs';
import { rocketStyle } from './vendor/dys/rocket.mjs';

const $ = id => document.getElementById(id);
const style = document.createElement('style');style.textContent=rocketStyle;document.head.append(style);
const escape = value => String(value??'').replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const crew = {agent:'ai',human:'human',script:'machine'};
const crewNames = {human:'Mensch',ai:'KI',pair:'Mensch + KI',machine:'Maschine'};
function showCrew(container,scene){
 const key=container.parentElement.querySelector('.crew-key');
 if(!key)return;
 const active=new Set([...scene.stations.values()].map(s=>s.crew));
 key.innerHTML=Object.entries(crewNames).filter(([id])=>active.has(id))
  .map(([id,label])=>`<li>${crewIcon(id)}${label}</li>`).join('');
}
const looks = {specify:['draft','Brief'],plan_review:['scan','Planreview'],approval:['stamp','Freigabe'],implement:['build','Bauen'],frontend:['build','Frontend'],verify:['flask','Prüfen'],review:['lens','Review'],second_review:['shield','2. Meinung'],result:['launch','Übergabe'],rework:['wrench','Nacharbeit'],stop:['stop','Stopp'],feedback:['package','Rückmeldung']};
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
 const stations=new Map(Object.entries(flow.stations).sort(([,a],[,b])=>a.number-b.number).map(([id,s])=>[id,{...s,id,index:s.number,crew:s.crew||crew[s.kind],role:id==='result'?'handoff':id==='stop'?'stop':'station',look:{icon:looks[id]?.[0]},on:Object.fromEntries(Object.entries(s.next||{}).map(([outcome,to])=>[outcome,{to}]))}]));
 const spine=[],seen=new Set();let id=flow.start;
 while(stations.has(id)&&!seen.has(id)){seen.add(id);const s=stations.get(id);spine.push(s);id=s.next?.pass||s.next?.approve;}
 const edges=new Map();for(const s of stations.values())for(const [outcome,to] of Object.entries(s.next||{}))if(stations.has(to)){const key=s.id+':'+outcome;edges.set(key,{key,source:s,target:stations.get(to)});}
 const travelled=new Set();const steps=detail?.steps||[];
 for(let i=1;i<steps.length;i++)for(const e of edges.values())if(e.source.id===steps[i-1].stage&&e.target.id===steps[i].stage)travelled.add(e.key);
 if(detail?.run.approved_sha){
  const before=spine.find(s=>s.next?.pass==='approval');
  if(before)travelled.add(before.id+':pass');
  travelled.add('approval:approve');
 }
 const shortOf=s=>s.id==='implement'&&stations.has('frontend')?'Backend':looks[s.id]?.[1]||s.label;
 return {stations,spine,edges,travelled,shortOf,entry:stations.get(flow.start)};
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

export function renderFactoryView({state,detail,selectedStation,onStation,onFactory}){
 const run=detail?.run,flow=run?.configuration?.flow||state.factory;
 if(!flow)return;
 const project=state.projects.find(p=>p.id===(run?.project_id||state.factories?.find(f=>f.id===document.querySelector('main').dataset.factoryId)?.project_id));
 const stage=selectedStation||stoppedAt(detail)||run?.human_request?.station||run?.stage||flow.start;
 put('line-title','Standardlinie · '+Object.keys(flow.stations).length+' Stationen.');
 put('hall-selection-label',flow.stations[stage].label+' · '+(flow.stations[stage].crew==='pair'?'Mensch + KI':{agent:'KI',script:'Automatischer Schritt',human:'Deine Entscheidung'}[flow.stations[stage].kind]));
 put('line-rounds',flow.limits.rework===0?'Aus':flow.limits.rework===1?'1 Runde':flow.limits.rework+' Runden');
 const scene=standardScene(flow,detail);
 const liveStage=stoppedAt(detail)||(run?.state==='completed'?(flow.stations.result?'result':run.stage):run?.human_request?.station||run?.stage||flow.start);
 const hs=JSON.stringify([flow,detail?.steps.map(s=>[s.id,s.state,s.result?.status]),run?.state,run?.approved_sha,run?.human_request,liveStage,stage,project?.name]);
 if(hs!==lastHall){
  lastHall=hs;const focus=$('factory-hall').contains(document.activeElement)?document.activeElement?.getAttribute('href'):null;
  const parts=[];
  if(stationStatus('implement',detail)==='passed'){
   parts.push('base','core');
   if(!flow.stations.frontend||stationStatus('frontend',detail)==='passed')parts.push('top');
  }
  if(stationStatus('verify',detail)==='passed')parts.push('fins');
  const reviews=['review','second_review'].filter(id=>flow.stations[id]);
  if(reviews.length&&reviews.every(id=>stationStatus(id,detail)==='passed'))parts.push('nose');
  const rendered=renderHallScene(scene,{html:escape,labelOf:s=>s.label,shortOf:scene.shortOf,stateOf:s=>stationStatus(s.id,detail),workOf:s=>({specify:'think',plan_review:'scan',approval:'stamp',implement:'build',frontend:'build',verify:'scan',review:'scan',second_review:'scan',rework:'inspect'}[s.id]||'none'),selected:scene.stations.get(liveStage),hrefOf:s=>'#station-'+s.number,workpiece:run?.state==='stopped'?'halt':'plan',parts,working:run?.state==='running',flight:false,live:!!run,name:project?.name||'Dein nächstes Startup',sign:'Startup Factory'});
  $('factory-hall').style.setProperty('--scene-ratio',rendered.ratio);
  $('factory-hall').innerHTML=rendered.markup;
  showCrew($('factory-hall'),scene);
  const sign=$('factory-hall').querySelector('.sign');sign.removeAttribute('aria-hidden');sign.setAttribute('role','button');sign.setAttribute('tabindex','0');sign.setAttribute('aria-label','Fabrik-Konfiguration öffnen');sign.onclick=()=>onFactory();sign.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();onFactory();}};
  for(const a of $('factory-hall').querySelectorAll('a')){const key=[...scene.stations.values()].find(s=>s.index===Number(a.dataset.site))?.id;a.dataset.selected=String(key===stage);a.querySelector('title').textContent=flow.stations[key].label+' · '+stationLabels[stationStatus(key,detail)];a.setAttribute('aria-label',flow.stations[key].label);if(run?.human_request?.station===key){a.dataset.needsHuman='true';const lamp=a.querySelector('.lamp');const badge=document.createElementNS('http://www.w3.org/2000/svg','g');badge.setAttribute('class','hall-human-badge');badge.setAttribute('aria-label','Mensch benötigt');badge.setAttribute('transform',`translate(${Number(lamp.getAttribute('cx'))+18} ${Number(lamp.getAttribute('cy'))-22})`);badge.innerHTML='<circle r="15"/><circle class="person" cy="-4" r="3"/><path class="person" d="M-6 7v-2a6 6 0 0 1 12 0v2"/>';a.append(badge);}a.onclick=e=>{e.preventDefault();onStation(key);};}
  if(focus)[...$('factory-hall').querySelectorAll('a')].find(a=>a.getAttribute('href')===focus)?.focus();
 }
}

export function renderConfigurationHall(container,flow,name,selected,onStation,topDown=false,globalChanged=false){
 const scene=standardScene(flow,null);
 const rendered=renderHallScene(scene,{html:escape,labelOf:s=>s.label,shortOf:scene.shortOf,stateOf:()=> 'pending',workOf:()=> 'none',selected:scene.stations.get(selected),hrefOf:s=>'#configure-'+s.id,workpiece:'plan',parts:[],working:false,flight:false,live:false,name,sign:'Fabrik gestalten'});
 container.style.setProperty('--scene-ratio',rendered.ratio);container.innerHTML=rendered.markup;
 container.querySelector('.pallet')?.remove();
 showCrew(container,scene);
 if(topDown)arrangeTopDownHall(container,scene);
 else container.querySelector('.sign')?.remove();
 container.dataset.globalChanged=String(globalChanged);
 if(globalChanged){
  const shell=container.querySelector('svg > g');shell.classList.add('factory-shell');shell.removeAttribute('aria-hidden');shell.setAttribute('role','button');shell.setAttribute('tabindex','0');shell.setAttribute('aria-label','Fabrik-Eigenschaften · Änderungen vorgeschlagen');
  const title=document.createElementNS('http://www.w3.org/2000/svg','title');title.textContent='Gemeinsame Eigenschaften geändert · Details öffnen';shell.prepend(title);
  shell.onclick=()=>onStation(null);shell.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();onStation(null);}};
 }
 for(const a of container.querySelectorAll('a')){const station=[...scene.stations.values()].find(s=>s.index===Number(a.dataset.site));a.dataset.selected=String(station.id===selected);a.dataset.short=scene.shortOf(station);a.setAttribute('aria-label',station.label+' bearbeiten');a.querySelector('title').textContent=station.label+' · Im Chat bearbeiten';a.onclick=e=>{e.preventDefault();onStation(station.id);};}
}

// Lay out the Hub's own station artwork on one shared isometric factory floor.
import {renderHallScene} from './vendor/dys/hall.mjs';
import {dressFloor} from './campus-scenery.js';

import {at,c,point,repeat,ground,cabinet,equipment,dock,rail,gate} from './floor-props.js';
const accents=['#b5cbe0','#d3c4a8','#a7c7b9','#c9bed9','#d9beae'];
const aisle=216;
const escape=value=>String(value??'').replace(/[&<>"']/g,ch=>'&#'+ch.charCodeAt(0)+';');
const fit=(value,n)=>value.length>n?value.slice(0,n-1)+'…':value;


export function sceneOf(line) {
  const stations=new Map(line.stations.map((station,i)=>[station.id,{
    ...station,index:i,look:{icon:station.icon},
    crew:station.crew||({human:'human',agent:'ai',script:'machine'})[station.kind]||station.kind,
    on:Object.fromEntries(Object.entries(station.next||{}).map(([outcome,to])=>[outcome,{to}]))
  }]));
  const spine=[],edges=new Map(),entry=stations.get(line.start)||stations.values().next().value;
  let station=entry;
  while(station&&!spine.includes(station)) {
    spine.push(station);
    const next=station.next||{};
    const advance=next[station.advance]||next.pass||next.approve||next.completed||next.clean;
    station=stations.get(advance) || Object.values(next).map(id=>stations.get(id)).find(s=>s?.destination);
  }
  for(const source of stations.values()) for(const [outcome,to] of Object.entries(source.next||{})) {
    const target=stations.get(to);
    if(target){const key=source.id+':'+outcome;edges.set(key,{key,source,target});}
  }
  return {stations,spine,edges,entry,shortOf:s=>fit(s.short||s.label,13),travelled:new Set(line.travelled||[])};
}

function control(item,line,station) {
  item.removeAttribute('href');
  item.removeAttribute('aria-hidden');
  item.setAttribute('role','button');
  item.setAttribute('tabindex','0');
  item.setAttribute('aria-pressed','false');
  item.setAttribute('aria-label',(station?.label||line.label)+(station?.active?' · active':''));
  item.dataset.line=line.id;
  item.classList.add(station?'ff-station':'ff-line');
  if (station) {
    item.dataset.station=station.id;
    item.dataset.active=String(Boolean(station.active));
  }
}

function workshop(line,back) {
  const scene=sceneOf(line), template=document.createElement('template');
  const {markup}=renderHallScene(scene,{
    html:escape,shortOf:scene.shortOf,labelOf:s=>s.label,hrefOf:()=>'',
    stateOf:s=>s.status&&s.status!=='idle'?s.status:s.active?'active':'pending',live:line.live??Boolean(line.active),workpiece:line.stopped?'halt':'plan',parts:line.parts||[],selected:scene.stations.get(line.liveStage),working:!!line.working,workOf:s=>s.work||'none',
    sign:fit(line.label,21),name:line.stations.length+(line.stations.length===1?' station':' stations')+(line.active?' · '+line.active+' open':'')
  });
  template.innerHTML=markup;
  const svg=template.content.querySelector('svg');
  const far=svg.querySelector('.slab-t').points.getItem(2);
  const width=Math.round(far.y+far.x/(2*c));
  const depth=Math.round(far.y-far.x/(2*c));
  if(!back) svg.querySelectorAll('.win').forEach(item=>item.remove());
  dressFloor(svg);
  if(!back) svg.querySelectorAll('.chim-f,.chim-r,.chim-t,.wall-t,.wall-r,.wall-f').forEach(item=>item.remove());
  // A single order already travels as the rocket. Crates stand for orders in the overview.
  const carriesRocket=line.live&&line.liveStage;
  if(carriesRocket||!line.stations.some(s=>s.status==='running'))svg.querySelectorAll('.ys-cargo').forEach(item=>item.remove());
  svg.querySelectorAll('.ys-scenery > .ys-crate,.star,.steam,.slab-t,.slab-r,.slab-s').forEach(item=>item.remove());
  svg.querySelectorAll('.hall-station').forEach(item=>{
    const station=line.stations[Number(item.dataset.site)];
    control(item,line,station);
    const center=item.querySelector('.glow');
    const px=Number(center.getAttribute('cx')),py=Number(center.getAttribute('cy'))-6;
    const x=Math.round(py+px/(2*c)),y=Math.round(py-px/(2*c));
    const branch=item.classList.contains('branch');
    item.dataset.status=station.status||'idle';
    if (!branch) item.insertAdjacentHTML('afterbegin',equipment(station,x,y));
    if (station.role!=='handoff') item.insertAdjacentHTML('beforeend',cabinet(x,y,branch));
    if (station.active) {
      const label=station.status==='waiting'?'Decision':station.status==='queued'?'Waiting':'In progress';
      item.insertAdjacentHTML('beforeend',`<g transform="translate(${at(x,y,92)})" class="ff-status">
        <rect x="-47" y="-17" width="94" height="22" rx="4"/><text y="-2" text-anchor="middle">${label}</text>
      </g>`);
    }
    if(station.role==='handoff'&&!carriesRocket) {
      const rocket=template.content.querySelector('.rocket .shell');
      const center=item.querySelector('.glow');
      rocket.querySelectorAll('.holo,.flame').forEach(n=>n.remove());
      rocket.setAttribute('transform',`translate(${center.getAttribute('cx')} ${Number(center.getAttribute('cy'))-14}) scale(.61)`);
      item.append(rocket);
    }
  });
  // Keep the run's workpiece in the same coordinates as the shared floor artwork.
  if(carriesRocket){
    const pallet=template.content.querySelector('[data-pallet]');
    if(pallet){
      const [x,y,width,height]=svg.getAttribute('viewBox').split(' ').map(Number);
      const overlay=document.createElementNS(svg.namespaceURI,'foreignObject');
      for(const [key,value] of Object.entries({x,y,width,height}))overlay.setAttribute(key,value);
      overlay.setAttribute('pointer-events','none');overlay.setAttribute('aria-hidden','true');
      const canvas=document.createElement('div');canvas.style.cssText='position:relative;width:100%;height:100%';
      canvas.append(pallet);overlay.append(canvas);svg.append(overlay);
    }
  }
  const sign=svg.querySelector('.sign');
  control(sign,line);
  return {line,width,depth,svg,sign};
}

function layout(lines) {
  let y=0;
  return lines.filter(line=>line.stations.length).map((line,i)=>{
    const site=workshop(line,!i);
    site.x=162*i;
    site.y=y;
    y+=site.depth+aisle;
    return site;
  });
}

// The sweep back to the receiving dock is in the clear lane between the two belts.
function transfer(from,to,label,track) {
  const a=from.x+from.width-16,b=to.x-78;
  const start=from.y+12,end=to.y+12,lane=from.y+from.depth+20;
  const direct=to.y>from.y && to.y-from.y===from.depth+aisle;
  const side=-130-42*track;
  const path=`M${a-94} ${start} H${a} V${lane} ${direct?'':`H${side} V${end}`} H${b} V${end} H${to.x-30}`;
  return `<g transform="${ground}" fill="none" stroke-linejoin="round">
    <path d="${path}" stroke="#09090a" stroke-width="26"/>
    <path d="${path}" stroke="#535962" stroke-width="21"/>
    <path d="${path}" stroke="#0d0e0f" stroke-width="18"/>
    <path d="${path}" stroke="#343a41" stroke-width="15" stroke-dasharray="3 5"/>
    <path d="${path}" stroke="${from.color}" stroke-width="1.5" stroke-dasharray="12 16"/>
    ${repeat(Math.floor((a-b-60)/100),i=>`<path d="M${a-50-i*100} ${lane-6}l-9 6 9 6" stroke="${from.color}" stroke-width="3"/>`)}
  </g>
  <g transform="translate(${at((a+b)/2,lane+5)}) rotate(30)" class="ff-note">
    <rect x="-81" y="-17" width="162" height="25" rx="3" fill="#181b1e" stroke="${from.color}"/>
    <text text-anchor="middle" y="0" fill="${from.color}">← ${escape(fit(label,20))}</text>
  </g>`;
}

function groundPlane(left,right,back,front) {
  const w=right-left,h=front-back;
  return `<g transform="${ground}">
    <rect x="${left}" y="${back}" width="${w}" height="${h}" fill="#1c1e21"/>
    <path d="${repeat(Math.ceil(w/56),i=>`M${left+i*56} ${back}v${h}`)}${repeat(Math.ceil(h/56),i=>`M${left} ${back+i*56}h${w}`)}" stroke="#26292d" stroke-width="1"/>
    <rect x="${left+12}" y="${back+12}" width="${w-24}" height="${h-24}" stroke="#42474d" stroke-dasharray="18 10" stroke-width="3" fill="none"/>
  </g>`;
}

export function draw(model) {
  const sites=layout(model.lines), index=new Map(sites.map(s=>[s.line.id,s]));
  const left=-240, right=Math.max(500,...sites.map(s=>s.x+s.width))+100;
  const back=-182,front=(sites.at(-1)?.y||0)+(sites.at(-1)?.depth||0)+100;
  const x0=point(left,front)[0]-20,y0=point(left,back)[1]-140;
  const width=point(right,back)[0]-x0+20,height=point(right,front)[1]-y0+55;
  const map=document.createElementNS('http://www.w3.org/2000/svg','svg');
  map.setAttribute('class','ff-map');
  map.setAttribute('viewBox',[x0,y0,width,height].join(' '));
  map.setAttribute('width',width);
  map.setAttribute('height',height);
  map.innerHTML=groundPlane(left,right,back,front);
  sites.forEach((site,i)=>{site.color=accents[i%accents.length];});
  for (const [i,edge] of model.edges.entries()) {
    const from=index.get(edge.from),to=index.get(edge.to);
    if (from && to) map.insertAdjacentHTML('beforeend',transfer(from,to,edge.label,i));
  }
  sites.forEach((site,i)=>{
    const group=document.createElementNS(map.namespaceURI,'g');
    group.setAttribute('transform',`translate(${at(site.x,site.y)})`);
    group.style.setProperty('--ff-accent',site.color);
    group.classList.add('ff-workshop');
    site.sign.remove();
    group.innerHTML=`<g aria-hidden="true" pointer-events="none">
      ${i ? rail(-26,-126,site.width-24) : gate(-95,-112)}
      ${dock(-55,67)}${dock(site.width+35,-37)}
    </g>`;
    group.append(...site.svg.children);
    map.append(group);
  });
  for(const site of sites) {
    site.sign.setAttribute('transform',`translate(${at(site.x-126,site.y+20,-131)})`);
    site.sign.style.setProperty('--ff-accent',site.color);
    map.append(site.sign);
  }
  return {map,width,height,homeX:-x0,homeY:-y0};
}

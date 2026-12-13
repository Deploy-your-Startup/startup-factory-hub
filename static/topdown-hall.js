// Orthographic floor plan for the conversation and proposal views.
// Reuse station identities and glyphs; all links still refer to the real configuration.
const NS='http://www.w3.org/2000/svg';
const node=(tag,attrs={},text)=>{const e=document.createElementNS(NS,tag);for(const [k,v] of Object.entries(attrs))if(v!==undefined)e.setAttribute(k,v);if(text!==undefined)e.textContent=text;return e;};
const W=188,H=112,WIDTH=736,LEFT=144,STEP=224,ROW=176,TOP=144;

export function arrangeTopDownHall(container,scene){
 const original=container.querySelector('svg'),route=scene.spine.length?scene.spine:[scene.entry];
 const main=new Set(route.map(s=>s.id)),positions=new Map();
 for(const [i,s] of route.entries()){const row=Math.floor(i/3),col=row%2?2-i%3:i%3;positions.set(s.id,{x:LEFT+col*STEP,y:TOP+row*ROW,row});}
 const branches=[...scene.stations.values()].filter(s=>!main.has(s.id));
 const mainRows=Math.ceil(route.length/3),branchTop=TOP+mainRows*ROW+32;
 for(const [i,s] of branches.entries())positions.set(s.id,{x:LEFT+(i%3)*STEP,y:branchTop+Math.floor(i/3)*ROW,row:mainRows+Math.floor(i/3)});
 const height=(branches.length?branchTop+(Math.ceil(branches.length/3)-1)*ROW:TOP+(mainRows-1)*ROW)+110;
 const svg=node('svg',{class:'hall-svg topdown-hall',viewBox:`0 0 ${WIDTH} ${height}`,role:'group','aria-label':'Fabrik in der Draufsicht'});
 const markerId=container.id+'-floor-arrow',gridId=container.id+'-floor-grid';
 const defs=node('defs'),marker=node('marker',{id:markerId,viewBox:'0 0 8 8',refX:6,refY:4,markerWidth:5,markerHeight:5,orient:'auto',markerUnits:'userSpaceOnUse'});
 marker.append(node('path',{d:'M1 1L7 4L1 7',fill:'none',stroke:'#9cbedc','stroke-width':1.5}));
 const pattern=node('pattern',{id:gridId,width:24,height:24,patternUnits:'userSpaceOnUse'});pattern.append(node('path',{d:'M24 0H0V24',class:'floor-grid'}));defs.append(marker,pattern);svg.append(defs);
 const floor=node('g',{'aria-hidden':'true'});
 floor.append(node('rect',{class:'wall-f',x:10,y:10,width:WIDTH-20,height:height-20,rx:14}),node('rect',{class:'slab-t',x:22,y:22,width:WIDTH-44,height:height-44,rx:7}),node('rect',{x:23,y:23,width:WIDTH-46,height:height-46,fill:`url(#${gridId})`,rx:7}));
 floor.append(node('text',{class:'topdown-caption',x:48,y:58},'FABRIKBODEN · DRAUFSICHT'));
 for(let x=80;x<WIDTH-60;x+=96)floor.append(node('rect',{class:'win',x,y:12,width:40,height:6,rx:2}));
 if(branches.length)floor.append(node('path',{class:'topdown-divider',d:`M48 ${branchTop-88}H${WIDTH-48}`}),node('text',{class:'topdown-caption',x:48,y:branchTop-69},'ABZWEIGE & NACHARBEIT'));
 floor.append(node('text',{class:'topdown-caption',x:48,y:height-40},'── HAUPTABLAUF     ··· ABZWEIGE BEIM ANWÄHLEN'));
 svg.append(floor);
 const paths=node('g',{'aria-hidden':'true',class:'topdown-paths'});
 for(const [index,e] of [...scene.edges.values()].entries()){
  const a=positions.get(e.source.id),b=positions.get(e.target.id);
  const sequential=main.has(e.source.id)&&main.has(e.target.id)&&route.indexOf(e.target)===route.indexOf(e.source)+1;
  let d;
  if(sequential&&a.row===b.row){const dir=Math.sign(b.x-a.x);d=`M${a.x+dir*(W/2+2)} ${a.y}H${b.x-dir*(W/2+5)}`;}
  else if(sequential)d=`M${a.x} ${a.y+H/2+2}V${b.y-H/2-5}`;
  else{
   const offset=(index%5)*3,lane=a.x<WIDTH/2?30+offset:WIDTH-30-offset;
   d=`M${a.x} ${a.y+H/2+3}V${a.y+H/2+16+offset}H${lane}V${b.y-H/2-16-offset}H${b.x}V${b.y-H/2-5}`;
  }
  if(sequential)paths.append(node('path',{class:'topdown-belt',d}));
  const path=node('path',{class:'topdown-route'+(sequential?' main-route':' branch-route'),d,'data-edge':e.key,'data-source':e.source.id,'data-target':e.target.id,'marker-end':`url(#${markerId})`});paths.append(path);
 }
 svg.append(paths);
 const focus=id=>{svg.dataset.edgeFocus=String(!!id);for(const path of paths.querySelectorAll('[data-edge]'))path.dataset.connected=String(path.dataset.source===id||path.dataset.target===id);};
 for(const station of scene.stations.values()){
  const a=original.querySelector(`a[data-site="${station.index}"]`),p=positions.get(station.id),glyph=a.querySelector('.paint').cloneNode(true);
  a.replaceChildren(node('title',{},station.label));a.removeAttribute('style');a.setAttribute('transform',`translate(${p.x-W/2} ${p.y-H/2})`);a.setAttribute('tabindex','0');a.dataset.flowPosition=main.has(station.id)?'main':'branch';
  a.append(node('rect',{class:'plate',x:-5,y:-5,width:W+10,height:H+10,rx:9}),node('rect',{class:'topdown-station',width:W,height:H,rx:7}));
  a.append(node('rect',{class:'cell-t',x:12,y:12,width:42,height:40,rx:5}));
  const icon=node('g',{transform:'translate(21 20)'});icon.append(glyph);a.append(icon);
  a.append(node('text',{class:'topdown-number',x:66,y:29},String(station.number).padStart(2,'0')),node('text',{class:'topdown-kind',x:66,y:46},{pair:'MENSCH + KI',ai:'KI-AGENT',human:'FREIGABE',machine:'AUTOMATISCH'}[station.crew]||'PROZESS'),node('circle',{class:'lamp',cx:W-15,cy:21,r:3.5}));
  // Straight labels with two lines; no perspective distortion or rotated text.
  const label=node('text',{class:'topdown-label',x:13,y:77}),words=station.label.split(/\s+/),lines=[''];
  for(const word of words){if((lines.at(-1)+' '+word).trim().length>22&&lines.at(-1))lines.push(word);else lines[lines.length-1]=(lines.at(-1)+' '+word).trim();}
  const labelLines=lines.slice(0,2);if(lines.length>2)labelLines[1]=labelLines[1].slice(0,20)+'…';
  labelLines.forEach((text,i)=>label.append(node('tspan',{x:13,dy:i?19:0,textLength:text.length>24?W-26:undefined},text)));
  a.append(label);a.addEventListener('pointerenter',()=>focus(station.id));a.addEventListener('focus',()=>focus(station.id));a.addEventListener('pointerleave',()=>focus(null));a.addEventListener('blur',()=>focus(null));
  svg.append(a);
 }
 original.replaceWith(svg);container.style.setProperty('--scene-ratio',`${WIDTH}/${height}`);
}

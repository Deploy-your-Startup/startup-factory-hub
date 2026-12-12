// The factory drawings share the projection used by the DYS machines.
// These layers are decorative. Only real jobs drive signal colours and motion.
const point = (x,y,z=0) => [Math.round((x-y)*86.6)/100, (x+y)/2-z];
const points = corners => corners.map(c=>point(...c).join(',')).join(' ');
const face = (color,...corners) => `<polygon fill="${color}" points="${points(corners)}"/>`;
const rail = (color,width,...corners) => `<polyline fill="none" stroke="${color}" stroke-width="${width}" points="${points(corners)}"/>`;
const steel = ['#aebfce','#738390','#4b5c69'];
const gold = ['#f6d79e','#ce9456','#936039'];
const slate = ['#566573','#394654','#27343e'];

function box(x,y,z,w,d,h,[top,left,right]=steel) {
  return face(left,[x,y+d,z],[x+w,y+d,z],[x+w,y+d,z+h],[x,y+d,z+h])+
    face(right,[x+w,y,z],[x+w,y+d,z],[x+w,y+d,z+h],[x+w,y,z+h])+
    face(top,[x,y,z+h],[x+w,y,z+h],[x+w,y+d,z+h],[x,y+d,z+h]);
}

function crate(x,y,z=0) {
  return box(x,y,z,16,16,15,gold)+rail('#825530',2,[x+7,y+16,z],[x+7,y+16,z+15],[x+7,y,z+15]);
}

function forklift(x,y) {
  const cab = box(x,y,5,39,22,10,gold)+box(x+12,y+4,15,12,14,9,slate);
  const frame = [8,28].map(dx=>[1,19].map(dy=>
    box(x+dx,y+dy,15,2,2,20,slate)).join('')).join('');
  const forks = [4,17].map(dy=>
    rail('#a6b0bd',2.4,[x+41,y+dy,36],[x+41,y+dy,1],[x+60,y+dy,1])).join('');
  const wheels = [8,32].map(dx=>{
    const [a,b]=point(x+dx,y+22,6);
    return `<g transform="translate(${a} ${b}) matrix(.866 .5 0 1 0 0)"><circle r="7" fill="#121921"/><circle r="3" fill="#8597a4"/></g>`;
  }).join('');
  return cab+frame+box(x+5,y,35,28,22,3,gold)+forks+wheels;
}

function tank(x,y,h) {
  const [a,b]=point(x,y);
  return `<g transform="translate(${a} ${b-h})">
    <path d="M-14 0v${h}a14 7 0 0 0 28 0v-${h}" fill="#617482"/>
    <path d="M-9 5v${h-2}m19 0v-${h-2}" stroke="#8195a3" stroke-width="5"/>
    <path d="M-14 9a14 7 0 0 0 28 0M-14 ${h-10}a14 7 0 0 0 28 0" fill="none" stroke="#384852" stroke-width="3"/>
    <ellipse rx="14" ry="7" fill="#b9c9d2"/><ellipse rx="5" ry="2.5" fill="#5b717f"/>
  </g>`;
}

// A small section of each production line. The station count and live status
// alongside it come from the corresponding configuration and execution data.
export function lineIllustration(portfolio) {
  const body = portfolio
    ? tank(15,-13,36)+tank(39,-16,46)+box(50,-28,0,20,20,20)+box(53,-25,20,14,14,5,slate)
    : box(12,-22,0,9,10,49,steel)+box(7,-24,49,57,14,7,gold)+
      rail('#bac5ce',2,[52,-16,49],[52,-16,31],[55,-16,28],[58,-16,31])+
      box(39,-22,0,24,18,14,steel)+box(42,-19,14,18,12,4,slate);
  return `<svg class="line-illustration" aria-hidden="true" viewBox="-25 -69 147 130">
    ${box(-4,-38,-5,98,61,5,slate)}${body}${box(0,0,0,86,17,5,slate)}
    ${[2,22,42,62].map(x=>box(x,2,5,14,13,5,steel)).join('')}${crate(portfolio?25:5,1,10)}
    ${rail('#9cabb6',2,[83,-10,0],[83,-10,30])}<circle class="line-signal" cx="80.5" cy="6.5" r="4"/>
  </svg>`;
}

// Vary the silhouette by stable ID, never by position, filter or transient status.
export function factoryExterior(id, building) {
  let seed = 0;
  for (const char of id) seed = (seed*31 + char.charCodeAt(0)) >>> 0;
  const type = seed % 4;
  const yard = [
    tank(163,-44,61)+tank(186,-34,47),
    box(165,-41,0,10,12,100,slate)+box(136,-43,100,66,15,7,gold)+
      rail('#adb5bf',2,[195,-36,101],[195,-36,59],[191,-36,55],[188,-36,58])+
      box(160,-22,0,34,23,9,steel)+crate(169,-17,9),
    box(151,-46,0,33,40,44,steel)+box(154,-43,44,26,34,7,slate)+
      [12,20,28,36].map(z=>rail('#223444',3,[184,-40,z],[184,-12,z])).join('')+
      tank(178,10,31),
    tank(169,-41,88)+box(153,-21,0,33,29,25,steel)+box(155,-18,25,27,22,6,slate)
  ][type];
  const caps = [[26,92],[122,104]].map(([x,h])=>
    box(x-1,-67,h-14,14,14,6,type%2?gold:steel)+box(x-2,-68,h-4,16,16,5,slate)).join('');
  const roof = [0,50,100].map(x=>
    rail('#d5dee4',1.8,[x,-49,34],[x+50,-49,52],[x+50,10,52])+
    [10,25,40].map(y=>rail('#617583',1,[x,y-50,34],[x+50,y-50,52])).join('')).join('');
  const pallets = crate(2,44)+crate(21,44)+(type%2 ? crate(20,44,15) : '')+
    box(125,10,0,12,12,2,slate);
  return `<g class="factory-detail">${box(0,-62,-1,189,111,1,slate)}</g>${building}
    <g class="factory-detail">${caps}${roof}${yard}${pallets}
    ${rail('#384859',3,[3,10,6],[148,10,6])}
    ${[0,1,2,3].map(i=>rail('#2b3541',1.6,[19+26*i,10,14],[19+26*i,10,26])).join('')}
    ${[0,1,2,3,4,5].map(i=>rail('#d4ac66',2,[146+i*7,53],[144+i*7,61])).join('')}
    </g>`;
}

// Keep machinery clear of the actual station links and their lamp/crew markers.
export function detailProductionLine(container) {
  const svg=container.querySelector('.hall-svg');
  const shell=svg?.querySelector('.slab-t')?.parentNode;
  if (!shell) return;
  const windows=[...shell.querySelectorAll('.win')];
  let trim='';
  for (const [i,win] of windows.entries()) {
    const {x,y}=win.points.getItem(0);
    const glass = i%4===0 ? '#f0be79' : i%3===0 ? '#879fae' : '#617784';
    trim+=`<g transform="translate(${x} ${y}) matrix(.866 .5 0 1 0 0)">
      <rect width="44" height="24" fill="${glass}" opacity=".67"/>
      <path d="M0 12h44M11 0v24M22 0v24M33 0v24" stroke="#28333c" stroke-width="2"/>
      <path d="M-2 25h48M-15 -19v82" stroke="#526473" stroke-width="3"/>
      <path d="M-15 -12h80" stroke="#97adbb" stroke-width="2"/></g>`;
  }
  trim+=box(-39,12,0,27,34,3,slate)+crate(-34,13,3)+crate(-34,31,3)+crate(-34,26,18);
  const slab=shell.querySelector('.slab-t').points;
  const front=slab.getItem(3);
  const fy=Math.round(front.y*2)+50;
  const right=Math.round(slab.getItem(2).y*2)-fy;
  const hasSpace = [...svg.querySelectorAll('.branch .glow')].every(glow=>
    glow.cx.baseVal.value > 0);
  if (fy>150 && hasSpace) {
    trim+=forklift(-9,fy-68)+crate(53,fy-66)+crate(53,fy-48);
  }
  // The brass edge and the clear lane keep the loading area distinct
  // from real process paths, including branches added in the designer.
  trim+=rail('#485f6c',1.8,[50,fy-9],[right-8,fy-9],[right-8,fy-66]);
  trim+=rail('#c89355',3,[-48,-109,12],[right-7,-109,12],[right-7,-109,60]);
  for(let i=0;i<5;i++)trim+=rail('#697882',2,[right-27+i*5,-110,62],[right-27+i*5,-110,78]);
  trim+=rail('#61737d',1.5,[-39,fy-12],[-39,fy-50],[-22,fy-50]);
  for(let i=0;i<8;i++)trim+=rail('#bc9457',3,[-32+i*9,fy-10],[-26+i*9,fy-19]);
  for (const station of svg.querySelectorAll('.hall-station:not([data-role="handoff"])')) {
    const corner=station.querySelector('.cell-l')?.points.getItem(0);
    if (!corner) continue;
    const length=station.classList.contains('branch')?47:60;
    station.querySelector('.cell-r').insertAdjacentHTML('afterend',
      `<g class="factory-detail" transform="translate(${corner.x} ${corner.y}) matrix(.866 .5 0 1 0 0)">
      <path d="M6 -5h14M6 -9h14M6 -13h14" stroke="#121a21" stroke-width="2" opacity=".55"/>
      <path d="M${length-7} -7h7" stroke="#e1c287" stroke-width="3"/></g>`);
  }
  shell.insertAdjacentHTML('beforeend',`<g class="factory-detail">${trim}</g>`);
}

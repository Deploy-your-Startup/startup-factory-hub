// Floor fixtures use the same units and projection as the shared hall drawing.
export const c=.866;
export const point=(x,y,z=0)=>[(x-y)*c,(x+y)/2-z];
export const at=(...args)=>point(...args).join(' ');
export const ground=`matrix(${c} .5 ${-c} .5 0 0)`;
export const repeat=(count,fn)=>Array.from({length:Math.max(0,count)},(_,i)=>fn(i)).join('');

const steel=['#a0b4c6','#5b7083','#374959'];
const light=['#d7e1ea','#99adbf','#5d7087'];
const dark=['#4a6074','#2f4153','#192535'];
const warning=['#ffce83','#d09243','#966134'];
const line=['var(--ff-accent)','var(--ff-mid)','var(--ff-shade)'];

function block(x,y,z,w,d,h,[top,front,side]=steel) {
  return `<g transform="translate(${at(x,y,z)})">
    <path d="M0 0l${w*c} ${w/2}v-${h}l-${w*c} -${w/2}Z" fill="${front}"/>
    <path d="M${w*c} ${w/2}l${d*c} -${d/2}v-${h}l-${d*c} ${d/2}Z" fill="${side}"/>
    <path d="M0 -${h}l${d*c} -${d/2} ${w*c} ${w/2} -${d*c} ${d/2}Z" fill="${top}"/>
  </g>`;
}
const face=(x,y,z,body)=>`<g transform="translate(${at(x,y,z)}) matrix(${c} .5 0 1 0 0)">${body}</g>`;
const screen=`<rect width="22" height="13" rx="1" fill="#121c28"/>
  <path d="M3 4h15M3 7h8m-8 3h12" stroke="#90d5e0" stroke-width="1.5"/>`;
const slots=`<path d="M0 0h17M0 3h17M0 6h17" stroke="#102033" stroke-width="1.8"/>`;
const stripe=n=>`<path d="${repeat(n,i=>`M${i*8} 0l4 6`)}" stroke="#19232d" stroke-width="3.5"/>`;
function operator(x,y) {
  return `<g transform="translate(${at(x,y)})">
    <ellipse rx="11" ry="5" fill="#101620" opacity=".8"/>
    <path d="M-5 0v-12M3 2v-12" stroke="#273448" stroke-width="5" stroke-linecap="round"/>
    <path d="M-9 -16q0 -9 8 -10Q7 -26 7 -14v6Q0 -4 -9 -9Z" fill="#df9553"/>
    <path d="M-9 -14Q1 -10 6 -14" stroke="#ffe0a2" stroke-width="2" fill="none"/>
    <path d="M4 -18l6 3 3 -5" fill="none" stroke="#65839a" stroke-width="5" stroke-linecap="round"/>
    <circle cy="-27" r="7" fill="#d0aa8d"/><circle cx="4" cy="-27" r="1.3" fill="#1e2732"/>
    <path d="M-9 -29q-1 -11 8 -11Q8 -40 8 -31l4 2Q5 -25 -9 -29" fill="#ffbc5f"/>
    <path d="M-6 -33q1 -6 6 -5" fill="none" stroke="#ffe8ad" stroke-width="2"/>
  </g>`;
}
const arms = `<path d="M0 -13L-7 -41 17 -54 30 -39" stroke="#192633" stroke-width="13" stroke-linejoin="round" fill="none"/>
  <path d="M0 -13L-7 -41 17 -54 30 -39" stroke="#f5b25c" stroke-width="8" fill="none"/>
  <path d="M27 -36v6m6 -6v6" stroke="#d3e4ee" stroke-width="2.5"/>
  <g fill="#283a4a" stroke="#dce8f1" stroke-width="2"><circle cx="-7" cy="-41" r="5"/><circle cx="17" cy="-54" r="4"/></g>`;
function tower(x,y,h,tint) {
  return `<g transform="translate(${at(x,y)})">
    <path d="M-10 0v-${h}h20v${h}q-10 9 -20 0" fill="#4a6378"/>
    <path d="M-7 0v-${h}" stroke="#8da5b7" stroke-width="4"/>
    <path d="M-10 -12q10 9 20 0" fill="none" stroke="${tint}" stroke-width="5"/>
    <ellipse cy="-${h}" rx="10" ry="5" fill="#b9cddd"/>
    <ellipse cy="-${h}" rx="6" ry="3" fill="#5a758a"/>
  </g>`;
}
export function equipment(station,x,y) {
  const role=station.icon;
  let fixture='';
  if (station.role==='handoff') return '';
  if (station.kind==='human' || station.crew==='human' || role==='stamp') {
    fixture=block(-24,-63,0,38,12,43,dark)+block(-24,-63,43,38,12,3,steel)+
      face(-16,-63,39,screen)+operator(-48,-34);
  } else if (role==='build'||role==='wrench') {
    fixture=block(-15,-68,0,22,18,14,dark)+block(-16,-67,14,24,20,3,warning)+
      `<g transform="translate(${at(-3,-74,2)})">${arms}</g>`;
  } else if (role==='flask') {
    fixture=tower(-16,-76,46,'var(--ff-accent)')+tower(8,-76,55,'var(--ff-accent)');
  } else if (role==='scan'||role==='lens'||role==='shield') {
    fixture=block(-30,-60,0,7,10,42,steel)+block(17,-60,0,7,10,42,steel)+
      block(-31,-59,42,56,12,9,light)+block(-27,-60,40,47,5,3,line)+
      face(-11,-59,49,'<path stroke="#304758" stroke-width="4" d="M0 0h15"/>');
  } else {
    fixture=block(-20,-59,0,32,14,42,dark)+block(-20,-59,42,32,14,3,steel)+face(-15,-59,39,screen);
  }
  return `<g transform="translate(${at(x,y)}) scale(.83)" pointer-events="none" class="ff-props">
    <ellipse rx="45" ry="24" fill="#0b0c0d" opacity=".68"/>${fixture}</g>`;
}
export function cabinet(x,y,branch) {
  return `<g transform="translate(${at(x,y)}) scale(${branch ? .78 : 1})" pointer-events="none">
    ${face(-30,25,20,screen)}${face(4,25,16,slots)}
    ${face(24,25,23,'<path stroke="#ffcf75" stroke-width="5" d="M0 0h7"/>')}
    </g>`;
}
export function dock(x,y) {
  return `<g transform="translate(${at(x,y)})">
    ${block(-24,14,0,42,35,3,dark)}
    ${block(-19,12,3,17,17,14,warning)}${block(-1,12,3,17,17,14,steel)}
    ${block(-19,-6,3,17,14,14,light)}${block(-19,12,17,17,17,14,light)}
    ${block(-13,12,31,4,17,1,dark)}
  </g>`;
}
export function rail(x,y,length) {
  const n=Math.floor(length/48);
  return `<g transform="translate(${at(x,y)}) matrix(${c} .5 0 1 0 0)" fill="none">
    <path d="M0 0h${n*48}" stroke="#111922" stroke-width="6"/>
    <path d="M0 -18h${n*48}M0 -9h${n*48}${repeat(n+1,i=>`M${48*i} 0v-19`)}" stroke="#dda85e" stroke-width="2"/>
  </g>`;
}
export function gate(x,y) {
  return `<g transform="translate(${at(x,y)})">
    ${block(-36,4,0,72,16,62,dark)}${block(-38,6,62,76,20,8,warning)}
    ${face(-32,6,69,stripe(8))}
    ${face(-30,4,59,`<rect width="60" height="59" fill="#17191c"/>
    <path d="${repeat(9,i=>`M2 ${i*5+4}h56`)}" stroke="#3f4449" stroke-width="4"/>`)}
  </g>`;
}

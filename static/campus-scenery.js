// The shared renderer owns the layout. Recover its isometric coordinates from
// painted corners so larger floors and different viewBoxes use the same art.
const c = .866;
const ground = `matrix(${c} .5 ${-c} .5 0 0)`;
const plane = y => `matrix(${c} .5 0 -1 ${-c*y} ${y/2})`;
const point = (x,y,z=0) => `${(x-y)*c} ${(x+y)/2-z}`;
const worldX = p => Math.round(p.y + p.x / (2*c));
const worldY = p => Math.round(p.y - p.x / (2*c));
let nextId = 0;

// A strapped crate viewed from the same three sides as the factory roofs.
function crate(x,y,z,w,h,kind) {
  const corner = w*c;
  return `<g transform="translate(${point(x,y,z)})" class="ys-crate ${kind}">
    <path d="M${-corner} 0 l${corner} ${-w/2} ${corner+5} ${w/2+2} ${-corner} ${w/2}Z" fill="#080a0c" opacity=".8"/>
    <path d="M${-corner} 0v${-h}l${corner} ${w/2}v${h}Z" fill="var(--front)"/>
    <path d="M${corner} 0v${-h}l${-corner} ${w/2}v${h}Z" fill="var(--side)"/>
    <path d="M${-corner} ${-h}l${corner} ${-w/2} ${corner} ${w/2} ${-corner} ${w/2}Z" fill="var(--top)"/>
    <path d="M${-corner/2} ${w/4}v${-h}l${corner} ${-w/2}" stroke="#222830" stroke-width="2" opacity=".7" fill="none"/>
  </g>`;
}

function facade(windows, rear, id) {
  return windows.map((win,index) => {
    const x = Math.round(win.points.getItem(0).x/c + rear);
    return `
    <g transform="${plane(rear)}">
      <path d="M${x} 39h44 M${x+22} 40v24" stroke="#1c1e22" stroke-width="2"/>
      <path d="M${x} 63h44" stroke="#f6dbac" stroke-width="1.6" opacity=".48"/>
      <path d="M${x} 39h44v25h-44Z" fill="url(#${id}-glass)"/>
      ${index%2 ? '' : `<path d="M${x-18} 0v83" stroke="#191b20" stroke-width="7"/>
      <path d="M${x-20} 0v83" stroke="#393d43" stroke-width="5"/>`}
    </g>
    <path transform="${ground}" d="M${x} ${rear}h44l8 60h-60Z" fill="url(#${id}-spill)"/>`;
  }).join('');
}

function apron(left,right,front,rear) {
  const length = right-left;
  const studs = Array.from({length:Math.floor(length/90)}, (_,i) =>
    `<path d="M${left+30+90*i} -7h10"/>`).join('');
  return `
    <g transform="${ground}">
      <path d="M${left+6} ${front-15}h${length-19}V${rear+12}" fill="none" stroke="#525961" opacity=".6" stroke-width="1.6"/>
      <path d="M${left+83} ${front-9}h${length-105}" fill="none" stroke="#8a959e" opacity=".45" stroke-width="3" stroke-dasharray="14 14"/>
    </g>
    <g transform="${plane(front)}" fill="none">
      <path d="M${left} 0h${length}" stroke="#484d55" stroke-width="1.5"/>
      <g stroke="#0f1113" stroke-width="6">${studs}</g>
      <g class="ys-studs" stroke="#96acbe" stroke-width="2">${studs}</g>
    </g>
    ${crate(right-49,front-61,0,17,13,'ys-steel')}
    ${crate(right-28,front-61,0,17,13,'ys-steel')}
    ${crate(right-49,front-61,13,16,12,'ys-kraft')}
    ${crate(right-49,front-40,0,17,13,'ys-steel')}`;
}

function conveyor(belt) {
  const a = belt.points.getItem(0), b = belt.points.getItem(1);
  const length = (b.x-a.x)/c;
  const count = Math.max(1,Math.floor(length/210));
  return `<g transform="translate(${a.x} ${a.y})">
    <g transform="${ground}" fill="none">
      <path d="M2 0h${length-4}" stroke="#343a41" stroke-dasharray="2 7" stroke-width="13"/>
      <path d="M0 -8h${length}M0 8h${length}" stroke="#3b424a" stroke-width="1.6"/>
    </g>
    ${Array.from({length:count}, (_,i) => {
      const t = (i+.35)/count;
      return `<g class="ys-cargo" style="--dx:${b.x-a.x}px;--dy:${b.y-a.y}px;--duration:${length/52}s;--delay:${-t*length/52}s"
        transform="translate(${t*(b.x-a.x)} ${t*(b.y-a.y)})">
        ${crate(0,0,0,14,10,i%2 ? 'ys-kraft' : 'ys-ice')}
      </g>`;
    }).join('')}
  </g>`;
}

export function dressFloor(svg) {
  const slab = svg.querySelector('.slab-t'), belt = svg.querySelector('.belt-base');
  if (!slab || !belt || svg.querySelector('.ys-scenery')) return;
  const origin = slab.points.getItem(0), far = slab.points.getItem(2);
  const left = worldX(origin), right = worldX(far), front = worldY(far);
  const rear = worldY(svg.querySelector('.wall-f').points.getItem(0));
  const id = 'yard-art-'+(++nextId);
  belt.insertAdjacentHTML('afterend', `<g class="ys-scenery" aria-hidden="true" pointer-events="none">
    <defs>
      <linearGradient id="${id}-glass" x2="0" y2="1">
        <stop stop-color="#f8c679" stop-opacity=".04"/><stop offset="1" stop-color="#ffe2aa" stop-opacity=".28"/>
      </linearGradient>
      <linearGradient class="ys-spill" id="${id}-spill" x2="0" y2="1">
        <stop stop-color="#ffd69b" stop-opacity=".11"/><stop offset="1" stop-color="#ffd69b" stop-opacity="0"/>
      </linearGradient>
    </defs>
    ${facade([...svg.querySelectorAll('.win')],rear,id)}
    ${apron(left,right,front,rear)}
    ${conveyor(belt)}
  </g>`);
}

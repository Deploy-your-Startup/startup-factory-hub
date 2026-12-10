// The Factory's own rocket, copied from sprowi/factory-rocket.mjs in
// Deploy-your-Startup/startup-factory-template. The page says that visitors see
// this renderer, so change the drawing there first and copy it again.
//
// The rocket on its sled: the workpiece of a run, with everything that happens
// to it. It is drawn once above the hall, in the hall's units, with the sled at
// 0/0. Data attributes on the pallet choose what shows:
//   data-workpiece and data-parts   what it is and the parts it has, by name
//   data-work with data-working     the tool of the station it stands at
//   data-adds with data-working     the parts this station is making
//   data-countdown, data-ignition, data-flight and data-finale   the way out

const SILHOUETTE = 'M0 -64C7 -56 10 -49 10 -44L10 -24L19 -6L10 -10L8 -4L-8 -4L-10 -10L-19 -6L-10 -24L-10 -44C-10 -49 -7 -56 0 -64Z';
// The hull from the bottom up, then what checks and reviews add.
export const hullParts = ['base', 'core', 'top'];
export const rocketParts = [...hullParts, 'fins', 'nose'];
export const ROCKET_BOX = { x: -46, y: -150, w: 92, h: 168 };

const star = (x, y, size, index) => `<path class="spark-star" style="--i:${index}" d="M${x} ${y - size}l${size / 4} ${size * .75} ${size * .75} ${size / 4}-${size * .75} ${size / 4}-${size / 4} ${size * .75}-${size / 4}-${size * .75}-${size * .75}-${size / 4} ${size * .75}-${size / 4}z"/>`;
const sparks = (x, y) => `<g class="sparks" transform="translate(${x} ${y})">${[0, 50, 105, 160, 215, 265, 315].map((turn, index) =>
  `<path transform="rotate(${turn})" style="--i:${index % 3}" d="M0 -4V-17"/>`).join('')}</g>`;

// What a station does to the rocket while it works. The names are the values of look.work.
const tools = {
  scan: `<path class="rig" d="M-40 8V-132h8M40 -8V-132h-8"/><g class="beam"><rect x="-36" y="-10" width="72" height="20"/><path d="M-36 0H36"/></g>`,
  think: star(-34, -112, 13, 0) + star(36, -132, 17, 1) + star(46, -84, 10, 2) + star(-42, -64, 8, 3),
  stamp: `<ellipse class="ring" cx="48" cy="-50" rx="24" ry="13"/><g class="press"><path class="rig-fill" d="M42 -92h12l3 24h-18z"/><circle class="rig-fill" cx="48" cy="-96" r="9"/><path class="rig-dark" d="M31 -68h34v10H31z"/></g>`,
  build: `<g class="arm arm-left"><path class="rig" d="M-54 4V-34L-40 -62L-22 -52"/><circle class="joint" cx="-54" cy="-34" r="4"/><circle class="joint" cx="-40" cy="-62" r="4"/>${sparks(-20, -51)}</g>
    <g class="arm arm-right"><path class="rig" d="M58 -50V-92L40 -104L22 -84"/><circle class="joint" cx="58" cy="-92" r="4"/><circle class="joint" cx="40" cy="-104" r="4"/>${sparks(20, -82)}</g>`,
  test: `<g class="clamp clamp-left"><path class="rig" d="M-60 -58h26"/><path class="rig-fill" d="M-36 -76h7v36h-7z"/></g><g class="clamp clamp-right"><path class="rig" d="M60 -58h-26"/><path class="rig-fill" d="M29 -76h7v36h-7z"/></g>
    <rect class="rig-dark" x="-26" y="-154" width="52" height="18" rx="4"/>${[-15, 0, 15].map((x, index) => `<circle class="probe" style="--i:${index}" cx="${x}" cy="-145" r="4.4"/>`).join('')}`,
  inspect: `<g class="lens"><circle class="lens-glass" r="19"/><path class="rig" d="M13.5 13.5L30 30"/><path class="glint" d="M-10 -5A11 11 0 0 1 -3 -11"/></g>`,
  repair: `<g transform="translate(-36 -38)"><path class="wrench" transform="scale(2) translate(-7 -17)" d="M19.5 7.5a4.5 4.5 0 0 1-6 5L7 19a2 2 0 0 1-3-3l6.5-6.5a4.5 4.5 0 0 1 5-6L13 6l.5 2.5L16 9z"/></g>${sparks(-18, -20)}`,
};

// A board on the launch tower. The page counts it down.
const board = `<g class="board"><path class="rig" d="M43 -128v-8"/><rect class="board-back" x="18" y="-184" width="88" height="48" rx="5"/><path class="board-line" d="M18 -172h88"/><text class="board-top" x="62" y="-175.5" text-anchor="middle">LIFT-OFF</text><text class="board-count" data-count x="62" y="-146" text-anchor="middle">GO</text></g>`;
const puffs = (name, list) => `<g class="${name}">${list.map(([x, y, r], index) => `<circle style="--i:${index};--dx:${x}px;--dy:${y}px" r="${r}"/>`).join('')}</g>`;
// The clouds of a launch roll over the floor: the far half behind the rocket, the near half in front of it.
const tones = ['#f3f1ee', '#cfd4da', '#ffe0c0', '#b4bbc3', '#e2dfdb', '#dde1e6', '#f2d9c2'];
const clouds = Array.from({ length: 30 }, (_, index) => {
  const turn = index * 2.4;
  const reach = 70 + (index * 37) % 120;
  return { x: Math.round(Math.cos(turn) * reach), y: Math.round(Math.sin(turn) * reach * .52), r: 17 + (index * 7) % 19, index };
});
const smoke = (name, list) => `<g class="smoke ${name}">${list.map(({ x, y, r, index }) =>
  `<circle style="--i:${index % 10};--dx:${x}px;--dy:${y}px" fill="${tones[index % tones.length]}" r="${r}"/>`).join('')}</g>`;
const waves = `<g class="waves">${[0, 1, 2].map(index => `<ellipse style="--i:${index}" rx="40" ry="22"/>`).join('')}</g>`;
const embers = `<g class="embers">${Array.from({ length: 18 }, (_, index) =>
  `<circle style="--i:${index % 6};--dx:${Math.round(Math.cos(index * 2.1) * (80 + index * 47 % 110))}px;--dy:${-20 - index * 29 % 120}px" r="${2 + index % 3}"/>`).join('')}</g>`;
// How far up the rocket is at a time from 0 to 1. It starts heavily, so the column grows with it.
const climbAt = time => time ** 2.6;
const heights = Array.from({ length: 34 }, (_, index) => (index + .5) / 34);
const column = `<g class="column">${heights.map((height, index) =>
  `<g style="--f:${height.toFixed(3)};--at:${(height ** (1 / 2.6)).toFixed(3)}"><circle fill="${tones[index % 2]}" r="${15 - index % 3 * 3}" cx="${[-6, 7, -2, 4, 0][index % 5]}"/></g>`).join('')}</g>`;
const lift = [0, .12, .25, .38, .5, .62, .74, .87].map(time =>
  `${time * 100}% { transform: translateY(calc((var(--climb) - var(--sky)) * ${-climbAt(time).toFixed(4)}px)) scale(${time < .4 ? (1 + time * .4).toFixed(3) : `calc(1.16 - (1.16 - var(--far)) * ${((time - .4) / .6).toFixed(3)})`}); }`).join(' ');
const vent = puffs('vent', [[-58, -6, 9], [56, 4, 10], [-46, 14, 8], [64, -14, 8]]);
const burst = (x, y, size, colour, index) => `<g transform="translate(${x} ${y}) scale(${size})"><g class="burst ${colour}" style="--i:${index}">${Array.from({ length: 12 }, (_, ray) =>
  `<path transform="rotate(${ray * 30})" d="M0 ${ray % 2 ? -10 : -14}V${ray % 2 ? -22 : -32}"/>`).join('')}</g></g>`;

export function renderRocket() {
  return `<svg class="pallet-svg" viewBox="${ROCKET_BOX.x} ${ROCKET_BOX.y} ${ROCKET_BOX.w} ${ROCKET_BOX.h}" aria-hidden="true" focusable="false">
    <polygon class="sled-s" points="-29.4,-3 5.2,17 5.2,12 -29.4,-8"/><polygon class="sled-s" points="29.4,3 5.2,17 5.2,12 29.4,-2"/><polygon class="sled-t" points="-5.2,-22 29.4,-2 5.2,12 -29.4,-8"/>
    ${waves}<rect class="trail" x="-3.5" width="7" height="1"/>${column}${vent}${smoke('smoke-far', clouds.filter(({ y }) => y < 0))}
    <g class="twinkle">${star(0, 0, 52, 0)}</g><g class="rocket"><g class="shell"><g transform="translate(0 -4) scale(1.9)">
      <g class="flame"><path class="fire" d="M-8 -5Q-12 12 0 52Q12 12 8 -5Z"/><path class="heat" d="M-6 -5Q-8 8 0 34Q8 8 6 -5Z"/><path class="core" d="M-3.5 -5Q-4 4 0 18Q4 4 3.5 -5Z"/></g>
      <path class="holo" d="${SILHOUETTE}"/>
      <g class="part part-fins"><path class="red" d="M-10 -24L-19 -6L-10 -10Z"/><path class="red" d="M10 -24L19 -6L10 -10Z"/></g>
      <g class="part part-base"><path class="darkp" d="M-6 -10H6L8 -4H-8Z"/><path class="white" d="M-10 -22H10V-10H-10Z"/></g>
      <g class="part part-core"><path class="white" d="M-10 -33.5H10V-21.5H-10Z"/><path class="red" d="M-10 -28H10V-25.5H-10Z"/></g>
      <g class="part part-top"><path class="white" d="M-10 -44.5H10V-33H-10Z"/></g>
      <g class="part part-nose"><path class="red" d="M0 -64C7 -56 10 -49 10 -44L-10 -44C-10 -49 -7 -56 0 -64Z"/><circle class="glass" cx="0" cy="-35" r="4"/></g>
    </g></g></g>
    ${smoke('smoke-near', clouds.filter(({ y }) => y >= 0))}${embers}
    <g class="fireworks">${burst(-104, 30, 1.7, 'gold', 0)}${burst(-40, 128, 1.4, 'mint', 1)}${burst(72, 84, 1.9, 'rose', 2)}</g>
    ${Object.entries(tools).map(([name, drawing]) => `<g class="tool tool-${name}">${drawing}</g>`).join('')}${board}</svg>`;
}

const shows = name => `.pallet[data-working='true'][data-work='${name}'] .tool-${name}`;

export const rocketStyle = `
.pallet { --sky: 76; --far: .52; --lift: 4.4s; position: absolute; z-index: 4; left: var(--x); top: var(--y); width: var(--w); aspect-ratio: 92 / 168; transform: translate(-50%, -89.3%); pointer-events: none; transition: left 620ms cubic-bezier(.22,.74,.24,1), top 620ms cubic-bezier(.22,.74,.24,1); }
/* Where a launched rocket ends: this far below the top edge, and below the button on a phone. */
@container (max-width: 560px) { .pallet { --sky: 235; --far: .7; } }
.pallet[data-staged='true'] { transition: none; }
.pallet-svg { display: block; width: 100%; height: 100%; overflow: visible; }
.pallet .sled-t { fill: #a3aab3; } .pallet .sled-s { fill: #696f78; }
.pallet .holo { fill: #7c98b955; stroke: #c0d7ef; stroke-width: 1.1; stroke-dasharray: 2.5 2; transition: opacity .4s; }
.pallet .white { fill: #f5f0e9; } .pallet .red { fill: #d94843; } .pallet .darkp { fill: #2a2d31; } .pallet .glass { fill: #2a3c55; stroke: #9faab7; stroke-width: 1.4; }
.pallet .rocket { transition: transform 360ms ease, filter 240ms ease; }
.pallet .part { transition: transform .5s cubic-bezier(.3,1.5,.5,1), opacity .25s; }
.pallet .part-base { --from: translateY(10px); } .pallet .part-core { --from: translate(18px, -10px); } .pallet .part-top { --from: translate(-18px, -10px); }
.pallet .part-fins { --from: translateY(12px) scaleX(1.7); } .pallet .part-nose { --from: translateY(-20px); }
${rocketParts.map(part => `.pallet:not([data-parts~='${part}']) .part-${part}`).join(', ')} { opacity: 0; transform: var(--from); }
${rocketParts.map(part => `.pallet[data-working='true'][data-adds~='${part}'] .part-${part}`).join(', ')} { opacity: .45; transform: none; animation: part-fit 1s cubic-bezier(.3,1.2,.5,1) infinite alternate; }
.pallet[data-parts~='base'] .holo { opacity: .5; } .pallet[data-parts~='nose'] .holo { opacity: 0; }
.pallet[data-workpiece='concept'] :is(.white, .red) { fill: #9fbddb; } .pallet[data-workpiece='concept'] .shell { opacity: .8; }
.pallet[data-workpiece='halt'] .rocket { filter: grayscale(1) brightness(.7); transform: rotate(9deg); transform-box: fill-box; transform-origin: 50% 100%; }
.pallet[data-jolt='true'] .shell { animation: rocket-jolt .5s ease-out; }
.pallet .tool { display: none; }
${Object.keys(tools).map(shows).join(', ')} { display: inline; }
.pallet .rig { fill: none; stroke: #d7c7aa; stroke-width: 4; stroke-linecap: round; stroke-linejoin: round; }
.pallet .rig-fill { fill: #d7c7aa; } .pallet .rig-dark { fill: #2a2d31; stroke: #8f846f; } .pallet .joint { fill: #2a2d31; stroke: #d7c7aa; stroke-width: 2; }
.pallet .beam rect { fill: #92e4ba; opacity: .2; } .pallet .beam path { stroke: #b5f3d1; stroke-width: 2.5; }
.pallet .beam { transform: translateY(-64px); animation: tool-scan 1.5s ease-in-out infinite alternate; }
.pallet .spark-star { fill: #ffe0a0; transform-box: fill-box; transform-origin: center; animation: tool-think 1.6s ease-in-out calc(var(--i) * .3s) infinite backwards; }
.pallet .press { transform: translateY(-14px); animation: tool-stamp 1.5s ease-in infinite; }
.pallet .ring { fill: none; stroke: #ffd27b; stroke-width: 2; opacity: 0; transform-box: fill-box; transform-origin: center; animation: tool-ring 1.5s ease-out infinite; }
/* The arms reach for the first part they add. */
.pallet .tool-build { transform: translateY(var(--reach, 0)); }
.pallet[data-adds='base'] { --reach: 26px; } .pallet[data-adds='base core'] { --reach: 14px; } .pallet[data-adds~='top']:not([data-adds~='base']) { --reach: -12px; }
.pallet .arm-left { transform-origin: -54px 4px; animation: tool-arm .9s ease-in-out infinite alternate; }
.pallet .arm-right { transform-origin: 58px -50px; animation: tool-arm .7s ease-in-out infinite alternate-reverse; }
.pallet .sparks path { fill: none; stroke: #ffc454; stroke-width: 2.8; stroke-linecap: round; stroke-dasharray: 10; animation: tool-spark .42s ease-out calc(var(--i) * -.14s) infinite; }
.pallet .clamp-left { animation: tool-clamp 1.1s ease-in-out infinite; } .pallet .clamp-right { --side: -1; animation: tool-clamp 1.1s ease-in-out infinite; }
.pallet .probe { fill: #64dba0; animation: tool-probe 1.5s steps(1) calc(var(--i) * .3s) infinite backwards; }
.pallet .lens { transform: translate(6px, -72px); animation: tool-lens 3.2s ease-in-out infinite; }
.pallet .lens-glass { fill: #a9c5e83d; stroke: #d7c7aa; stroke-width: 4; } .pallet .glint { fill: none; stroke: #f5f7fa; stroke-width: 2; stroke-linecap: round; }
.pallet .wrench { fill: #d7c7aa; stroke: #2a2d31; stroke-width: .6; }
.pallet .tool-repair { transform-origin: -20px -22px; animation: tool-turn .8s ease-in-out infinite alternate; }
.pallet .board { display: none; }
.pallet:is([data-countdown='true'], [data-flight='true']) .board { display: inline; }
.pallet .board-back { fill: #17181a; stroke: #d7c7aa; stroke-width: 1.5; } .pallet .board-line { stroke: #3a3d42; }
.pallet .board-top { fill: #a4a8ae; font: 650 7.5px var(--mono, monospace); letter-spacing: .16em; }
.pallet .board-count { fill: #ffd27b; font: 800 25px var(--mono, monospace); transform-box: fill-box; transform-origin: center; }
.pallet[data-ignition='true'] .board-count { fill: #ffa871; }
.pallet :is(.vent, .smoke) circle { opacity: 0; } .pallet .vent circle { fill: #dfe4ea; }
.pallet .vent { display: none; } .pallet[data-countdown='true'] .vent { display: inline; }
.pallet .vent circle { animation: rocket-vent 1.4s linear calc(var(--i) * -.35s) infinite; }
.pallet .flame { display: none; } .pallet .flame path { transform-box: fill-box; transform-origin: 50% 0; animation: rocket-burn .11s steps(2) infinite; }
.pallet .fire { fill: #ff7a3d; } .pallet .heat { fill: #ffc454; } .pallet .core { fill: #fffaf0; }
.pallet[data-ignition='true'] .flame { transform: scaleY(.55); }
/* The engine lights the floor. */
.pallet::before { content: ''; position: absolute; z-index: -1; left: 50%; top: 89.3%; width: 760%; aspect-ratio: 1.9; transform: translate(-50%, -50%); opacity: 0; background: radial-gradient(closest-side, #ffd9a0d9, #ff9a4d80 28%, #ff7a3d33 58%, transparent); }
.pallet[data-ignition='true']::before { opacity: .6; transform: translate(-50%, -50%) scale(.6); transition: opacity .5s, transform 1.8s; }
.pallet[data-flight='true']::before { animation: rocket-glow 3.4s ease-out both; }
.pallet:is([data-ignition='true'], [data-flight='true']) .flame { display: inline; }
.pallet[data-ignition='true'] .shell { animation: rocket-rumble .13s steps(2) infinite; }
.pallet .trail { display: none; fill: #dfe4ea; opacity: .16; transform: scaleY(calc(var(--sky) - var(--climb))); }
.pallet[data-flight='true'] .trail { display: inline; animation: rocket-trail 1.2s var(--lift) both; }
.pallet[data-flight='true'] .rocket { transform: translateY(calc((var(--climb) - var(--sky)) * -1px)) scale(var(--far)); animation: rocket-lift var(--lift) linear both; }
.pallet[data-flight='true'] .shell { animation: rocket-rumble .13s steps(2) 16; }
.pallet[data-flight='true'] .smoke circle { animation: rocket-smoke 4.6s cubic-bezier(.08,.72,.25,1) calc(var(--i) * .13s) both; }
.pallet .column g { transform: translateY(calc((var(--climb) - var(--sky)) * var(--f) * -1px)); }
.pallet .column circle { opacity: 0; transform-box: fill-box; transform-origin: center; }
.pallet[data-flight='true'] .column circle { animation: rocket-column 2.8s ease-out calc(var(--lift) * var(--at)) both; }
.pallet .waves ellipse { fill: none; stroke: #ffe3c2; stroke-width: 3; vector-effect: non-scaling-stroke; opacity: 0; }
.pallet[data-flight='true'] .waves ellipse { animation: rocket-wave 1.5s ease-out calc(var(--i) * .32s) both; }
.pallet .embers circle { fill: #ffc454; opacity: 0; }
.pallet[data-flight='true'] .embers circle { animation: rocket-ember 1.5s cubic-bezier(.1,.6,.4,1) calc(var(--i) * .22s) both; }
.pallet .twinkle { opacity: 0; transform: translateY(calc((var(--climb) - var(--sky) + 34) * -1px)); }
.pallet .twinkle .spark-star { animation: none; }
.pallet[data-flight='true'] .twinkle { animation: rocket-twinkle 1s ease-out calc(var(--lift) - .15s) both; }
/* The hall shakes with the engine, and the camera pulls back slowly. */
.hall-canvas:has(.pallet[data-ignition='true']) .hall-svg { animation: hall-quake .16s steps(2) infinite; }
.hall-canvas:has(.pallet[data-flight='true']) .hall-svg { animation: hall-quake .16s steps(2) 13; }
.hall-camera:has(.pallet[data-flight='true']) { transition-duration: 2.4s; transition-timing-function: cubic-bezier(.45,0,.3,1); }
.pallet[data-flight='true'] .board { opacity: 0; animation: rocket-board 1.5s both; }
.pallet .fireworks { display: none; transform: translateY(calc((var(--climb) - var(--sky)) * -1px)); }
.pallet[data-finale='fireworks'][data-flight='true'] .fireworks { display: inline; }
.pallet .burst { opacity: .6; }
.pallet[data-flight='true'] .burst { animation: rocket-burst 1.5s cubic-bezier(.1,.7,.3,1) calc(var(--lift) - .2s + var(--i) * .35s) both; }
.pallet .burst path { fill: none; stroke: currentColor; stroke-width: 2.6; stroke-linecap: round; }
.pallet .gold { color: #ffd27b; } .pallet .mint { color: #92e4ba; } .pallet .rose { color: #ffa096; }
@keyframes tool-scan { from { transform: translateY(-122px); } to { transform: translateY(-8px); } }
@keyframes tool-think { 0%, 100% { transform: scale(.3) rotate(-20deg); opacity: .15; } 50% { transform: none; opacity: 1; } }
@keyframes tool-stamp { 0%, 100% { transform: translateY(-14px); } 45% { transform: translateY(-20px); } 60%, 72% { transform: translateY(10px); } }
@keyframes tool-ring { 0%, 59% { transform: scale(.5); opacity: 0; } 62% { transform: scale(.6); opacity: .9; } 100% { transform: scale(1.35); opacity: 0; } }
@keyframes tool-arm { from { transform: rotate(-3deg); } to { transform: rotate(4deg); } }
@keyframes tool-spark { from { stroke-dashoffset: 10; opacity: 1; } to { stroke-dashoffset: -10; opacity: 0; } }
@keyframes tool-clamp { 0%, 100% { transform: translateX(calc(var(--side, 1) * -12px)); } 45%, 60% { transform: translateX(calc(var(--side, 1) * 8px)); } }
@keyframes tool-probe { 0% { fill: #64dba0; } 60%, 100% { fill: #3f444a; } }
@keyframes tool-lens { 0%, 100% { transform: translate(-12px, -104px); } 25% { transform: translate(14px, -86px); } 50% { transform: translate(-10px, -56px); } 75% { transform: translate(12px, -30px); } }
@keyframes tool-turn { from { transform: rotate(-16deg); } to { transform: rotate(14deg); } }
@keyframes part-fit { from { opacity: .15; transform: var(--from); } to { opacity: .55; transform: none; } }
@keyframes rocket-jolt { 20% { transform: translateX(-7px) rotate(-4deg); } 45% { transform: translateX(6px) rotate(3deg); } 70% { transform: translateX(-3px) rotate(-1deg); } }
@keyframes rocket-rumble { 50% { transform: translate(1.6px, -1px); } }
@keyframes rocket-vent { from { transform: translate(0, -2px) scale(.4); opacity: 0; } 25% { opacity: .8; } to { transform: translate(var(--dx), var(--dy)) scale(1.5); opacity: 0; } }
@keyframes rocket-smoke { 0% { transform: scale(.2); opacity: 0; } 10% { opacity: .95; } 55% { opacity: .8; } 100% { transform: translate(var(--dx), var(--dy)) scale(1.9); opacity: 0; } }
@keyframes rocket-lift { ${lift} }
@keyframes rocket-trail { from { opacity: 0; } }
@keyframes rocket-column { 0% { transform: scale(.4); opacity: 0; } 12% { opacity: .85; } 100% { transform: translateX(8px) scale(2.1); opacity: 0; } }
@keyframes rocket-glow { 0% { opacity: .6; transform: translate(-50%, -50%) scale(.6); } 12% { opacity: 1; transform: translate(-50%, -50%); } 55% { opacity: .7; } 100% { opacity: 0; } }
@keyframes rocket-wave { 0% { transform: scale(.4); opacity: .9; } 100% { transform: scale(6.5); opacity: 0; } }
@keyframes rocket-ember { 0% { transform: none; opacity: 0; } 8% { opacity: 1; } 60% { opacity: .9; } 100% { transform: translate(var(--dx), var(--dy)); opacity: 0; } }
@keyframes rocket-twinkle { 0% { opacity: 0; } 35% { opacity: 1; } 100% { opacity: 0; } }
@keyframes rocket-burn { 50% { transform: scale(.86, .74); } }
@keyframes hall-quake { 50% { transform: translate(1.6px, -1.2px); } }
@keyframes rocket-board { 0%, 70% { opacity: 1; } }
@keyframes rocket-burst { 0% { transform: scale(0); opacity: 1; } 60% { opacity: 1; } }
`;

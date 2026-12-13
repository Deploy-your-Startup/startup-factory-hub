// The Factory's own hall renderer, copied from sprowi/factory-hall.mjs in
// Deploy-your-Startup/startup-factory-template. The page says that visitors see
// this renderer, so change the drawing there first and copy it again.

import { ROCKET_BOX, hullParts, renderRocket, rocketParts } from './rocket.mjs';

const C = 0.866;
const iso = (X, Y, Z = 0) => [(X - Y) * C, (X + Y) * 0.5 - Z];
const n = value => Number(value.toFixed(1));
const P = points => points.map(point => iso(...point).map(n).join(',')).join(' ');
const box = (x0, x1, y0, y1, z0, z1, [top, left, right]) =>
  `<polygon class="${left}" points="${P([[x0, y1, z0], [x1, y1, z0], [x1, y1, z1], [x0, y1, z1]])}"/>` +
  `<polygon class="${right}" points="${P([[x1, y0, z0], [x1, y1, z0], [x1, y1, z1], [x1, y0, z1]])}"/>` +
  `<polygon class="${top}" points="${P([[x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]])}"/>`;
const floor = (X, Y, Z = 0, s = 1) => {
  const [x, y] = iso(X, Y, Z);
  return `matrix(${n(C * s)} ${n(0.5 * s)} ${n(-C * s)} ${n(0.5 * s)} ${n(x)} ${n(y)})`;
};
const XI = index => 40 + index * 112;
const BRANCH_Y = 112;

const icons = {
  draft: 'M6 3.5h8l4 4v13H6z M14 3.5V8h4 M9 12h6 M9 15.5h5',
  scan: 'M5 4h12v5 M5 4v16h7 M8 8h5 M8 12h2 M18 17l3 3 M18.5 14a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0',
  stamp: 'M3 19v-1a6 6 0 0 1 10-4 M13 7a3 3 0 1 1-6 0 3 3 0 0 1 6 0 M14 17l2 2 5-6',
  build: 'm8 7-5 5 5 5 M16 7l5 5-5 5 M14 4l-4 16',
  flask: 'M9.5 3.5h5 M10.5 3.5v6L5.5 18.2c-.8 1.4 0 2.3 1.4 2.3h10.2c1.4 0 2.2-.9 1.4-2.3L13.5 9.5v-6 M8 15h8',
  lens: 'M16.5 10.5a6 6 0 1 1-12 0 6 6 0 0 1 12 0 M15 15l5.5 5.5 M8 10.7l1.9 1.9 3.3-3.6',
  shield: 'M12 3.5l7 2.5v5.5c0 4.2-2.8 7.2-7 9-4.2-1.8-7-4.8-7-9V6z M9 12l2.2 2.2L15.2 10',
  wrench: 'M19.5 7.5a4.5 4.5 0 0 1-6 5L7 19a2 2 0 0 1-3-3l6.5-6.5a4.5 4.5 0 0 1 5-6L13 6l.5 2.5L16 9z',
  launch: 'M12 3c3 2.5 4 6 3.5 10h-7C8 9 9 5.5 12 3z M8.5 13 6 17h3 M15.5 13 18 17h-3 M10 19h4',
  stop: 'm8 3 8 0 5 5v8l-5 5H8l-5-5V8z M8 12h8',
  package: 'm3 8 9-5 9 5-9 5z M3 8v9l9 5 9-5V8 M12 13v9',
};
const iconFor = {
  'discovery.research': 'scan', 'sprowi.discovery': 'draft', 'factory.await-selection': 'stamp',
  'feature.prepare': 'draft', 'factory.approval': 'stamp', 'sprowi.feature': 'build',
  'sprowi.plan-review': 'scan', 'sprowi.implement': 'build', 'sprowi.verify': 'flask', 'sprowi.review': 'lens',
  'factory.rework': 'wrench', 'factory.handoff': 'launch', 'factory.stop': 'stop',
};

const crewMarks = {
  human: (x, y) => `<g class="mark" transform="translate(${n(x)} ${n(y)})"><circle cy="-19" r="3.6"/><rect x="-4" y="-14" width="8" height="14" rx="4"/></g>`,
  ai: (x, y) => `<path class="mark" transform="translate(${n(x)} ${n(y - 12)})" d="M0 -7l1.8 5.2 5.2 1.8-5.2 1.8L0 7l-1.8-5.2L-7 0l5.2-1.8z"/>`,
  machine: (x, y) => `<path class="mark" fill-rule="evenodd" transform="translate(${n(x - 7)} ${n(y - 19)}) scale(.9)" d="M8 1.5l1.3 1.8 2.2-.4.4 2.2 1.8 1.3-1 2 1 2-1.8 1.3-.4 2.2-2.2-.4L8 15.3l-1.3-1.8-2.2.4-.4-2.2-1.8-1.3 1-2-1-2 1.8-1.3.4-2.2 2.2.4z M8 5.6a2.4 2.4 0 1 0 0 4.8 2.4 2.4 0 0 0 0-4.8z"/>`,
};
crewMarks.pair = (x, y) => crewMarks.human(x - 4, y) + crewMarks.ai(x + 11, y - 14);
export function crewIcon(crew) {
  return `<svg aria-hidden="true" width="24" height="24" viewBox="-16 -36 38 38" fill="currentColor">${crewMarks[crew](0, 0)}</svg>`;
}


function block(station, X, Y, small, { html, label, short, state, work, working, selected, href, position }) {
  const pad = station.role === 'handoff';
  const w = small ? 54 : 68, d = small ? 40 : 50, h = pad ? 6 : small ? 18 : 26;
  const [px, py] = iso(X + w / 2 - 5, Y - d / 2 + 5, h);
  const [mx, my] = iso(X + w / 2 + 12, Y - 4, 0);
  const [gx, gy] = iso(X, Y, 0);
  const tower = pad ? (() => {
    const [a, b] = iso(X - 26, Y - 20, h);
    return `<path class="pole" d="M${n(a)} ${n(b)}v-74 M${n(a)} ${n(b - 66)}h16 M${n(a)} ${n(b - 42)}h12 M${n(a)} ${n(b - 18)}h12"/>`;
  })() : '';
  return `<a class="hall-station${small ? ' branch' : ''}" data-site="${station.index}" data-role="${station.role}" data-label="${html(label)}" data-state="${state}" data-work="${work}" data-working="${working}" data-selected="${selected}" href="${href}" aria-label="${html(label)}" style="${position}">
    <title>${html(label)}</title>
    <ellipse class="glow" cx="${n(gx)}" cy="${n(gy + 6)}" rx="${small ? 70 : 90}" ry="${small ? 36 : 46}"/>
    <polygon class="plate" points="${P([[X - w / 2 - 10, Y - d / 2 - 10], [X + w / 2 + 10, Y - d / 2 - 10], [X + w / 2 + 10, Y + d / 2 + 10], [X - w / 2 - 10, Y + d / 2 + 10]])}"/>
    ${box(X - w / 2, X + w / 2, Y - d / 2, Y + d / 2, 0, h, ['cell-t', 'cell-l', 'cell-r'])}
    <g transform="${floor(X, Y, h, small ? 1.05 : 1.35)} translate(-12 -12)"><path class="paint" d="${icons[station.look?.icon ?? iconFor[station.uses] ?? 'package']}"/></g>
    ${tower}<path class="pole" d="M${n(px)} ${n(py)}v-20"/><circle class="lamp" cx="${n(px)}" cy="${n(py - 22)}" r="3.6"/>
    <g class="hands">${(crewMarks[station.crew] ?? crewMarks.machine)(mx, my)}</g>
    <g transform="${floor(X - (small ? 26 : 34), Y + (small ? 58 : 84))}"><text class="floor-txt">${html(short.toUpperCase())}</text></g></a>`;
}

function sprowiFigure() {
  return `<ellipse class="sp-shadow" cx="0" cy="0" rx="15" ry="5"/>
    <path class="sp-leg" d="M-6 -3V-19M6 -3V-19"/>
    <path class="sp-boot" d="M-10 -1h8M2 -1h8"/>
    <path class="sp-arm" d="M-11 -42l-6 14"/>
    <rect class="sp-board" x="-25" y="-36" width="15" height="19" rx="2"/><rect class="sp-clip" x="-20.5" y="-38" width="6" height="3.5" rx="1"/>
    <path class="sp-lines" d="M-22 -30h9M-22 -26h9M-22 -22h6"/>
    <path class="sp-body" d="M-12 -18Q-13 -45 0 -47Q13 -45 12 -18Z"/>
    <path class="sp-vest" d="M-12 -18L-11.5 -38L-5 -45.5L-3 -18ZM12 -18L11.5 -38L5 -45.5L3 -18Z"/>
    <path class="sp-stripe" d="M-11.8 -28H-3.4M3.4 -28H11.8"/>
    <path class="sp-arm" d="M11 -42l7 13"/><circle class="sp-hand" cx="18.4" cy="-28.2" r="3.2"/>
    <circle class="sp-head" cx="0" cy="-60" r="12"/>
    <circle class="sp-eye" cx="-4.2" cy="-59.5" r="1.7"/><circle class="sp-eye" cx="4.2" cy="-59.5" r="1.7"/>
    <path class="sp-smile" d="M-4 -54.5Q0 -51.5 4 -54.5"/>
    <path class="sp-helmet" d="M-12.5 -64.5A12.5 12 0 0 1 12.5 -64.5Z"/><rect class="sp-brim" x="-15.5" y="-66" width="31" height="3.6" rx="1.8"/>
    <path class="sp-stem" d="M0 -76.5V-85"/>
    <path class="sp-leaf" d="M0 -82Q-9 -89 -11 -80Q-4 -77 0 -82Z"/><path class="sp-leaf-r" d="M0 -84.5Q6 -94 11 -88Q6 -82.5 0 -84.5Z"/>`;
}

const workpieceParts = { plan: [], assembly: hullParts };

// Short names on the floor start right of the station and floor paths leave the
// belt right after them. workOf names what moves at the
// rocket while a station works; working is true while the selected one does.
export function renderHallScene(scene, { html, labelOf, shortOf, stateOf, workOf = () => 'none', selected, hrefOf, workpiece, parts = workpieceParts[workpiece] ?? rocketParts, adds = [], working = false, flight, finale = 'liftoff', live, name, sign = 'Startup works' }) {
  const route = scene.spine.length ? scene.spine : [scene.entry];
  const onRoute = new Set(route.map(station => station.id));
  const branches = [...scene.stations.values()].filter(station => !onRoute.has(station.id));
  const last = XI(route.length - 1);
  const positions = new Map(route.map((station, index) => [station.id, XI(index)]));
  const targets = station => Object.values(station.on ?? {}).map(edge => edge.to);
  const branchX = new Map();
  for (const station of branches) {
    const linked = route.filter(main => targets(main).includes(station.id) || targets(station).includes(main.id))
      .map(main => positions.get(main.id));
    let X = station.role === 'stop' || !linked.length ? last : linked.reduce((a, b) => a + b, 0) / linked.length;
    while ([...branchX.values()].some(other => Math.abs(other - X) < 96)) X += 104;
    branchX.set(station.id, X);
  }
  const L = -50, R = Math.max(last, ...branchX.values()) + 90, B = -120, Fr = branchX.size ? BRANCH_Y + 84 : 120;

  const exit = main => {
    const X = positions.get(main.id);
    const width = shortOf(main).length * 7.9;
    return Math.min(X + 70, Math.max(X + 8, X - 26 + width));
  };
  const edgeMarks = [...scene.edges.values()].map(({ key, source, target }) => {
    const taken = scene.travelled.has(key);
    const attributes = `data-edge="${key}" data-taken="${taken}"`;
    const from = positions.get(source.id), to = positions.get(target.id);
    if (from !== undefined && to !== undefined) {
      if (route.indexOf(target) === route.indexOf(source) + 1)
        return `<polyline class="belt-run" ${attributes} points="${P([[from, 12, 2], [to, 12, 2]])}"/>`;
      const a = exit(source), b = exit(target);
      return `<polyline class="path" ${attributes} points="${P([[a, 30], [a, 62], [b, 62], [b, 30]])}"/>`;
    }
    if (from !== undefined) {
      const X = exit(source), bx = branchX.get(target.id);
      return `<polyline class="path" ${attributes} points="${P([[X, 30], [X, BRANCH_Y - 40], [bx + 8, BRANCH_Y - 40], [bx + 8, BRANCH_Y - 22]])}"/>`;
    }
    if (to !== undefined) {
      const X = exit(target) + (targets(target).includes(source.id) ? 14 : 0), bx = branchX.get(source.id);
      return `<polyline class="path back" ${attributes} points="${P([[bx - 10, BRANCH_Y - 22], [bx - 10, BRANCH_Y - 52], [X, BRANCH_Y - 52], [X, 30]])}"/>`;
    }
    return `<polyline class="path" ${attributes} points="${P([[branchX.get(source.id) + 46, BRANCH_Y + 6], [branchX.get(target.id) - 34, BRANCH_Y + 6]])}"/>`;
  }).join('');

  const windows = Array.from({ length: Math.max(0, Math.floor((R - L - 60) / 80)) }, (_, index) => {
    const a = L + 50 + index * 80;
    return `<polygon class="win" points="${P([[a, -112, 64], [a + 44, -112, 64], [a + 44, -112, 40], [a, -112, 40]])}"/>`;
  }).join('');
  const chimney = X => `${box(X - 10, X + 10, -124, -106, 84, 136, ['chim-t', 'chim-f', 'chim-r'])}
    <g class="steam" transform="translate(${iso(X, -115, 136).map(n).join(' ')})"><circle r="8"/><circle r="8"/><circle r="8"/></g>`;
  const [hx, hy] = iso(-10, -54, 196), [ax, ay] = iso(-10, -118, 196), [bx, by] = iso(-10, -118, 84);
  const stars = Array.from({ length: 40 }, (_, index) =>
    `<circle class="star" cx="${(index * 223) % 1400 - 100}" cy="${-60 - ((index * 137) % 360)}" r="${index % 5 ? 0.9 : 1.5}"/>`).join('');

  const left = iso(L, Fr)[0] - 12, right = iso(R, B)[0] + 12;
  const top = hy - 12, bottom = iso(R, Fr, -14)[1] + 12;
  const width = right - left, height = bottom - top;
  const percent = ([x, y]) => `--x:${((x - left) / width * 100).toFixed(3)}%;--y:${((y - top) / height * 100).toFixed(3)}%;--climb:${n(y - top)}`;
  const anchor = station => positions.has(station.id)
    ? iso(positions.get(station.id), 12, 2) : iso(branchX.get(station.id), BRANCH_Y - 15, 2);
  const stationMarks = [...route, ...branches].map((station, index) => block(station,
    positions.get(station.id) ?? branchX.get(station.id), positions.has(station.id) ? -44 : BRANCH_Y, !positions.has(station.id), {
      html, label: labelOf(station), short: shortOf(station), state: stateOf(station), selected: station === selected,
      work: workOf(station), working: working && station === selected,
      href: hrefOf(station), position: `${percent(anchor(station))};--n:${index}`,
    })).join('');
  const pallet = selected ?? route[0];

  const svg = `<svg class="hall-svg${live ? ' live' : ''}" viewBox="${[left, top, width, height].map(n).join(' ')}" focusable="false">
    <g aria-hidden="true">${stars}
    ${box(L, R, B, Fr, -14, 0, ['slab-t', 'slab-s', 'slab-r'])}
    ${box(L, R, B, -112, 0, 84, ['wall-t', 'wall-f', 'wall-r'])}${windows}
    ${chimney(170)}${chimney(Math.max(330, R - 220))}
    ${box(-30, last - 20, 0, 24, -2, 2, ['belt-t', 'belt-s', 'belt-s'])}
    <polyline class="belt-base" points="${P([[-30, 12, 2], [last - 20, 12, 2]])}"/>
    ${edgeMarks}</g>
    ${stationMarks}
    <g class="sign" aria-hidden="true"><path class="pole" d="M${n(bx)} ${n(by)}V${n(ay)} L${n(hx)} ${n(hy)}"/>
      <g class="swing" style="transform-origin:${n(hx)}px ${n(hy)}px"><path class="chain" d="M${n(hx)} ${n(hy)}L${n(hx - 80)} ${n(hy + 18)}M${n(hx)} ${n(hy)}L${n(hx + 80)} ${n(hy + 18)}"/>
      <rect x="${n(hx - 96)}" y="${n(hy + 18)}" width="192" height="48" rx="4"/>
      <text class="big" x="${n(hx)}" y="${n(hy + 41)}" text-anchor="middle">${html(sign.toUpperCase())}</text>
      <text class="small" x="${n(hx)}" y="${n(hy + 56)}" text-anchor="middle">${html(String(name ?? '').toUpperCase().slice(0, 34))}</text></g></g>
  </svg>`;
  const palletMark = `<div class="pallet" aria-hidden="true" data-pallet data-flight="${flight}" data-finale="${finale}" data-workpiece="${workpiece}" data-parts="${parts.join(' ')}" data-adds="${adds.join(' ')}" data-work="${workOf(pallet)}" data-working="${working}" style="${percent(anchor(pallet))};--w:${(ROCKET_BOX.w / width * 100).toFixed(3)}%">${renderRocket()}</div>`;
  return { markup: svg + palletMark, ratio: `${n(width)}/${n(height)}`, aspect: (width / height).toFixed(4) };
}

// A small steaming works: a sawtooth hall with two chimneys and, in front of
// it, a belt with one block per station of the workshop's line. Visited
// stations are lit. Drawn around the floor origin in the hall's units.
const fit = (text, max) => text.length > max ? `${text.slice(0, max - 1)}…` : text;

export function miniFactory(stations) {
  const teeth = [0, 1, 2].map(index => {
    const x0 = index * 50, x1 = x0 + 50;
    return `<polygon class="mf-glass" points="${P([[x1, -50, 34], [x1, 10, 34], [x1, 10, 52], [x1, -50, 52]])}"/>` +
      `<polygon class="mf-roof" points="${P([[x0, -50, 34], [x1, -50, 52], [x1, 10, 52], [x0, 10, 34]])}"/>` +
      `<polygon class="mf-gable" points="${P([[x0, 10, 34], [x1, 10, 52], [x1, 10, 34]])}"/>`;
  }).join('');
  const windows = [0, 1, 2, 3].map(index => {
    const a = 12 + index * 26;
    return `<polygon class="mf-window" points="${P([[a, 10, 26], [a + 14, 10, 26], [a + 14, 10, 14], [a, 10, 14]])}"/>`;
  }).join('');
  const chimney = (x, y, high, delay) => box(x, x + 12, y, y + 12, 0, high, ['mf-chim-t', 'mf-chim-f', 'mf-chim-r']) +
    `<g class="mf-steam" transform="translate(${iso(x + 6, y + 6, high).map(n).join(' ')})">${[0, 1, 2].map(puff =>
      `<circle r="6" style="animation-delay:${n(delay + puff * 1.2)}s"/>`).join('')}</g>`;
  const step = 176 / Math.max(1, stations.length);
  const blocks = stations.map((state, index) => {
    const x = 8 + step * index + step / 2;
    return `<g class="mf-block" data-state="${state}">${box(x - 6, x + 6, 26, 38, 3, 12, ['mf-cell-t', 'mf-cell-l', 'mf-cell-r'])}</g>`;
  }).join('');
  const [px, py] = iso(196, 50, 0);
  return `${chimney(26, -66, 92, 0)}${chimney(122, -66, 104, 1.8)}
    ${box(0, 150, -50, 10, 0, 34, ['mf-wall-t', 'mf-wall-f', 'mf-wall-r'])}${windows}
    <polygon class="mf-gate" points="${P([[118, 10, 22], [140, 10, 22], [140, 10, 0], [118, 10, 0]])}"/>
    ${teeth}
    ${box(0, 190, 24, 40, 0, 3, ['mf-belt-t', 'mf-belt-s', 'mf-belt-s'])}
    <polyline class="mf-belt-run" points="${P([[2, 32, 3], [188, 32, 3]])}"/>
    ${blocks}
    <path class="mf-pole" d="M${n(px)} ${n(py)}v-30"/><circle class="mf-lamp" cx="${n(px)}" cy="${n(py - 32)}" r="4.2"/>`;
}

// The Factory overview: one floor like the hall's, with every workshop as a
// small works along a central belt, Discovery first, the way stations stand
// along the line in a hall. Each works links into its hall and carries its
// name painted on the floor in front of it.
export function renderFactoryFloor(workshops, { html, title }) {
  const S = 0.62;           // works are drawn at this scale on the floor
  const SPACING = 210;       // floor units between neighbouring works
  const ROWS = [-150, 64];   // behind and in front of the belt
  const BELT = [-46, -28];
  const columns = Math.max(3, Math.ceil(workshops.length / 2));
  const lastX = (columns - 1) * SPACING;
  const L = -90, R = lastX + 210, B = -270, Fr = 196;
  const plots = workshops.map((workshop, index) => {
    const X = Math.floor(index / 2) * SPACING, Y = ROWS[index % 2];
    const [ox, oy] = iso(X, Y, 0);
    const gate = X + 80 * S;
    const path = index % 2 === 0
      ? P([[gate, Y + 10 * S, 0], [gate, BELT[0], 0]])
      : P([[X + 60 * S, BELT[1], 0], [X + 60 * S, Y - 50 * S, 0]]);
    return `<polyline class="floor-path" points="${path}"/>
    <a class="campus-plot" href="${workshop.href}" data-state="${workshop.status}" data-workflow="${workshop.hubWorkflow ?? ''}" aria-label="${html(workshop.label)}, ${html(workshop.statusLabel)}">
      <title>${html(workshop.label)} · ${html(workshop.statusLabel)}</title>
      <polygon class="plate" points="${P([[X - 26, Y - 92 * S - 16, 0], [X + 214 * S, Y - 92 * S - 16, 0], [X + 214 * S, Y + 92, 0], [X - 26, Y + 92, 0]])}"/>
      <g class="mf-factory" transform="translate(${n(ox)} ${n(oy)}) scale(${S})">${miniFactory(workshop.stations)}</g>
      <g transform="${floor(X - 8, Y + 62)}"><text class="floor-txt">${html(fit(workshop.label.toUpperCase(), 17))}</text></g>
      <g transform="${floor(X - 8, Y + 80)}"><text class="floor-sub">${html(workshop.statusLabel.toUpperCase())}</text></g>
    </a>`;
  }).join('');
  const windows = Array.from({ length: Math.max(0, Math.floor((R - L - 60) / 80)) }, (_, index) => {
    const a = L + 50 + index * 80;
    return `<polygon class="win" points="${P([[a, B + 8, 64], [a + 44, B + 8, 64], [a + 44, B + 8, 40], [a, B + 8, 40]])}"/>`;
  }).join('');
  const [hx, hy] = iso(-40, B + 60, 150), [ax, ay] = iso(-40, B, 150), [bx, by] = iso(-40, B, 84);
  const stars = Array.from({ length: 50 }, (_, index) =>
    `<circle class="star" cx="${(index * 223) % 1800 - 300}" cy="${-260 - ((index * 137) % 300)}" r="${index % 5 ? 0.9 : 1.5}"/>`).join('');
  const left = iso(L, Fr)[0] - 12, right = iso(R, B)[0] + 12;
  const top = Math.min(hy - 12, iso(L, B, 84)[1] - 20), bottom = iso(R, Fr, -14)[1] + 12;
  return `<svg class="hall-svg campus-svg" viewBox="${[left, top, right - left, bottom - top].map(n).join(' ')}" role="group" aria-label="${html(title)} floor">
    <g aria-hidden="true">${stars}
    ${box(L, R, B, Fr, -14, 0, ['slab-t', 'slab-s', 'slab-r'])}
    ${box(L, R, B, B + 8, 0, 84, ['wall-t', 'wall-f', 'wall-r'])}${windows}
    ${box(-60, lastX + 180, BELT[0], BELT[1], 0, 3, ['belt-t', 'belt-s', 'belt-s'])}
    <polyline class="belt-base" points="${P([[-60, (BELT[0] + BELT[1]) / 2, 3], [lastX + 180, (BELT[0] + BELT[1]) / 2, 3]])}"/></g>
    ${plots}
    <g class="sprowi-floor" aria-hidden="true" transform="translate(${iso(L + 28, Fr - 24).map(n).join(' ')}) scale(0.56)">${sprowiFigure()}</g>
    <g class="sign" aria-hidden="true"><path class="pole" d="M${n(bx)} ${n(by)}V${n(ay)} L${n(hx)} ${n(hy)}"/>
      <g class="swing" style="transform-origin:${n(hx)}px ${n(hy)}px"><path class="chain" d="M${n(hx)} ${n(hy)}L${n(hx - 80)} ${n(hy + 18)}M${n(hx)} ${n(hy)}L${n(hx + 80)} ${n(hy + 18)}"/>
      <rect x="${n(hx - 104)}" y="${n(hy + 18)}" width="208" height="48" rx="4"/>
      <text class="big" x="${n(hx)}" y="${n(hy + 41)}" text-anchor="middle">STARTUP FACTORY</text>
      <text class="small" x="${n(hx)}" y="${n(hy + 56)}" text-anchor="middle">${html(String(title ?? '').toUpperCase().slice(0, 34))}</text></g></g>
  </svg>`;
}

import {renderHallScene} from './vendor/dys/hall.mjs';

const element = id => document.getElementById(id);
const escape = text => String(text).replace(/[&<>"']/g, char => '&#' + char.charCodeAt(0) + ';');
let current;
let activeHall = null;
const starting = new Set();

function orderStatus(hall) {
  const section = element('portfolio-order'), start = element('portfolio-start');
  section.hidden = !hall.order;
  if (hall.order) {
    element('portfolio-order-title').textContent = hall.order.title;
    element('portfolio-order-revision').textContent = 'Git-Stand ' + hall.order.revision.slice(0, 8);
  }
  const receipt = hall.receipt, status = element('portfolio-receipt');
  start.disabled = starting.has(hall.name) || receipt?.outcome === 'running';
  if (starting.has(hall.name)) status.textContent = 'Windmill startet die Vorprüfung …';
  else if (!receipt) status.textContent = hall.order ? 'Windmill prüft den Auftrag und die Startup-Schnittstelle.' : 'Für diese Halle ist noch kein Auftrag vorbereitet.';
  else if (receipt.outcome === 'running') status.textContent = 'Vorprüfung läuft in Windmill …';
  else if (receipt.outcome === 'ready') {
    const next = hall.line.stations[receipt.next];
    status.textContent = 'Vorprüfung bestanden · ' + receipt.checks.join(', ') +
      '. Nächste Station: ' + (next?.label || receipt.next) + '. ' +
      (next?.uses === 'sprowi.plan-review' ? 'Das Sprowi-Planreview ist noch nicht angebunden.' : 'Die Vorprüfung endet hier.');
  } else status.textContent = 'Vorprüfung gestoppt · ' + receipt.findings.join(' · ');
}


function showLine(title, line, source, receipt) {
  const dialog = element('portfolio-line');
  const stations = new Map(Object.entries(line.stations).map(([id, s], index) =>
    [id, {...s, id, index: index + 1, role: s.uses === 'factory.stop' ? 'stop' : s.uses === 'factory.handoff' ? 'handoff' : 'station'}]));
  const spine = line.spine.map(id => stations.get(id)), edges = new Map();
  for (const from of stations.values()) {
    for (const [outcome, edge] of Object.entries(from.on)) {
      const key = from.id + ':' + outcome;
      edges.set(key, {key, source: from, target: stations.get(edge.to)});
    }
  }
  const travelled = new Set(receipt ? [receipt.station + ':' + receipt.outcome] : []);
  const scene = {stations, spine, edges, travelled, entry: stations.get(line.entry)};
  element('portfolio-line-title').textContent = title;
  element('portfolio-source').textContent = source;
  const hall = element('portfolio-hall');
  const rendered = renderHallScene(scene, {
    html: escape, labelOf: s => s.label, shortOf: s => s.id, hrefOf: s => '#portfolio-station-' + s.index,
    stateOf: s => receipt?.station === s.id ? (receipt.outcome === 'ready' ? 'passed' : 'failed') : 'pending',
    selected: stations.get(receipt?.next ?? line.entry), workpiece: 'plan', parts: [], live: false,
    name: title, sign: 'Startup Factory'
  });
  hall.innerHTML = rendered.markup;
  hall.style.setProperty('--scene-ratio', rendered.ratio);
  const detail = element('portfolio-station');
  function select(s) {
    const targets = Object.entries(s.on).map(([result, edge]) => result + ' → ' + stations.get(edge.to).label);
    detail.textContent = [s.label, s.uses, ...targets].join(' · ');
  }
  for (const link of hall.querySelectorAll('a[data-site]')) {
    link.onclick = e => { e.preventDefault(); select([...stations.values()][Number(link.dataset.site) - 1]); };
  }
  select(stations.get(receipt?.next ?? line.entry));
  element('portfolio-order').hidden = true;
  element('portfolio-standard-order').hidden = true;
  element('portfolio-receipt').textContent = '';
  dialog.showModal();
}

export function portfolioPlots(portfolio) {
  current = portfolio;
  const viewed = portfolio?.halls.find(hall => hall.name === activeHall);
  if (viewed && element('portfolio-line').open) orderStatus(viewed);
  element('portfolio-workshop').hidden = !portfolio;
  if (!portfolio) return [];
  element('portfolio-ideas').textContent = 'Ideenwerkstatt · ' + portfolio.ideas.length + ' Ideen';
  element('portfolio-ideas').onclick = () => {
    const list = element('portfolio-idea-list');
    const unassigned = portfolio.ideas.filter(idea => !idea.target).length;
    element('portfolio-idea-count').textContent = portfolio.ideas.length + ' Ideen' + (unassigned ? ' · ' + unassigned + ' ohne Zuordnung' : '');
    list.replaceChildren(...portfolio.ideas.map(idea => {
      const row = document.createElement('li');
      row.textContent = idea.title;
      if (idea.target) {
        const meta = document.createElement('small');
        meta.textContent = idea.target === 'new-startup' ? 'Neues Startup' : idea.target;
        row.append(meta);
      }
      return row;
    }));
    element('portfolio-ideas-dialog').showModal();
    list.scrollTop = 0;
  };
  element('portfolio-discovery').onclick = () => {
    activeHall = null;
    showLine('Ideenwerkstatt', portfolio.discovery, 'Portfolio · discovery');
  };
  return portfolio.halls.map(hall => ({
    id: 'portfolio:' + hall.name, label: hall.name, portfolio: true, href: '#portfolio-' + hall.name,
    status: 'pending', statusLabel: 'Produktionsstrecke ansehen', orders: 0,
    stations: Object.keys(hall.line.stations).map(() => 'pending')
  }));
}

export function openPortfolioHall(name, startOrder, openOrder) {
  activeHall = name;
  const hall = current.halls.find(item => item.name === name);
  showLine(name, hall.line, hall.source + ' · factory.yaml · feature', hall.receipt);
  orderStatus(hall);
  const standard = element('portfolio-standard-order');
  standard.hidden = !openOrder;
  standard.onclick = () => { element('portfolio-line').close(); openOrder(); };
  element('portfolio-start').onclick = async () => {
    if (!hall.order || starting.has(name)) return;
    starting.add(name);
    orderStatus(hall);
    try {
      const receipt = await startOrder(name, hall.order.key);
      const updated = current.halls.find(item => item.name === name);
      if (updated) updated.receipt = receipt;
      starting.delete(name);
      if (updated && activeHall === name) orderStatus(updated);
    } catch (error) {
      starting.delete(name);
      if (activeHall === name) {
        orderStatus(hall);
        element('portfolio-receipt').textContent = error.message;
      }
    }
  };
}

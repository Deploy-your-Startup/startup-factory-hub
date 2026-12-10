import {renderHallScene} from './vendor/dys/hall.mjs';

const element = id => document.getElementById(id);
const escape = text => String(text).replace(/[&<>"']/g, char => '&#' + char.charCodeAt(0) + ';');
let current;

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
  element('portfolio-receipt').textContent = receipt
    ? 'Vorprüfung ' + (receipt.outcome === 'ready' ? 'bestanden' : 'gestoppt') + ' · ' +
      receipt.revision.slice(0, 8) + ' · ' + [ ...receipt.checks, ...receipt.findings ].join(' · ')
    : '';
  dialog.showModal();
}

export function portfolioPlots(portfolio) {
  current = portfolio;
  element('portfolio-workshop').hidden = !portfolio;
  if (!portfolio) return [];
  element('portfolio-ideas').textContent = 'Ideenwerkstatt · ' + portfolio.ideas.length + ' Ideen';
  element('portfolio-ideas').onclick = () => {
    const list = element('portfolio-idea-list');
    list.replaceChildren(...portfolio.ideas.map(idea => {
      const row = document.createElement('li');
      const target = idea.target === 'new-startup' ? 'Neues Startup' : idea.target || 'Ziel offen';
      row.textContent = idea.title + ' · ' + target;
      return row;
    }));
    element('portfolio-ideas-dialog').showModal();
  };
  element('portfolio-discovery').onclick = () => showLine('Ideenwerkstatt', portfolio.discovery, 'Portfolio · discovery');
  return portfolio.halls.map(hall => ({
    id: 'portfolio:' + hall.name, label: hall.name, portfolio: true, href: '#portfolio-' + hall.name,
    status: 'pending', statusLabel: 'Produktionsstrecke ansehen', orders: 0,
    stations: Object.keys(hall.line.stations).map(() => 'pending')
  }));
}

export function openPortfolioHall(name) {
  const hall = current.halls.find(item => item.name === name);
  showLine(name, hall.line, hall.source + ' · factory.yaml · feature', hall.receipt);
}

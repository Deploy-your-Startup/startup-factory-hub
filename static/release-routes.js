// Display the resolved graph and recorded decisions separately. A configured
// edge is not evidence that the worker actually took it.
const outcomes = new Map(Object.entries({
  clean:'Konfliktfrei', conflict:'Konflikt erkannt', failed:'Prüfung fehlgeschlagen',
  matched:'Passende Datei geändert', unmatched:'Keine passende Datei geändert',
  selection_required:'Manuelle Auswahl erforderlich',
  called:'Linie aufgerufen', started:'Integrationslauf gestartet', completed:'Integrationslauf abgeschlossen',
}));
const operations = new Map(Object.entries({
  git_merge:'Git-Prüfung', changed_files:'Geänderte Dateien', workflow:'Integrationslinie',
}));

export function outcomeLabel(outcome, uses) {
  if (outcome === 'failed' && uses === 'workflow') return 'Integration fehlgeschlagen';
  return outcomes.get(outcome) ?? outcome;
}

function element(tag, value) {
  const node = document.createElement(tag);
  if (value) node.textContent = value;
  return node;
}

function destination(target) {
  if (target === 'complete') return 'Ergebnis abschließen';
  if (target === 'stop') return 'Auslieferung stoppen';
  return element('code', target);
}

function routes(station, legacy = false) {
  const list = element('dl');
  for (const [outcome, target] of Object.entries(station.next)) {
    const row = element('div');
    const route = element('dd');
    route.append(legacy && target === 'integration' ? 'Integrationslauf starten' : destination(target));
    const custom = station.uses==='workflow' && station.workflow!=='integration';
    row.append(element('dt', custom ? (outcome==='completed'?'Linie abgeschlossen':'Linie fehlgeschlagen') : outcomeLabel(outcome, station.uses)), route);
    list.append(row);
  }
  return list;
}

export function showReleasePolicy(config) {
  const graph = config?.routing;
  const legacy = config?.release_check;
  document.getElementById('linked-lines-release-policy').hidden = !graph && !legacy;
  document.getElementById('release-policy-title').textContent =
    graph ? 'Wege vor der Auslieferung' : 'Git-Prüfung vor der Auslieferung';
  const container = document.getElementById('release-policy-routes');
  container.replaceChildren();
  if (!graph) {
    if (legacy) container.append(routes(legacy, true));
    return;
  }
  // Start at the configured entry even if the API serializes keys alphabetically.
  showBlock(container,graph,graph);
  for (const [name,block] of Object.entries(graph.workflows || {})) {
    const title = element('h3',block.label || name);
    if (block.label) title.append(' · ',element('code',name));
    container.append(title);
    showBlock(container,block,graph);
  }
}

function showBlock(container,graph,root) {
  const stations = new Map(Object.entries(graph.stations));
  const order = new Set([graph.start]);
  for (const id of order) {
    const station = stations.get(id);
    const section = element('section');
    const heading = element('h4');
    if (id === graph.start) heading.append(element('span', 'Start'));
    const call = station.uses==='workflow' && station.workflow!=='integration';
    const target = call && root.workflows?.[station.workflow];
    heading.append(element('code', id), call ? '→ '+(target?.label || station.workflow) : operations.get(station.uses) ?? station.uses);
    section.append(heading);
    if (station.paths?.length) section.append(element('code', station.paths.join(', ')));
    section.append(routes(station));
    container.append(section);
    for (const target of Object.values(station.next)) {
      if (stations.has(target)) order.add(target);
    }
  }
}

export function showReleaseSteps(decision) {
  const list = document.getElementById('run-release-steps');
  list.hidden = !decision.steps?.length;
  list.replaceChildren(...(decision.steps || []).map(step => {
    const entry = element('li');
    const custom = step.workflow && step.workflow!=='integration';
    const caption = custom && step.outcome==='completed' ? 'Linie abgeschlossen' :
      custom && step.outcome==='failed' ? 'Aufruf fehlgeschlagen' : outcomeLabel(step.outcome, step.uses);
    if (step.line) entry.append(element('code',step.line),' / ');
    entry.append(element('code', step.station), ' · ', caption);
    if (step.outcome !== 'started') entry.append(' → ', destination(step.target));
    if (step.summary && step.summary !== decision.summary) entry.append(element('p', step.summary));
    if (step.matches?.length) {
      const details = element('details');
      details.append(element('summary', 'Passende Dateien (' + step.matches.length + ')'));
      const files = element('ul');
      for (const path of step.matches) {
        const file = element('li');
        file.append(element('code', path));
        files.append(file);
      }
      details.append(files);
      entry.append(details);
    }
    return entry;
  }));
}

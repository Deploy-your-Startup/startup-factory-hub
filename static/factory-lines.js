// One startup can declare several lines in factory.yaml. The browser keeps the
// choice per factory. Orders and process changes always name their line.
export const FEATURE = 'feature';
const key = id => 'factory-line:' + id;

export function chooseLine(factoryId, workflow) {
  sessionStorage.setItem(key(factoryId), workflow || FEATURE);
}

// An opened order shows the line it was started on, not the last selection.
export function lineOf(factory, workflow) {
  if (!factory?.lines) return factory;
  const wanted = workflow || sessionStorage.getItem(key(factory.id));
  const line = factory.lines.find(item => item.workflow === wanted);
  return line ? {...line, lines:factory.lines} : factory;
}

export const runLine = run => run?.configuration?.flow?.workflow_id || FEATURE;

export function lineName(factory) {
  const name = factory?.configuration?.name || factory?.effective?.name;
  const workflow = factory?.workflow || FEATURE;
  if (workflow === FEATURE && (!name || name === 'Startup Factory')) return 'Standard line';
  return name || workflow;
}

export function lineQuery(workflow) {
  return workflow && workflow !== FEATURE ? '&workflow=' + encodeURIComponent(workflow) : '';
}

export function configHref(factory) {
  return '/factory/config?factory_id=' + encodeURIComponent(factory.id) + lineQuery(factory.workflow);
}

export function renderLinePicker(host, factory, onChange) {
  const select = host.querySelector('select');
  const lines = factory?.lines || [];
  host.hidden = lines.length < 2;
  const signature = JSON.stringify(lines.map(line => [line.workflow, lineName(line), !!line.contract_error]));
  if (host.dataset.signature !== signature) {
    host.dataset.signature = signature;
    select.replaceChildren(...lines.map(line =>
      new Option(lineName(line) + (line.contract_error ? ' · needs attention' : ''), line.workflow)));
  }
  if (lines.length) select.value = factory.workflow;
  select.onchange = () => onChange(select.value);
}

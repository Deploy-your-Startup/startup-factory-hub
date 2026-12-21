// Render the evidence an owner needs to choose the next improvement. The server owns every figure.
const $ = id => document.getElementById(id);
const REASONS = {
  turn_limit: 'Model call limit reached', timeout: 'Time limit reached', plan_revisions: 'Plan revision limit reached',
  rework_limit: 'Rework limit reached', human: 'Stopped by a human', model: 'Model response unusable',
  git: 'Git revision could not be applied', paths: 'Change outside the allowed paths', station: 'Station failed',
  flow: 'Windmill ended without a result', cancel: 'Cancelled in Windmill', other: 'Other, see run',
};
const TABLES = ['weeks', 'stops', 'stations', 'orders', 'models', 'versions'];

function node(tag, text = '', cls) {
  const element = document.createElement(tag);
  element.textContent = text;
  if (cls) element.className = cls;
  return element;
}

export function compact(value) {
  return value == null ? '—' : value.toLocaleString('en-GB', {notation: 'compact', maximumFractionDigits: 1});
}

const dollars = value => value == null ? '—' : '$' + value.toLocaleString('en-GB', {minimumFractionDigits: 2, maximumFractionDigits: 2});
const share = (part, whole) => whole && part != null ? Math.round(100 * part / whole) + ' %' : '—';
const ratio = (part, whole) => part + ' / ' + whole;
export const coverage = usage => ratio(usage.measured, usage.calls) + ' calls measured';
// A partial price must not read like the whole bill.
const cost = usage => dollars(usage.api_usd) + (usage.api_usd != null && usage.priced < usage.calls ? ' known' : '');
const perDelivery = metric => compact(metric.mean) + ' (n = ' + metric.samples + ')';

function runLink(id, text) {
  const link = node('a', text);
  link.href = '?run=' + encodeURIComponent(id);
  return link;
}

function fill(name, rows, cells) {
  $('monitor-' + name + '-section').hidden = !rows.length;
  $('monitor-' + name).replaceChildren(...rows.map(row => {
    const tr = node('tr');
    cells(row).forEach((value, index) => {
      const cell = node(index ? 'td' : 'th');
      cell.append(value);
      tr.append(cell);
    });
    return tr;
  }));
}

export function insightCards(data) {
  const {usage, tokens_per_delivery: perOrder} = data;
  return [
    ['Delivered orders', ratio(data.delivered, data.closed), 'Of finished orders · ' + data.attempts + ' attempts in total'],
    ['Right on the first try', ratio(data.first_try, data.closed), 'Delivered in one attempt without rework'],
    ['Tokens', compact(usage.tokens), coverage(usage) + ' · Estimated API price ' + cost(usage)],
    ['Tokens per delivered order', compact(perOrder.mean), 'Including failed attempts · ' +
      ratio(perOrder.samples, data.delivered) + ' orders fully measured'],
  ];
}

function nextSteps(data, names) {
  const items = [];
  const top = data.stops.find(row => !['human', 'other'].includes(row.reason));
  if (top && top.attempts > 1) {
    const text = (REASONS[top.reason] || top.reason) + ' at ' + top.label + ' stopped ' + top.attempts +
      ' attempts across ' + top.orders + (top.orders === 1 ? ' order.' : ' orders.');
    items.push([text, top.run_id]);
  }
  for (const finding of data.findings) {
    items.push([[names.get(finding.factory_id), finding.line === 'feature' ? '' : finding.line]
      .filter(Boolean).join(' · ') + ': ' + finding.text, finding.run_id]);
  }
  const {calls, measured} = data.usage;
  if (measured < calls) items.push([(calls - measured) + ' of ' + calls +
    ' model calls have no token receipt. Totals show known usage only.']);
  $('monitor-next-section').hidden = !items.length;
  $('monitor-next').replaceChildren(...items.map(([text, run]) => {
    const item = node('li', text + ' ');
    if (run) item.append(runLink(run, 'Open latest run'));
    return item;
  }));
}

export function renderInsights(data, names) {
  nextSteps(data, names);
  fill('weeks', data.weeks, row => [row.week, ratio(row.delivered, row.closed), ratio(row.first_try, row.closed),
    row.closed ? (row.attempts / row.closed).toFixed(1) : '—', compact(row.usage.tokens),
    perDelivery(row.tokens_per_delivery), ratio(row.usage.measured, row.usage.calls)]);
  fill('stops', data.stops, row => [REASONS[row.reason] || row.reason, row.label, String(row.attempts),
    String(row.orders), compact(row.usage.tokens), runLink(row.run_id, 'Latest run')]);
  const total = data.usage.tokens;
  fill('stations', data.stations, row => {
    const tokens = node('span', compact(row.usage.tokens));
    const bar = node('i', '', 'duration-bar');
    bar.style.width = total ? 100 * (row.usage.tokens || 0) / total + '%' : '0';
    const cell = document.createDocumentFragment();
    cell.append(tokens, bar);
    return [row.label, cell, share(row.usage.tokens, total), share(row.usage.cached, row.usage.input),
      compact(row.usage.output), cost(row.usage), ratio(row.first_pass, row.attempts),
      ratio(row.usage.measured, row.usage.calls)];
  });
  fill('orders', data.costly_orders, row => [runLink(row.run_id, row.title || row.id), names.get(row.factory_id) || '—',
    {delivered: 'Delivered', stopped: 'Stopped', open: 'Open'}[row.outcome], String(row.attempts),
    compact(row.usage.tokens), cost(row.usage), ratio(row.usage.measured, row.usage.calls)]);
  fill('models', data.models, row => [row.model, compact(row.usage.tokens), compact(row.usage.input),
    share(row.usage.cached, row.usage.input), compact(row.usage.output), compact(row.usage.reasoning), cost(row.usage),
    ratio(row.usage.measured, row.usage.calls)]);
  fill('versions', data.versions, row => [[names.get(row.factory_id), row.line, row.version].filter(Boolean).join(' · '),
    new Date(row.since * 1000).toLocaleDateString('en-GB'), ratio(row.completed, row.attempts),
    ratio(row.clean, row.attempts), perDelivery(row.tokens)]);
  const lost = $('monitor-stopped-usage');
  lost.textContent = data.stopped_usage.tokens == null ? '' : 'Stopped attempts used ' + compact(data.stopped_usage.tokens) +
    ' known tokens, ' + share(data.stopped_usage.tokens, total) + ' of the known total. Later attempts can reuse part of that work.';
  $('monitor-trials').textContent = data.trials.attempts ? 'Factory Engineer trials are listed separately: ' + data.trials.attempts +
    (data.trials.attempts === 1 ? ' attempt' : ' attempts') + ', ' + compact(data.trials.usage.tokens) + ' known tokens.' : '';
}

export function clearInsights() {
  for (const name of [...TABLES, 'next']) {
    $('monitor-' + name + '-section').hidden = true;
    $('monitor-' + name).replaceChildren();
  }
  $('monitor-stopped-usage').textContent = $('monitor-trials').textContent = '';
}

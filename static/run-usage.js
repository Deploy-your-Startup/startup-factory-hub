import {limitAmount, limitTitle} from './budgets.js';
import {diagnostics} from './run-diagnostics.js';
const number = new Intl.NumberFormat('en-GB');
export function money(value, currency = 'EUR') {
  if (value == null) return 'unknown';
  const format = new Intl.NumberFormat('en-GB', {style:'currency', currency, maximumFractionDigits:4});
  return value > 0 && value < 0.0001 ? '< ' + format.format(0.0001) : format.format(value);
}

function totals(row) {
  const part = key => row[key] != null && row[key + '_missing'] ? ' (partial)' : '';
  const count = row.total == null ? 'Tokens unknown' : number.format(row.total) + ' tokens' + part('total');
  const api = 'API equivalent ' + money(row.api_eur) + part('api_usd');
  const reported = row.reported_usd == null ? '' : ' · Reported ' + money(row.reported_eur) + part('reported_usd');
  return count + ' · ' + api + reported;
}

export function showUsage(detail) {
  const panel = document.getElementById('run-usage');
  const usage = detail?.usage;
  panel.hidden = !usage && !detail?.diagnostics?.length;
  if (panel.hidden) return;
  if (panel.dataset.run !== detail.run.id) panel.open = false;
  panel.dataset.run = detail.run.id;
  panel.querySelector('summary').textContent = 'Run diagnostics' + (usage?.summary.calls ? ' · ' + totals(usage.summary) : '');
  const body = panel.querySelector('div');
  const open = new Set([...body.querySelectorAll('details[open]')].map(d => d.dataset.stage));
  body.replaceChildren();
  diagnostics(body, detail, open);
  if (!usage) return;
  const fx = usage.pricing;
  const note = document.createElement('p');
  note.textContent = 'API equivalent at the standard rate · Catalog ' + fx.version +
    ' · 1 € = ' + number.format(fx.usd_per_eur) + ' USD (ECB ' + fx.fx_date +
    ') · Subscription and actual billing may differ. Partial means that some data is missing.';
  body.append(note);
  for(const row of usage.limits||[]){
    const title = limitTitle(row.scope,detail.run.configuration.flow);
    const format = value => limitAmount(row.key,value);
    const item = document.createElement('label');
    item.className = 'budget-meter';
    const meter = document.createElement('progress');
    meter.max = row.limit;
    meter.value = row.spent;
    item.dataset.tone = row.reached ? 'limit' : row.warning ? 'warning' : 'normal';
    item.append(title+' · '+format(row.spent)+' / '+format(row.limit)+(row.missing?' · incomplete':'')+(row.unmeasured?' · '+row.unmeasured+' failed calls unmeasured':''),meter);
    body.append(item);
  }
  const order = usage.limits?.find(row=>row.scope==='whole-order');
  if(order) panel.querySelector('summary').textContent += ' · Whole order '+limitAmount(order.key,order.spent)+' of '+limitAmount(order.key,order.limit);
  if(usage.limits?.some(r=>r.warning||r.reached)) panel.querySelector('summary').textContent += ' · Check budget';
  for (const [stage, row] of Object.entries(usage.stations)) {
    const group = document.createElement('details');
    group.dataset.stage = stage;
    group.open = open.has(stage);
    const heading = document.createElement('summary');
    heading.textContent = (detail.run.configuration?.flow?.stations?.[stage]?.label || stage) +
      ' · ' + totals(row);
    group.append(heading);
    for (const call of usage.calls.filter(c => c.stage === stage)) {
      const line = document.createElement('p');
      const status = call.state === 'pending' ? 'Response pending' : call.state === 'failed' ? 'Failed' : '';
      const tokens = call.total == null ? 'Tokens unknown' :
        'Input ' + number.format(call.input) + ' (cache read ' + number.format(call.cached) +
        ', written ' + number.format(call.cache_write) + ') · Output ' + number.format(call.output) +
        ' (of which reasoning ' + number.format(call.reasoning) + ')';
      const model = call.requested_model ? 'Requested ' + call.requested_model +
        ' · Reported ' + (call.reported_model || 'unknown') : call.model + ' (legacy)';
      line.textContent = [model, call.protocol, status, call.failure, call.usage_issue,
        call.retry_reason && 'After ' + call.retry_reason, call.seconds == null ? '' : number.format(call.seconds) + ' s',
        tokens, 'API equivalent ' + money(call.api_usd, 'USD'),
        call.reported_usd == null ? '' : 'Reported ' + money(call.reported_usd, 'USD')].filter(Boolean).join(' · ');
      group.append(line);
    }
    body.append(group);
  }
}

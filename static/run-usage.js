const number = new Intl.NumberFormat('de-DE');
export function money(value, currency = 'EUR') {
  if (value == null) return 'unbekannt';
  const format = new Intl.NumberFormat('de-DE', {style:'currency', currency, maximumFractionDigits:4});
  return value > 0 && value < 0.0001 ? '< ' + format.format(0.0001) : format.format(value);
}

function totals(row) {
  const part = key => row[key] != null && row[key + '_missing'] ? ' (anteilig)' : '';
  const count = row.total == null ? 'Tokens unbekannt' : number.format(row.total) + ' Tokens' + part('total');
  const api = 'API-Gegenwert ' + money(row.api_eur) + part('api_usd');
  const reported = row.reported_usd == null ? '' : ' · Gemeldet ' + money(row.reported_eur) + part('reported_usd');
  return count + ' · ' + api + reported;
}

export function showUsage(detail) {
  const panel = document.getElementById('run-usage');
  const usage = detail?.usage;
  panel.hidden = !usage;
  if (!usage) return;
  if (panel.dataset.run !== detail.run.id) panel.open = false;
  panel.dataset.run = detail.run.id;
  panel.querySelector('summary').textContent = usage.summary.calls ? totals(usage.summary) : 'Noch keine Modellaufrufe';
  const body = panel.querySelector('div');
  const open = new Set([...body.querySelectorAll('details[open]')].map(d => d.dataset.stage));
  body.replaceChildren();
  const fx = usage.pricing;
  const note = document.createElement('p');
  note.textContent = 'API-Gegenwert zum Standardtarif · Katalog ' + fx.version +
    ' · 1 € = ' + number.format(fx.usd_per_eur) + ' USD (EZB ' + fx.fx_date +
    ') · Abo und tatsächliche Abrechnung können abweichen. Anteilig bedeutet, dass Angaben fehlen.';
  body.append(note);
  for(const row of usage.limits||[]){
    const title = row.scope === 'run' ? 'Gesamtlauf' : detail.run.configuration.flow.stations[row.scope].label;
    const format = row.key === 'max_cost' ? value => money(value) : value => number.format(value)+' Tokens';
    const item = document.createElement('label');
    item.className = 'budget-meter';
    const meter = document.createElement('progress');
    meter.max = row.limit;
    meter.value = row.spent;
    item.dataset.tone = row.reached ? 'limit' : row.warning ? 'warning' : 'normal';
    item.append(title+' · '+format(row.spent)+' / '+format(row.limit)+(row.missing?' · unvollständig':''),meter);
    body.append(item);
  }
  if(usage.limits?.some(r=>r.warning||r.reached)) panel.querySelector('summary').textContent += ' · Budget prüfen';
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
      const status = call.state === 'pending' ? 'Antwort ausstehend' : call.state === 'failed' ? 'Fehlgeschlagen' : '';
      const tokens = call.total == null ? 'Tokens unbekannt' :
        'Eingabe ' + number.format(call.input) + ' (Cache gelesen ' + number.format(call.cached) +
        ', geschrieben ' + number.format(call.cache_write) + ') · Ausgabe ' + number.format(call.output) +
        ' (davon Reasoning ' + number.format(call.reasoning) + ')';
      line.textContent = [call.model, call.protocol, status, call.seconds == null ? '' : number.format(call.seconds) + ' s',
        tokens, 'API-Gegenwert ' + money(call.api_usd, 'USD'),
        call.reported_usd == null ? '' : 'Gemeldet ' + money(call.reported_usd, 'USD')].filter(Boolean).join(' · ');
      group.append(line);
    }
    body.append(group);
  }
}

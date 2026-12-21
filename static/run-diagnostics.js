const fmt = new Intl.NumberFormat('en-GB');
const duration = s => !Number.isFinite(s) ? 'unknown' : s >= 60
  ? Math.floor(s / 60) + 'm ' + Math.floor(s % 60) + 's' : fmt.format(s) + 's';
const sum = (rows, key) => rows.reduce((total, row) => total + row[key], 0);
function add(parent, tag, text) {
  const item = document.createElement(tag);
  item.textContent = text;
  parent.append(item);
  return item;
}

function toolSummary(parent, tools) {
  if (tools.source === 'unknown') return add(parent, 'p', 'Tool history unavailable');
  const snapshot = tools.source === 'snapshot';
  const events = tools.events || [];
  const exits = snapshot ? tools.nonzero : events.filter(e => e.exit).length;
  const missing = snapshot ? tools.unavailable : events.filter(e => e.exit === 127).length;
  const activity = snapshot ?
    tools.requests + ' tool requests · ' + tools.results + ' recorded results · Timing unavailable' :
    events.length + ' timed tool calls · ' + duration(sum(events, 'seconds')) + (tools.source === 'partial' ? ' (partial)' : '');
  add(parent, 'p', activity + ' · ' + exits + ' recorded non-zero exits' +
    (missing ? ' · ' + missing + ' exit 127 (command usually missing)' : ''));
}

function timeline(parent, row, calls) {
  const entries = [...calls, ...(row.tools.events || [])].sort((a,b) => a.started - b.started);
  if (!entries.length) return;
  const list = add(parent, 'ol', '');
  for (const event of entries) {
    const time = Number.isFinite(row.started) && event.started >= row.started ?
      '+' + duration(event.started - row.started) : '';
    const action = event.tool ? event.tool + (event.exit == null ? '' : ' · exit ' + event.exit) :
      [event.protocol, event.model, event.state, event.total == null ? 'Tokens unknown' :
        fmt.format(event.input) + ' in / ' + fmt.format(event.output) + ' out'].join(' · ');
    add(list, 'li', [time, action, duration(event.seconds)].filter(Boolean).join(' · '));
  }
}

export function diagnostics(body, detail, open) {
  const rows = detail.diagnostics;
  if (!rows?.length) return;
  const section = add(body, 'section', '');
  section.className = 'run-diagnostics';
  add(section, 'strong', 'Run diagnostics');
  const flow = detail.run.configuration?.flow;
  const calls = detail.usage?.calls || [];
  const known = calls.filter(c => c.total != null);
  const timed = calls.filter(c => c.seconds != null);
  const fresh = calls.filter(c => c.fresh_session).length;
  const toolEvents = rows.flatMap(r => r.tools.events || []);
  if (calls.length) add(section, 'p', 'Model time ' + duration(timed.length ? sum(timed, 'seconds') : null) +
    (timed.length < calls.length ? ' (incomplete)' : '') +
    ' · Token coverage ' + known.length + '/' + calls.length + ' calls');
  if (fresh) add(section, 'p', fresh + ' completed requests started a fresh agent session.');
  if (toolEvents.length) add(section, 'p', 'Measured tool time ' + duration(sum(toolEvents, 'seconds')) +
    ' · ' + toolEvents.length + ' timed actions');
  if (detail.run.state === 'stopped') {
    add(section, 'p', detail.run.error || detail.run.previous?.summary || 'Run stopped').className = 'stop-reason';
  }
  for (const [index, row] of rows.entries()) {
    const visit = add(section, 'details', '');
    visit.dataset.stage = 'visit-' + row.step;
    visit.open = open.has(visit.dataset.stage);
    const label = flow?.stations?.[row.stage]?.label || row.stage;
    const reason = {turn_limit:'Turn limit reached', timeout:'Time limit reached',
      environment:'Environment error'}[row.reason] || row.reason?.replaceAll('_',' ');
    const title = add(visit, 'summary', [index+1 + '. ' + label, duration(row.seconds), row.outcome, reason]
      .filter(Boolean).join(' · '));
    if (row.outcome === 'failed') title.className = 'stop-reason';
    const group = calls.filter(c => c.step === row.step);
    const measured = group.filter(c => c.total != null);
    const times = group.filter(c => c.seconds != null);
    add(visit, 'p', 'Queue ' + duration(row.queue) + (row.seconds_limit ? ' · Time limit ' + duration(row.seconds_limit) : '') +
      (row.turns_limit ? ' · Turn limit ' + row.turns_limit : ''));
    if (group.length) {
      add(visit, 'p', 'Model time ' + duration(times.length ? sum(times,'seconds') : null) +
        ' (' + times.length + '/' + group.length + ' calls timed) · ' +
        (measured.length ? fmt.format(sum(measured,'total')) + ' known tokens' : 'Tokens unknown') +
        ' · Token coverage ' + measured.length + '/' + group.length + ' calls');
    }
    if (group.length || row.tools.source !== 'unknown') toolSummary(visit, row.tools);
    const step = detail.steps?.find(s => s.id === row.step);
    if (row.outcome === 'failed' && step?.result?.summary) add(visit, 'p', step.result.summary);
    if (step?.input_sha && step.output_sha) add(visit, 'p', 'Git ' + step.input_sha.slice(0,8) + ' → ' + step.output_sha.slice(0,8));
    timeline(visit, row, group);
  }
  add(section, 'p', 'Times are measured separately. Requests can include retries. Missing token counts are excluded.');
}

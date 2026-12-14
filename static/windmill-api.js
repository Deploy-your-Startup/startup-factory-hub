// UI calls individual native Windmill scripts. Windmill owns authentication and jobs.
let configuration, lastState;
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
export async function config() {
  return configuration ||= fetch('/factory-config.json').then(r => {
    if (!r.ok) throw new Error('Windmill-Anbindung fehlt.');
    return r.json();
  });
}
export async function nativeApi(path, body, token, method) {
  const settings = await config(), url = new URL(path, location.origin);
  if (!settings.localAccess && !token) throw Object.assign(new Error('Bitte mit deinem Windmill-Zugang anmelden.'), {status:401});
  method ||= body === undefined ? 'GET' : 'POST';
  let operation, payload = Object.fromEntries(url.searchParams);
  for (const route of settings.actions) {
    if (route.method !== method) continue;
    const keys = [], pattern = route.path.replace(/\{(\w+)\}/g, (_, key) => { keys.push(key); return '([^/]+)'; });
    const match = url.pathname.match(new RegExp('^' + pattern + '$'));
    if (!match) continue;
    keys.forEach((key, index) => payload[key] = decodeURIComponent(match[index + 1]));
    if (route.body) payload.value = body;
    operation = route.action;
    break;
  }
  if (!operation) throw new Error('Diese Aktion ist nicht an Windmill angebunden.');
  // Keep the original snapshot private to this tab. The UI mutates its copy.
  // Capture the exact request baseline even if another refresh finishes first.
  const baseline = operation === 'state' ? lastState : undefined;
  if (baseline) payload.state_revision = baseline.revision;
  const base = '/api/w/' + encodeURIComponent(settings.workspace);
  async function request(endpoint, value) {
    const response = await fetch(base + endpoint, {method:value === undefined ? 'GET' : 'POST', headers:{...(settings.localAccess ? {'X-Factory-Local':'1'} : {Authorization:'Bearer '+token}),'Content-Type':'application/json'}, body:value === undefined ? undefined : JSON.stringify(value)});
    if (!response.ok) throw Object.assign(new Error(response.status === 401 ? 'Dein Windmill-Zugang ist abgelaufen. Bitte erneut anmelden.' : 'Windmill-Anfrage fehlgeschlagen ('+response.status+').'), {status:response.status});
    const text = await response.text();
    try { return JSON.parse(text); } catch { return text; }
  }
  const job = await request('/jobs/run/p/f/factory/' + operation, {payload:JSON.stringify(payload)});
  let delay = 100;
  for (;;) {
    await sleep(delay);
    const result = await request('/jobs_u/get/' + job);
    if (Object.hasOwn(result, 'success')) {
      if (!result.success) throw new Error('Windmill konnte die Aktion nicht abschließen. Job: ' + job);
      const output = result.result === 'WINDMILL_TOO_BIG'
        ? await request('/jobs_u/completed/get_result/' + job)
        : result.result;
      if (output?.error) throw Object.assign(new Error(output.error.detail), {status:output.error.status});
      if (operation === 'state') {
        if (baseline && output?.state_unchanged === baseline.revision) {
          return structuredClone(baseline.data);
        }
        lastState = output?.state_revision && output.data
          ? {revision:output.state_revision, data:structuredClone(output.data)}
          : undefined;
      }
      return output?.data;
    }
    delay = Math.min(1500, delay * 1.5);
  }
}

// UI calls individual native Windmill scripts. Windmill owns authentication and jobs.
let configuration;
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
export async function config() {
  return configuration ||= fetch('/factory-config.json').then(r => {
    if (!r.ok) throw new Error('The Windmill connection is missing.');
    return r.json();
  });
}
export async function nativeApi(path, body, token, method) {
  const settings = await config(), url = new URL(path, location.origin);
  if (!settings.localAccess && !token) throw Object.assign(new Error('Please sign in with your Windmill access.'), {status:401});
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
  if (!operation) throw new Error('This action is not connected to Windmill.');
  const base = '/api/w/' + encodeURIComponent(settings.workspace);
  async function request(endpoint, value) {
    const response = await fetch(base + endpoint, {method:value === undefined ? 'GET' : 'POST', headers:{...(settings.localAccess ? {'X-Factory-Local':'1'} : {Authorization:'Bearer '+token}),'Content-Type':'application/json'}, body:value === undefined ? undefined : JSON.stringify(value)});
    if (!response.ok) throw Object.assign(new Error(response.status === 401 ? 'Your Windmill access has expired. Please sign in again.' : 'Windmill request failed ('+response.status+').'), {status:response.status});
    const text = await response.text();
    try { return JSON.parse(text); } catch { return text; }
  }
  if (settings.localAccess && ['state','run'].includes(operation)) {
    const output = await request('/jobs/run_wait_result/p/f/factory/' + operation, {payload:JSON.stringify(payload)});
    if (output?.error) throw Object.assign(new Error(output.error.detail), {status:output.error.status});
    if (!output?.data) throw new Error('Windmill could not load the requested data.');
    return output.data;
  }
  const job = await request('/jobs/run/p/f/factory/' + operation, {payload:JSON.stringify(payload)});
  // Check frequently during the first paint, then resume normal job backoff.
  const opening = operation === 'state' && payload.initial === 'true';
  let delay = opening ? 350 : 100, polls = 0;
  for (;;) {
    await sleep(delay);
    const result = await request('/jobs_u/get/' + job);
    if (Object.hasOwn(result, 'success')) {
      if (!result.success) throw new Error('Windmill could not complete the action. Job: ' + job);
      const output = result.result === 'WINDMILL_TOO_BIG'
        ? await request('/jobs_u/completed/get_result/' + job)
        : result.result;
      if (output?.error) throw Object.assign(new Error(output.error.detail), {status:output.error.status});
      return output?.data;
    }
    delay = opening && ++polls < 7 ? 95 : Math.min(1500, delay * 1.5);
  }
}

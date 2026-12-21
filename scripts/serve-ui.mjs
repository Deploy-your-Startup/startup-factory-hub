import {exchange} from "./channel-api.mjs";
// Static files + transparent Windmill reverse proxy. No application state or job routing.
import {createHash,timingSafeEqual} from 'node:crypto';
import http from 'node:http';
import https from 'node:https';
import {readFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const upstream = new URL(process.env.WM_BASE_URL || 'http://127.0.0.1:8800');
const workspace = process.env.WM_WORKSPACE || 'factory';
const port = Number(process.env.PORT || 8787);
const localKeyFile = process.env.FACTORY_LOCAL_UI_KEY_FILE;
const localHosts = new Set(['127.0.0.1', 'localhost', '[::1]'].map(host => host + ':' + port));
const actions = JSON.parse(await readFile(path.join(root,'windmill/actions.json'),'utf8'));
const jobsBase = '/api/w/' + encodeURIComponent(workspace);
const jobStarts = new Set(actions.map(({action}) => jobsBase + '/jobs/run/p/f/factory/' + action));
// Only bounded reads may wait on the local proxy. Keep writes asynchronous.
for (const name of ['state','run']) {
  if (actions.some(route => route.action === name && route.method === 'GET'))
    jobStarts.add(jobsBase + '/jobs/run_wait_result/p/f/factory/' + name);
}
const managed = process.env.FACTORY_PRIVATE_CREDENTIALS === '1';
const deviceFile = managed && process.env.FACTORY_DEVICE_FILE;
async function device(req,res) {
  const end = (status, data={}) => {
    res.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'});
    res.end(JSON.stringify(data));
  };
  if (!deviceFile || !/^\/private\/device\/(start|status|disconnect)$/.test(req.url)) return end(404);
  if (req.method !== 'POST' || req.headers['sec-fetch-site'] !== 'same-origin' ||
      !['http://','https://'].some(prefix=>req.headers.origin===prefix+req.headers.host) ||
      !req.headers.authorization?.startsWith('Bearer ')) return end(403);
  try {
    const {owner, key, endpoint} = JSON.parse(await readFile(deviceFile,'utf8'));
    const digest = createHash('sha256').update(req.headers.authorization.slice(7)).digest();
    if (!/^[a-f0-9]{64}$/.test(owner) || !timingSafeEqual(digest,Buffer.from(owner,'hex'))) return end(403);
    if (!/^[a-f0-9]{64}$/.test(key)) return end(503);
    const result = await fetch(endpoint+req.url.slice('/private/device'.length), {
      method:'POST',headers:{Authorization:'Bearer '+key},redirect:'error',signal:AbortSignal.timeout(35000)
    });
    if (!result.ok) return end(503);
    const {status,code} = await result.json();
    if (status==='waiting' && typeof code==='string' && /^[A-Z0-9-]{6,24}$/.test(code)) return end(200,{status,code});
    if (['verified','idle','failed'].includes(status)) return end(200,{status});
  } catch { /* No upstream error or credentials in the response. */ }
  return end(503);
}
const disabled = new Set(['provider','discover_provider','existing_provider_models','use_existing',
  'provider_models','connect_provider','preview_registered_models','register_provider','registered_models',
  'default_provider','connect_slack','start_browser_login','browser_login_status','cancel_browser_login',
  'browser_login_models','connect_browser_login','publish']);
function rejectSecrets(value) {
  if (!value || typeof value !== 'object') return;
  for (const [key,item] of Object.entries(value)) {
    if (/^(api_?key|(?:.*_)?token|password|secret|private_?key|authorization)$/i.test(key) && item)
      throw Error();
    if (['source','base_url'].includes(key) && typeof item === 'string' && /[@?#]/.test(item))
      throw Error();
    rejectSecrets(item);
  }
}
async function managedRequest(req, pathname) {
  if (req.url !== pathname || req.headers['content-encoding']) throw Error();
  if (req.method === 'GET') {
    for (const suffix of ['/jobs_u/get/', '/jobs_u/completed/get_result/']) {
      const prefix = jobsBase + suffix;
      if (pathname.startsWith(prefix) && /^[0-9a-f-]{36}$/.test(pathname.slice(prefix.length))) return;
    }
  }
  if (req.method !== 'POST' || !jobStarts.has(pathname) || disabled.has(pathname.split('/').at(-1))) throw Error();
  let text = '';
  req.setEncoding('utf8');
  for await (const chunk of req) {
    text += chunk;
    if (text.length > 2000000) throw Error();
  }
  const input = JSON.parse(text);
  if (typeof input.payload !== 'string' || Object.keys(input).length !== 1) throw Error();
  const payload = JSON.parse(input.payload);
  rejectSecrets(payload);
  return Buffer.from(JSON.stringify({payload:JSON.stringify(payload)}));
}
const mime = {'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.mjs':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.svg':'image/svg+xml','.png':'image/png','.json':'application/json'};
const server = http.createServer(async (req,res) => {
  const pathname = new URL(req.url, 'http://localhost').pathname;
  res.setHeader('X-Content-Type-Options','nosniff');
  res.setHeader('Referrer-Policy','same-origin');
  const localAccess = Boolean(localKeyFile && localHosts.has(req.headers.host));
  if (localAccess) res.setHeader('Content-Security-Policy', "frame-ancestors 'none'");
  if (pathname.startsWith('/private/device/')) return device(req,res);
  if (!managed && pathname === "/api/v1/conversations") return exchange(req,res,{localKeyFile,upstream,jobsBase});
  if (pathname.startsWith('/api/')) {
    let body;
    if (managed) {
      if (!req.headers.authorization && !localAccess) { res.writeHead(401);res.end();return; }
      try { body = await managedRequest(req, pathname); }
      catch { res.writeHead(403);res.end('Use server-managed credentials.');return; }
    }
    const headers = managed ? {host:upstream.host, authorization:req.headers.authorization || '',
      'content-type':'application/json'} : {...req.headers,host:upstream.host};
    if (body) headers['content-length'] = body.length;
    if (req.headers['x-factory-local'] === '1') {
      const expectedOrigin = 'http://' + req.headers.host;
      const originOK = req.method === 'POST' ? req.headers.origin === expectedOrigin :
        !req.headers.origin || req.headers.origin === expectedOrigin;
      const readJob = ['/jobs_u/get/', '/jobs_u/completed/get_result/'].some(suffix => {
        const prefix = jobsBase + suffix;
        return pathname.startsWith(prefix) && /^[0-9a-f-]{36}$/.test(pathname.slice(prefix.length));
      });
      const allowed = (req.method === 'POST' && jobStarts.has(pathname)) || (req.method === 'GET' && readJob);
      if (!localAccess || req.url !== pathname || !allowed || !originOK || req.headers['sec-fetch-site'] !== 'same-origin') {
        res.writeHead(403);res.end();return;
      }
      try {
        headers.authorization = 'Bearer ' + (await readFile(localKeyFile, 'utf8')).trim();
      } catch {
        res.writeHead(503);res.end('Local access not available.');return;
      }
      delete headers['x-factory-local'];
    }
    const transport = upstream.protocol === 'https:' ? https : http;
    const proxy = transport.request(new URL(req.url, upstream), {method:req.method, headers}, response => {
      if (managed && pathname.startsWith(jobsBase + '/jobs_u/get/')) {
        let data = '';
        response.setEncoding('utf8');
        response.on('data', chunk => { data += chunk; });
        response.on('end', () => {
          try {
            const {id,success,result} = JSON.parse(data);
            res.writeHead(response.statusCode, {'Content-Type':'application/json','Cache-Control':'no-store'});
            res.end(JSON.stringify({id,success,result}));
          } catch { res.writeHead(502);res.end(); }
        });
        return;
      }
      res.writeHead(response.statusCode,response.headers); response.pipe(res);
    });
    proxy.on('error', () => { if (!res.headersSent) res.writeHead(502); res.end('Windmill unavailable'); });
    if (managed) proxy.end(body);
    else req.pipe(proxy);
    return;
  }
  try {
    if (pathname === '/factory-config.json') {
      res.writeHead(200,{'Content-Type':'application/json','Cache-Control':'no-store'});
      res.end(JSON.stringify({workspace,actions,localAccess,...(managed?{managed:true,deviceLogin:Boolean(deviceFile)}:{})}));return;
    }
    const relative = pathname === '/' ? 'index.html' : pathname.startsWith('/static/') ? decodeURIComponent(pathname.slice(8)) : '';
    const file = path.resolve(root,'static',relative);
    if (!relative || !file.startsWith(path.join(root,'static')+path.sep)) {res.writeHead(404);res.end();return;}
    const content=await readFile(file);
    res.writeHead(200,{'Content-Type':mime[path.extname(file)]||'application/octet-stream','Cache-Control':'no-cache'});res.end(content);
  } catch {res.writeHead(404);res.end('Not found');}
});
server.listen(port,process.env.HOST || '127.0.0.1',() => console.log('Factory UI ready; Windmill workspace: '+workspace));

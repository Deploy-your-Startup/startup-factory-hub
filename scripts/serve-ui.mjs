// Static files + transparent Windmill reverse proxy. No application state or job routing.
import http from 'node:http';
import https from 'node:https';
import {readFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const upstream = new URL(process.env.WM_BASE_URL || 'http://127.0.0.1:8800');
const workspace = process.env.WM_WORKSPACE || 'factory';
const mime = {'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.mjs':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.svg':'image/svg+xml','.png':'image/png','.json':'application/json'};
const server = http.createServer(async (req,res) => {
  const pathname = new URL(req.url, 'http://localhost').pathname;
  res.setHeader('X-Content-Type-Options','nosniff');
  res.setHeader('Referrer-Policy','same-origin');
  if (pathname.startsWith('/api/')) {
    const transport = upstream.protocol === 'https:' ? https : http;
    const proxy = transport.request(new URL(req.url, upstream), {method:req.method, headers:{...req.headers,host:upstream.host}}, response => {
      res.writeHead(response.statusCode,response.headers); response.pipe(res);
    });
    proxy.on('error', () => { if (!res.headersSent) res.writeHead(502); res.end('Windmill unavailable'); });
    req.pipe(proxy); return;
  }
  try {
    if (pathname === '/factory-config.json') {
      const actions=JSON.parse(await readFile(path.join(root,'windmill/actions.json'),'utf8'));
      res.writeHead(200,{'Content-Type':'application/json','Cache-Control':'no-store'});
      res.end(JSON.stringify({workspace,actions}));return;
    }
    const relative = pathname === '/' ? 'index.html' : pathname.startsWith('/static/') ? decodeURIComponent(pathname.slice(8)) : '';
    const file = path.resolve(root,'static',relative);
    if (!relative || !file.startsWith(path.join(root,'static')+path.sep)) {res.writeHead(404);res.end();return;}
    const content=await readFile(file);
    res.writeHead(200,{'Content-Type':mime[path.extname(file)]||'application/octet-stream','Cache-Control':'no-cache'});res.end(content);
  } catch {res.writeHead(404);res.end('Not found');}
});
server.listen(Number(process.env.PORT || 8787),process.env.HOST || '127.0.0.1',() => console.log('Factory UI ready; Windmill workspace: '+workspace));

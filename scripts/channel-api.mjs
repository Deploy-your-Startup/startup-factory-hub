import {createHmac, timingSafeEqual} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import {setTimeout as delay} from 'node:timers/promises';
import {receive} from './uploads.mjs';

function signature(key, data) {
  return createHmac('sha256', key).update('factory.channels.v1.' + data).digest();
}

// Provision offline. Give the client only this expiring, line-bound capability.
export function issue(key, {factory, channel, actors, expires}) {
  if (!/^[a-f0-9]{12}$/.test(factory) || !channel || !actors?.length || !Number.isSafeInteger(expires))
    throw Error('Invalid channel policy');
  const data = Buffer.from(JSON.stringify({factory,channel,actors,expires})).toString('base64url');
  return data + '.' + signature(key.trim(),data).toString('base64url');
}

// The binding of a valid, unexpired capability. Anything else returns nothing.
async function authorize(req, localKeyFile) {
  if (!localKeyFile || req.method !== 'POST' || req.headers.origin) return;
  const key = (await readFile(localKeyFile,'utf8')).trim();
  const parts = /^Bearer ([\w-]+)\.([\w-]{43})$/.exec(req.headers.authorization || '');
  if (!key || !parts || !timingSafeEqual(signature(key,parts[1]),Buffer.from(parts[2],'base64url'))) return;
  const policy = JSON.parse(Buffer.from(parts[1],'base64url'));
  if (Date.now() < policy.expires) return {key,policy};
}

function reply(res, status, data = {}) {
  // The rest of a refused body is not read. Close instead of reusing the connection.
  if (status !== 200) res.setHeader('Connection','close');
  res.writeHead(status, {'Content-Type':'application/json','Cache-Control':'no-store'});
  res.end(JSON.stringify(data));
}

// Store one file for a later message of this binding. The body is the file itself.
export async function attach(req, res, {localKeyFile, uploads}) {
  try {
    const access = await authorize(req,localKeyFile);
    if (!access || req.headers['x-factory-channel'] !== access.policy.channel ||
        !access.policy.actors.includes(req.headers['x-factory-actor'])) return reply(res,403);
  } catch {
    return reply(res,503);
  }
  if (!uploads) return reply(res,404,{detail:'This Hub does not accept files.'});
  return receive(req,res,uploads);
}

export async function exchange(req, res, {localKeyFile, upstream, jobsBase}) {
  const end = (status, data) => reply(res,status,data);
  try {
    const access = await authorize(req,localKeyFile);
    if (!access) return end(403);
    const {key,policy} = access;
    let body = '';
    req.setEncoding('utf8');
    for await (const chunk of req) {
      body += chunk;
      if (body.length > 64000) return end(413);
    }
    const value = JSON.parse(body);
    if (value.channel !== policy.channel || !policy.actors.includes(value.actor)) return end(403);
    value.factory = policy.factory;
    const signal = AbortSignal.timeout(90000);
    async function windmill(path, payload) {
      const response = await fetch(new URL(jobsBase + path, upstream), {
        signal, redirect:'error', method:payload ? 'POST' : 'GET',
        headers:{Authorization:'Bearer '+key,'Content-Type':'application/json'},
        body: payload && JSON.stringify({payload:JSON.stringify(payload)})
      });
      if (!response.ok) throw Error('Windmill unavailable');
      return payload ? response.text() : response.json();
    }
    const id = await windmill('/jobs/run/p/f/factory/conversation',{value});
    if (!/^[0-9a-f-]{36}$/.test(id)) return end(502);
    for (;;) {
      await delay(250);
      const job = await windmill('/jobs_u/get/'+id);
      if (!('success' in job)) continue;
      if (!job.success) return end(502);
      const result = job.result === 'WINDMILL_TOO_BIG'
        ? await windmill('/jobs_u/completed/get_result/'+id) : job.result;
      // Only this status explains a file problem that the person in the channel can solve.
      if (result.error?.status === 422) return end(422,{detail:result.error.detail});
      if (result.error) return end([400,404,409].includes(result.error.status) ? result.error.status : 400);
      return end(200,result.data);
    }
  } catch (error) {
    return end(error instanceof SyntaxError ? 400 : 503);
  }
}

// Stream one file of the owner into the private inbox. Windmill only receives its ID.
import {randomBytes} from 'node:crypto';
import {createWriteStream} from 'node:fs';
import {readdir, rename, rm, stat} from 'node:fs/promises';
import path from 'node:path';
import {Transform} from 'node:stream';
import {pipeline} from 'node:stream/promises';

export const MAX_FILE_BYTES = 50 * 1024 * 1024;
const MAX_INBOX_BYTES = 1024 * 1024 * 1024;
const KEEP_MS = 24 * 60 * 60 * 1000;

// Files that never became part of an order. Returns the bytes still waiting.
export async function sweep(directory, now = Date.now()) {
  let waiting = 0;
  for (const name of await readdir(directory)) {
    const file = path.join(directory, name);
    const info = await stat(file).catch(() => null);
    if (!info?.isFile()) continue;
    if (now - info.mtimeMs > KEEP_MS) await rm(file, {force:true});
    else waiting += info.size;
  }
  return waiting;
}

export async function receive(req, res, directory) {
  const end = (status, data) => {
    // The rest of a refused body is not read. Close instead of reusing the connection.
    if (status !== 200) res.setHeader('Connection', 'close');
    res.writeHead(status, {'Content-Type':'application/json','Cache-Control':'no-store'});
    res.end(JSON.stringify(data));
  };
  const tooLarge = () => end(413, {detail:`Files can have at most ${MAX_FILE_BYTES / 1024 ** 2} MB.`});
  if (Number(req.headers['content-length']) > MAX_FILE_BYTES) return tooLarge();
  const id = randomBytes(16).toString('hex'), target = path.join(directory, id);
  let size = 0;
  try {
    if (await sweep(directory) > MAX_INBOX_BYTES)
      return end(507, {detail:'Too many files are waiting for an order. Please try again later.'});
    await pipeline(req, new Transform({transform(chunk, _, done) {
      size += chunk.length;
      done(size > MAX_FILE_BYTES ? Object.assign(Error(), {large:true}) : null, chunk);
    }}), createWriteStream(target + '.part', {flags:'wx', mode:0o600}));
    if (!size) {
      await rm(target + '.part', {force:true});
      return end(400, {detail:'This file is empty.'});
    }
    await rename(target + '.part', target);
    return end(200, {id, size});
  } catch (error) {
    await rm(target + '.part', {force:true}).catch(() => {});
    if (res.destroyed) return;
    if (error.large) return tooLarge();
    return end(500, {detail:'The file could not be saved. Please check the Hub storage.'});
  }
}

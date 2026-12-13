// Both launchd and interactive requests submit the same native Windmill job.
// Only the local Hub worker can consume the one-time authorization.
import { randomUUID } from "node:crypto";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { hubRoot } from "./lib.mjs";

export async function trigger(options) {
  const local = resolve(import.meta.dirname, "../.local");
  const binding = JSON.parse(readFileSync(join(local, "portfolio-review.json"), "utf8"));
  if (binding.hub !== hubRoot) throw new Error("Connect this workspace with --portfolio first.");
  const token = readFileSync(join(local, "compose/native-ui-token"), "utf8").trim();
  const ticket = randomUUID();
  const pending = join(local,"discovery-requests");
  mkdirSync(pending,{recursive:true, mode:0o700});
  writeFileSync(join(pending,ticket+".json"), JSON.stringify({
    hub:hubRoot, expires:Date.now()+300000, options
  }),{flag:"wx",mode:0o600});
  const port = Number(process.env.FACTORY_HUB_PORT || 8787);
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error("Invalid Hub port");
  const response = await fetch(`http://127.0.0.1:${port}/api/w/factory/jobs/run/p/f/factory/discovery`, {
    method:"POST", redirect:"error", signal:AbortSignal.timeout(15000),
    headers:{Authorization:"Bearer "+token,"Content-Type":"application/json"},
    body:JSON.stringify({payload:JSON.stringify({ticket})})
  });
  if (!response.ok) throw new Error("Windmill rejected discovery: HTTP "+response.status);
  const job = (await response.text()).trim().replaceAll('"',"");
  if (!/^[0-9a-f-]{36}$/.test(job)) throw new Error("Missing Windmill job ID");
  console.log("Windmill discovery job "+job);
}

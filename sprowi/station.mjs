// Internal Windmill worker entry point. The worker has claimed the local ticket.
import { readFileSync, writeFileSync } from "node:fs";
import { discoveryCommand } from "./discovery.mjs";
const { options, localBrief, budget } = JSON.parse(readFileSync(process.argv[2], "utf8"));
const args = Object.entries(options).flatMap(([key,value]) => value === true ? ["--"+key] : ["--"+key,String(value)]);
const usage = await discoveryCommand(["run", ...args], true, localBrief, budget);
if (usage) writeFileSync(process.argv[2] + ".usage.json", JSON.stringify(usage), {flag:"wx", mode:0o600});

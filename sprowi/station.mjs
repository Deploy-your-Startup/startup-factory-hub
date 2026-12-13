// Internal Windmill worker entry point. The worker has claimed the local ticket.
import { readFileSync } from "node:fs";
import { discoveryCommand } from "./discovery.mjs";
const { options } = JSON.parse(readFileSync(process.argv[2], "utf8"));
const args = Object.entries(options).flatMap(([key,value]) => value === true ? ["--"+key] : ["--"+key,String(value)]);
await discoveryCommand(["run", ...args], true);

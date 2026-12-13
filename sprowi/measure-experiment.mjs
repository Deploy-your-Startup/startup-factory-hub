import { readFileSync } from "node:fs";
import { evaluateExperiment } from "./experiment-metrics.mjs";

const { values, feedback } = JSON.parse(readFileSync("input.json", "utf8"));
const observation = JSON.parse(feedback);
const evaluation = evaluateExperiment(values.spec, observation);
console.log(JSON.stringify({ observation, evaluation }));

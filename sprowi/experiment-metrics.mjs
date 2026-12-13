export function validatePlan(spec) {
  const missing = [];
  for (const field of ["hypothesis", "audience", "distribution"]) {
    if (typeof spec[field] !== "string" || !spec[field].trim()) missing.push(field);
  }
  const kpi = spec.primaryKpi ?? {};
  for (const field of ["name", "event", "source"]) {
    if (typeof kpi[field] !== "string" || !kpi[field].trim()) missing.push(`primaryKpi.${field}`);
  }
  if (!["count", "ratio"].includes(kpi.unit)) missing.push("primaryKpi.unit");
  if (!Number.isInteger(kpi.minimumSample) || kpi.minimumSample < 0) missing.push("primaryKpi.minimumSample");
  if (typeof kpi.successAtLeast !== "number" || !Number.isFinite(kpi.successAtLeast)) missing.push("primaryKpi.successAtLeast");
  if (typeof kpi.failureBelow !== "number" || !Number.isFinite(kpi.failureBelow)) missing.push("primaryKpi.failureBelow");
  if (missing.length === 0 && kpi.failureBelow > kpi.successAtLeast) missing.push("primaryKpi.failureBelow must not exceed successAtLeast");
  if (missing.length === 0 && kpi.unit === "ratio" && (kpi.failureBelow < 0 || kpi.successAtLeast > 1)) missing.push("ratio thresholds must be between 0 and 1");
  return missing;
}

function validDate(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(date.getTime()) && date.toISOString().slice(0, 10) === value;
}

export function evaluateExperiment(spec, observation, today = new Date().toISOString().slice(0, 10)) {
  const missing = validatePlan(spec);
  if (missing.length) return { verdict: "incomplete", reasons: missing };
  const { start, end } = spec.window ?? {};
  if (!validDate(start) || !validDate(end) || start > end) {
    return { verdict: "incomplete", reasons: ["Set a valid measurement window (start and end)."] };
  }
  if (today < end) return { verdict: "pending", reasons: [`Measurement window ends on ${end}.`] };
  if (!Number.isInteger(observation.eventCount) || observation.eventCount < 0 ||
      !Number.isInteger(observation.sampleSize) || observation.sampleSize < 0 ||
      !observation.source?.trim() || !validDate(observation.recordedAt) || observation.recordedAt < end || observation.recordedAt > today) {
    return { verdict: "incomplete", reasons: ["Record an event count, sample size, source and date in observation.json."] };
  }
  if (spec.primaryKpi.unit === "ratio" && (observation.sampleSize === 0 || observation.eventCount > observation.sampleSize)) {
    return { verdict: "incomplete", reasons: ["A ratio needs a nonzero sample and an event count no larger than that sample."] };
  }
  if (observation.sampleSize < spec.primaryKpi.minimumSample) {
    return { verdict: "inconclusive", reasons: [`Sample ${observation.sampleSize} is below ${spec.primaryKpi.minimumSample}.`] };
  }
  const value = spec.primaryKpi.unit === "ratio" ? observation.eventCount / observation.sampleSize : observation.eventCount;
  const kpi = spec.primaryKpi;
  const verdict = value >= kpi.successAtLeast ? "supported" : value < kpi.failureBelow ? "rejected" : "inconclusive";
  return { verdict, kpi: kpi.name, value, eventCount: observation.eventCount, sampleSize: observation.sampleSize, source: observation.source, window: spec.window };
}

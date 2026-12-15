import {plotHref} from "./board-navigation.js";

const $ = id => document.getElementById(id);
const plan = $("experiment-plan");
const observation = $("experiment-observation");
const approve = $("experiment-approve");
const reject = $("experiment-reject");
const observe = $("experiment-observe");
const startFeature = $("experiment-start-feature");
let current, targetKey, pending, hooks, sending = false, submittedKey;

const verdicts = {
  supported: "Ziel erreicht",
  rejected: "Ziel verfehlt",
  inconclusive: "Zu wenige Daten",
  incomplete: "Beobachtung unvollständig",
  pending: "Messzeitraum läuft",
};

export function isExperimentRun(run) {
  return run.configuration?.flow?.purpose === "product_experiment";
}

export function experimentStatus(detail) {
  if (!detail?.experiment) return;
  return {
    completed: "Experiment abgeschlossen",
    stopped: "Experiment gestoppt",
    awaiting_approval: "Deine Entscheidung ist gefragt",
  }[detail.run.state];
}

function node(tag, value) {
  const element = document.createElement(tag);
  element.textContent = value;
  return element;
}

function formValues(form, counts) {
  const data = Object.fromEntries(new FormData(form));
  for (const field of counts) data[field] = Number(data[field]);
  return data;
}

function setSending(value) {
  sending = value;
  for (const button of [plan.querySelector("button"), observe, reject, approve, startFeature]) {
    button.disabled = value;
  }
}

async function submit(fn) {
  if (sending) return;
  setSending(true);
  $("experiment-error").textContent = "";
  try {
    await fn();
  } catch (error) {
    $("experiment-error").textContent = error.message;
  } finally {
    setSending(false);
    updateExperimentUi(current);
  }
}

function decide(action, feedback) {
  const request = pending;
  if (!request || !request.outcomes.includes(action) || targetKey === submittedKey) return;
  const {run: {id}} = current.detail;
  const key = targetKey;
  return submit(async () => {
    await hooks.api("/runs/" + id + "/decision", {action, digest:request.digest, feedback});
    submittedKey = key;
    await hooks.refresh();
  });
}

export function initExperimentUi(value) {
  hooks = value;
  plan.onsubmit = event => {
    event.preventDefault();
    const id = current.factoryId;
    submit(async () => {
      const run = await hooks.api("/factories/" + id + "/experiments", formValues(plan, ["minimum", "target"]));
      if (current.preview && current.factoryId === id) {
        plan.reset();
        await hooks.selectRun(run.id);
      }
    });
  };
  observation.onsubmit = event => {
    event.preventDefault();
    const action = pending?.station === "record" ? "approve" : "revise";
    decide(action, JSON.stringify(formValues(observation, ["eventCount", "sampleSize"])));
  };
  startFeature.onclick = () => {
    const {experiment, run} = current.detail;
    if (!experiment?.feature_digest || run.feature_run_id) return;
    submit(async () => {
      const feature = await hooks.api("/runs", {experiment_id:run.id, experiment_digest:experiment.feature_digest});
      if (current.detail?.run.id === run.id) await hooks.selectRun(feature.id);
    });
  };
  reject.onclick = () => decide("reject");
  approve.onclick = () => decide("approve");
}

export function focusExperimentGate() {
  $("experiment-gate-title").focus();
}

function connect(link, runId) {
  link.hidden = !runId;
  if (!runId) return;
  link.href = plotHref({runId});
  link.onclick = event => {
    if (event.button || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    event.preventDefault();
    hooks.selectRun(runId);
  };
}

export function updateExperimentUi(context) {
  current = context;
  const {preview, detail, factoryId} = context;
  const record = detail?.experiment;
  connect($("feature-experiment-source"), detail?.run.experiment_source?.run_id);
  const key = (detail?.run.id || (preview ? factoryId : "")) + ":" + (detail?.run.human_request?.digest || "");
  $("factory-page").toggleAttribute("data-experiment", Boolean(preview || record));
  $("product-experiment").hidden = !preview && !record;
  plan.hidden = !preview;
  $("experiment-record").hidden = !record;
  if (key !== targetKey) {
    targetKey = key;
    $("experiment-error").textContent = "";
  }
  pending = record && detail.run.human_request;
  if (!record) return;
  const {spec, measurements, decision, remaining, today} = record;
  const {run} = detail;
  const kpi = spec.primaryKpi;
  $("experiment-rule").textContent = "Mindestens " + kpi.minimumSample + " Versuche. Ziel sind " +
    kpi.successAtLeast + " Versuche mit der Aktion „" + kpi.event + "“.";
  $("experiment-spec").replaceChildren(...[
    ["Teilnehmende", spec.audience], ["Ablauf", spec.distribution], ["Geplante Datenquelle", kpi.source],
    ["Messzeitraum", spec.window.start + " bis " + spec.window.end],
  ].flatMap(([label, value]) => [node("dt", label), node("dd", value)]));
  const recent = measurements.at(-1)?.evaluation;
  const list = $("experiment-measurements");
  const evidence = JSON.stringify(measurements);
  if (list.dataset.evidence !== evidence) {
    list.dataset.evidence = evidence;
    list.replaceChildren(...measurements.map(({observation: value, evaluation}) => {
      const item = node("li", value.eventCount + " von " + value.sampleSize + " Versuchen mit Aktion · ");
      item.append(node("strong", verdicts[evaluation.verdict]),
        " · " + value.source + " · " + value.recordedAt);
      return item;
    }));
  }
  $("experiment-results").hidden = !measurements.length && !decision;
  $("experiment-decision").textContent = {
    approve: "Owner-Entscheidung · Mit dem Produkt weitermachen. Lauf abgeschlossen.",
    reject: "Owner-Entscheidung · Experiment abgebrochen.",
  }[run.state === "completed" || run.state === "stopped" ? decision : null] || "";
  $("experiment-followup").hidden = !record.feature_digest && !run.feature_run_id;
  startFeature.hidden = $("experiment-followup-note").hidden = !record.feature_digest || Boolean(run.feature_run_id);
  connect($("experiment-open-feature"), run.feature_run_id);
  const actionable = pending && !decision && submittedKey !== targetKey;
  $("experiment-gate").hidden = !actionable;
  const waiting = $("experiment-wait");
  waiting.hidden = Boolean(actionable) || ["stopped", "completed"].includes(run.state);
  waiting.textContent = waiting.hidden ? "" : "Windmill verarbeitet den nächsten Schritt …";
  if (!actionable) return;

  $("experiment-gate-title").textContent = pending.summary;
  if (observation.dataset.gate !== targetKey) {
    observation.reset();
    observation.dataset.gate = targetKey;
    observation.elements.source.value = kpi.source;
    observation.elements.recordedAt.value = today;
  }
  observation.elements.recordedAt.min = spec.window.end;
  observation.elements.recordedAt.max = today;
  const first = pending.station === "record";
  const canRecord = first || (pending.outcomes.includes("revise") && remaining > 0);
  observation.hidden = !canRecord || today < spec.window.end;
  if (today < spec.window.end && canRecord) {
    waiting.hidden = false;
    waiting.textContent = "Beobachtungen können ab dem Messende am " + spec.window.end + " erfasst werden.";
  }
  observe.textContent = measurements.length ? "Weitere Beobachtung auswerten →" : "Beobachtung auswerten →";
  approve.hidden = first || !pending.outcomes.includes("approve") || !["supported", "rejected"].includes(recent?.verdict);
  reject.hidden = !pending.outcomes.includes("reject");
}

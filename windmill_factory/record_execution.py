"""Backend for lines whose immutable inputs and results are stored as records."""

import hashlib
import json
import time
import uuid

from windmill_factory import core, decision_rules, human_decisions, line, portfolio_storage
from windmill_factory.prompts import BASE


open_gate = human_decisions.open_gate
recorded_digest = human_decisions.recorded_digest
decision_digest = human_decisions.decision_digest
apply_decision = human_decisions.apply_decision
stale_decision_message = human_decisions.stale_decision_message


def human_gate_kind(graph, station):
    return "decision"


def accept_reply(run, station, feedback):
    pass


def model_write_workspace(run, stage, work):
    return None


def authorize(run, station):
    station = run["flow"]["stations"][station]
    if station.get("requires_approval") or line.grants_approval(station):
        raise ValueError("Diese Station benötigt eine Planfreigabe in einem Git-basierten Lauf.")
    return None


def actions(run, stage):
    station = run["flow"]["stations"][stage]
    return line.station_actions(station)


def start_station(run):
    decision_rules.for_graph(run["flow"])
    return run["flow"]["start"]


def is_verification(graph, stage):
    return False


def on_complete(run, step):
    pass


def validate_human_input(run, action, digest, feedback):
    rule = decision_rules.for_graph(run["flow"])
    if rule:
        return rule(run, action, digest, feedback)
    return feedback


def execute(run, step, station, work, prior, resuming, evidence, current, execute_worker):
    if not resuming and work.exists():
        work.rename(work.parent / ("interrupted-" + uuid.uuid4().hex))
    work.mkdir(parents=True, exist_ok=True)
    context = {
        "station": step["stage"], "task": run["task"], "values": run["record_input"],
        "previous": run["previous"], "feedback": run["feedback"],
    }
    portfolio_storage.save(work / "input.json", context)
    result = execute_worker(
        {
            "stage": step["stage"], "kind": station["kind"],
            "actions": line.station_actions(station),
            "require_checks": False,
            "capture_output": run["harness"].get("capture_output", station.get("checks", [])),
            "workdir": str(work), "context": context, "harness": run["harness"],
            "prompt": BASE + "\n" + station.get("instructions", ""),
            "message": run["previous"].get("summary", ""),
            "max_turns": station.get("agent_turns", run["flow"]["limits"]["agent_turns"]),
            "command_timeout": station.get("step_seconds", run["flow"]["limits"]["step_seconds"]),
        },
    )
    line.validate_result(station, result)
    with core.LOCK:
        return finish(current(), step, result=result)


def result_digest(step, result):
    return hashlib.sha256(json.dumps([step["input_sha"], step["id"], result], sort_keys=True).encode()).hexdigest()


def finish(run, step, evidence=None, *, result=None):
    result = step["result"] if result is None else result
    sha = result_digest(step, result)
    step.update(state="completed", result=result, output_sha=sha, finished=time.time())
    core.put("steps", step["id"], step)
    run.update(sha=sha, previous=result)
    run["messages"].append({"station": step["stage"], "text": result["summary"], "time": time.time()})
    core.put("runs", run["id"], run)
    return line.stage_response(run, step)

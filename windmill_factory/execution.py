"""Execute pinned Windmill steps and validate transitions against the saved graph."""

import copy
import hashlib
import json
import re
import os
import time
import uuid

import httpx

from windmill_factory import (
    budgets,
    portfolio_storage,
    attachments as order_files,
    core,
    disk,
    factories,
    feature_execution,
    flow,
    line,
    record_execution,
    recovery,
    sessions,
    store,
    worker,
    order_runner,
)
from windmill_factory.errors import ActionError


def backend_for(graph):
    if graph.get("storage") == "records":
        return record_execution
    return feature_execution


def mark_stopped(run, reason, **details):
    run.update(state="stopped", stopped=True, error=reason, **details)
    run.pop("tool_request", None)
    run.pop("tool_answer", None)
    if run.get("tool_step"):
        (core.DATA / "jobs" / run.pop("tool_step") / "tool-resume.json").unlink(missing_ok=True)
    if run.get("workflow_route"):
        from windmill_factory import release_routing

        run["release_decision"] = release_routing.continuation(run)


def start_flow(run):
    graph = run["flow"]
    backend = backend_for(graph)
    if graph.get("engine"):
        actions = run["harness"].get("actions", {})
        for key, station in graph["stations"].items():
            if station["kind"] != "script":
                continue
            selected = backend.actions(run, key)
            if selected is not None and (not selected or any(action not in actions for action in selected)):
                raise ValueError(f"{key}: No complete mapping to executable actions.")
    start = backend.start_station(run)
    if start not in graph["stations"]:
        raise ValueError("Invalid entry point into the saved line.")
    definition = flow.for_run(run)
    path = "f/factory/order_" + run["id"]
    store.request("POST", store.api("/flows/create"), {"path": path, **definition})
    job_id = str(uuid.uuid4())
    run.update(windmill_job_id=job_id, windmill_flow_path=path, execution="windmill", stage=start)
    if graph.get("engine"):
        run.update(cursor=start, transitions=[], transition_limits={})
    core.put("runs", run["id"], run)
    try:
        store.request(
            "POST",
            store.api("/jobs/run/f/" + path + "?job_id=" + job_id),
            {"run_id": run["id"], **{
                key: value for key, value in graph["limits"].items() if key in definition["schema"]["properties"]
            }},
        )
    except Exception:
        # A lost response must not start a second flow. The preassigned job ID is stable.
        if not store.request("GET", store.api("/jobs_u/get/" + job_id), missing=True):
            mark_stopped(run, "The Windmill flow could not be started.")
            core.put("runs", run["id"], run)
            raise


def start_record_run(factory_id, graph, actions, values, task, *, provider=None, capture_output=()):
    """Start a server-owned line whose visits persist as records without a Git checkout."""
    from windmill_factory import factories, model_registry

    snapshot = line.validate_graph({
        **graph, "storage": "records",
        "limits": {"agent_turns": 30, "step_seconds": 900, **graph["limits"]},
    })
    if snapshot.get("publish", {}).get("mode", "none") != "none" or any(
        station.get("requires_approval") or line.grants_approval(station)
        for station in snapshot["stations"].values()
    ):
        raise ValueError("These stations need a Git-based run.")
    if set(capture_output) - actions.keys():
        raise ValueError("Recording needs a known action.")
    factories.require(factory_id)
    if provider is None and any(station["kind"] == "agent" for station in snapshot["stations"].values()):
        raise ValueError("The agent station needs a model.")
    run_id = uuid.uuid4().hex[:12]
    sha = hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()
    run = {
        "id": run_id, "project_id": None, "factory_id": factory_id, "order_id": run_id, "task": task,
        "flow": snapshot, "harness": {"actions": actions, "capture_output": list(capture_output)}, "record_input": values,
        "provider": provider or {}, "station_providers": model_registry.snapshot(snapshot, provider) if provider else {},
        "base_sha": sha, "sha": sha, "created": time.time(), "state": "queued", "stage": graph["start"],
        "history": [], "messages": [], "previous": {}, "feedback": "", "step": None, "revision": 0, "rework": 0,
        "branch": None, "stopped": False, "published": False,
    }
    start_flow(run)
    return core.public_run(run)


def require_run(run_id):
    run = core.get("runs", run_id)
    if not run:
        raise ValueError("Order not found.")
    return run


def require_flow(run_id, *, publication=False):
    run = require_run(run_id)
    root = os.environ.get("WM_ROOT_FLOW_JOB_ID") or os.environ.get("WM_FLOW_JOB_ID")
    expected = run.get("publication_job_id") if publication else None
    if root != (expected or run.get("windmill_job_id")):
        raise ValueError("This step does not belong to the Windmill flow of the order.")
    return run


def retry_publication(run_id):
    """Retry a failed evidence check with the same delivery, gates and native CI loop."""
    from . import release_routing

    with core.LOCK:
        run = require_run(run_id)
        if not release_routing.retryable(run):
            return None
        job = str(uuid.uuid4())
        path = "f/factory/publication_" + job.replace("-", "")
        store.request("POST", store.api("/flows/create"), {
            "path": path, "summary": "Recheck delivery and publish",
            "schema": flow.flow_schema(), "value": {"modules": flow.publication_steps()},
        })
        run.update(publication_job_id=job, publication_started=time.time())
        core.put("runs", run_id, run)
        try:
            store.request("POST", store.api("/jobs/run/f/" + path + "?job_id=" + job), {"run_id": run_id})
        except Exception:
            if not store.request("GET", store.api("/jobs_u/get/" + job), missing=True):
                run.pop("publication_job_id")
                run.pop("publication_started")
                core.put("runs", run_id, run)
                raise
        return core.public_run(run)


def recheck_delivery(run_id):
    from . import release_actions, release_routing

    with core.LOCK:
        run = require_flow(run_id, publication=True)
        if not release_routing.retryable(run, scheduled=True):
            return run
        run.pop("release_decision")
        run.pop("publish_error", None)
        feature_execution.on_complete(run, core.get("steps", run["history"][-1]))
    release_actions.finish(run_id)
    return require_flow(run_id, publication=True)


def checkpoint(run_id, status, stage=None):
    if status in ("publish_pr", "github_ci"):
        from . import github_ci, publication

        run = require_flow(run_id, publication=True)
        if status == "publish_pr" and run.get("publication_job_id"):
            run = recheck_delivery(run_id)
        if (run["state"] != "completed" or not run["flow"]["publish"].get("ci")
                or run.get("engineer_source") or run.get("release_decision", {}).get("target", "complete") != "complete"):
            return {"finished": True, "status": "withheld"}
        if status == "publish_pr":
            published = publication.publish(run_id, automatic=True)
            return {"pr_url": published.get("pr_url")}
        return github_ci.check(run)
    if status == "cursor":
        run = require_flow(run_id)
        return {"stage": run["cursor"], "finished": run["state"] in {"completed", "stopped"}}
    if status == "advance":
        return advance(run_id, stage)
    if status == "invalid_stage":
        raise ValueError("No executable station for the saved transition.")
    if status == "budget_result":
        run = require_flow(run_id)
        return {"run_id": run_id, **run["previous"], "rework": run["rework"]}
    if status in {"stopped", "completed"}:
        with core.LOCK:
            run = require_flow(run_id)
            graph = run["flow"]
            operation = getattr(backend_for(graph), "legacy_checkpoint", None)
            if graph.get("engine") or operation is None:
                raise ValueError("Only a valid transition can complete this line.")
            operation(run, status)
    run = require_flow(run_id)
    return {"run_id": run_id, "status": status, "revision": run["revision"], "rework": run["rework"]}


def advance(run_id, stage):
    transition = _advance(run_id, stage)
    if transition["target"] == "complete":
        from . import release_actions

        release_actions.finish(run_id)
    return transition


def _advance(run_id, stage):
    """Persist exactly one transition for the completed visit, including exhausted routes."""
    with core.LOCK:
        run = require_flow(run_id)
        graph = run["flow"]
        job_id = os.environ["WM_JOB_ID"]
        transitions = run["transitions"]
        if transitions and transitions[-1]["job_id"] == job_id:
            transition = transitions[-1]
            if transition["target"] == "complete":
                backend_for(graph).on_complete(run, core.get("steps", transition["visit_id"]))
            return transition
        if stage != run["cursor"] or run["state"] not in {"running", "completed"}:
            raise ValueError("Outdated station transition.")
        visit = core.get("steps", run["history"][-1]) if run["history"] else None
        if (
            not visit or visit["run_id"] != run_id or visit["stage"] != stage
            or visit["state"] != "completed" or visit["output_sha"] != run["sha"]
        ):
            raise ValueError("A valid station visit is missing for the transition.")
        result = visit["result"]
        status = result["status"]
        target, reason = route(run, visit, status, job_id)
        if target == "stop":
            mark_stopped(run, reason or result["summary"], finished=time.time())
        elif target == "complete":
            run.update(state="completed", step=None, finished=run.get("finished", time.time()))
        run["cursor"] = target
        transition = transitions[-1]
        core.put("runs", run_id, run)
        if target == "complete":
            backend_for(graph).on_complete(run, visit)
        return transition


def route(run, visit, status, job_id):
    """Take one edge of the pinned graph and count it against its limits."""
    graph, stage, transitions = run["flow"], visit["stage"], run["transitions"]
    station = graph["stations"][stage]
    target = station["next"].get(status)
    if target is None:
        raise ValueError("Invalid process result.")
    reason = None
    quota = station.get("retry", {}).get(status)
    edge_limit = station.get("retry_limits", {}).get(status)
    if edge_limit is not None:
        # Count successful returns on this exact edge of the pinned graph.
        consumed = sum(
            edge["source"] == stage and edge["outcome"] == status and edge["target"] == target
            for edge in transitions
        )
    if visit["result"].get("error_kind") == "environment":
        target = "stop"
    elif edge_limit is not None and consumed >= edge_limit:
        target = "stop"
        reason = f"{stage}: Return limit reached for {status}."
    elif quota:
        used = run["transition_limits"].get(quota, 0)
        limit = graph["limits"][quota]
        counter = graph.get("retry_counters", {}).get(quota)
        if used >= limit or (counter and run[counter] >= limit):
            target = "stop"
            reason = graph.get("retry_labels", {}).get(quota, "The limit for the return path has been reached.")
        else:
            run["transition_limits"][quota] = used + 1
            if quota == "rework" and graph["stations"][target].get("operation") == "build":
                run["rework"] += 1
    transition = {
        "job_id": job_id, "visit_id": visit["id"], "source": stage, "outcome": status,
        "target": target, "time": time.time(),
    }
    if quota:
        transition["remaining"] = max(
            0, graph["limits"][quota] - max(
                run["transition_limits"].get(quota, 0),
                run.get(graph.get("retry_counters", {}).get(quota), 0),
            )
        )
        if edge_limit is not None:
            available = edge_limit - consumed - int(target != "stop")
            transition["remaining"] = max(0, min(available, transition["remaining"]))
    transitions.append(transition)
    return target, reason


def return_ci(run_id, findings):
    """Send red CI back along the declared edge. Without a remaining round the published result stays as it is."""
    with core.LOCK:
        run = require_flow(run_id)
        visit = core.get("steps", run["history"][-1])
        station = run["flow"]["stations"][visit["stage"]]
        if (
            "ci_failed" not in station["next"] or run["state"] != "completed" or run["cursor"] != "complete"
            or run.get("product_review") or run.get("archived") or core.order_attempts(run)[-1]["id"] != run_id
        ):
            return False
        before = copy.deepcopy(run)
        target, reason = route(run, visit, "ci_failed", os.environ["WM_JOB_ID"])
        if target == "stop":
            before["publish_error"] += " " + (reason or "The line ends here.")
            core.put("runs", run_id, before)
            return False
        summary = "GitHub CI failed on the published revision: " + "; ".join(item["problem"] for item in findings)
        run.update(state="running", cursor=target, step=None, published=False, replaces=run["delivery"]["sha"],
                   previous={"status": "ci_failed", "summary": summary[:2000], "findings": findings})
        for key in ("finished", "publish_error", "check_input", "release_decision"):
            run.pop(key, None)
        run["messages"].append({"station": visit["stage"], "text": summary[:2000], "time": time.time()})
        core.put("runs", run_id, run)
        return True


def prepare_gate(run_id, kind, station=None):
    with core.LOCK:
        run = require_flow(run_id)
        job_id = os.environ["WM_JOB_ID"]
        if run["state"] == "stopped":
            raise ValueError("The run has already ended.")
        graph = run["flow"]
        backend = backend_for(graph)
        human_visit = kind == "station"
        if graph.get("engine"):
            if station != run["cursor"] or kind not in {"station", "questions", "budget", "tool"}:
                raise ValueError("This station does not expect a human decision.")
            if run.get("gate_job_id") not in (None, job_id):
                raise ValueError("A decision is already open for this station.")
            if kind == "questions" and (run["stage"] != station or run["previous"].get("status") != "questions"):
                raise ValueError("This station has no open question.")
        if kind == "tool":
            if not run.get("tool_request") or run.get("tool_step") != run.get("step"):
                raise ValueError("No tool request for this step.")
            if run.get("gate_job_id") == job_id:
                return {"run_id": run_id, "gate_job_id": job_id}
        if human_visit:
            definition = graph["stations"][station]
            if definition["kind"] != "human":
                raise ValueError("Not a human station.")
            kind = backend.human_gate_kind(graph, station)
            if run.get("gate_job_id") == job_id:
                return {"run_id": run_id, "gate_job_id": job_id, "digest": run["gate_digest"]}
        run.update(
            state="awaiting_approval" if kind in {"approval", "decision"} else "needs_input",
            gate_job_id=job_id,
            gate_kind=kind,
            human_wait_started=time.time(),
        )
        if kind == "budget":
            # The daily or weekly limit can become free again before this gate opens.
            if not run.get("budget_step") or not (
                budgets.blocked(run) or {budgets.DAY, budgets.WEEK} & run["budgets"].keys()
            ):
                raise ValueError("No open budget decision.")
            run["state"] = "budget_paused"
        if kind in {"approval", "decision"}:
            run["step"] = job_id if human_visit else None
            backend.open_gate(run, station)
        if human_visit:
            visit = {
                "id": job_id, "run_id": run_id, "stage": station, "state": "running",
                "input_sha": run["sha"], "created": time.time(), "started": time.time(),
                "execution": "windmill", "result": None,
            }
            core.put("steps", job_id, visit)
            run["history"].append(job_id)
        core.put("runs", run_id, run)
        return {"run_id": run_id, "gate_job_id": job_id, "digest": run.get("gate_digest")}


def validate_decision(run, action, digest=None, feedback="", question_id=None, *, recheck=False, **fields):
    if run.get("tool_request"):
        request = run["tool_request"]
        if (run["state"] != "needs_input" or run.get("gate_kind") != "tool"
                or not run.get("gate_job_id") or not question_id or question_id != request["id"]
                or not digest or digest != request["digest"] or run.get("tool_step") != run["step"]):
            raise ActionError(409, "This tool request is outdated.")
        if not isinstance(feedback, str) or len(feedback) > 1000:
            raise ValueError("Tool feedback must be at most 1,000 characters.")
        if action == "tool_deny" or (
            request["can_allow"] and (action == "tool_once" or (action == "tool_run" and request["can_remember"]))
        ):
            return
        raise ActionError(409, "This decision is not available for this tool.")
    if run["state"] == "budget_paused" and action == "extend_budget":
        if not question_id or question_id != run.get("gate_job_id"):
            raise ActionError(409, "This budget question is outdated.")
        return budgets.extend(run, fields.get("budgets"), recheck=recheck)
    if run["state"] == "awaiting_approval" and action in {"approve", "revise", "reject"}:
        if run["flow"].get("engine") and action not in run["flow"]["stations"][run["stage"]]["outcomes"]:
            raise ActionError(409, "This decision is not possible for this station.")
        backend = backend_for(run["flow"])
        if digest != backend.recorded_digest(run) or digest != backend.decision_digest(run):
            raise ActionError(409, backend.stale_decision_message(run))
        if action == "revise" and not feedback.strip():
            raise ValueError("Please describe the requested change.")
        return backend.validate_human_input(run, action, digest, feedback)
    elif run["state"] == "needs_input" and action in {"reply", "request_draft"}:
        if action == "reply" and not feedback.strip():
            raise ValueError("Please answer the open question.")
        request = core.human_request(run)
        if not request or (question_id and question_id != request["step_id"]):
            raise ActionError(409, "The question has changed. Please open it again.")
        if action == "request_draft":
            station = run["flow"]["stations"][request["station"]]
            if (
                not question_id or feedback or not request["draft_offer"]
                or not run["previous"].get("draft_offer") or run.get("draft_requested")
                or backend_for(run["flow"]) is not feature_execution
                or station.get("crew") != "pair" or not station.get("draft_action")
            ):
                raise ActionError(409, "There is no matching draft offer.")
            return station["draft_action"]
    else:
        raise ActionError(409, "This decision is not possible for the current revision.")


def decide(run_id, action, *, attachments=None, **decision):
    with core.LOCK:
        run = require_run(run_id)
        if not run.get("windmill_job_id"):
            raise ValueError("This historical run is archived. Please start a new attempt.")
        if action == "stop":
            if decision.get("question_id") and (
                run["state"] != "budget_paused" or decision["question_id"] != run.get("gate_job_id")
            ):
                raise ActionError(409, "This budget question is outdated.")
            store.request(
                "POST",
                store.api("/jobs_u/queue/cancel/" + run["windmill_job_id"]),
                {"reason": "Stopped by a human."},
            )
            mark_stopped(run, "Stopped by a human.", finished=time.time())
            if run.get("step"):
                step = core.get("steps", run["step"])
                if step and step["state"] == "running":
                    step.update(state="cancelled", finished=time.time())
                    core.put("steps", step["id"], step)
            core.put("runs", run_id, run)
            if run.get("budget_step"):
                (core.DATA / "jobs" / run["budget_step"] / "budget-resume.json").unlink(missing_ok=True)
            return core.public_run(run)
        validate_decision(run, action, **decision)
        if attachments and action not in {"reply", "revise"}:
            raise ValueError("Add files to an answer or a requested change.")
        added = order_files.check(attachments, run.get("attachments", ()))
        if run.get("tool_request") and run.get("tool_submitted") == run["gate_job_id"]:
            raise ActionError(409, "A decision has already been submitted for this tool.")
        store.resume_gate(run["gate_job_id"], {"action": action, **decision})
        if added:
            # The resumed flow waits for this lock, so its next visit already sees the files.
            run["attachments"] = order_files.claim(factories.order_id(run), added, run.get("attachments", ()))
            core.put("runs", run_id, run)
        if run.get("tool_request"):
            run["tool_submitted"] = run["gate_job_id"]
            core.put("runs", run_id, run)
        return core.public_run(run)


def consume_gate(run_id, decision, gate_job_id):
    with core.LOCK:
        run = require_flow(run_id)
        job_id = os.environ.get("WM_JOB_ID")
        consumed = run.get("last_gate")
        if consumed and consumed["job_id"] == job_id and consumed["gate_job_id"] == gate_job_id:
            return checkpoint(run_id, consumed["status"])
        if run.get("gate_job_id") != gate_job_id:
            raise ActionError(409, "This decision has already been processed.")
        if not isinstance(decision, dict):
            raise ValueError("Invalid decision.")
        validated = validate_decision(run, **{**decision, "recheck": True})
        backend = backend_for(run["flow"])
        action, feedback = decision["action"], decision.get("feedback", "")
        if action in {"tool_once", "tool_run", "tool_deny"}:
            request = run.pop("tool_request")
            run.pop("tool_submitted", None)
            run["tool_answer"] = dict(request, action=action, feedback=feedback)
            if action == "tool_run" and request["digest"] not in run.setdefault("tool_grants", []):
                run["tool_grants"].append(request["digest"])
            feedback = run["feedback"]
        elif action == "extend_budget":
            run["budgets"] = validated
            budgets.grant(run, decision["budgets"])
            run.setdefault("budget_history", []).append({"time": time.time(), "changes": decision["budgets"]})
            feedback = run["feedback"]
        elif action in {"reply", "request_draft"}:
            request = core.human_request(run)
            if action == "request_draft":
                run["draft_requested"] = True
                feedback = validated

            run["messages"].append(
                {
                    "station": request["station"],
                    "role": "user",
                    "text": feedback,
                    "question_id": request["step_id"],
                    "questions": request["questions"],
                    "time": time.time(),
                }
            )
        else:
            feedback = validated
            text = backend.apply_decision(run, action, feedback)
            run["messages"].append(
                {"station": run["stage"], "text": text, "time": time.time(), "digest": decision["digest"]}
            )
            if run["flow"].get("engine"):
                visit = core.get("steps", gate_job_id)
                result = {"status": action, "summary": text, "digest": decision["digest"]}
                visit.update(state="completed", output_sha=run["sha"], finished=time.time(), result=result)
                core.put("steps", gate_job_id, visit)
                run["previous"] = result
        run.update(feedback=feedback, state="running", gate_job_id=None)
        run.setdefault("human_events", []).append({"action": action, "time": time.time()})
        run["human_wait_seconds"] = run.get("human_wait_seconds", 0) + max(
            0, time.time() - run.pop("human_wait_started", time.time())
        )
        status = "revise" if action in {"reply", "request_draft"} else action
        if run["flow"].get("engine"):
            run["last_gate"] = {"job_id": job_id, "gate_job_id": gate_job_id, "status": status}
        core.put("runs", run_id, run)
        return checkpoint(run_id, status)


def execute_stage(run_id, stage):
    # Windmill can redeliver the same job after a lost worker heartbeat.
    # Serialize that job only. Human decisions and other runs stay independent.
    job_id = os.environ["WM_JOB_ID"]
    with store.FileLock(core.DATA / "jobs" / job_id / "execution.lock"):
        return _execute_stage(run_id, stage, job_id)


def _execute_stage(run_id, stage, job_id):
    from . import tool_gate

    started = time.monotonic()
    with core.LOCK:
        run = require_flow(run_id)
        if run["state"] == "stopped" or stage not in run["flow"]["stations"]:
            raise ValueError("The order has stopped or the process is unknown.")
        graph = run["flow"]
        station = graph["stations"][stage]
        backend = backend_for(graph)
        if graph.get("engine") and (run["cursor"] != stage or station["kind"] == "human"):
            raise ValueError("It is not yet this station’s turn in the saved graph.")
        # A budget grant creates a new native job for the same logical step.
        # Its redelivery must still find that step after budget_step was cleared.
        native_job = job_id
        retry = run.get("model_step")
        tool_step = run.get("tool_step")
        resuming = retry or tool_step or run.get("budget_step")
        policy_settings = run.get("recovery", {}).get(stage)
        if retry and not policy_settings:
            raise ValueError("Recovery policy missing.")
        if run.get("stage_job_id") == native_job:
            if resuming and run["stage"] == stage:
                if tool_step:
                    return {"run_id": run_id, "status": "tool_pause"}
                return {"run_id": run_id, "status": "model_retry" if retry else "budget_pause"}
            job_id = run["history"][-1]
        elif resuming:
            if run["stage"] != stage or run["state"] != "running" or run["step"] != resuming:
                raise ValueError("Invalid station continuation.")
            job_id = resuming
        prior = core.get("steps", job_id)
        if prior and (prior["run_id"] != run_id or prior["stage"] != stage):
            raise ValueError("This job belongs to another step.")
        recorded = run["history"][-1:] == [job_id]
        if prior and prior["state"] == "completed" and run["sha"] == prior.get("output_sha") and recorded:
            backend.on_complete(run, prior)
            return line.stage_response(run, prior)
        if run["state"] == "completed":
            raise ValueError("The order has already been completed.")
        if prior and (
            prior["input_sha"] != run["sha"]
            or prior["state"] not in ("running", "completed")
            or (not recorded and (prior.get("pending") or prior["state"] == "completed"))
            or (recorded and (run["step"] != job_id or run["state"] != "running" or run["stage"] != stage))
            or (not recorded and job_id in run["history"])
        ):
            raise ValueError("The interrupted step is outdated.")
        evidence = backend.authorize({**run, "history": run["history"][:-1]} if recorded else run, stage)
        if prior and not resuming:
            prior["redeliveries"] = prior.get("redeliveries", 0) + 1
            if prior.get("pending") or prior["state"] == "completed":
                core.put("steps", job_id, prior)
                return backend.finish(run, prior, evidence)
        step = {
            "id": job_id,
            "run_id": run_id,
            "stage": stage,
            "state": "running",
            "created": time.time(),
            "started": time.time(),
            "input_sha": run["sha"],
            "result": None,
            "execution": "windmill",
        }
        if backend.is_verification(graph, stage):
            step["verification"] = True
        if run["flow"]["stations"][stage]["kind"] == "agent":
            from windmill_factory.model_registry import public_model

            provider = run.get("station_providers", {}).get(stage, run["provider"])
            step["model_settings"] = public_model(provider)
        run.update(stage=stage, step=job_id, stage_job_id=native_job, state="running")
        if prior:
            step = prior
        if retry:
            step["recovery"]["started"] = time.time()
            recovery.activity(step, "work", model=step["recovery"]["model"], resumed=True)
        if resuming:
            if tool_step:
                if not run.get("tool_answer"):
                    raise ValueError("This tool request has no answer.")
                run.pop("tool_step")
                answer = run.pop("tool_answer")
            else:
                run.pop("model_step" if retry else "budget_step")
        if not recorded:
            run["history"].append(job_id)
        core.put("steps", job_id, step)
        core.put("runs", run_id, run)
    work = core.DATA / "jobs" / job_id / "repo"
    work.parent.mkdir(parents=True, exist_ok=True)
    saved = work.parent / "budget-resume.json"
    tool_path = work.parent / "tool-resume.json"
    checkpoint_path = work.parent / "model-resume.json"
    binding = [run_id, job_id, stage, step["input_sha"]]
    seconds = station.get("step_seconds", graph["limits"]["step_seconds"])

    def current():
        latest = require_flow(run_id)
        if latest["state"] != "running" or latest.get("step") != job_id or latest["sha"] != step["input_sha"]:
            raise ValueError("Late result from a stopped job.")
        return latest

    def execute_worker(config, script=None):
        if retry:
            checkpoint = portfolio_storage.read(checkpoint_path)
            if (not checkpoint or checkpoint["binding"] != binding or not work.is_dir()
                    or core.git(work, "rev-parse", "HEAD") != step["input_sha"]):
                raise ValueError("The model checkpoint is missing or outdated.")
            config["resume"] = checkpoint["resume"]
        elif tool_step:
            checkpoint = portfolio_storage.read(tool_path)
            if (not checkpoint or checkpoint["binding"] != binding or not work.is_dir()
                    or checkpoint["request"] != {k: v for k, v in answer.items() if k not in {"feedback", "action"}}
                    or (backend is feature_execution and core.git(work, "rev-parse", "HEAD") != step["input_sha"])):
                raise ValueError("The tool checkpoint is missing or outdated.")
            config["resume"] = checkpoint["resume"]
            config["tool_answer"] = answer
            tool_path.unlink()
        elif resuming:
            config["resume"] = portfolio_storage.read(saved)
            if not config["resume"]:
                raise ValueError("The saved working state is missing or outdated.")
        try:
            from .sandbox import policy
            if station.get("tool_policy"):
                from .browser_login import secret_values
                protected = sessions.credentials(step, run) + secret_values()
                config["tool_sensitive"] = lambda value: any(s in value for s in protected)
            from . import diagnostics
            config["tool_timing"] = lambda name, start, output: diagnostics.record(
                core.DATA / "jobs" / step["id"], name, start, output, bool(station.get("tool_policy"))
            )
            config["failed_output"] = lambda action, output: diagnostics.keep_output(
                core.DATA / "jobs" / step["id"], action, output, sessions.credentials(step, run)
            )
            config["tool_station"] = station
            config["tool_binding"] = dict(stage=stage, run_id=run_id, sha=step["input_sha"], job_id=job_id)
            config["tool_record"] = lambda event: tool_gate.record(run_id, job_id, event)
            config["tool_grants"] = run.get("tool_grants", [])
            config["sandbox"] = policy(graph.get("sandbox", {}), station.get("sandbox", {}))
            if station.get("harness"):
                from . import agent_session

                agent_session.validate(station, graph)
                config["native_session"] = lambda settings, runtime: agent_session.execute(
                    settings, runtime, step=step, run=run, station=station,
                    seconds=seconds - (time.monotonic() - started),
                )
            write_workspace = backend.model_write_workspace(run, stage, work)
            if (order_runner.enabled() or config["sandbox"]["enabled"] or config.get("access", {}).get("tools") is not None
                    or station.get("tool_policy")):
                write_workspace = None

            def request(payload):
                if not policy_settings:
                    return sessions.request(step, run, payload, write_workspace=write_workspace)
                portfolio_storage.save(checkpoint_path, dict(binding=binding, resume=config["resume"]))
                response = sessions.request(
                    step, run, payload, write_workspace=write_workspace,
                    remaining=lambda: seconds - (time.monotonic() - started) - min(20, seconds / 5),
                )
                checkpoint_path.unlink(missing_ok=True)
                return response

            with order_files.provide(config, run, work.parent,
                                     isolated=order_runner.enabled() or config["sandbox"]["enabled"]):
                result = worker.main(
                    config,
                    request,
                    script=script,
                )
        except tool_gate.Pause as pause:
            portfolio_storage.save(tool_path, dict(binding=binding, request=pause.request, resume=config["resume"]))
            raise
        except budgets.Pause:
            portfolio_storage.save(saved, config["resume"])
            raise
        if resuming:
            saved.unlink(missing_ok=True)
        return result

    try:
        # A resumed conversation keeps its saved state, so it continues even with little space.
        if not resuming and (station.get("harness") or line.station_actions(station)):
            disk.require()
        return backend.execute(run, step, station, work, prior, resuming, evidence, current, execute_worker)
    except recovery.Continue:
        with core.LOCK:
            latest = current()
            latest["model_step"] = job_id
            step["recovery"]["queued"] = time.time()
            recovery.activity(step, "retry", until=time.time() + 10, **step["recovery"])
            core.put("steps", job_id, step)
            core.put("runs", run_id, latest)
        return {"run_id": run_id, "status": "model_retry"}
    except tool_gate.Pause as pause:
        with core.LOCK:
            latest = current()
            latest.update(tool_step=job_id, tool_request=pause.request)
            core.put("runs", run_id, latest)
        return {"run_id": run_id, "status": "tool_pause"}
    except budgets.Pause:
        with core.LOCK:
            latest = current()
            latest["budget_step"] = job_id
            core.put("runs", run_id, latest)
        return {"run_id": run_id, "status": "budget_pause"}
    except Exception as error:
        with core.LOCK:
            if "pending" not in step and step["state"] == "running":
                failed = core.get("steps", job_id)
                if failed and failed["state"] == "running":
                    record_failure(failed, failure_code(error))
        raise
    finally:
        worker.clean_children()


# Only these messages cross the job boundary. Exception text, paths and native
# error payloads can contain credentials, model responses or shell commands.
FAILURES = {
    "paths": (
        "A change is outside the allowed write area.",
        "Check the order and allowed paths before a new attempt.",
    ),
    "git": (
        "The Git revision could not be applied safely.",
        "Compare the last saved commit with the run branch. Do not overwrite any changes.",
    ),
    "repeat": (
        "Planning repeated a question already answered for this revision.",
        "Review the saved answer and use Try again to restart planning with the discussion.",
    ),
    "response_timeout": (
        "The model did not respond before the response limit.",
        "Check model availability and the response limit before trying again.",
    ),
    "capacity": (
        "The model is at capacity. Automatic recovery has ended.",
        "Check model availability before trying again.",
    ),
    "connection": (
        "The connection to the model was interrupted repeatedly.",
        "Check the network connection of the Factory workers, then use Try again.",
    ),
    "timeout": (
        "The available time has run out.",
        "Check the station time limit. Try again starts a new attempt with your previous answers.",
    ),
    "worker": (
        "Windmill lost contact with the worker.",
        "Check the worker and whether a job is still active before you try the order again.",
    ),
    "cancel": (
        "Windmill cancelled the order.",
        "Check the reason for the cancellation and start a new attempt only if needed.",
    ),
    "model": (
        "The model response could not be processed.",
        "Check the model configuration and test the connection before a new attempt.",
    ),
    "disk": (
        "The disk of the Factory is full or almost full.",
        "Free space on the computer and in Docker, then use Try again. Interrupted checks repeat on the finished build.",
    ),
    "station": (
        "The station could not complete its work.",
        "Check the job log in Windmill and fix the cause before a new attempt.",
    ),
    "flow": (
        "Windmill ended the flow without a usable result.",
        "Check the last flow step in Windmill and whether any jobs are still active.",
    ),
}


def failure_code(error):
    if isinstance(error, recovery.Capacity):
        return "capacity"
    if isinstance(error, recovery.ResponseTimeout):
        return "response_timeout"
    if isinstance(error, recovery.ConnectionLost):
        return "connection"
    if isinstance(error, disk.Full):
        return "disk"
    if isinstance(error, feature_execution.RepeatedQuestion):
        return "repeat"
    text = str(error).lower()
    if "forbidden file change" in text or "forbidden file" in text:
        return "paths"
    if "timeout" in text or "timed out" in text or "duration limit" in text:
        return "timeout"
    if "heartbeat" in text or "zombie" in text or "last ping" in text:
        return "worker"
    if "cancel" in text:
        return "cancel"
    if "git failed" in text or "unexpected git revision" in text:
        return "git"
    if "invalid status" in text or "process result" in text or isinstance(error, json.JSONDecodeError):
        return "model"
    return "station" if isinstance(error, Exception) else "flow"


def record_failure(step, code):
    step.update(
        state="failed",
        failure_code=code,
        finished=time.time(),
        result={"status": "failed", "summary": FAILURES[code][0]},
    )
    core.put("steps", step["id"], step)


def native_timeout(run):
    """The parent flow can lose a child cancellation reason. Never expose raw job text."""
    if run.get("execution") != "windmill" or not run.get("stage_job_id"):
        return None
    try:
        job_id = str(uuid.UUID(run["stage_job_id"]))
        job = store.request("GET", store.api("/jobs_u/get/" + job_id), missing=True)
    except (ValueError, RuntimeError, OSError, httpx.HTTPError):
        return None
    if not job or not job.get("canceled"):
        return None
    match = re.search(r"exceeded the (\d+)s (?:custom )?timeout", job.get("canceled_reason") or "")
    return match[1] if match else None


def timeout_view(run):
    if (run.get("failure") or {}).get("code") not in {"flow", "cancel"}:
        return run
    seconds = native_timeout(run)
    if not seconds:
        return run
    return {
        **run, "error": f"Windmill stopped this station after its {seconds}-second time limit.",
        "failure": {**run["failure"], "code": "timeout", "next": FAILURES["timeout"][1]},
    }


def stop_failed(run, error):
    if run["state"] in {"completed", "stopped"}:
        return
    step = core.get("steps", run.get("step"))
    code = failure_code(error)
    if step and step["stage"] == run["stage"]:
        if step.get("pending"):
            code = "git"
        elif step.get("failure_code") and code == "flow":
            code = step["failure_code"]
        if step["state"] == "running":
            record_failure(step, code)
    reason, action = FAILURES[code]
    mark_stopped(
        run, reason, finished=time.time(),
        failure={"code": code, "next": action, "redeliveries": (step or {}).get("redeliveries", 0)},
    )
    resolved = timeout_view(run)
    if resolved is not run:
        run.update(resolved)
        if step and step.get("failure_code") == code:
            step.update(failure_code="timeout", result={"status": "failed", "summary": run["error"]})
            core.put("steps", step["id"], step)
    core.put("runs", run["id"], run)


def fail_run(run_id, error=None):
    with core.LOCK:
        stop_failed(require_flow(run_id), error)
    return {"run_id": run_id, "status": "failed"}


def reconcile(run):
    """Project native cancellation/failure into the UI; never advance the flow."""
    if run.get("execution") != "windmill" or run["state"] in {"completed", "stopped"}:
        return run
    job = store.request("GET", store.api("/jobs_u/get/" + run["windmill_job_id"]), missing=True)
    if job and "success" in job and (job.get("canceled") or not job["success"]):
        with core.LOCK:
            run = require_run(run["id"])
            stop_failed(run, "canceled" if job.get("canceled") else job.get("result"))
    return run

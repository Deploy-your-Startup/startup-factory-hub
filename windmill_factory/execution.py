"""Execute pinned Windmill steps and validate transitions against the saved graph."""

import hashlib
import json
import os
import time
import uuid

from windmill_factory import (
    budgets,
    portfolio_storage,
    core,
    feature_execution,
    flow,
    line,
    record_execution,
    sessions,
    store,
    worker,
)
from windmill_factory.errors import ActionError


def backend_for(graph):
    if graph.get("storage") == "records":
        return record_execution
    return feature_execution


def mark_stopped(run, reason, **details):
    run.update(state="stopped", stopped=True, error=reason, **details)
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
                raise ValueError(f"{key}: Keine vollständige Zuordnung zu ausführbaren Aktionen.")
    start = backend.start_station(run)
    if start not in graph["stations"]:
        raise ValueError("Ungültiger Einstieg in die gespeicherte Linie.")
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
            mark_stopped(run, "Windmill-Flow konnte nicht gestartet werden.")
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
        raise ValueError("Diese Stationen benötigen einen Git-basierten Lauf.")
    if set(capture_output) - actions.keys():
        raise ValueError("Aufzeichnung benötigt eine bekannte Aktion.")
    factories.require(factory_id)
    if provider is None and any(station["kind"] == "agent" for station in snapshot["stations"].values()):
        raise ValueError("Für die Agentenstation wird ein Modell benötigt.")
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
        raise ValueError("Auftrag nicht gefunden.")
    return run


def require_flow(run_id):
    run = require_run(run_id)
    root = os.environ.get("WM_ROOT_FLOW_JOB_ID") or os.environ.get("WM_FLOW_JOB_ID")
    if root != run.get("windmill_job_id"):
        raise ValueError("Dieser Schritt gehört nicht zum Windmill-Flow des Auftrags.")
    return run


def checkpoint(run_id, status, stage=None):
    if status == "cursor":
        run = require_flow(run_id)
        return {"stage": run["cursor"], "finished": run["state"] in {"completed", "stopped"}}
    if status == "advance":
        return advance(run_id, stage)
    if status == "invalid_stage":
        raise ValueError("Keine ausführbare Station für den gespeicherten Übergang.")
    if status == "budget_result":
        run = require_flow(run_id)
        return {"run_id": run_id, **run["previous"], "rework": run["rework"]}
    if status in {"stopped", "completed"}:
        with core.LOCK:
            run = require_flow(run_id)
            graph = run["flow"]
            operation = getattr(backend_for(graph), "legacy_checkpoint", None)
            if graph.get("engine") or operation is None:
                raise ValueError("Nur ein gültiger Übergang kann diese Linie abschließen.")
            operation(run, status)
    run = require_flow(run_id)
    return {"run_id": run_id, "status": status, "revision": run["revision"], "rework": run["rework"]}


def advance(run_id, stage):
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
            raise ValueError("Veralteter Stationsübergang.")
        visit = core.get("steps", run["history"][-1]) if run["history"] else None
        if (
            not visit or visit["run_id"] != run_id or visit["stage"] != stage
            or visit["state"] != "completed" or visit["output_sha"] != run["sha"]
        ):
            raise ValueError("Für den Übergang fehlt ein gültiger Stationsbesuch.")
        result = visit["result"]
        status = result["status"]
        station = graph["stations"][stage]
        target = station["next"].get(status)
        if target is None:
            raise ValueError("Ungültiges Prozessergebnis.")
        reason = None
        quota = station.get("retry", {}).get(status)
        if result.get("error_kind") == "environment":
            target = "stop"
        elif quota:
            used = run["transition_limits"].get(quota, 0)
            limit = graph["limits"][quota]
            counter = graph.get("retry_counters", {}).get(quota)
            if used >= limit or (counter and run[counter] >= limit):
                target = "stop"
                reason = graph.get("retry_labels", {}).get(quota, "Limit für den Rückweg erreicht.")
            else:
                run["transition_limits"][quota] = used + 1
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
        if target == "stop":
            mark_stopped(run, reason or result["summary"], finished=time.time())
        elif target == "complete":
            run.update(state="completed", step=None, finished=run.get("finished", time.time()))
        run["cursor"] = target
        transitions.append(transition)
        core.put("runs", run_id, run)
        if target == "complete":
            backend_for(graph).on_complete(run, visit)
        return transition


def prepare_gate(run_id, kind, station=None):
    with core.LOCK:
        run = require_flow(run_id)
        job_id = os.environ["WM_JOB_ID"]
        if run["state"] == "stopped":
            raise ValueError("Der Lauf ist bereits beendet.")
        graph = run["flow"]
        backend = backend_for(graph)
        human_visit = kind == "station"
        if graph.get("engine"):
            if station != run["cursor"] or kind not in {"station", "questions", "budget"}:
                raise ValueError("Diese Station erwartet keine menschliche Entscheidung.")
            if run.get("gate_job_id") not in (None, job_id):
                raise ValueError("Für diese Station ist bereits eine Entscheidung offen.")
            if kind == "questions" and (run["stage"] != station or run["previous"].get("status") != "questions"):
                raise ValueError("Diese Station hat keine offene Rückfrage.")
        if human_visit:
            definition = graph["stations"][station]
            if definition["kind"] != "human":
                raise ValueError("Keine menschliche Station.")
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
            if not run.get("budget_step") or not budgets.blocked(run):
                raise ValueError("Keine offene Budgetentscheidung.")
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


def validate_decision(run, action, digest=None, feedback="", question_id=None, **fields):
    if run["state"] == "budget_paused" and action == "extend_budget":
        if not question_id or question_id != run.get("gate_job_id"):
            raise ActionError(409, "Diese Budgetfrage ist veraltet.")
        return budgets.extend(run, fields.get("budgets"))
    if run["state"] == "awaiting_approval" and action in {"approve", "revise", "reject"}:
        if run["flow"].get("engine") and action not in run["flow"]["stations"][run["stage"]]["outcomes"]:
            raise ActionError(409, "Diese Entscheidung ist für diese Station nicht möglich.")
        backend = backend_for(run["flow"])
        if digest != backend.recorded_digest(run) or digest != backend.decision_digest(run):
            raise ActionError(409, backend.stale_decision_message(run))
        if action == "revise" and not feedback.strip():
            raise ValueError("Bitte den Änderungswunsch beschreiben.")
        return backend.validate_human_input(run, action, digest, feedback)
    elif run["state"] == "needs_input" and action == "reply":
        if not feedback.strip():
            raise ValueError("Bitte die offene Frage beantworten.")
        request = core.human_request(run)
        if not request or (question_id and question_id != request["step_id"]):
            raise ActionError(409, "Die Rückfrage hat sich geändert. Bitte erneut öffnen.")
    else:
        raise ActionError(409, "Diese Entscheidung ist für den aktuellen Stand nicht möglich.")


def decide(run_id, action, **decision):
    with core.LOCK:
        run = require_run(run_id)
        if not run.get("windmill_job_id"):
            raise ValueError("Dieser historische Lauf ist archiviert. Bitte einen neuen Versuch starten.")
        if action == "stop":
            if decision.get("question_id") and (
                run["state"] != "budget_paused" or decision["question_id"] != run.get("gate_job_id")
            ):
                raise ActionError(409, "Diese Budgetfrage ist veraltet.")
            store.request(
                "POST",
                store.api("/jobs_u/queue/cancel/" + run["windmill_job_id"]),
                {"reason": "Vom Menschen gestoppt."},
            )
            mark_stopped(run, "Vom Menschen gestoppt.", finished=time.time())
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
        # Resume is authenticated. The subsequent native flow step independently revalidates the digest.
        gate = store.request("GET", store.api("/jobs_u/get/" + run["gate_job_id"]))
        store.request(
            "POST", store.api("/jobs/flow/resume/" + gate["parent_job"]), {"action": action, **decision}
        )
        return core.public_run(run)


def consume_gate(run_id, decision, gate_job_id):
    with core.LOCK:
        run = require_flow(run_id)
        job_id = os.environ.get("WM_JOB_ID")
        consumed = run.get("last_gate")
        if consumed and consumed["job_id"] == job_id and consumed["gate_job_id"] == gate_job_id:
            return checkpoint(run_id, consumed["status"])
        if run.get("gate_job_id") != gate_job_id:
            raise ActionError(409, "Diese Entscheidung wurde bereits verarbeitet.")
        if not isinstance(decision, dict):
            raise ValueError("Ungültige Entscheidung.")
        validated = validate_decision(run, **decision)
        backend = backend_for(run["flow"])
        action, feedback = decision["action"], decision.get("feedback", "")
        if action == "extend_budget":
            run["budgets"] = validated
            run.setdefault("budget_history", []).append({"time": time.time(), "changes": decision["budgets"]})
            feedback = run["feedback"]
        elif action == "reply":
            request = core.human_request(run)
            backend.accept_reply(run, request["station"], feedback)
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
        status = "revise" if action == "reply" else action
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
    with core.LOCK:
        run = require_flow(run_id)
        if run["state"] == "stopped" or stage not in run["flow"]["stations"]:
            raise ValueError("Auftrag gestoppt oder Prozess unbekannt.")
        graph = run["flow"]
        station = graph["stations"][stage]
        backend = backend_for(graph)
        if graph.get("engine") and (run["cursor"] != stage or station["kind"] == "human"):
            raise ValueError("Diese Station ist im gespeicherten Graph noch nicht an der Reihe.")
        # A budget grant creates a new native job for the same logical step.
        # Its redelivery must still find that step after budget_step was cleared.
        native_job = job_id
        resuming = run.get("budget_step")
        if run.get("stage_job_id") == native_job:
            if resuming and run["stage"] == stage:
                return {"run_id": run_id, "status": "budget_pause"}
            job_id = run["history"][-1]
        elif resuming:
            if run["stage"] != stage or run["state"] != "running" or run["step"] != resuming:
                raise ValueError("Ungültige Budgetfortsetzung.")
            job_id = resuming
        prior = core.get("steps", job_id)
        if prior and (prior["run_id"] != run_id or prior["stage"] != stage):
            raise ValueError("Dieser Job gehört zu einem anderen Schritt.")
        recorded = run["history"][-1:] == [job_id]
        if prior and prior["state"] == "completed" and run["sha"] == prior.get("output_sha") and recorded:
            backend.on_complete(run, prior)
            return line.stage_response(run, prior)
        if run["state"] == "completed":
            raise ValueError("Auftrag bereits abgeschlossen.")
        if prior and (
            prior["input_sha"] != run["sha"]
            or prior["state"] not in ("running", "completed")
            or (not recorded and (prior.get("pending") or prior["state"] == "completed"))
            or (recorded and (run["step"] != job_id or run["state"] != "running" or run["stage"] != stage))
            or (not recorded and job_id in run["history"])
        ):
            raise ValueError("Der unterbrochene Schritt ist veraltet.")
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
        if resuming:
            run.pop("budget_step")
        if not recorded:
            run["history"].append(job_id)
        core.put("steps", job_id, step)
        core.put("runs", run_id, run)
    work = core.DATA / "jobs" / job_id / "repo"
    work.parent.mkdir(parents=True, exist_ok=True)
    saved = work.parent / "budget-resume.json"
    def current():
        latest = require_flow(run_id)
        if latest["state"] != "running" or latest.get("step") != job_id or latest["sha"] != step["input_sha"]:
            raise ValueError("Verspätetes Ergebnis eines gestoppten Jobs.")
        return latest

    def execute_worker(config, script=None):
        if resuming:
            config["resume"] = portfolio_storage.read(saved)
            if not config["resume"]:
                raise ValueError("Gesicherter Arbeitsstand fehlt oder ist veraltet.")
        try:
            write_workspace = backend.model_write_workspace(run, stage, work)
            if config.get("access", {}).get("tools") is not None:
                write_workspace = None
            result = worker.main(
                config,
                lambda payload: sessions.request(step, run, payload, write_workspace=write_workspace),
                script=script,
            )
        except budgets.Pause:
            portfolio_storage.save(saved, config["resume"])
            raise
        if resuming:
            saved.unlink(missing_ok=True)
        return result

    try:
        return backend.execute(run, step, station, work, prior, resuming, evidence, current, execute_worker)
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
        "Eine Änderung liegt außerhalb des erlaubten Schreibbereichs.",
        "Prüfe Auftrag und erlaubte Pfade vor einem neuen Versuch.",
    ),
    "git": (
        "Der Git-Stand konnte nicht sicher übernommen werden.",
        "Vergleiche den letzten gespeicherten Commit mit dem Laufbranch. Überschreibe keine Änderungen.",
    ),
    "timeout": (
        "Die verfügbare Zeit ist abgelaufen.",
        "Prüfe Stationsdauer und Zeitlimit vor einem neuen Versuch.",
    ),
    "worker": (
        "Windmill hat den Kontakt zum Worker verloren.",
        "Prüfe den Worker und ob noch ein Job aktiv ist, bevor du den Auftrag erneut versuchst.",
    ),
    "cancel": (
        "Windmill hat den Auftrag abgebrochen.",
        "Prüfe den Abbruchgrund und starte nur bei Bedarf einen neuen Versuch.",
    ),
    "model": (
        "Die Modellantwort konnte nicht verarbeitet werden.",
        "Prüfe die Modellkonfiguration und teste die Verbindung vor einem neuen Versuch.",
    ),
    "station": (
        "Die Station konnte ihre Arbeit nicht abschließen.",
        "Prüfe das Jobprotokoll in Windmill und behebe die Ursache vor einem neuen Versuch.",
    ),
    "flow": (
        "Windmill hat den Ablauf ohne verwertbares Ergebnis beendet.",
        "Prüfe den letzten Flow-Schritt in Windmill und ob noch Jobs aktiv sind.",
    ),
}


def failure_code(error):
    text = str(error).lower()
    if "unerlaubte dateiänderung" in text or "unzulässige datei" in text:
        return "paths"
    if "timeout" in text or "timed out" in text or "duration limit" in text:
        return "timeout"
    if "heartbeat" in text or "zombie" in text or "last ping" in text:
        return "worker"
    if "cancel" in text:
        return "cancel"
    if "git failed" in text or "abweichender git-stand" in text:
        return "git"
    if "invalid status" in text or "prozessergebnis" in text or isinstance(error, json.JSONDecodeError):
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

"""Windmill step implementations. Branches and loops live exclusively in flow.py."""

import fnmatch
import hashlib
import json
import os
import tempfile
import time
import uuid

from windmill_factory import (
    budgets,
    portfolio_storage,
    core,
    delivery,
    flow,
    line,
    local_skills,
    sessions,
    store,
    worker,
    write_policy,
)
from windmill_factory.errors import ActionError
from windmill_factory.prompts import BASE, station_prompt


def start_flow(run):
    graph = run["flow"]
    if graph.get("engine"):
        actions = run["harness"].get("actions", {})
        for key, station in graph["stations"].items():
            if station["kind"] != "script" or station["role"] in {"rework", "result"}:
                continue
            selected = station.get("setup", []) + station.get("checks", [])
            if not selected or any(action not in actions for action in selected):
                raise ValueError(f"{key}: Keine vollständige Zuordnung zu ausführbaren Aktionen.")
    definition = flow.for_run(run)
    path = "f/factory/order_" + run["id"]
    store.request("POST", store.api("/flows/create"), {"path": path, **definition})
    job_id = str(uuid.uuid4())
    resume = graph.get("resume", {})
    start = (
        resume.get("verification", "verify") if run.get("resume_verify")
        else resume.get("implementation", "implement") if run.get("resume_implementation")
        else graph.get("start", "specify")
    )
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
            run.update(state="stopped", stopped=True, error="Windmill-Flow konnte nicht gestartet werden.")
            core.put("runs", run["id"], run)
            raise


def start_record_run(factory_id, graph, actions, values, task, *, provider=None):
    """Start a server-owned line whose visits persist as records without a Git checkout."""
    from windmill_factory import factories, model_registry

    snapshot = line.validate_graph({
        **graph, "storage": "records",
        "limits": {"agent_turns": 30, "step_seconds": 900, **graph["limits"]},
    })
    if snapshot.get("publish", {}).get("mode", "none") != "none" or any(
        station.get("requires_approval") or station["role"] in line.FEATURE_ROLES.values()
        for station in snapshot["stations"].values()
    ):
        raise ValueError("Diese Stationen benötigen einen Git-basierten Lauf.")
    factories.require(factory_id)
    if provider is None and any(station["kind"] == "agent" for station in snapshot["stations"].values()):
        raise ValueError("Für die Agentenstation wird ein Modell benötigt.")
    run_id = uuid.uuid4().hex[:12]
    sha = hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()
    run = {
        "id": run_id, "project_id": None, "factory_id": factory_id, "order_id": run_id, "task": task,
        "flow": snapshot, "harness": {"actions": actions}, "record_input": values,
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
    if status == "stopped":
        with core.LOCK:
            run = require_flow(run_id)
            if run["state"] != "stopped":
                previous = run.get("previous") or {}
                reason = previous.get("summary") or "Der Lauf wurde beendet."
                if run["stage"] == "approval":
                    reason = run["messages"][-1]["text"]
                elif previous.get("status") in {"revise", "questions"} and run["stage"] in {
                    "specify",
                    "plan_review",
                }:
                    reason = "Limit für Planüberarbeitungen erreicht."
                elif (
                    run["stage"] in {"verify", "review", "second_review"}
                    and previous.get("error_kind") != "environment"
                ):
                    routes = run["flow"]["stations"][run["stage"]]["next"]
                    if (
                        routes.get(previous.get("status")) == "rework"
                        and run["rework"] >= run["flow"]["limits"]["rework"]
                    ):
                        reason = "Limit für Nacharbeit erreicht."
                run.update(state="stopped", stopped=True, finished=time.time(), error=reason)
                core.put("runs", run_id, run)
    if status == "completed":
        with core.LOCK:
            run = require_flow(run_id)
            if (
                run["state"] != "running"
                or "result" in run["flow"]["stations"]
                or run["stage"] not in {"review", "second_review"}
                or run["previous"]["status"] != "pass"
            ):
                raise ValueError("Abschluss ohne erfolgreiche Prüfung nicht möglich.")
            run.update(state="completed", step=None, finished=time.time())
            core.put("runs", run_id, run)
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
                stage_response(run, core.get("steps", transition["visit_id"]))
            return transition
        if stage != run["cursor"] or run["state"] not in {"running", "completed"}:
            raise ValueError("Veralteter Stationsübergang.")
        visit = core.get("steps", run["history"][-1])
        if visit["stage"] != stage or visit["state"] != "completed" or visit["output_sha"] != run["sha"]:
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
                reason = {
                    "plan_revisions": "Limit für Planüberarbeitungen erreicht.",
                    "rework": "Limit für Nacharbeit erreicht.",
                    "clarifications": "Limit für Rückfragen erreicht.",
                }.get(quota, "Limit für den Rückweg erreicht.")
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
            run.update(state="stopped", stopped=True, finished=time.time(), error=reason or result["summary"])
        elif target == "complete":
            run.update(state="completed", step=None, finished=run.get("finished", time.time()))
        run["cursor"] = target
        transitions.append(transition)
        core.put("runs", run_id, run)
        if target == "complete":
            stage_response(run, visit)
        return transition


def decision_digest(run):
    if run.get("gate_kind", "approval") == "approval":
        return core.plan_digest(run)
    return hashlib.sha256(
        json.dumps([run["id"], run["stage"], run["gate_job_id"], run["sha"]]).encode()
    ).hexdigest()


def prepare_gate(run_id, kind, station=None):
    with core.LOCK:
        run = require_flow(run_id)
        job_id = os.environ["WM_JOB_ID"]
        if run["state"] == "stopped":
            raise ValueError("Der Lauf ist bereits beendet.")
        graph = run["flow"]
        human_visit = kind == "station"
        if graph.get("engine") and station != run["cursor"]:
            raise ValueError("Diese Station erwartet keine menschliche Entscheidung.")
        if human_visit:
            definition = graph["stations"][station]
            if definition["kind"] != "human":
                raise ValueError("Keine menschliche Station.")
            kind = "approval" if definition["role"] == "approval" else "decision"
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
            run.update(stage=station or "approval", step=job_id if human_visit else None)
            run["gate_digest"] = decision_digest(run)
            if kind == "approval":
                run["approval_digest"] = run["gate_digest"]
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
        if digest != run.get("gate_digest", run.get("approval_digest")) or digest != decision_digest(run):
            raise ActionError(409, "Der Planstand hat sich geändert. Bitte neu laden.")
        if action == "revise" and not feedback.strip():
            raise ValueError("Bitte den Änderungswunsch beschreiben.")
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
            run.update(state="stopped", stopped=True, finished=time.time(), error="Vom Menschen gestoppt.")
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
        extended = validate_decision(run, **decision)
        action, feedback = decision["action"], decision.get("feedback", "")
        if action == "extend_budget":
            run["budgets"] = extended
            run.setdefault("budget_history", []).append({"time": time.time(), "changes": decision["budgets"]})
            feedback = run["feedback"]
        elif action == "reply":
            request = core.human_request(run)
            if run["previous"].get("draft_offer") and line.role(run["flow"], request["station"]) == "specify":
                action_label = run["flow"]["stations"][request["station"]]["draft_action"]
                if feedback.strip() == action_label:
                    run["draft_requested"] = True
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
            text = {
                "approve": "Plan freigegeben.",
                "revise": "Plan zur Überarbeitung zurückgegeben: " + feedback,
                "reject": "Plan abgelehnt.",
            }[action]
            if run["gate_kind"] == "approval" and action == "approve":
                run["approved_sha"] = run["sha"]
            elif run["gate_kind"] == "decision":
                text = {"approve": "Angenommen.", "revise": "Überarbeitung angefordert: " + feedback,
                        "reject": "Abgelehnt."}[action]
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


PLAN_FILES = ("proposal.md", "tasks.md", "specs/feature/spec.md")


def save_plan_documents(work, spec_path, documents):
    if not isinstance(documents, dict) or set(documents) != set(PLAN_FILES):
        raise ValueError("Spezifikation benötigt proposal.md, tasks.md und specs/feature/spec.md.")
    for name in PLAN_FILES:
        target = work / spec_path / name
        if (
            not target.is_relative_to(work)
            or target.resolve() != target
            or not isinstance(documents[name], str)
            or not documents[name].strip()
        ):
            raise ValueError("Ungültiges Spezifikationsdokument: " + name)
    for name in PLAN_FILES:
        target = work / spec_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=target.parent, delete=False
        ) as pending:
            pending.write(documents[name])
        os.replace(pending.name, target)


def verified_evidence(run, stage):
    """Require a continuous, passing chain from this round's checks through each earlier review."""
    graph = run["flow"]
    if graph.get("engine"):
        key = graph["resume"]["verification"]
        required = []
        while key != stage and key not in line.TERMINALS:
            required.append(key)
            station = graph["stations"][key]
            key = station["next"][station["advance"]]
        if key != stage:
            raise ValueError("Für die Übergabe fehlt die durchgehende Prüfkette.")
    else:
        required = ["verify", *flow.review_stages(graph["stations"]), "result"]
        required = required[: required.index(stage)]
    if len(run["history"]) < len(required):
        raise ValueError(f"{stage}: Für die Übergabe fehlen Prüfungen oder Reviews.")
    visits = [core.get("steps", step_id) for step_id in run["history"][-len(required) :]]
    candidate = run["sha"]
    for name, visit in zip(reversed(required), reversed(visits), strict=True):
        if (
            not visit
            or visit["run_id"] != run["id"]
            or visit["stage"] != name
            or visit["state"] != "completed"
            or visit.get("output_sha") != candidate
            or (visit.get("result") or {}).get("status") != "pass"
        ):
            raise ValueError(f"{stage}: Erfolgreicher Schritt {name} für den aktuellen Stand fehlt.")
        candidate = visit["input_sha"]
    evidence = None
    harness = run["harness"]
    for name, visit in zip(required, visits, strict=True):
        role = line.role(graph, name)
        if role not in {"check", "verify"}:
            continue
        result = visit["result"]
        checks = result.get("checks", [])
        expected = harness.get("station_actions", {}).get(name, harness["selected"])
        if not checks or [check["action"] for check in checks] != expected or any(
            check.get("exit_code") != 0 for check in checks
        ):
            raise ValueError(f"{name}: Für den aktuellen Stand fehlen erfolgreiche Prüfungen.")
        if role == "verify":
            evidence = result
    if evidence is None:
        raise ValueError("Für den aktuellen Stand fehlt die abschließende Prüfung.")
    delivered = (evidence.get("delivery") or {}).get("sha")
    if graph.get("engine") and delivered and any(
        visit["result"].get("verification_sha") != delivered
        for visit in visits if line.role(graph, visit["stage"]) == "check"
    ):
        raise ValueError("Die zusätzliche Prüfung belegt einen anderen Lieferstand.")
    return evidence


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
        role = line.role(graph, stage)
        if graph.get("engine") and (run["cursor"] != stage or station["kind"] == "human"):
            raise ValueError("Diese Station ist im gespeicherten Graph noch nicht an der Reihe.")
        required_approval = station.get(
            "requires_approval", role in {"implement", "frontend", "verify", "review", "second_review", "rework", "result"}
        )
        if required_approval and (
            not run.get("approved_sha") or core.plan_digest(run) != run.get("approval_digest")
        ):
            raise ValueError("Für diesen Planstand fehlt eine gültige Freigabe.")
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
            return stage_response(run, prior)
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
        evidence = None
        if role in {"review", "second_review", "result"}:
            evidence = verified_evidence({**run, "history": run["history"][:-1]} if recorded else run, stage)
        if prior and not resuming:
            prior["redeliveries"] = prior.get("redeliveries", 0) + 1
            if prior.get("pending") or prior["state"] == "completed":
                core.put("steps", job_id, prior)
                if graph.get("storage") == "records":
                    return finish_record(run, prior, prior["result"])
                return finish_stage(run, prior, evidence)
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
    try:
        if graph.get("storage") == "records":
            return execute_record(run, step, station, work.parent / ("record-" + uuid.uuid4().hex))
        project = core.get("projects", run["project_id"])
        if prior and not resuming:
            # Keep the interrupted files for diagnosis, never reuse unverified edits.
            # Usage stays in place so retries still count against the same budget.
            archive = work.parent / ("interrupted-" + uuid.uuid4().hex)
            for name in ("repo", "candidate", "session.json", "budget-resume.json"):
                source = work.parent / name
                if source.exists() or source.is_symlink():
                    archive.mkdir(exist_ok=True)
                    source.rename(archive / name)
        if not resuming:
            core.command(["git", "clone", "--no-hardlinks", str(core.mirror(project)), str(work)])
            core.git(work, "checkout", "--detach", step["input_sha"])
        core.git(work, "config", "user.name", "Startup Factory")
        core.git(work, "config", "user.email", "factory@localhost")
        station = run["flow"]["stations"][stage]
        seconds = station.get("step_seconds", run["flow"]["limits"]["step_seconds"])
        harness = run["harness"]
        acceptance = station.get("acceptance", run["flow"].get("acceptance", "plan"))
        scope = (
            "\nAcceptance scope for this result branch: LOCAL. Check the approved functionality and "
            "local evidence. Real deployment, production content and launch checks are separate operator "
            "tasks. Do not request production access or send a correct implementation back for those tasks."
            if acceptance == "local"
            else ""
        )
        draft_action = station.get("draft_action") if station.get("crew") == "pair" else None
        exploring = bool(draft_action and not run.get("draft_requested"))
        config = {
            "stage": stage,
            "role": role,
            "kind": station["kind"],
            "actions": station.get("setup", []) + station.get("checks", []),
            "workdir": str(work),
            "harness": harness,
            "max_turns": station.get("agent_turns", run["flow"]["limits"]["agent_turns"]),
            "command_timeout": seconds,
            "message": run["previous"].get("summary", "Ergebnisbranch erstellt."),
            "prompt": BASE
            + write_policy.prompt(run)
            + ("" if exploring else station_prompt(role, {line.role(graph, key) for key in graph["stations"]}))
            + "\n"
            + station.get("instructions", "")
            + scope,
            "context": {
                "station": stage,
                "task": run["task"],
                "spec_path": run["spec_path"],
                "base_sha": run["base_sha"],
                "candidate_sha": step["input_sha"],
                "checks": harness.get("commands", []),
                "acceptance": acceptance,
                "inputs": {name: harness["resources"][name]["path"] for name in station.get("inputs", [])},
                "allowed_paths": write_policy.allowed_paths(run, project),
                "previous": run["previous"],
                "feedback": run["feedback"],
                "answers": [m["text"] for m in run["messages"] if m.get("role") == "user"],
            },
        }
        for key in station.get("skills", []):
            body = (
                local_skills.read(core.DATA, key)
                if key.startswith(local_skills.PREFIX)
                else harness["skills"][key]
            )
            config["prompt"] += "\nStation skill " + key + ":\n" + body
        config["hooks"] = {phase: station.get(phase, []) for phase in ("before", "after")}
        if station.get("crew") == "pair":
            config["context"]["phase"] = "explore" if exploring else "specify"
            config["prompt"] += "\n" + station["refinement"]
        if role in {"specify", "plan_review"}:
            config["context"]["discussion"] = [
                {"questions": m.get("questions", []), "answer": m["text"]}
                for m in run["messages"]
                if m.get("role") == "user"
            ]
        if role in {"implement", "frontend"} and run["rework"]:
            for name in run["flow"]["stations"]["rework"].get("inputs", []):
                config["context"]["inputs"][name] = harness["resources"][name]["path"]
        if config["context"]["inputs"]:
            config["prompt"] += "\nRead the project documents identified by context.inputs."
        if role == "frontend" and run.get("rework_step"):
            # The backend summary alone cannot carry all feedback for the frontend.
            config["context"]["rework"] = core.get("steps", run["rework_step"])["result"]
        if role in {"review", "second_review"}:
            # Give both reviewers fresh checks rather than the previous reviewer's verdict.
            config["context"]["previous"] = evidence
            if evidence.get("delivery"):
                config["context"]["candidate_sha"] = evidence["delivery"]["sha"]
                config["prompt"] += (
                    "\nReview git diff between context.base_sha and context.candidate_sha. "
                    "HEAD also contains internal evidence and the approved plan for reference. "
                    "Only the checked candidate commit will be delivered."
                )
        if role in {"review", "second_review"} and run.get("prior_verification") and not run["rework"]:
            ref = run["prior_verification"]
            previous = core.get("steps", ref["step_id"])["result"]
            config["context"]["prior_verification"] = {
                **ref,
                "note": "Additional historical local evidence on identical application files.",
                "checks": [
                    {"command": item["command"], "output": item["output"][-4000:]}
                    for item in previous["checks"]
                ],
            }
        candidate = None
        if role in {"check", "verify"} and run["flow"].get("publish", {}).get("mode", "none") != "none":
            checkout, candidate = delivery.prepare(work, run, project)
            config["workdir"] = str(checkout)
        elif graph.get("engine") and station["kind"] == "script" and config["actions"]:
            # Generated reports and other transient files belong only to the check checkout.
            checkout = work.parent / "candidate"
            core.git(work, "worktree", "add", "--detach", str(checkout), step["input_sha"])
            config["workdir"] = str(checkout)
        if resuming:
            config["resume"] = portfolio_storage.read(saved)
            if not config["resume"] or step["input_sha"] != run["sha"]:
                raise ValueError("Gesicherter Arbeitsstand fehlt oder ist veraltet.")
        try:
            result = worker.main(config, lambda payload: sessions.request(step, run, payload))
        except budgets.Pause:
            portfolio_storage.save(saved, config["resume"])
            with core.LOCK:
                latest = require_flow(run_id)
                if latest["state"] != "running" or latest["step"] != job_id:
                    raise ValueError("Lauf wurde inzwischen beendet.")
                latest["budget_step"] = job_id
                core.put("runs", run_id, latest)
            return {"run_id": run_id, "status": "budget_pause"}
        if resuming:
            saved.unlink(missing_ok=True)
        if config["workdir"] != str(work):
            checked_sha = candidate["sha"] if candidate else step["input_sha"]
            if graph.get("engine") and role in {"check", "verify"}:
                result["verification_sha"] = checked_sha
            if result["status"] == "pass":
                if core.git(checkout, "rev-parse", "HEAD") != checked_sha or core.git(
                    checkout, "diff", "--name-only", checked_sha
                ):
                    raise ValueError("Die Projektprüfung hat den Lieferstand verändert.")
                if candidate and role == "verify":
                    delivery.record(work, checkout, candidate, job_id)
                    result["delivery"] = {**candidate, "checks": [c["action"] for c in result["checks"]]}
        if result.get("status") not in {"pass", "failed", "revise", "questions"}:
            raise ValueError("Ungültiges Prozessergebnis.")
        # Only the worker can issue a draft offer. Its reply never authorizes a build.
        result.pop("draft_offer", None)
        if exploring and result["status"] == "pass":
            scope_summary = result.get("summary")
            if not isinstance(scope_summary, str) or not scope_summary.strip():
                raise ValueError("Der gemeinsame Brief braucht eine Zusammenfassung.")
            result = {
                "status": "questions",
                "draft_offer": True,
                "summary": scope_summary,
                "questions": [
                    {
                        "question": "Passt dieser Arbeitsauftrag? Du kannst ihn noch ändern.",
                        "context": scope_summary,
                        "options": [draft_action],
                    }
                ],
            }
        if graph.get("engine") and result["status"] not in station["outcomes"]:
            raise ValueError("Ungültiges Prozessergebnis für diese Station.")
        if station.get("crew") == "pair" and result["status"] == "questions":
            result["questions"] = result["questions"][:1]
            result.pop("documents", None)
        if role == "specify" and result["status"] == "pass" and "documents" in result:
            save_plan_documents(work, run["spec_path"], result.pop("documents"))
        core.git(work, "add", "--all")
        for path in core.git(work, "diff", "--cached", "--name-only", step["input_sha"]).splitlines():
            allowed = (
                role == "specify" and result["status"] == "pass" and path.startswith(run["spec_path"] + "/")
            ) or (
                role in {"implement", "frontend"}
                and any(fnmatch.fnmatch(path, pat) for pat in write_policy.allowed_paths(run, project))
            )
            if (
                write_policy.protected(path, run)
                or (role != "specify" and path.startswith(run["spec_path"] + "/"))
                or not allowed
            ):
                raise ValueError("Unerlaubte Dateiänderung: " + path)
        if role == "specify" and result["status"] == "pass":
            for path in PLAN_FILES:
                if not core.safe_read(work / run["spec_path"] / path, work).strip():
                    raise ValueError("Spezifikation unvollständig.")
        artifact = work / ".factory" / run_id / job_id
        if not artifact.resolve().is_relative_to(work.resolve()):
            raise ValueError("Ungültiges Artefaktverzeichnis.")
        artifact.mkdir(parents=True, exist_ok=True)
        if role == "result":
            result.update(
                branch=run["flow"]["publish"]["branch_prefix"] + run_id,
                candidate_sha=evidence["delivery"]["sha"],
                acceptance=acceptance,
            )
            patch = core.git(
                work,
                "diff",
                "--binary",
                run["base_sha"],
                evidence["delivery"]["sha"],
            )
            (artifact / "result.patch").write_text(patch + "\n")
        (artifact / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False))
        core.git(work, "add", "--all")
        core.git(work, "commit", "-m", "factory: " + stage + " (" + run_id + ")")
        sha = core.git(work, "rev-parse", "HEAD")
        with core.LOCK:
            latest = require_flow(run_id)
            if (
                latest.get("step") != job_id
                or latest["state"] != "running"
                or latest["sha"] != step["input_sha"]
            ):
                raise ValueError("Verspätetes Ergebnis eines gestoppten Jobs.")
            # Persist the validated result before making its commit visible in the mirror.
            step["pending"] = {"sha": sha, "result": result}
            core.put("steps", job_id, step)
            return finish_stage(latest, step, evidence)
    except Exception as error:
        with core.LOCK:
            if "pending" not in step and step["state"] == "running":
                current = core.get("steps", job_id)
                if current and current["state"] == "running":
                    record_failure(current, failure_code(error))
        raise
    finally:
        worker.clean_children()


def execute_record(run, step, station, work):
    work.mkdir(parents=True, exist_ok=True)
    context = {
        "station": step["stage"], "task": run["task"], "values": run["record_input"],
        "previous": run["previous"], "feedback": run["feedback"],
    }
    portfolio_storage.save(work / "input.json", context)
    result = worker.main(
        {
            "stage": step["stage"], "role": station["role"], "kind": station["kind"],
            "actions": station.get("setup", []) + station.get("checks", []),
            "workdir": str(work), "context": context, "harness": run["harness"],
            "prompt": BASE + "\n" + station.get("instructions", ""),
            "message": run["previous"].get("summary", ""),
            "max_turns": station.get("agent_turns", run["flow"]["limits"]["agent_turns"]),
            "command_timeout": station.get("step_seconds", run["flow"]["limits"]["step_seconds"]),
        },
        lambda payload: sessions.request(step, run, payload),
    )
    if result.get("status") not in station["outcomes"]:
        raise ValueError("Ungültiges Prozessergebnis für diese Station.")
    with core.LOCK:
        latest = require_flow(run["id"])
        if latest["state"] != "running" or latest["step"] != step["id"]:
            raise ValueError("Verspätetes Ergebnis eines gestoppten Jobs.")
        return finish_record(latest, step, result)


def finish_record(run, step, result):
    sha = hashlib.sha256(json.dumps([step["input_sha"], step["id"], result], sort_keys=True).encode()).hexdigest()
    step.update(state="completed", result=result, output_sha=sha, finished=time.time())
    core.put("steps", step["id"], step)
    run.update(sha=sha, previous=result)
    run["messages"].append({"station": step["stage"], "text": result["summary"], "time": time.time()})
    core.put("runs", run["id"], run)
    return stage_response(run, step)


def finish_stage(latest, step, evidence):
    """Under core.LOCK, reconcile the mirror, step and run in that order."""
    run_id, job_id, stage = latest["id"], step["id"], step["stage"]
    role = line.role(latest["flow"], stage)
    project = core.get("projects", latest["project_id"])
    mirror = core.mirror(project)
    ref = "refs/heads/runs/" + run_id
    pending = step.get("pending")
    sha = pending["sha"] if pending else step["output_sha"]
    result = pending["result"] if pending else step["result"]
    current = core.git(mirror, "for-each-ref", "--format=%(objectname)", ref)
    if current != sha:
        if not pending or current not in ("", step["input_sha"]):
            raise ValueError("Abweichender Git-Stand im Lauf.")
        work = core.DATA / "jobs" / job_id / "repo"
        core.git(work, "push", str(mirror), sha + ":" + ref)
    if pending:
        step = {**step, "state": "completed", "result": result, "output_sha": sha, "finished": time.time()}
        del step["pending"]
        core.put("steps", job_id, step)
    latest.update(sha=sha, previous=result)
    latest["messages"].append({"station": stage, "text": result.get("summary", ""), "time": time.time()})
    if role == "specify" and result["status"] != "questions":
        latest["revision"] += 1
    if role == "rework":
        latest["rework"] += 1
        if "frontend" in latest["flow"]["stations"]:
            latest["rework_step"] = job_id
    if role == "result" and result["status"] == "pass":
        latest["branch"] = result["branch"]
        latest["delivery"] = evidence["delivery"]
        branch_ref = "refs/heads/" + latest["branch"]
        existing = core.git(mirror, "for-each-ref", "--format=%(objectname)", branch_ref)
        if existing != result["candidate_sha"]:
            if existing:
                raise ValueError("Abweichender Git-Stand im Ergebnis.")
            core.git(mirror, "update-ref", branch_ref, result["candidate_sha"], "")
        if not latest["flow"].get("engine"):
            latest.update(state="completed", step=None, finished=time.time())
    core.put("runs", run_id, latest)
    return stage_response(latest, step)


def stage_response(run, step):
    if (
        line.role(run["flow"], step["stage"]) == "result"
        and run["state"] == "completed"
        and run.get("branch")
        and run["flow"]["publish"]["automatic"]
    ):
        from windmill_factory import publication

        publication.publish(run["id"], automatic=True)
    return {"run_id": run["id"], **step["result"], "rework": run["rework"]}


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
    run.update(
        state="stopped",
        stopped=True,
        finished=time.time(),
        error=reason,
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

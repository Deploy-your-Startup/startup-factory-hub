"""Use completed, checked Git results as inputs to a factory's integration line."""

import logging
import re
import time
import uuid

from windmill_factory import core, delivery, factories, feature_execution, result_routes
from windmill_factory.errors import ActionError


MINIMUM = 2
TASK = "Integrate checked results."
COMPLETED = "production_line.completed"
COMMIT = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})")
TABLE = "linked_lines"
START_FAILED = "The integration line could not be started."
SOURCE_INVALID = "A selected run has no matching checked delivery commit in this factory."
LOGGER = logging.getLogger(__name__)


def target(factory_id):
    factory = core.get("factories", factory_id)
    if not factory:
        raise ActionError(404)
    project = core.get("projects", factory.get("project_id"))
    return factory, project if project and core.mirror(project).is_dir() else None


def definition(factory):
    project_id = factory.get("project_id")
    saved = core.get(TABLE, factory["id"])
    if saved and saved["project_id"] == project_id:
        return saved
    return {
        "revision": f"initial-{factory['id']}-{project_id or 'none'}",
        "project_id": project_id,
        "preset": "integration",
        "input": "run_results",
        "enabled": False,
        "trigger": "manual",
        "automatic_since": None,
        "seen": {},
        "pending": [],
        "last_run_id": None,
        "error": None,
    }


def source_input(run, factory, project):
    """Resolve the attested delivery commit, independently of the run's internal HEAD."""
    if (
        not run
        or run.get("state") != "completed"
        or run.get("run_inputs")
        or run.get("project_id") != project["id"]
        or factories.for_run(run) != factory["id"]
    ):
        return None
    graph = run.get("flow", {})
    delivered = run.get("delivery") or {}
    sha, base = delivered.get("sha", ""), run.get("base_sha", "")
    if (
        graph.get("storage") == "records"
        or not run.get("branch")
        or not all(isinstance(value, str) and COMMIT.fullmatch(value) for value in (sha, base))
        or sha == run.get("sha")
    ):
        return None
    try:
        stage = feature_execution.station_for(graph, "handoff")
        visit_id = run["history"][-1]
        visit = core.get("steps", visit_id)
        if not (
            stage
            and visit
            and visit["run_id"] == run["id"]
            and visit["stage"] == stage
            and visit["state"] == "completed"
            and visit["output_sha"] == run["sha"]
        ):
            return None
        result = visit["result"]
        if (
            result["status"] != "pass"
            or result.get("candidate_sha") != sha
            or result.get("branch") != run["branch"]
        ):
            return None
        evidence = feature_execution.verified_evidence(
            {**run, "sha": visit["input_sha"], "history": run["history"][:-1]},
            stage,
            allow_historical_candidate=True,
        )
        repo = core.mirror(project)
        expected = feature_execution.handoff_delivery(repo, evidence["delivery"], graph["stations"][stage], result)
        if expected != delivered:
            return None
        ref = "refs/heads/" + run["branch"]
        if core.git(repo, "rev-parse", "--verify", ref + "^{commit}") != sha:
            return None
        if core.git(repo, "rev-list", "--parents", "--max-count=1", sha).split() != [sha, base]:
            return None
    except (IndexError, KeyError, TypeError, RuntimeError, ValueError):
        return None
    title = " ".join((delivered.get("title") or run["task"]).split())[:100]
    source = {"run_id": run["id"], "sha": sha, "base_sha": base, "title": title}
    # Two titles on the same checked commit are still one result.
    return source | ({"verified_sha": delivered["verified_sha"]} if "verified_sha" in delivered else {})


def selectable(run):
    """A manual pairing must not bypass a pending or stopped delivery decision."""
    if not run or not run.get("flow", {}).get("routing"):
        return bool(run)
    decision = run.get("release_decision") or {}
    return decision.get("target") == "complete" or decision.get("selection_required") is True


def workflow_route(graph):
    return result_routes.integration_route(graph) if graph else None


def public(factory, project, saved):
    eligible = []
    if project:
        ordered = sorted(core.all_items("runs"), key=lambda run: (run["created"], run["id"]), reverse=True)
        for run in ordered:
            if selectable(run) and (source := source_input(run, factory, project)):
                eligible.append({key: value for key, value in source.items() if key not in ("base_sha", "verified_sha")})
    return {
        **{
            key: saved[key]
            for key in ("revision", "preset", "input", "enabled", "trigger", "last_run_id", "error")
        },
        "available": project is not None,
        "automatic": saved["trigger"] == COMPLETED,
        "eligible": eligible,
        "minimum": MINIMUM,
        "pending_count": len(saved["pending"]),
    }


def configured_policy(factory, project):
    if not project:
        return None
    from windmill_factory import contracts, factory_config

    base = factory_config.validate(factory_config.read(factory["id"])["content"])
    effective = contracts.describe(project, base).get("effective", {})
    return {key: effective[key] for key in ("routing", "release_check") if effective.get(key)}


def read(factory_id):
    with core.LOCK:
        factory, project = target(factory_id)
        result = public(factory, project, definition(factory))
        policy = configured_policy(factory, project)
        if policy:
            graph = policy.get("routing")
            result.update(
                enabled=not graph or bool(workflow_route(graph)),
                trigger="routing" if graph else "release_check",
                automatic=False,
                **policy,
            )
        return result


def save(factory_id, revision, enabled, automatic):
    with core.LOCK:
        factory, project = target(factory_id)
        if configured_policy(factory, project):
            raise ActionError(409, "The handoff is configured in factory.yaml.")
        current = definition(factory)
        if revision != current["revision"]:
            raise ActionError(409, "The integration line has changed in the meantime. Please open it again.")
        if enabled and not project:
            raise ActionError(409, "A Git repository is missing for the integration line.")
        if automatic and not enabled:
            raise ValueError("The integration line must be enabled for automatic starts.")
        if automatic != (current["trigger"] == COMPLETED):
            current.update(automatic_since=time.time() if automatic else None, pending=[])
        current.update(
            revision=uuid.uuid4().hex, enabled=enabled, trigger=COMPLETED if automatic else "manual"
        )
        core.put(TABLE, factory_id, current)
        return public(factory, project, current)


def validated_inputs(run_ids, factory, project):
    if len(run_ids) != MINIMUM or len(set(run_ids)) != len(run_ids):
        raise ValueError("Choose exactly two different completed runs.")
    inputs = []
    for run_id in run_ids:
        source = source_input(core.get("runs", run_id), factory, project)
        if source is None:
            raise ActionError(409, SOURCE_INVALID)
        inputs.append(source)
    if len({delivery.proof(source) for source in inputs}) != len(inputs):
        raise ValueError("Choose runs with different delivery commits.")
    return inputs


def validate_inputs(project_id, factory_id, inputs):
    """Revalidate the pinned snapshots when starting or retrying the integration line."""
    with core.LOCK:
        factory, project = target(factory_id)
        if not project or project["id"] != project_id:
            raise ActionError(409, "The repository and factory do not belong together.")
        if not isinstance(inputs, list) or not all(
            isinstance(item, dict) and isinstance(item.get("run_id"), str) for item in inputs
        ):
            raise ValueError("Recorded run results are missing for the integration line.")
        resolved = validated_inputs([item["run_id"] for item in inputs], factory, project)
        if resolved != inputs:
            raise ActionError(409, SOURCE_INVALID)
        return resolved


def matching_run(factory, project, inputs):
    selected = {(item["run_id"], item["sha"]) for item in inputs}
    return max(
        (
            run
            for run in core.all_items("runs")
            if run.get("project_id") == project["id"]
            and factories.for_run(run) == factory["id"]
            and {(item["run_id"], item["sha"]) for item in run.get("run_inputs", [])} == selected
        ),
        key=lambda run: (run["created"], run["id"]),
        default=None,
    )


def start(factory_id, run_ids):
    with core.LOCK:
        factory, project = target(factory_id)
        current = definition(factory)
        policy = configured_policy(factory, project) or {}
        route = workflow_route(policy.get("routing"))
        if not project or ("routing" in policy and not route) or not (current["enabled"] or policy):
            raise ActionError(409, "Enable the integration line for a connected Git repository.")
        inputs = validated_inputs(run_ids, factory, project)
        for run_id in run_ids:
            run = core.get("runs", run_id)
            if not selectable(run):
                raise ActionError(409, "The delivery rule blocks this result.")
            decision = run.get("release_decision") or {}
            if decision.get("selection_required") and run.get("flow", {}).get("routing"):
                if not set(run_ids).intersection(decision["partners"]) or route != decision["workflow_route"]:
                    raise ActionError(409, "Choose a conflict partner with a matching delivery rule.")
        return launch(factory, project, current, inputs, workflow_route=route)


def launch(factory, project, current, inputs, *, workflow_route=None):
    existing = matching_run(factory, project, inputs)
    if existing:
        current.update(last_run_id=existing["id"], error=existing.get("error"))
        core.put(TABLE, factory["id"], current)
        return core.public_run(existing)
    # Record the launch before requesting the job. The run is saved before Windmill receives it.
    current.update(last_run_id=None, error="The start of the integration line has not been confirmed yet.")
    core.put(TABLE, factory["id"], current)
    try:
        run = core.start_run(
            project["id"], TASK, factory["id"], run_inputs=inputs, workflow_route=workflow_route
        )
    except Exception as error:
        current["error"] = str(error) if isinstance(error, ValueError) else START_FAILED
        if saved := matching_run(factory, project, inputs):
            current["last_run_id"] = saved["id"]
        core.put(TABLE, factory["id"], current)
        raise ActionError(409, current["error"]) from None
    current.update(last_run_id=run["id"], error=None)
    core.put(TABLE, factory["id"], current)
    return run


def on_completed(run):
    """Consume an eligible completion without affecting the completed run."""
    if run.get("state") != "completed" or not run.get("project_id") or run.get("run_inputs"):
        return
    # Automatic pairing belongs to the feature line. Other lines declare their own delivery.
    if core.workflow_of(run) != "feature":
        return
    try:
        with core.LOCK:
            factory_id = factories.for_run(run)
            factory, project = target(factory_id)
            current = definition(factory)
            if not project or not current["enabled"] or current["trigger"] != COMPLETED:
                return
            completed = core.get("runs", run["id"])
            source = source_input(completed, factory, project)
            if not source or (completed.get("finished") or 0) < current["automatic_since"]:
                return
            seen = current["seen"]
            if source["run_id"] not in seen and delivery.proof(source) not in seen.values():
                seen[source["run_id"]] = delivery.proof(source)
                current["pending"].append(source["run_id"])
                core.put(TABLE, factory_id, current)
            while len(current["pending"]) >= MINIMUM:
                batch = current["pending"][:MINIMUM]
                try:
                    inputs = validated_inputs(batch, factory, project)
                    launch(factory, project, current, inputs)
                except ActionError as error:
                    current["error"] = str(error)
                current["pending"] = current["pending"][MINIMUM:]
                core.put(TABLE, factory_id, current)
    except Exception:
        LOGGER.warning("A completed run could not be handed over to the integration line.")

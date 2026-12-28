"""Typed domain functions exposed as individual Windmill scripts, without HTTP routing."""

from windmill_factory.attachments import Attachment
from windmill_factory.channels import Conversation, exchange
from windmill_factory.errors import ActionError as HTTPException

import os
import json
import hashlib


import yaml

from pathlib import Path

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StrictBool, StrictInt

from windmill_factory import (
    core,
    execution,
    store,
    connections,
    factory_config,
    factory_views,
    contracts,
    feature_layout,
    resource_config,
    sessions,
    write_policy,
    coach,
    factories,
    monitoring,
    model_registry,
    schedules,
    portfolio_runs,
    integrations,
    coach_context,
    browser_login,
    project_registry,
    product_experiment,
    lifecycle,
    integration_line,
    linked_lines,
    publication,
)


def PlainTextResponse(text, **kwargs):
    return str(text)


class Provider(BaseModel):
    name: str = "My model provider"
    protocol: Literal["openai", "anthropic", "responses", "codex"] = "openai"
    base_url: str
    model: str = ""
    api_key: str = ""


class Project(BaseModel):
    factory_id: str | None = None
    name: str = Field(min_length=1, max_length=80)
    source: str
    ref: str = "HEAD"
    git_token: str = ""
    allowed_paths: list[str] = Field(
        default=[
            "backend/**",
            "frontend/**",
            "shared/**",
            "assets/**",
            "preview/**",
            "tests/**",
            "e2e_tests/**",
            "docs/**",
        ]
    )
    image: str = "startup-factory-runner:0.1"


class NewRun(BaseModel):
    budgets: dict | None = None
    coach_session: str | None = None
    proposal_id: str | None = None
    project_id: str | None = None
    factory_id: str | None = None
    workflow: str | None = Field(default=None, max_length=48)
    task: str
    attachments: list[Attachment] = Field(default=[], max_length=20)


class PortfolioOrder(BaseModel):
    portfolio_project: str
    order_key: str


class ProjectRegistry(BaseModel):
    source: str = Field(min_length=1, max_length=2000)
    ref: str = Field(default="HEAD", min_length=1, max_length=200)
    git_token: str = Field(default="", max_length=4000)
    clear_git_token: bool = False


class RegistrySync(BaseModel):
    force: bool = False


class Decision(BaseModel):
    budgets: dict | None = None
    action: str
    digest: str | None = None
    feedback: str = ""
    question_id: str | None = None
    attachments: list[Attachment] = Field(default=[], max_length=20)


def factory_view(factory, link=None, *, mirrored=False):
    """Show every startable line. One invalid line must not hide its neighbours."""
    from . import blueprint, process_files

    names = process_files.workflow_names(factory["id"], mirrored=mirrored)
    if len(names) < 2:
        return line_view(factory, None, link, mirrored=mirrored)
    lines = []
    for name in names:
        try:
            view = line_view(factory, name, link if name == blueprint.DEFAULT else None, mirrored=mirrored)
        except ValueError as error:
            view = {
                **factories.public(factory), "contract_error": str(error), "effective": {"stations": {}},
                "configuration": {"stations": {}}, "commands": [], "station_commands": {},
                "integration_line": None, "integration_trigger": None, "process_revision": None,
                "process_setup": None, "workflow": name,
            }
        lines.append(view)
    selected = next(view for view in lines if view["workflow"] == blueprint.default(names))
    return {**selected, "lines": lines}


def line_view(factory, workflow, link=None, *, mirrored=False):
    document = factory_config.read(factory["id"], workflow, mirrored=mirrored)
    base = factory_config.parse(document["content"])
    project = core.get("projects", factory.get("project_id"))
    view = config_view(document, project)
    if project and not base.get("explicit"):
        view.setdefault("contract_error", "Replace the inherited workflow with a complete project factory.yaml.")
    # Use the same graph as a new attempt without replaying delivery evidence on every poll.
    integration = None
    routing = view["effective"].get("routing")
    if project and (
        linked_lines.workflow_route(routing)
        or view["effective"].get("release_check")
        or (not routing and link and link.get("enabled") and link.get("project_id") == project["id"])
    ):
        try:
            integration = integration_line.preview(view["effective"])
        except ValueError as error:
            view["contract_error"] = str(error)
    return {
        **factories.public(factory),
        "workflow": base.get("workflow_id", "feature"),
        "configuration": base,
        "process_revision": document["revision"],
        "effective": view["effective"],
        "integration_line": integration,
        "integration_trigger": link.get("trigger") if integration and link and link.get("enabled") else None,
        "commands": view.get("harness", {}).get("commands", []),
        "station_commands": view.get("harness", {}).get("station_commands", {}),
        "contract_error": view.get("contract_error"),
        "process_setup": {"missing_files": document["missing_files"]} if "missing_files" in document else None,
    }


def state(initial: bool = False, compact: bool = False, revision: str = ""):
    with store.connection_pool():
        data = workspace_state(initial)
    if not compact:
        return data
    data["runs"] = [run_summary(run) for run in data["runs"]]
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    if revision == digest:
        return {"unchanged": True, "revision": digest}
    return {**data, "revision": digest}


def run_summary(run):
    """Keep the board, order picker, release receipts and review fields."""
    summary = {k: run[k] for k in (
        "id", "factory_id", "order_id", "project_id", "task", "created", "state",
        "stage", "human_request", "release_decision", "delivery", "product_review",
        "run_inputs", "sha", "attempt", "retry_of", "updated", "archived",
    ) if k in run}
    # Details can change even after completion, for example on publication.
    summary["revision"] = hashlib.sha256(json.dumps(run, sort_keys=True).encode()).hexdigest()
    flow = run["configuration"]["flow"]
    summary["configuration"] = {"flow": {
        "purpose": flow.get("purpose"), "workflow_id": flow.get("workflow_id"), "line_label": flow.get("line_label"),
        "routing": bool(flow.get("routing") or flow.get("release_check") or run.get("workflow_route")),
        "stations": {key: {"label": stage.get("label"), "number": stage.get("number")}
                     for key, stage in flow.get("stations", {}).items()},
    }}
    if run.get("run_inputs"):
        summary["configuration"]["flow"] = flow
    return summary


def workspace_state(initial):
    cfg = core.get("settings", "windmill")
    active = core.all_items("factories")
    links = store.items_by_key(linked_lines.TABLE)
    views = factory_views.views(active, links, factory_view, initial=initial)
    active_ids = {f["id"] for f in active}
    archived = core.all_items("archives")
    hidden_projects = {(a.get("factory") or {}).get("project_id") for a in archived}
    hidden_projects.difference_update(f.get("project_id") for f in active)
    return {
        "archives": [{"id": a["id"], "name": a["name"]} for a in archived],
        "provider": core.public_provider(),
        "project_registry": project_registry.public(),
        "model_providers": [core.public_provider(p) for p in model_registry.all_providers().values()],
        "integrations": {"slack": integrations.slack_public()},
        "projects": [core.public_project(p) for p in core.all_items("projects") if p["id"] not in hidden_projects],
        "runs": [core.public_run(execution.reconcile(r)) for r in core.all_items("runs") if factories.for_run(r) in active_ids],
        "chats": coach.history(),
        "experiment_line": product_experiment.GRAPH,
        "stations": {},
        "factory": {"stations": {}},
        "runner_resources": core.runner_resources(),
        "portfolio": portfolio_runs.snapshot(),
        "factories": views,
        "suggested_project": core.get("settings", "suggested_project"),
        "windmill": {"configured": bool(cfg), "url": cfg["url"] if cfg else ""},
        "connectors": {
            "git": "available",
            "model": "openai-compatible",
            "thread": "local",
            "slack": "connected" if integrations.slack_public()["connected"] else "not-configured",
        },
    }


class FactoryDetails(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    project_id: str | None = None


def create_factory(value: FactoryDetails):
    return lifecycle.details(**value.model_dump())


def update_factory(factory_id: str, value: FactoryDetails):
    return lifecycle.details(**value.model_dump(), factory_id=factory_id)


class FactoryChange(BaseModel):
    id: str
    op: Literal["archive", "delete", "restore"]
    name: str


def change_factory(value: FactoryChange):
    return lifecycle.transition(value.id, value.op, value.name)


def factory_monitoring(factory_id: str | None = None, days: Annotated[int, Field(ge=1, le=366)] | None = None):
    return monitoring.report(factory_id, days)


def health():
    # This function itself runs as an authenticated Windmill job; init already read its resource store.
    return {"windmill": "connected"}


def provider(value: Provider):
    return core.save_provider(value.model_dump())


class ExistingConnection(BaseModel):
    connection_id: str
    model: str = ""
    add_only: bool = False


def discover_provider():
    return {"connections": connections.discover()}


def existing_provider_models(value: ExistingConnection):
    provider = connections.resolve(value.connection_id)
    core.validate_url(provider["base_url"])
    active = core.get("settings", "provider") or {}
    same_connection = (
        provider["base_url"].rstrip("/") == active.get("base_url", "").rstrip("/")
        and provider["protocol"] == active.get("protocol")
        and provider["api_key"] == active.get("api_key")
    )
    return {
        "models": connections.models(provider),
        "model": active.get("model", "") if same_connection else provider["model"],
    }


def use_existing(value: ExistingConnection):
    provider = connections.resolve(value.connection_id)
    core.validate_url(provider["base_url"])
    if value.model.strip():
        provider["model"] = value.model.strip()
    if not provider["model"]:
        return {"needs_model": True, "name": provider["name"], "models": connections.models(provider)}
    # Only switch the active provider after a real connection check succeeds.
    core.model_request({"messages": [{"role": "user", "content": "Reply with OK only."}]}, provider)
    if value.add_only:
        return model_registry.save({**provider, "verified": True})
    core.save_provider(provider)
    saved = core.get("settings", "provider")
    saved["verified"] = True
    model_registry.save(saved, provider_id=saved["id"], make_default=True)
    return core.public_provider(saved)


def provider_models(value: Provider):
    provider = value.model_dump()
    core.validate_url(provider["base_url"])
    old = core.get("settings", "provider") or {}
    if (
        not provider["api_key"]
        and provider["base_url"].rstrip("/") == old.get("base_url", "").rstrip("/")
        and provider["protocol"] == old.get("protocol")
    ):
        provider["api_key"] = old.get("api_key", "")
    return {"models": connections.models(provider)}


def connect_provider(value: Provider):
    provider = value.model_dump()
    core.validate_url(provider["base_url"])
    if not provider["model"].strip():
        raise ValueError("Please choose a model.")
    old = core.get("settings", "provider") or {}
    same_endpoint = provider["base_url"].rstrip("/") == old.get("base_url", "").rstrip("/") and provider[
        "protocol"
    ] == old.get("protocol")
    if not provider["api_key"] and same_endpoint:
        provider["api_key"] = old.get("api_key", "")
    core.model_request({"messages": [{"role": "user", "content": "Reply with OK only."}]}, provider)
    core.save_provider(provider)
    saved = core.get("settings", "provider")
    saved["verified"] = True
    model_registry.save(saved, provider_id=saved["id"], make_default=True)
    return core.public_provider(saved)


def provider_test():
    core.model_request({"messages": [{"role": "user", "content": "Reply with OK only."}]})
    value = core.get("settings", "provider")
    value["verified"] = True
    model_registry.save(value, provider_id=value["id"], make_default=True)
    return {"ok": True}


class RegisteredProvider(Provider):
    id: str | None = None


def registered_provider_value(value: RegisteredProvider):
    provider = value.model_dump(exclude={"id"})
    core.validate_url(provider["base_url"])
    if value.id:
        old = model_registry.require(value.id)
        if old.get("oauth_id"):
            if provider["api_key"] or any(provider[k] != old[k] for k in ("base_url", "protocol")):
                raise ValueError("ChatGPT access is managed through the browser sign-in.")
            provider.update({k: old[k] for k in ("oauth_id", "auth_type", "account_email") if k in old})
        if not provider["api_key"] and all(provider[k] == old[k] for k in ("base_url", "protocol")):
            provider["api_key"] = old.get("api_key", "")
    return provider


def preview_registered_models(value: RegisteredProvider):
    return {"models": connections.models(registered_provider_value(value))}


def register_provider(value: RegisteredProvider):
    provider = registered_provider_value(value)
    core.model_request({"messages": [{"role": "user", "content": "Reply with OK only."}]}, provider)
    return model_registry.save({**provider, "verified": True}, provider_id=value.id)


def registered_models(provider_id: str):
    return model_registry.catalog(provider_id)


def default_provider(provider_id: str):
    return model_registry.select_default(provider_id)


class ResourceEdit(BaseModel):
    model_config = {"extra": "forbid"}
    stage: str | None = None
    resources: dict[str, StrictInt] | None
    revision: str = Field(min_length=1)


def read_resources(factory_id: str, stage: str | None = None):
    return resource_config.read(factory_id, stage)


def edit_resources(factory_id: str, value: ResourceEdit):
    try:
        return resource_config.save(factory_id, value.stage, value.resources, value.revision)
    except factory_config.Conflict as error:
        raise HTTPException(409, str(error)) from None


class RunStationModel(BaseModel):
    run_id: str = Field(min_length=1, max_length=100)
    model_config = {"extra": "forbid"}
    provider_id: str = Field(min_length=1, max_length=200)
    model: str = Field(min_length=1, max_length=200)
    effort: str | None
    revision: StrictInt


def run_station_model(factory_id: str, stage: str, value: RunStationModel):
    # The worker takes its own copy under the same lock when a visit starts.
    with core.LOCK:
        run_id = value.run_id
        run = execution.require_run(run_id)
        if factories.for_run(run) != factory_id:
            raise HTTPException(404)
        if run.get("stopped") or run["state"] in ("completed", "stopped", "failed", "cancelled"):
            raise HTTPException(409, "This run has ended.")
        if run.get("model_revision") != value.revision:
            raise HTTPException(409, "Please reopen the current settings of the run.")
        current = run.get("station_providers", {}).get(stage)
        if not current or run["flow"]["stations"][stage]["kind"] != "agent":
            raise ValueError("Model and thinking are available for AI stations only.")
        model_registry.validate_effort(value.effort)
        model = value.model.strip()
        if not model or model.startswith("$var:"):
            raise ValueError("Please choose a model.")
        provider = (
            current if value.provider_id == current.get("id") else model_registry.require(value.provider_id)
        )
        station = run["flow"]["stations"][stage]
        if station.get("harness"):
            from windmill_factory import agent_session

            agent_session.harness_for(station, provider)
        run["station_providers"][stage] = {**provider, "model": model, "effort": value.effort}
        run.get("recovery", {}).pop(stage, None)
        run["model_revision"] += 1
        core.put("runs", run_id, run)
        return {"revision": run["model_revision"]}


class StationModel(BaseModel):
    process_scope: str = "startup"
    process_digest: str | None = None
    preview: StrictBool = False
    model_config = {"extra": "forbid"}
    effort: str | None = None
    provider_id: str | None = None
    model: str | None = Field(default=None, max_length=200)
    workflow: str | None = Field(default=None, max_length=48)
    revision: str


def station_model(factory_id: str, stage: str, value: StationModel | RunStationModel):
    if isinstance(value, RunStationModel):
        return run_station_model(factory_id, stage, value)
    with core.LOCK:
        current = factory_config.read(factory_id, value.workflow)
        if current["revision"] != value.revision:
            raise factory_config.Conflict(
                "The factory has changed in the meantime. Please open the process again."
            )
        flow = factory_config.editable_flow(current, target_project(factory_id), stage)
        station = flow["stations"].get(stage)
        if not station or station["kind"] != "agent":
            raise ValueError("A model choice is available for AI stations only.")
        if "effort" in value.model_fields_set:
            station["effort"] = value.effort
        if value.provider_id is None and value.model is None:
            station.pop("provider_id", None)
            station.pop("model", None)
        else:
            station["model"] = value.model.strip() if value.model else value.model
            if value.provider_id is None:
                station.pop("provider_id", None)
            else:
                station["provider_id"] = value.provider_id
        content = yaml.safe_dump(flow, allow_unicode=True, sort_keys=False)
        if value.preview:
            from . import process_files

            return {"process_change": process_files.prepare(factory_id, content, value.process_scope)}
        return factory_config.save(content, value.revision, factory_id, value.process_scope, value.process_digest)


class SlackConnection(BaseModel):
    token: str = Field(default="", max_length=2000)
    channel: str = Field(default="", max_length=200)


def connect_slack(value: SlackConnection):
    return integrations.connect_slack(value.token, value.channel)


def project(value: Project):
    payload = value.model_dump()
    if not payload["git_token"]:
        payload["git_token"] = project_registry.project_token(value.factory_id, value.source)
    return core.save_project(payload)


def read_project_registry():
    return project_registry.public()


def save_project_registry(value: ProjectRegistry):
    return project_registry.save(**value.model_dump())


def sync_project_registry(value: RegistrySync):
    return project_registry.sync(value.force)


class ExperimentOrder(BaseModel):
    model_config = {"extra": "forbid"}
    experiment_id: str = Field(pattern=r"^[a-f0-9]{12}$")
    experiment_digest: str = Field(pattern=r"^[a-f0-9]{64}$")


def new_run(value: ExperimentOrder | PortfolioOrder | NewRun):
    if isinstance(value, ExperimentOrder):
        return product_experiment.start_feature(value.experiment_id, value.experiment_digest)
    if isinstance(value, PortfolioOrder):
        return portfolio_runs.start(value.portfolio_project, value.order_key)
    return core.start_run(
        value.project_id,
        value.task,
        value.factory_id,
        budget_overrides=value.budgets,
        coach_session=value.coach_session,
        proposal_id=value.proposal_id,
        workflow=value.workflow,
        attachments=value.attachments,
    )


def start_experiment(factory_id: str, value: product_experiment.Plan):
    return product_experiment.start(factory_id, value)


class LinkedLineEdit(BaseModel):
    model_config = {"extra": "forbid"}
    revision: str = Field(min_length=1)
    enabled: StrictBool
    automatic: StrictBool


class LinkedLineStart(BaseModel):
    model_config = {"extra": "forbid"}
    run_ids: list[Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")]]


def read_linked_line(factory_id: str):
    return linked_lines.read(factory_id)


def edit_linked_line(factory_id: str, value: LinkedLineEdit):
    return linked_lines.save(factory_id, **value.model_dump())


def start_linked_line(factory_id: str, value: LinkedLineStart):
    return linked_lines.start(factory_id, value.run_ids)


def archive_order(run_id: str):
    with core.LOCK:
        run = core.get("runs", run_id)
        if not run:
            raise ValueError("Order not found.")
        held = run["state"] == "completed" and (run.get("release_decision") or {}).get("target") == "stop"
        # GitHub has to confirm that the owner discarded this exact pull request.
        if run["state"] != "stopped" and not held and not (run["state"] == "completed" and publication.withdrawn(run)):
            raise ValueError("Only stopped orders and deliveries or closed pull requests can be archived.")
        # Scope the flag to this attempt so even a concurrent retry stays visible.
        if not run.get("archived"):
            core.put("runs", run_id, run | {"archived": True})
        return {"id": run_id, "archived": True}


def retry_run(run_id: str):
    return core.retry_run(run_id)


class RestartApproval(BaseModel):
    model_config = {"extra": "forbid"}
    owner_confirmed: Literal[True]


def allow_restart(run_id: str, value: RestartApproval):
    """Separate from the retry, so repeating the retry never passes the restart limit."""
    return core.allow_restart(run_id)


def run(run_id: str):
    with store.connection_pool():
        return run_detail(run_id)


def run_detail(run_id):
    if run_id.startswith("portfolio-"):
        return portfolio_runs.report(run_id.removeprefix("portfolio-"))
    result = core.get("runs", run_id)
    if not result:
        raise HTTPException(404)
    from windmill_factory import budgets, usage

    result = execution.timeout_view(execution.reconcile(result))
    steps = core.run_steps(run_id)
    if steps and (result.get("failure") or {}).get("code") == "timeout" and steps[-1].get("failure_code") in {"flow", "cancel"}:
        steps[-1] = {**steps[-1], "failure_code": "timeout", "result": {"status": "failed", "summary": result["error"]}}
    from windmill_factory import recovery

    activity = recovery.view(result)
    if activity and steps and steps[-1]["state"] == "running" and steps[-1]["id"] == result["step"]:
        result = {**result, "activity": activity}
    from . import diagnostics
    measured = usage.report(core.DATA, result, steps)
    if measured and result.get("budgets"):
        measured["limits"] = budgets.progress(result, measured["calls"])
    return {
        "run": core.public_run(result),
        "usage": measured,
        "diagnostics": diagnostics.visits(core.DATA, result, steps, (measured or {}).get("calls", [])),
        "steps": [core.public_step(s) for s in steps],
        **({"experiment": product_experiment.view(result, steps)} if product_experiment.matches(result) else {}),
    }


def create_run_evaluation(run_id: str):
    """Write a separate local report. This action never accepts model settings."""
    from windmill_factory.requirement_evaluation import create_report_for_run

    return create_report_for_run(run_id)


def run_engineer(run_id: str):
    from .engineer import diagnose

    return diagnose(run_id)


def run_evaluations(run_id: str):
    from windmill_factory.requirement_evaluation import reports_for_run

    return reports_for_run(run_id)


def run_review_comparisons(run_id: str):
    from windmill_factory.review_comparison import reports_for_run

    return reports_for_run(run_id)


def decision(run_id: str, value: Decision):
    return core.decide(run_id, **value.model_dump())


def inspect_product(run_id: str, sha: str, scene: str = "", side: str = ""):
    from . import product_review
    return product_review.inspect_result(run_id, sha, scene, side)


def review_product(run_id: str, value: Decision):
    from . import product_review
    return product_review.decide(run_id, value.digest or "", value.action, value.feedback)


def publish(run_id: str):
    return execution.retry_publication(run_id) or core.publish(run_id)


def artifact(run_id: str, path: str):
    run = core.get("runs", run_id)
    if not run:
        raise HTTPException(404)
    if ".." in Path(path).parts or not path.startswith((run["spec_path"] + "/", ".factory/" + run_id + "/")):
        raise HTTPException(400, "Invalid artifact path.")
    project = core.get("projects", run["project_id"])
    if "artifact_store" in run and path.startswith(run["spec_path"] + "/"):
        from . import plan_artifacts
        name = path[len(run["spec_path"]) + 1:]
        docs = plan_artifacts.files(run)
        if name not in docs:
            raise HTTPException(404)
        return PlainTextResponse(docs[name])
    return PlainTextResponse(core.git(core.mirror(project), "show", run["sha"] + ":" + path))


def files(run_id: str):
    run = core.get("runs", run_id)
    if not run:
        raise HTTPException(404)
    project = core.get("projects", run["project_id"])
    paths = core.git(
        core.mirror(project),
        "ls-tree",
        "-r",
        "--name-only",
        run["sha"],
        "--",
        run["spec_path"],
        ".factory/" + run_id,
    ).splitlines()
    if "artifact_store" in run:
        from . import plan_artifacts
        paths = [p for p in paths if not p.startswith(run["spec_path"] + "/")]
        paths.extend(run["spec_path"] + "/" + name for name in plan_artifacts.files(run))
    return {"files": paths}


def diff(run_id: str):
    run = core.get("runs", run_id)
    if not run:
        raise HTTPException(404)
    project = core.get("projects", run["project_id"])
    return PlainTextResponse(
        core.git(
            core.mirror(project),
            "diff",
            run["base_sha"],
            run["sha"],
            "--",
            *write_policy.allowed_paths(run, project),
        )
    )


def native_log(step_id):
    return str(store.request("GET", store.api("/jobs_u/get_logs/" + step_id)))


def step_log(step_id: str):
    step = core.get("steps", step_id)
    if not step:
        raise HTTPException(404)
    if step.get("execution") == "windmill":
        from . import diagnostics

        failed = diagnostics.failed_output(core.DATA / "jobs" / step_id)
        return failed + native_log(step_id)
    path = core.DATA / "jobs" / step_id / "container.log"
    return PlainTextResponse(path.read_text()[-60000:] if path.exists() else "Job is waiting for a worker.")


def step_session(step_id: str):
    step = core.get("steps", step_id)
    if not step:
        raise HTTPException(404)
    return sessions.read(step)


class FactoryEdit(BaseModel):
    process_scope: str = "startup"
    process_digest: str | None = None
    budget: dict | None = None
    delivery: dict | None = None
    model_config = {"extra": "forbid"}
    stage: str | None = None
    content: str | None = Field(default=None, max_length=60000)
    revision: str
    sandbox: dict | None = None
    selection: dict[str, list[str] | dict[str, str]] | None = None
    line: dict[str, StrictBool] | None = None
    additional_checks: list[dict] | None = Field(default=None, max_length=64)
    rework: StrictInt | None = Field(default=None, ge=0, le=10)
    preview: StrictBool = False


def target_project(factory_id):
    factory = factories.require(factory_id) if factory_id else {}
    return core.get("projects", factory.get("project_id"))


def config_view(document, project):
    base = factory_config.parse(document["content"])
    details = contracts.describe(project, base) if project else {}
    if stale := details.get("stale_inherited_checks"):
        repair = factory_config.remove_missing_inherited_checks(base, stale)
        preview = contracts.describe(project, repair)
        if "effective" in preview:
            details = {**preview, **details}
    effective = details.get("effective")
    if effective is None:
        effective = feature_layout.resolve_feature(base, factory_config.parse(core.CONFIG_PATH.read_text()))
    return {**document, **details, "effective": effective, "line": effective["line"] if effective.get("explicit") else feature_layout.choices(effective.get("line", {}))}


def read_factory_config(factory_id: str | None = None, stage: str | None = None, workflow: str | None = None):
    current = factory_config.read(factory_id, workflow)  # Refresh the project SHA before resolving its resources.
    project = target_project(factory_id)
    document = config_view(current, project)
    from windmill_factory import delivery_settings

    document["delivery"] = delivery_settings.view(
        factory_config.editable_flow(current, project), document["effective"], document.get("harness"), project)
    if stage is not None:
        station = document["effective"]["stations"].get(stage)
        if not station:
            raise ValueError("Unknown station.")
        if station["kind"] == "agent":
            from windmill_factory import local_skills

            document["local_skills"] = local_skills.catalog(core.DATA)
        inherited = (document.get("harness") or {}).get("inherited_checks", [])
        editable = factory_config.editable_flow(document, project, stage)["stations"]
        fragment = factory_config.editable_station(station, stage, document["effective"], inherited=stage in inherited)
        fragment["number"] = editable[stage]["number"]
        if editable[stage].get("inherit_position"):
            fragment["inherit_position"] = True
        for outcome, target in fragment["next"].items():
            if target not in editable and target in inherited:
                fragment["next"][outcome] = editable[stage]["next"][outcome]
        document["station_content"] = yaml.safe_dump(fragment, sort_keys=False, allow_unicode=True)
    return document


def edited_yaml(value, current, project, factory_id):
    if value.delivery is not None:
        from windmill_factory import delivery_settings, publication

        if not factory_id or any(x is not None for x in (
            value.content, value.selection, value.line, value.rework, value.additional_checks, value.budget, value.sandbox
        )):
            raise ValueError("Save the delivery of one line separately.")
        base = delivery_settings.edit(factory_config.editable_flow(current, project), value.delivery)
        if project:
            publication.options({"flow": base}, project)
    elif value.sandbox is not None:
        if not factory_id or not value.stage or any(x is not None for x in (
            value.content, value.selection, value.line, value.rework, value.additional_checks, value.budget
        )):
            raise ValueError("Edit sandbox settings for one station at a time.")
        base = factory_config.editable_flow(current, project, value.stage)
        target = base["stations"][value.stage]
        if value.sandbox:
            target["sandbox"] = value.sandbox
        else:
            target.pop("sandbox", None)
    elif value.budget is not None:
        from windmill_factory import budgets

        if not factory_id or any(
            x is not None for x in (value.line, value.content, value.rework, value.selection, value.additional_checks)
        ):
            raise ValueError("Save budgets for one factory separately.")
        base = factory_config.editable_flow(current, project, value.stage)
        target = base["stations"][value.stage] if value.stage else base["limits"]
        if value.budget:
            target["budget"] = budgets.validate(value.budget)
        else:
            target.pop("budget", None)
    elif value.selection is not None:
        if (not factory_id or not value.stage or not value.selection
                or any(isinstance(v, dict) != (k == "tool_policy") for k, v in value.selection.items())
                or set(value.selection) - {"tool_policy", "skills", "available_skills", "tools", "inputs", "before", "after"}
                or any(x is not None for x in (value.content, value.line, value.rework, value.additional_checks))):
            raise ValueError("Invalid station selection.")
        base = factory_config.editable_flow(current, project, value.stage)
        target = base["stations"][value.stage]
        target.update(value.selection)
        if target.get("tool_policy") == {}:
            target.pop("tool_policy")
    elif value.line is not None or value.additional_checks is not None:
        if not factory_id or value.stage is not None or value.content is not None:
            raise ValueError("Line options apply to exactly one factory without a simultaneous YAML change.")
        base = factory_config.parse(current["content"])
        if value.line is not None:
            if set(value.line) != set(feature_layout.DEFAULTS) or value.rework is None:
                raise ValueError("All line options and the rework limit are required.")
            base = feature_layout.configure(base, value.line, factory_config.parse(core.CONFIG_PATH.read_text()))
            base["limits"]["rework"] = value.rework
        elif value.rework is not None:
            raise ValueError("The rework limit belongs to the line options.")
        if value.additional_checks is not None:
            base = factory_config.edit_checks(base, project, value.additional_checks)
    elif value.content is None or value.rework is not None:
        raise ValueError("The factory configuration is missing.")
    elif value.stage is not None:
        base = factory_config.editable_flow(current, project, value.stage)
        base["stations"][value.stage] = factory_config.parse(value.content)
    else:
        return value.content
    return yaml.safe_dump(base, sort_keys=False, allow_unicode=True)


def edit_factory_config(value: FactoryEdit, factory_id: str | None = None, workflow: str | None = None):
    try:
        with core.LOCK:
            current = factory_config.read(factory_id, workflow)
            if value.revision != current["revision"]:
                raise factory_config.Conflict("The factory has changed in the meantime. Please open it again.")
            project = target_project(factory_id)
            content = edited_yaml(value, current, project, factory_id)
            factory_config.validate(content)
            if value.preview:
                from . import process_files

                change = process_files.prepare(factory_id, content, value.process_scope)
                return {**config_view({**current, "content": content}, project), "process_change": change}
            saved = factory_config.save(content, value.revision, factory_id, value.process_scope, value.process_digest)
            if value.line is not None or value.additional_checks is not None:
                return config_view(saved, project)
            return saved
    except factory_config.Conflict as error:
        raise HTTPException(409, str(error)) from None


class CoachRequest(BaseModel):
    line_review: StrictBool = False
    improve: StrictBool = False
    conversation_review: StrictBool = False
    initialize: StrictBool = False
    process_scope: str | None = None
    run_id: str | None = None
    stage: str | None = None
    factory_id: str | None = None
    workflow: str | None = Field(default=None, max_length=48)
    message: str = Field(min_length=1, max_length=8000)
    session_id: str | None = None
    model: str | None = Field(default=None, min_length=1, max_length=200)
    provider_id: str | None = Field(default=None, max_length=64)
    connection_id: str | None = Field(default=None, max_length=64)


class CoachApply(BaseModel):
    proposal_id: str


def runner_script():
    path = Path(os.environ.get("FACTORY_RUNNER_SCRIPT", str(core.ROOT / "windmill_factory" / "worker.py")))
    try:
        return PlainTextResponse(path.read_text())
    except OSError:
        raise ValueError("The configured runner script is not readable on the server.") from None


def coach_models():
    return coach.model_catalog()


def coach_message(value: CoachRequest):
    if not value.message.strip():
        raise ValueError("Please describe what should change.")
    if value.line_review:
        if not value.run_id or not value.factory_id or value.session_id or value.stage or value.initialize:
            raise ValueError("Choose a finished order and its factory for a new line review.")
        return coach.review_line(value.run_id, value.factory_id)
    return coach.discuss(**value.model_dump(exclude={"line_review"}))


def latest_coach_session(run_id: str | None = None, stage: str | None = None, factory_id: str | None = None,
                         workflow: str | None = None):
    return coach.latest(run_id, stage, factory_id, workflow)


def coach_session(session_id: str):
    return coach.public(coach.read(session_id))


def delete_coach_session(session_id: str):
    return coach.delete(session_id)


def coach_apply(session_id: str, value: CoachApply):
    return coach.apply(session_id, value.proposal_id)


def coach_retry(session_id: str):
    return coach.retry(session_id)


def inspect_factory(
    factory_id: str,
    action: str = "repository_list",
    path: str = "",
    query: str = "",
    run_id: str = "",
    step_id: str = "",
    section: str = "summary",
    offset: int = 0,
):
    if action == "repository_refresh":
        raise ValueError("Use the refresh button to refresh.")
    return coach_context.Reader(factory_id).inspect(action, path, query, run_id, step_id, section, offset)


def refresh_factory_repository(factory_id: str):
    return coach_context.Reader(factory_id).inspect("repository_refresh")


def factory(factory_id: str | None = None):
    return PlainTextResponse(factory_config.read(factory_id)["content"], media_type="text/yaml")


class ClaudeLoginInput(BaseModel):
    attempt_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    ciphertext: str = Field(pattern=r"^[A-Za-z0-9+/]{342}==$")


class BrowserLoginStart(BaseModel):
    terminal_input: ClaudeLoginInput | None = None
    provider: Literal["codex", "claude"] = "codex"
    account_id: str | None = None


class BrowserLoginConnect(BaseModel):
    model: str = Field(min_length=1, max_length=200)


def start_browser_login(value: BrowserLoginStart):
    if value.terminal_input:
        from windmill_factory.claude_login import submit

        if value.provider != "claude" or value.account_id:
            raise ValueError("Invalid Claude Code input.")
        return submit(value.terminal_input.attempt_id, value.terminal_input.ciphertext)
    return browser_login.start(value.account_id, value.provider)


def browser_login_status(attempt_id: str):
    return browser_login.status(attempt_id)


def cancel_browser_login(attempt_id: str):
    return browser_login.cancel(attempt_id)


def browser_login_models(attempt_id: str):
    return browser_login.models(attempt_id)


def connect_browser_login(attempt_id: str, value: BrowserLoginConnect):
    return browser_login.connect(attempt_id, value.model)


class FeatureBrief(BaseModel, extra="forbid"):
    line: Literal["portfolio"]
    project: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=160)
    brief: str = Field(min_length=1, max_length=8000)


class ResearchBrief(BaseModel, extra="forbid"):
    line: Literal["discovery"]
    project: str = Field(default="", max_length=200)
    brief: str = Field(default="", max_length=2000)


def line_schedules(value: schedules.Change):
    return schedules.manage(value)


def line_order(value: FeatureBrief | ResearchBrief):
    return start_line(value)


def start_line(value, settings=None):
    import fcntl
    from uuid import UUID

    from windmill_factory.portfolio_storage import read

    job = str(UUID(os.environ["WM_JOB_ID"]))
    catalog = read(core.DATA / "portfolio.json") or {}
    hall = next((h for h in catalog.get("halls", []) if h["name"] == value.project), None)
    if not catalog or (value.project and not hall):
        raise HTTPException(404, "Project or portfolio is missing. Please import again.")
    request = {"job": job, "kind": value.line, "project": value.project, "brief": value.brief.strip()}

    if settings:
        request["settings"] = settings

    # Refuse a second click from another tab instead of queuing another model call.
    with (core.DATA / ("line-" + value.line + ".lock")).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise HTTPException(409, "An order is already being started.") from None
        if isinstance(value, ResearchBrief):
            options = (hall or catalog).get("research", {})
            if not options.get("enabled", True):
                raise HTTPException(409, "Idea development is disabled.")
            return _run_discovery(request)
        return _start_feature(value, request, hall)


def _start_feature(value, request, hall):
    from windmill_factory.portfolio_review import review

    if not value.title.strip() or not request["brief"]:
        raise HTTPException(400, "Please fill in the title and the order.")
    result = review(dict(request, title=value.title.strip(), digest=hall["digest"]), core.DATA)
    if result["outcome"] != "passed":
        raise HTTPException(409, result["error"])
    return portfolio_runs.start(value.project, result["key"], prepared=result["order"])


def discovery(ticket: str):
    """Run one locally authorized discovery job. No workspace paths cross the API."""
    from uuid import UUID

    job = str(UUID(os.environ["WM_JOB_ID"]))
    return _run_discovery({"job": job, "ticket": str(UUID(ticket)), "kind": "discovery"})


def _run_discovery(request):
    from windmill_factory.portfolio_review import review
    from windmill_factory.ideas import run_discovery

    job = request["job"]
    result = run_discovery(request, core.DATA, review, core.LOCK)
    if result["outcome"] != "passed":
        raise HTTPException(409, result.get("error", "Discovery failed."))
    return {"job": job, "ideas": len(result["ideas"])}


class DeleteOrder(BaseModel):
    task: str = Field(min_length=1, max_length=16000)


def delete_order(factory_id: str, order_id: str, value: DeleteOrder):
    return lifecycle.delete_order(factory_id, order_id, value.task)


def conversation(value: Conversation):
    return exchange(value)

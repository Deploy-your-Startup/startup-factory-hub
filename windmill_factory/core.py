"""Factory domain operations executed by Windmill scripts. No server or scheduler."""

import hashlib
import json
import os
import re
import subprocess
import time
import uuid
from urllib.parse import urlparse
from pathlib import Path
import yaml
from windmill_factory import store, factories, plan_artifacts, artifact_store
from windmill_factory.errors import ActionError

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("FACTORY_DATA", ROOT / ".local")).resolve()
CONFIG_PATH = Path(__file__).with_name("legacy-v1.yaml")
FLOW = yaml.safe_load(CONFIG_PATH.read_text())
LOCK = store.FileLock(DATA / "native-state.lock")
UI_TOKEN = ""
INTERNAL_TOKEN = ""
get, put, all_items, wm = store.get, store.put, store.all_items, store.request


def init():
    global UI_TOKEN, FLOW
    DATA.mkdir(parents=True, exist_ok=True)
    # Historical settings remain stored for explicit migration, never as active defaults.
    FLOW = yaml.safe_load(CONFIG_PATH.read_text())
    identity = DATA / "identity-key"
    if identity.exists():
        UI_TOKEN = identity.read_text()


def runner_resources(value=None):
    """Persistent runtime limits for newly created job containers, in MiB."""
    if value is None:
        value = get("settings", "runner_resources") or {"memory_mb": 1024, "tmp_mb": 256}
    if not isinstance(value, dict) or set(value) != {"memory_mb", "tmp_mb"}:
        raise ValueError("Please specify memory_mb and tmp_mb as whole MiB values.")
    memory, temporary = value["memory_mb"], value["tmp_mb"]
    if type(memory) is not int or type(temporary) is not int or memory < 256 or temporary < 64:
        raise ValueError("At least 256 MiB of RAM and 64 MiB of temporary storage are required.")
    if temporary > memory - 256:
        raise ValueError("At least 256 MiB of RAM must remain for processes alongside temporary storage.")
    return dict(value)


def resource_snapshot(flow):
    """Resolve process > Factory > instance once when the order attempt starts."""
    defaults = runner_resources(flow.get("resources"))
    return {
        stage: runner_resources(station.get("resources", defaults))
        for stage, station in flow["stations"].items()
        if station["kind"] != "human"
    }


def resources_for_step(run, stage):
    saved = run.get("station_resources", {}).get(stage)
    if saved is not None:
        return runner_resources(saved)
    # Legacy attempts have no frozen resources; keep their former fallback behavior.
    return resource_snapshot(run["flow"])[stage]


def command(args, cwd=None, timeout=120, env=None):
    p = subprocess.run(
        args, cwd=cwd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, env=env
    )
    if p.returncode:
        # Git/server errors may contain credential-bearing URLs. Return a bounded, generic error.
        raise RuntimeError(f"{args[0]} failed (exit {p.returncode}); check connection or configured command.")
    return p.stdout.strip()


# Local copies are slow on a busy host. The station's own limit still ends work that hangs.
LOCAL_GIT_SECONDS = 600


def git(path, *args):
    return command(
        ["git", "-c", "safe.directory=" + str(path), "-C", str(path), *args], timeout=LOCAL_GIT_SECONDS
    )


def mirror(project):
    return DATA / "repositories" / (project["id"] + ".git")


def validate_url(value):
    u = urlparse(value)
    if not u.hostname or u.username or u.password or u.query or u.fragment:
        raise ValueError("Do not put credentials or parameters in the address.")
    if u.scheme != "https" and not (
        u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1", "host.docker.internal")
    ):
        raise ValueError("Use HTTPS; HTTP is allowed for local providers only.")
    return value.rstrip("/")


def save_provider(value):
    validate_url(value["base_url"])
    if not value["model"].strip():
        raise ValueError("The model name is missing.")
    old = get("settings", "provider") or {}
    same_endpoint = value["base_url"].rstrip("/") == old.get("base_url", "").rstrip("/") and value.get(
        "protocol", "openai"
    ) == old.get("protocol", "openai")
    value["api_key"] = value.get("api_key") or (old.get("api_key", "") if same_endpoint else "")
    value["verified"] = False
    from windmill_factory import model_registry

    return model_registry.save(value, make_default=True)


def public_provider(value=None):
    value = value or get("settings", "provider")
    if not value:
        return None
    return {k: v for k, v in value.items() if k != "api_key"} | {"has_key": bool(value.get("api_key"))}


def model_request(payload, provider=None, *, write_workspace=None):
    provider = provider or get("settings", "provider")
    if not provider:
        raise ValueError("Please connect a model provider first.")
    from windmill_factory.providers import chat_completion

    return chat_completion(provider, payload, write_workspace=write_workspace)


def git_auth_env(project):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    if os.environ.get("FACTORY_PRIVATE_CREDENTIALS") == "1":
        if project.get("git_token"):
            raise ValueError("Personal Git tokens are disabled on this server.")
        source = project["source"].strip()
        if not re.fullmatch(r"https://github[.]com/[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", source):
            raise ValueError("Use an approved GitHub repository on this server.")
        repo = source.removeprefix("https://github.com/").removesuffix(".git")
        if repo.split("/")[1].startswith("."):
            raise ValueError("Invalid repository name.")
        # Git keeps the canonical origin. Only the local read-only broker receives requests.
        env.update(
            GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="http",
            GIT_CONFIG_COUNT="4", GIT_CONFIG_KEY_0=f"url.http://127.0.0.1:9460/git/{repo}.git.insteadOf",
            GIT_CONFIG_VALUE_0=source, GIT_CONFIG_KEY_1="http.followRedirects", GIT_CONFIG_VALUE_1="false",
            GIT_CONFIG_KEY_2="credential.helper", GIT_CONFIG_VALUE_2="",
            GIT_CONFIG_KEY_3="http.proxy", GIT_CONFIG_VALUE_3="",
        )
        return env
    if project.get("git_token"):
        askpass = ROOT / "scripts" / "git-askpass.py"
        env.update(GIT_ASKPASS=str(askpass), FACTORY_GIT_TOKEN=project["git_token"])
    return env


def save_project(value):
    factory_id = value.pop("factory_id", None)
    if factory_id:
        factories.require(factory_id)
    source = value["source"].strip()
    value.pop("image", None)
    if source.startswith("https://"):
        validate_url(source)
    elif not Path(source).is_absolute() or not (Path(source) / ".git").exists():
        raise ValueError("Specify an HTTPS Git address or an absolute repository path.")
    value.pop("checks", None)
    value["id"] = uuid.uuid4().hex[:12]
    target = mirror(value)
    target.parent.mkdir(exist_ok=True)
    command(["git", "clone", "--bare", "--no-hardlinks", "--", source, str(target)], env=git_auth_env(value))
    ref = value.get("ref", "HEAD").strip() or "HEAD"
    if ref.startswith("-"):
        raise ValueError("Invalid Git ref.")
    sha = git(target, "rev-parse", "--verify", ref + "^{commit}")
    value.update(ref=ref, sha=sha, source=source)
    from windmill_factory import contracts

    preview = contracts.describe(value, FLOW)
    value["contract_error"] = preview.get("contract_error")
    value["commands"] = preview.get("harness", {}).get("commands", [])
    from . import lifecycle

    factory_id = lifecycle.save_project(value, factory_id)
    return public_project(value) | {"factory_id": factory_id}


def public_project(value):
    return {k: v for k, v in value.items() if k not in {"git_token", "checks"}} | {
        "has_git_token": bool(value.get("git_token"))
    }


def approval_configuration(flow):
    # Normalize historical snapshots while retaining the effective execution authority.
    from windmill_factory import budgets
    from windmill_factory.feature_execution import operation_for
    from windmill_factory.line import grants_approval, is_legacy_feature

    return {
        **{k: v for k, v in flow.items() if k not in {"policy", "retry_labels", "inactive_handoff"}},
        "stations": {
            name: {
                **{k: v for k, v in station.items() if k not in {"agent_turns", "step_seconds", "budget"}},
                "operation": operation_for(flow, name),
                "grants_approval": grants_approval(station, legacy=is_legacy_feature(flow)),
            }
            for name, station in flow["stations"].items()
        },
        "limits": {
            k: v for k, v in flow["limits"].items() if k not in {"agent_turns", "step_seconds", "budget"} | budgets.SETTINGS
        },
    }


def last_plan_decision(run):
    from windmill_factory.feature_execution import station_for

    station = station_for(run["flow"], "approve_plan")
    return next(
        (message for message in reversed(run["messages"]) if message.get("station") == station and message.get("digest")),
        None,
    )


def recover_approved_plan(run, source):
    """Resume a failed build only under the same plan, base and permissions."""
    if (
        source["state"] != "stopped"
        or not source.get("approved_sha")
        or source.get("error") == "Stopped by a human."
        or approval_configuration(run["flow"]) != approval_configuration(source["flow"])
        or any(run[key] != source.get(key) for key in ("base_sha", "project_id", "task", "project_paths"))
    ):
        return
    for step_id in reversed(source["history"]):
        step = get("steps", step_id)
        if step["stage"] not in {"stop", "feedback"}:
            break
    else:
        return
    from windmill_factory.feature_execution import station_for

    approved_sha = source["approved_sha"]
    if (
        step["stage"] != station_for(source["flow"], "build")
        or step["input_sha"] != source.get("resume_sha", approved_sha)
        or (step.get("result") or {}).get("status") != "failed"
    ):
        return
    digest = plan_digest({**source, "sha": approved_sha})
    approval = last_plan_decision(source)
    if (
        not approval
        or approval["text"] != "Plan approved."
        or digest != approval["digest"]
        or digest != source.get("approval_digest")
    ):
        return
    result = step["result"]
    exhausted = (
        result.get("error_kind") in ("turn_limit", "timeout") or result.get("summary") == "Agent turn limit reached."
    )
    # Only completed steps have an output commit checked against the write policy.
    candidate = step["output_sha"] if exhausted and step.get("output_sha") else step["input_sha"]
    if candidate != approved_sha and plan_digest({**source, "sha": candidate}) != digest:
        return
    summary = approval["text"]
    if candidate != approved_sha:
        summary += " The code changes so far are in the checkout. Review the diff and continue the open tasks."
    run.update(
        sha=candidate,
        resume_sha=candidate,
        approved_sha=approved_sha,
        approval_digest=digest,
        spec_path=source["spec_path"],
        **{k: source[k] for k in ("brief", "plan_snapshot", "artifact_store") if k in source},
        previous={"status": "approve", "summary": summary},
        resume_implementation=True,
    )
    run["messages"].append({**approval, "inherited_from": source["id"]})


def verification_interrupted(source, step):
    """The checks never reported a result for a commit that its build station had completed."""
    from windmill_factory.feature_execution import BUILDERS, operation_for

    if (
        step.get("state") != "failed"
        or step.get("failure_code") not in {"timeout", "worker", "disk"}
        or (step.get("result") or {}).get("checks")
        or source["history"][-1] != step["id"]
        or len(source["history"]) < 2
    ):
        return False
    build = get("steps", source["history"][-2])
    return (
        operation_for(source["flow"], build["stage"]) in BUILDERS
        and (build.get("result") or {}).get("status") == "pass"
        and build.get("output_sha") == step["input_sha"] == source["sha"]
    )


def check_entry(source, start):
    """The step that entered the first check after the last build, also across resumed attempts."""
    from windmill_factory.feature_execution import BUILDERS, operation_for

    while source:
        visits = [get("steps", step_id) for step_id in source["history"]]
        for index in reversed(range(len(visits))):
            if operation_for(source["flow"], visits[index]["stage"]) in BUILDERS:
                following = visits[index + 1:]
                entry = next((i for i, visit in enumerate(following) if visit["stage"] == start), None)
                return visits[index + entry] if entry is not None else None
        source = get("runs", source["parent_run_id"]) if source.get("resume_verify") else None


def resumed_verification(source, step):
    """A resumed attempt stopped for technical reasons before it could repeat its verification."""
    return (
        source.get("resume_verify")
        and source.get("prior_verification")
        and step.get("state") == "failed"
        and not (step.get("result") or {}).get("checks")
        and all(
            (get("steps", step_id).get("result") or {}).get("status") == "pass" for step_id in source["history"][:-1]
        )
    )


def recover_verified_candidate(run, source):
    """Repeat checks and review on unchanged code. Publication is resolved for the new attempt."""
    if (
        source["state"] not in ("stopped", "completed")
        or not source.get("approved_sha")
        or source.get("error") == "Stopped by a human."
        or any(run[key] != source.get(key) for key in ("base_sha", "project_id", "task", "project_paths"))
        or approval_configuration(run["flow"]) | {"publish": None}
        != approval_configuration(source["flow"]) | {"publish": None}
        or (source.get("harness") and source["harness"] != run["harness"])
    ):
        return
    approval = last_plan_decision(source)
    if not approval or approval["text"] != "Plan approved.":
        return
    digest = source.get("approval_digest")
    if approval["digest"] != digest or plan_digest({**source, "sha": source["approved_sha"]}) != digest:
        return
    from windmill_factory.feature_execution import start_station, station_for

    verify = station_for(source["flow"], "verify_candidate")
    evidence_run = source["id"]
    for step_id in reversed(source["history"]):
        step = get("steps", step_id)
        if step["stage"] == verify:
            break
    else:
        if not source["history"] or not resumed_verification(source, get("steps", source["history"][-1])):
            return
        evidence_run, step_id = (source["prior_verification"][key] for key in ("run_id", "step_id"))
        step = get("steps", step_id)
    result = step.get("result") or {}
    interrupted = verification_interrupted(source, step)
    if not interrupted and (
        result.get("status") != "pass"
        or not result.get("checks")
        or any(check.get("exit_code") != 0 for check in result["checks"])
    ):
        return
    repo = mirror(get("projects", run["project_id"]))
    candidate = source["sha"]
    if plan_digest(source) != digest or git(
        repo, "diff", "--name-only", step["input_sha"], candidate, "--", ".", ":(exclude).factory/**"
    ):
        return
    git(repo, "merge-base", "--is-ancestor", source["approved_sha"], candidate)
    git(repo, "merge-base", "--is-ancestor", step["input_sha"], candidate)
    run.update(
        sha=candidate,
        resume_sha=candidate,
        resume_verify=True,
        approved_sha=source["approved_sha"],
        approval_digest=digest,
        spec_path=source["spec_path"],
        **{k: source[k] for k in ("brief", "plan_snapshot", "artifact_store") if k in source},
    )
    # The checks forward the build's named values, which this attempt does not produce again.
    entry = check_entry(source, start_station(run))
    if entry and entry["state"] == "completed" and entry["result"].get("output_station"):
        run.update(previous=entry["result"], resume_entry=entry["id"])
    # Interrupted checks proved nothing. The new attempt runs them all, and review sees no earlier evidence.
    if not interrupted:
        run["prior_verification"] = {"run_id": evidence_run, "step_id": step_id, "sha": step["input_sha"]}
    run["messages"].append({**approval, "inherited_from": source["id"]})


def start_run(
    project_id,
    task,
    factory_id=None,
    *,
    retry_source=None,
    run_inputs=None,
    workflow_route=None,
    experiment_source=None,
    coach_session=None,
    proposal_id=None,
    budget_overrides=None,
    schedule_id=None,
    scheduled_model="",
    scheduled_provider="",
    conversation=None,
    workflow=None,
    attachments=None,
):
    with LOCK:
        if not task.strip() or len(task) > 16000:
            raise ValueError("Please describe a feature using at most 16,000 characters.")
        from windmill_factory import attachments as order_files

        attachments = order_files.check(attachments)
        factory = factories.require(factory_id) if factory_id else factories.default_for_project(project_id)
        if project_id and factory["project_id"] != project_id:
            raise ValueError("The repository and factory do not belong together.")
        project_id = factory["project_id"]
        project = get("projects", project_id)
        if not project:
            raise ValueError("Repository not found.")
        if not get("settings", "provider"):
            raise ValueError("Connect a model provider first.")
        if not get("settings", "windmill"):
            raise ValueError("Windmill is not connected.")
        # Fetch the selected source ref for each run. Dirty working files never enter a run.
        command(
            ["git", "-C", str(mirror(project)), "fetch", "--no-tags", "origin", project["ref"]],
            env=git_auth_env(project),
        )
        sha = git(mirror(project), "rev-parse", "FETCH_HEAD^{commit}")
        project["sha"] = sha
        put("projects", project_id, project)
        run_id = uuid.uuid4().hex[:12]
        provider = get("settings", "provider")
        from windmill_factory import blueprint, budgets, contracts, factory_config, model_registry, usage

        # A later attempt and a reviewed proposal stay on the line they were created for.
        if retry_source:
            workflow = workflow_of(retry_source)
        elif coach_session is not None:
            from windmill_factory import coach

            proposed = coach.read(coach_session).get("workflow") or blueprint.DEFAULT
            if workflow not in (None, proposed):
                raise ValueError("This proposal belongs to another line.")
            workflow = proposed
        elif experiment_source or run_inputs is not None:
            workflow = blueprint.DEFAULT
        process_document = factory_config.read(factory["id"], workflow)
        names = process_document.get("workflows", [blueprint.DEFAULT])
        if not workflow and len(names) > 1 and blueprint.DEFAULT not in names:
            raise ValueError("Choose a line for this order: " + ", ".join(names) + ".")
        if process_document.get("publication_migration"):
            fields = ", ".join(process_document["publication_migration"])
            raise ValueError(
                "Before the first run, review the previous publication and set it explicitly in factory.yaml "
                f"under workflows.{workflow or blueprint.DEFAULT}.publish: {fields}."
            )
        if process_document.get("initialized") is False:
            raise ValueError("Initialize and approve the missing process files first: "
                             + ", ".join(process_document.get("missing_files", ["factory.yaml"])))
        if not factory_config.parse(process_document["content"]).get("explicit"):
            raise ValueError("Replace the inherited workflow with a complete project factory.yaml before starting.")
        if process_document.get("sources", {}).get("startup", sha) != sha:
            raise factory_config.Conflict("The project revision has changed. Please start the order again.")
        base = factory_config.validate(process_document["content"])
        if coach_session is not None or proposal_id is not None:
            from windmill_factory import coach

            if not coach_session or sha != project["sha"]:
                raise ValueError("The project revision has changed. Please update the proposal.")
            base = coach.for_order(factory, coach_session, proposal_id)
        flow, harness = contracts.snapshot(project, sha, base)
        if experiment_source and flow.get("experiment_handoff") != {"workflow": "feature"}:
            raise ValueError("The factory has disabled the handoff from the experiment.")
        if retry_source:
            experiment_source = retry_source.get("experiment_source")
            run_inputs = retry_source.get("run_inputs")
            workflow_route = retry_source.get("workflow_route")
        if run_inputs is not None:
            from windmill_factory import integration_line, linked_lines

            run_inputs = linked_lines.validate_inputs(project_id, factory["id"], run_inputs)
            flow = integration_line.resolve(flow)
        if not coach_session:
            project.update(sha=sha, commands=harness["commands"], contract_error=None)
            put("projects", project_id, project)
        if retry_source:
            budget_overrides = retry_source.get("budget_overrides")
            schedule_id = retry_source.get("schedule_id")
            scheduled_model = retry_source.get("scheduled_model", "")
            scheduled_provider = retry_source.get("scheduled_provider", "")
        selected = model_registry.snapshot(flow, provider)
        if scheduled_model or scheduled_provider:
            account = model_registry.require(scheduled_provider) if scheduled_provider else provider
            selected = {
                k: {**account, "model": scheduled_model or account["model"], "effort": v.get("effort", "medium")}
                for k, v in selected.items()
            }
        from windmill_factory import agent_session

        agent_session.check(flow, selected)
        grants = (retry_source or {}).get("budget_grants", {})
        shared, max_restarts = budgets.shared(flow, budget_overrides, grants)
        run = dict(
            id=run_id,
            budgets=budgets.configured(flow, budgets.split(budget_overrides)[0]) | shared,
            budget_grants=grants,
            max_restarts=max_restarts,
            budget_overrides=budget_overrides,
            project_id=project_id,
            task=task.strip(),
            stage=flow["start"],
            state="queued",
            base_sha=sha,
            sha=sha,
            created=time.time(),
            step=None,
            revision=0,
            rework=0,
            history=[],
            messages=[],
            previous={},
            feedback="",
            branch=None,
            provider=provider,
            model_revision=0,
            station_providers=selected,
            schedule_id=schedule_id,
            scheduled_model=scheduled_model,
            scheduled_provider=scheduled_provider,
            station_resources={},
            flow=flow,
            process_sources=process_document.get("sources", {}),
            harness=harness,
            factory_id=factory["id"],
            order_id=run_id,
            metrics_version=1,
            tool_counts={},
            pricing=usage.CATALOG,
            human_events=[],
            human_wait_seconds=0,
            project_paths=list(project["allowed_paths"]),
            spec_path=(f"plans/{run_id}" if flow.get("explicit") or plan_artifacts.declarations(flow["stations"]) is not None
                       else f"openspec/changes/factory-{run_id}"),
            approved_sha=None,
            stopped=False,
            published=False,
        )
        if flow.get("explicit") or plan_artifacts.declarations(flow["stations"]) is not None:
            run["artifact_store"] = artifact_store.select(factory["id"], project)
            artifact_store.backend(run["artifact_store"])
        if coach_session:
            session = coach.read(coach_session)
            if session.get("improve"):
                from . import engineer

                engineer.bind_trial(run, session["run_id"], proposal_id)
        if flow.get("engine"):
            from windmill_factory import recovery

            policy = recovery.snapshot(selected, factories.order_id(retry_source) if retry_source else run_id)
            if policy:
                run["recovery"] = policy
        if experiment_source:
            run["experiment_source"] = experiment_source
        if run_inputs:
            run.update(run_inputs=run_inputs, draft_requested=True)
            if workflow_route is not None:
                run["workflow_route"] = workflow_route
            if flow.get("integration_approval"):
                run["source_plans"] = integration_line.source_plans(run)
                run["source_binding"] = integration_line.binding(run)
        if retry_source:
            from windmill_factory.feature_execution import station_for

            approval = station_for(retry_source["flow"], "approve_plan")
            # Preserve the question behind each reply, including identical answers to different questions.
            inherited = [
                {
                    "role": "user",
                    "station": flow["start"],
                    "text": m["text"],
                    "questions": m.get("questions", []),
                    "inherited_from": retry_source["id"],
                }
                for m in retry_source["messages"]
                if m.get("role") == "user"
                or (
                    m.get("station") == approval
                    and m.get("digest")
                    and m.get("text", "").startswith("Plan returned for revision:")
                )
            ]
            feedback = retry_source.get("feedback")
            if feedback and not any(m["text"].endswith(feedback) for m in inherited):
                inherited.append(
                    {
                        "role": "user",
                        "station": flow["start"],
                        "text": feedback,
                        "inherited_from": retry_source["id"],
                    }
                )
            run.update(
                parent_run_id=retry_source["id"],
                order_id=factories.order_id(retry_source),
                feedback=feedback or (inherited[-1]["text"] if inherited else ""),
                messages=inherited,
            )
            if not run_inputs:
                # A timed-out draft may resume its phase, never its implementation approval.
                if (
                    retry_source.get("draft_requested")
                    and (retry_source.get("failure") or {}).get("code") == "timeout"
                    and retry_source["stage"] == station_for(retry_source["flow"], "draft_plan")
                    and not retry_source.get("approved_sha")
                    and approval_configuration(flow) == approval_configuration(retry_source["flow"])
                    and all(run[key] == retry_source.get(key) for key in ("base_sha", "project_id", "task", "project_paths"))
                ):
                    run["draft_requested"] = True
                # A new attempt cannot resume beyond a decision tied to an earlier visit.
                if not station_for(flow, "decision"):
                    recover_verified_candidate(run, retry_source)
                    if not run.get("resume_verify"):
                        recover_approved_plan(run, retry_source)
        if flow.get("storage") != "records":
            # Stations clone the mirror. From a shallow mirror Git copies only commits that a branch
            # reaches, and a fetch by itself leaves the new source commit unreferenced.
            git(mirror(project), "update-ref", "refs/heads/sources/" + run["sha"], run["sha"])
        if files := order_files.claim(run["order_id"], attachments, (retry_source or {}).get("attachments", ())):
            run["attachments"] = files
        put("runs", run_id, run)
        from windmill_factory import execution

        if conversation:
            put("conversations", conversation, {"run": run_id})
        execution.start_flow(run)
        return public_run(run)


def workflow_of(run):
    """The project line pinned on an attempt. Older attempts always used the feature line."""
    return (run.get("flow") or {}).get("workflow_id", "feature")


def order_attempts(source):
    factory_id, order_id = factories.for_run(source), factories.order_id(source)
    return sorted(
        (
            r
            for r in all_items("runs")
            if factories.for_run(r) == factory_id and factories.order_id(r) == order_id
        ),
        key=lambda r: (r["created"], r["id"]),
    )


def allow_restart(run_id):
    """Record the owner's decision for exactly one attempt beyond the restart limit."""
    with LOCK:
        source = get("runs", run_id)
        if not source:
            raise ValueError("Order not found.")
        attempts = order_attempts(source)
        if attempts[-1]["id"] != run_id or source["state"] in ("queued", "running"):
            raise ActionError(409, "This order has changed. Open its latest attempt.")
        if source.get("restart_grant") != len(attempts):
            source["restart_grant"] = len(attempts)
            source["restart_granted"] = {"time": time.time(), "job_id": os.environ.get("WM_JOB_ID")}
            put("runs", run_id, source)
        return public_run(source)


def retry_run(run_id, *, allow_waiting=False, revised_task=None):
    """One successor per latest attempt; repeated clicks open it instead of creating duplicates."""
    with LOCK:
        source = get("runs", run_id)
        if not source:
            raise ValueError("Order not found.")
        if source.get("engineer_source"):
            raise ValueError("Repeat a Factory Engineer trial from its reviewed proposal.")
        if source["flow"].get("storage") == "records":
            raise ValueError("Start a new attempt from the original order.")
        factory_id = factories.for_run(source)
        attempts = order_attempts(source)
        latest = attempts[-1]
        if latest["id"] != source["id"]:
            if revised_task:
                raise ValueError("A newer attempt already exists.")
            return public_run(latest)
        allowed_states = {"stopped", "completed"}
        if allow_waiting:
            allowed_states |= {"needs_input", "awaiting_approval"}
        if source["state"] not in allowed_states or any(
            r["state"] in ("queued", "running") for r in attempts
        ):
            raise ValueError("This order is still active. End the current attempt first.")
        from windmill_factory import budgets, spending

        restarts = len(attempts) - 1
        if restarts >= source.get("max_restarts", budgets.MAX_RESTARTS) and source.get("restart_grant") != len(attempts):
            raise ActionError(
                428,
                f"This order was already restarted {restarts} times. Only the owner can allow another attempt "
                "in the Factory Hub. Agents and scripts must stop here and ask the owner.",
            )
        spending.adopt(attempts)
        return start_run(source["project_id"], revised_task or source["task"], factory_id, retry_source=source)


def public_run(run):
    from windmill_factory import model_registry, release_routing

    return {k: v for k, v in run.items() if k not in ("provider", "flow", "station_providers", "pricing",
                                                        "tool_answer", "tool_grants", "tool_submitted")
            and (k != "tool_request" or run["state"] == "needs_input")} | {
        "factory_id": factories.for_run(run),
        "order_id": factories.order_id(run),
        "human_request": human_request(run),
        "retry_publication": release_routing.retryable(run),
        "configuration": {
            "flow": run["flow"],
            "station_resources": run.get("station_resources", {}),
            "provider": {k: run["provider"].get(k, "") for k in ("name", "model", "protocol")},
            "station_models": {
                stage: model_registry.public_model(provider)
                for stage, provider in run.get("station_providers", {}).items()
            },
        },
    }


def question_context(project_id, sha, spec_path, question):
    try:
        proposal = git(mirror(get("projects", project_id)), "show", sha + ":" + spec_path + "/proposal.md")
    except RuntimeError:
        return ""
    for section in re.split(r"(?m)^##? ", proposal):
        if question and question in section:
            return section[:2400].replace("**", "").strip()
    return ""


def human_request(run):
    if run["state"] == "awaiting_approval":
        summary = run.get("brief") or "Review the plan and decide whether implementation may start."
        snapshot = run.get("plan_snapshot") or {}
        if snapshot.get("destination") and snapshot.get("files"):
            summary += " Approval archives these files in " + snapshot["destination"]["repository"] + "."
        return {
            "station": run["stage"],
            "kind": run.get("gate_kind") if run.get("gate_kind") == "decision" else "approval",
            **({
                "step_id": run["gate_job_id"],
                "digest": run["gate_digest"],
                "outcomes": run["flow"]["stations"][run["stage"]]["outcomes"],
            } if run.get("gate_kind") == "decision" else {}),
            "questions": [],
            "summary": (
                run["flow"]["stations"][run["stage"]]["label"] if run.get("gate_kind") == "decision"
                else summary
            ),
        }
    if run["state"] != "needs_input":
        return None
    if run.get("tool_request"):
        return dict(station=run["stage"], kind="tool", step_id=run["step"], questions=[],
                    summary="Review tool request")
    # Feedback notifications keep only a summary; the actual question belongs to its source visit.
    source = next(
        (s for s in reversed(run_steps(run["id"])) if (s.get("result") or {}).get("status") == "questions"),
        None,
    )
    if not source:
        return None
    result = source["result"]
    questions = []
    for q in result.get("questions", []):
        if isinstance(q, str) and q.strip():
            questions.append({"question": q, "context": "", "options": []})
        elif isinstance(q, dict) and isinstance(q.get("question"), str):
            questions.append(
                {
                    "question": q["question"],
                    "context": q.get("context", "") if isinstance(q.get("context", ""), str) else "",
                    "options": [o for o in q["options"] if isinstance(o, str) and o.strip()][:5]
                    if isinstance(q.get("options"), list)
                    else [],
                }
            )
    return {
        "station": source["stage"],
        "step_id": source["id"],
        "kind": "questions",
        "questions": questions,
        "draft_offer": result.get("draft_offer", False),
        "summary": result.get("summary", ""),
        "findings": result.get("findings", []),
        "plan_context": question_context(
            run["project_id"],
            source.get("output_sha", run["sha"]),
            run["spec_path"],
            questions[0]["question"],
        )
        if "artifact_store" not in run and run.get("project_id") and questions and not questions[0]["context"]
        else "",
    }


def run_steps(run_id):
    return sorted([s for s in store.steps_for_run(run_id) if s["run_id"] == run_id], key=lambda s: s["created"])


def public_step(step):
    return {k: v for k, v in step.items() if k not in ("job_token", "pending")}


def plan_digest(run, *, repo=None):
    if "artifact_store" in run:
        return plan_artifacts.digest(run)
    if repo is None:
        repo = mirror(get("projects", run["project_id"]))
    tree = git(repo, "ls-tree", "-r", run["sha"], "--", run["spec_path"])
    if not tree:
        raise ValueError("The specification draft is missing.")
    if run.get("run_inputs"):
        tree += "\n" + json.dumps([run["base_sha"], run["run_inputs"]], sort_keys=True)
    if run.get("workflow_route"):
        tree += "\n" + json.dumps(run["workflow_route"], sort_keys=True)
    return hashlib.sha256(tree.encode()).hexdigest()


def safe_read(path, root):
    if not path.resolve().is_relative_to(root.resolve()) or path.is_symlink():
        raise ValueError("Invalid artifact path.")
    return path.read_text()


def publish(run_id):
    from windmill_factory.publication import publish

    return publish(run_id)


def decide(run_id, **kwargs):
    from windmill_factory.execution import decide as apply_decision

    return apply_decision(run_id, **kwargs)

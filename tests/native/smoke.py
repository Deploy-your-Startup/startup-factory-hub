"""Integration proof against a real Windmill workspace, using only a local model fixture."""

import httpx
import importlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
Model = importlib.import_module("model_boundary").Model
os.environ.update(
    WM_WORKSPACE="factory-native-test",
    WM_TOKEN=(ROOT / ".local/native-test/native-admin-token").read_text(),
    FACTORY_DATA=str((ROOT / ".local/native-test").resolve()),
)
store = importlib.import_module("windmill_factory.store")


def call(name, allow_error=False, **payload):
    job = store.request("POST", store.api("/jobs/run/p/f/factory/" + name), {"payload": json.dumps(payload)})
    for _ in range(120):
        value = store.request("GET", store.api("/jobs_u/get/" + job))
        if "success" in value:
            assert value["success"], value.get("result")
            result = value.get("result")
            # Long-lived test workspaces can exceed the inline job response limit.
            if result == "WINDMILL_TOO_BIG":
                result = store.request("GET", store.api("/jobs_u/completed/get_result/" + job))
            assert allow_error or not isinstance(result, dict) or "error" not in result, result
            return result.get("data", result) if isinstance(result, dict) else result
        time.sleep(0.25)
    raise AssertionError("Job timed out: " + job)


def approved_edit(name, *, value, allow_error=False, **payload):
    """Simulate review of a process diff in a synthetic Git repository."""
    preview = call(name, value={**value, "preview": True}, allow_error=allow_error, **payload)
    if value.get("preview") or "error" in preview:
        return preview
    change = preview["process_change"]
    return call(name, value={**value, "process_digest": change["digest"]}, allow_error=allow_error, **payload)


def until(run_id, states, timeout=120):
    end = time.time() + timeout
    previous = None
    while time.time() < end:
        store.invalidate()
        run = store.get("runs", run_id)
        changed = (run["state"], run["stage"])
        if changed != previous:
            print(run_id, *changed, flush=True)
            previous = changed
        if run["state"] in states:
            return run
        job = store.request("GET", store.api("/jobs_u/get/" + run["windmill_job_id"]))
        if "success" in job:
            # The flow may finish between reading the run and reading its job.
            # Recheck the committed state before reporting an early exit.
            store.invalidate()
            final = store.get("runs", run_id)
            if final["state"] in states:
                return final
            print(
                json.dumps({k: job.get(k) for k in ("success", "result", "flow_status")})[:5000], flush=True
            )
            raise AssertionError("Flow ended early")
        time.sleep(0.5)
    raise AssertionError("Flow timed out")


def connected_factory(name="Native smoke", *, feature_options="", station_options=""):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    repo = Path(tempfile.mkdtemp(prefix="native-repo-", dir=ROOT / ".local/native-test"))

    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(repo), *args], stderr=subprocess.DEVNULL, text=True
        ).strip()

    git("init", "-b", "main")
    git("config", "user.email", "test@example.invalid")
    git("config", "user.name", "Native test")
    (repo / "app.py").write_text('def greeting():\n    return "Before"\n')
    (repo / "test_app.py").write_text('from app import greeting\nassert greeting() == "Hello"\n')
    (repo / ".gitignore").write_text("__pycache__/\n")
    (repo / "factory-interface.yaml").write_text(
        "version: 1\nactions:\n  checks.greeting: {argv: [python3, test_app.py]}\n"
    )
    (repo / "factory.yaml").write_text(
        "version: 1\nextends: hub\nworkflows:\n  feature:\n    acceptance: local\n"
        f"{feature_options}"
        "    stations:\n      specify: {draft_action: ''}\n      verify: {checks: [checks.greeting], step_seconds: 120}\n"
        f"{station_options}"
    )
    from project_workflow import materialize

    materialize(repo / "factory.yaml")
    git("add", ".")
    git("commit", "-m", "Fixture")
    call(
        "connect_provider",
        value={
            "name": "Native fixture",
            "protocol": "openai",
            "base_url": f"http://127.0.0.1:{server.server_port}/v1",
            "model": "fixture",
            "api_key": "test-secret-never-return",
        },
    )
    factory = call("create_factory", value={"name": name})
    project = call(
        "project",
        value={
            "factory_id": factory["id"],
            "name": name,
            "source": str(repo),
            "allowed_paths": ["app.py", "test_app.py"],
        },
    )
    return server, factory, project, repo, git


def order_budget(factory_id):
    """The real flow pauses a retry for usage of the attempt before it."""
    order = {"factory_id": factory_id, "task": "ordinary greeting"}
    first = call("new_run", value={**order, "budgets": {"whole-order": {"max_tokens": 150}}})
    first = until(first["id"], {"budget_paused", "stopped"})
    assert first["state"] == "budget_paused", first.get("error")
    call("decision", run_id=first["id"], value={"action": "stop", "question_id": first["gate_job_id"]})
    second = until(call("retry_run", run_id=first["id"])["id"], {"budget_paused", "stopped", "awaiting_approval"})
    assert second["state"] == "budget_paused", second.get("error")
    usage = call("run", run_id=second["id"])["usage"]
    assert usage["calls"] == []
    limit = next(row for row in usage["limits"] if row["scope"] == "whole-order")
    assert limit["reached"] and limit["spent"] >= 150
    grant = {"whole-order": {"max_tokens": 1_000_000}}
    call("decision", run_id=second["id"],
         value={"action": "extend_budget", "question_id": second["gate_job_id"], "budgets": grant})
    second = until(second["id"], {"awaiting_approval", "stopped"})
    assert second["state"] == "awaiting_approval", second.get("error")
    call("decision", run_id=second["id"], value={"action": "stop"})
    third = call("retry_run", run_id=second["id"])
    assert third["budgets"]["whole-order"] == grant["whole-order"]
    call("decision", run_id=third["id"], value={"action": "stop"})
    for _ in range(2):
        assert call("retry_run", run_id=third["id"], allow_error=True)["error"]["status"] == 428
    call("allow_restart", run_id=third["id"], value={"owner_confirmed": True})
    fourth = call("retry_run", run_id=third["id"])
    assert fourth["id"] != third["id"]
    call("decision", run_id=fourth["id"], value={"action": "stop"})
    print("PASS order budget and restart limit carry over attempts", flush=True)


def main():
    server, factory, project, repo, git = connected_factory()
    # GIVEN a registered project WHEN editing one station THEN invalid action IDs are refused,
    # and accepted edits are applied without changing adjacent stations.
    config = call("read_factory_config", factory_id=factory["id"], stage="verify")
    assert config["harness"]["selected"] == ["checks.greeting"]
    update = {"stage": "verify", "revision": config["revision"], "content": config["station_content"]}
    error = approved_edit(
        "edit_factory_config",
        allow_error=True,
        factory_id=factory["id"],
        value={**update, "content": update["content"].replace("checks.greeting", "checks.unknown")},
    )
    assert error["error"]["status"] == 400
    approved_edit(
        "edit_factory_config",
        factory_id=factory["id"],
        value={**update, "content": update["content"].replace("step_seconds: 120", "step_seconds: 140")},
    )
    # GIVEN a station default, WHEN the run starts THEN its provider and effort are recorded.
    config = call("read_factory_config", factory_id=factory["id"])
    approved_edit(
        "station_model",
        factory_id=factory["id"],
        stage="specify",
        value={"revision": config["revision"], "effort": "low"},
    )

    # GIVEN a persisted station cost limit WHEN starting a run THEN later edits cannot change it.
    def cost_limit(value):
        current = call("read_factory_config", factory_id=factory["id"])
        approved_edit(
            "edit_factory_config",
            factory_id=factory["id"],
            value={"revision": current["revision"], "stage": "implement", "budget": value},
        )

    cost_limit({"max_cost": 0.01})
    # GIVEN both ceilings WHEN a paid response reaches them THEN suspend without replay.
    order = {"project_id": project["id"], "task": "Add a greeting"}
    invalid = call("new_run", value={**order, "budgets": {"run": {"max_tokens": -1}}}, allow_error=True)
    assert invalid["error"]["status"] == 400
    run = call(
        "new_run", value={**order, "budgets": {"run": {"max_tokens": 100}, "specify": {"max_tokens": 90}}}
    )
    cost_limit({})
    paused = until(run["id"], {"budget_paused", "stopped"})
    assert paused["state"] == "budget_paused", paused.get("error")
    # The scoped UI may submit a decision, never mint a resume capability.
    ui_token = (ROOT / ".local/native-test/native-ui-token").read_text().strip()
    url = store.connection()[0] + "/api" + store.api("/jobs/job_signature/" + paused["gate_job_id"] + "/1")
    denied = httpx.get(url, headers={"Authorization": "Bearer " + ui_token}, trust_env=False)
    assert denied.status_code in (401, 403)
    measured = call("run", run_id=run["id"])["usage"]
    assert measured["summary"]["total"] == 100 and len(measured["limits"]) == 5
    order_usage = next(r for r in measured["limits"] if r["scope"] == "whole-order")
    assert order_usage["spent"] == 100 and not order_usage["reached"]
    decision = dict(
        action="extend_budget",
        question_id=paused["gate_job_id"],
        budgets={"run": {"max_tokens": 100000}, "specify": {"max_tokens": 10000}},
    )
    for bad in ({"question_id": "stale"}, {"budgets": {"specify": {"max_tokens": 300}}}):
        error = call("decision", run_id=run["id"], value={**decision, **bad}, allow_error=True)
        assert error["error"]["status"] in (400, 409)
    call("decision", run_id=run["id"], value=decision)
    (ROOT / ".local/native-test/last-test-run").write_text(run["id"])
    run = until(run["id"], {"awaiting_approval", "stopped"})
    assert run["state"] == "awaiting_approval", run.get("error")
    detail = call("run", run_id=run["id"])
    # GIVEN cached input WHEN approval pauses the flow THEN count each call once across stations.
    usage = detail["usage"]
    assert usage["summary"]["total"] == 100 * len(usage["calls"])
    assert usage["calls"][0]["id"] == measured["calls"][0]["id"]
    assert len(run["budget_history"]) == 1
    assert usage["stations"]["specify"]["total"] >= 100
    assert usage["stations"]["plan_review"]["total"] >= 100
    assert usage["summary"]["api_usd"] is None
    assert "test-secret-never-return" not in str(usage)
    assert detail["steps"][0]["model_settings"]["effort"] == "low"
    provider = detail["run"]["configuration"]["station_models"]["implement"]
    assert provider["effort"] == "medium"
    change = {
        "run_id": run["id"],
        "revision": 0,
        "provider_id": provider["id"],
        "model": "fixture-next",
        "effort": "high",
    }

    def change_model(stage, **updates):
        return call(
            "station_model", factory_id=factory["id"], stage=stage, value=change | updates, allow_error=True
        )

    # WHEN editing an order, THEN reject scripts, invalid effort, stale writes and finished runs.
    assert change_model("verify")["error"]["status"] == 400
    assert change_model("implement", effort="invalid")["error"]["status"] == 400
    assert change_model("implement")["revision"] == 1
    assert change_model("implement")["error"]["status"] == 409
    assert change_model("specify", revision=1)["revision"] == 2
    assert call("run", run_id=run["id"])["steps"][0]["model_settings"]["effort"] == "low"
    assert (
        call("read_factory_config", factory_id=factory["id"])["effective"]["stations"]["specify"]["effort"]
        == "low"
    )
    call("decision", run_id=run["id"], value={"action": "approve", "digest": run["approval_digest"]})
    # WHEN a different station reaches its own EUR limit THEN require a fresh grant.
    paused = until(run["id"], {"budget_paused", "stopped", "completed"})
    assert paused["state"] == "budget_paused" and paused["stage"] == "implement"
    assert paused["approved_sha"]
    measured = call("run", run_id=run["id"])["usage"]
    assert [r["scope"] for r in measured["limits"] if r["reached"]] == ["implement"]
    error = call("decision", run_id=run["id"], value=decision, allow_error=True)
    assert error["error"]["status"] == 409
    call(
        "decision",
        run_id=run["id"],
        value=dict(
            action="extend_budget", question_id=paused["gate_job_id"], budgets={"implement": {"max_cost": 5}}
        ),
    )
    run = until(run["id"], {"completed", "stopped"})
    assert run["state"] == "completed", run
    assert change_model("implement", revision=2)["error"]["status"] == 409
    visits = call("run", run_id=run["id"])["steps"]
    assert next(s for s in visits if s["stage"] == "implement")["model_settings"]["effort"] == "high"
    assert "test-secret-never-return" not in json.dumps(visits)
    assert run["flow"]["acceptance"] == "local"
    assert run["harness"]["selected"] == ["checks.greeting"]
    assert run["flow"]["stations"]["verify"]["step_seconds"] == 140
    call("publish", run_id=run["id"])
    assert git("show", run["branch"] + ":app.py").endswith('return "Hello"')
    assert git("rev-parse", run["branch"]) == run["delivery"]["sha"]
    assert git("rev-parse", run["branch"] + "^") == run["base_sha"]
    assert git("diff", "--name-only", run["base_sha"], run["branch"]) == "app.py"
    assert git("show", "main:app.py").endswith('return "Before"')
    print("PASS native approval → implementation → verify → result → publish", flush=True)
    order_budget(factory["id"])
    # GIVEN an unchanged, verified candidate WHEN retrying after a failed review
    # THEN native Windmill reruns verification and independent review without rewriting code.
    pending = call("new_run", value={"factory_id": factory["id"], "task": "interrupted review"})
    pending = until(pending["id"], {"awaiting_approval"})
    call("decision", run_id=pending["id"], value={"action": "approve", "digest": pending["approval_digest"]})
    pending = until(pending["id"], {"stopped"})
    retry = call("retry_run", run_id=pending["id"])
    retry = until(retry["id"], {"completed", "stopped", "awaiting_approval"})
    assert retry["state"] == "completed" and retry["resume_sha"] == pending["sha"]
    assert [s["stage"] for s in call("run", run_id=retry["id"])["steps"]] == [
        "verify",
        "review",
        "result",
    ]
    print("PASS contract retry verifies unchanged code and reviews local evidence", flush=True)
    server.interrupt_build = True
    broken = call("new_run", value={"factory_id": factory["id"], "task": "interrupted implementation"})
    broken = until(broken["id"], {"awaiting_approval"})
    digest = broken["approval_digest"]
    call("decision", run_id=broken["id"], value={"action": "approve", "digest": digest})
    broken = until(broken["id"], {"stopped"})
    recovered = call("retry_run", run_id=broken["id"])
    recovered = until(recovered["id"], {"completed", "stopped", "awaiting_approval"})
    assert recovered["state"] == "completed" and recovered["approval_digest"] == digest
    steps = call("run", run_id=recovered["id"])["steps"]
    assert steps[0]["stage"] == "implement"
    print(
        "PASS interrupted implementation retries the exact approved plan through verify and review",
        flush=True,
    )
    # GIVEN a single implementation turn, the write succeeds and the worker
    # itself exhausts the limit. A model cannot supply trusted error metadata.
    import yaml

    store.invalidate()
    settings = call("read_factory_config", factory_id=factory["id"])
    adjusted = yaml.safe_load(settings["content"])
    adjusted["stations"]["implement"]["agent_turns"] = 1
    approved_edit(
        "edit_factory_config",
        factory_id=factory["id"],
        value={"content": yaml.safe_dump(adjusted), "revision": settings["revision"]},
    )
    partial = call("new_run", value={"factory_id": factory["id"], "task": "partial build"})
    partial = until(partial["id"], {"awaiting_approval"})
    call("decision", run_id=partial["id"], value={"action": "approve", "digest": partial["approval_digest"]})
    partial = until(partial["id"], {"stopped"})
    built = next(s for s in call("run", run_id=partial["id"])["steps"] if s["stage"] == "implement")
    assert built["result"]["error_kind"] == "turn_limit"
    store.invalidate()
    settings = call("read_factory_config", factory_id=factory["id"])
    adjusted = yaml.safe_load(settings["content"])
    del adjusted["stations"]["implement"]["agent_turns"]
    adjusted["limits"].update(agent_turns=100, step_seconds=3600)
    approved_edit(
        "edit_factory_config",
        factory_id=factory["id"],
        value={"content": yaml.safe_dump(adjusted), "revision": settings["revision"]},
    )
    resumed = call("retry_run", run_id=partial["id"])
    resumed = until(resumed["id"], {"completed", "stopped", "awaiting_approval"})
    # A Git-owned process edit changes the base. Never carry the partial patch or
    # the previous approval over to that new revision.
    assert resumed["state"] == "awaiting_approval" and resumed["base_sha"] != partial["base_sha"]
    assert not resumed.get("resume_sha") and not resumed["approved_sha"]
    assert resumed["flow"]["limits"]["agent_turns"] == 100
    call("decision", run_id=resumed["id"], value={"action": "approve", "digest": resumed["approval_digest"]})
    assert until(resumed["id"], {"completed", "stopped"})["state"] == "completed"
    print("PASS retry after a Git process change requires a fresh approval", flush=True)
    # Invalid/stale decisions must leave the native gate suspended.
    run = call("new_run", value={"factory_id": factory["id"], "task": "structured question rework"})
    run = until(run["id"], {"needs_input", "stopped"})
    assert run["state"] == "needs_input"
    call("decision", run_id=run["id"], value={"action": "reply", "feedback": "Hello"})
    run = until(run["id"], {"awaiting_approval", "stopped"})
    assert run["state"] == "awaiting_approval"
    rejected = call(
        "decision", allow_error=True, run_id=run["id"], value={"action": "approve", "digest": "stale"}
    )
    assert rejected["error"]["status"] == 409
    call(
        "decision",
        run_id=run["id"],
        value={
            "action": "revise",
            "digest": run["approval_digest"],
            "feedback": "Please review the plan again.",
        },
    )
    # Wait until a NEW gate is reached, rather than accepting the still-visible old projection.
    prior_gate = run["gate_job_id"]
    for _ in range(120):
        time.sleep(0.5)
        store.invalidate()
        run = store.get("runs", run["id"])
        if run["state"] == "awaiting_approval" and run["gate_job_id"] != prior_gate:
            break
    else:
        raise AssertionError("Revised plan did not reach new gate")
    call("decision", run_id=run["id"], value={"action": "approve", "digest": run["approval_digest"]})
    run = until(run["id"], {"completed", "stopped"})
    assert run["state"] == "completed"
    assert run["rework"] == 1
    steps = call("run", run_id=run["id"])["steps"]
    assert [s["result"]["status"] for s in steps if s["stage"] == "verify"] == ["failed", "pass"]
    print("PASS question → answer → stale approval rejected → revision → rework", flush=True)
    # Enforce zero rework budget with a failing project check.

    store.invalidate()
    current = call("read_factory_config", factory_id=factory["id"])
    cfg = yaml.safe_load(current["content"])
    cfg["limits"]["rework"] = 0
    approved_edit(
        "edit_factory_config",
        factory_id=factory["id"],
        value={"content": yaml.safe_dump(cfg), "revision": current["revision"]},
    )
    run = call("new_run", value={"factory_id": factory["id"], "task": "limit rework"})
    run = until(run["id"], {"awaiting_approval", "stopped"})
    call("decision", run_id=run["id"], value={"action": "approve", "digest": run["approval_digest"]})
    run = until(run["id"], {"completed", "stopped"})
    assert run["state"] == "stopped" and run["rework"] == 0
    assert run["stage"] == "verify" and run["error"] == run["flow"]["retry_labels"]["rework"]
    print("PASS zero rework budget stops after failed check", flush=True)
    # Stop while a project command is running; no late commit may be accepted.
    run = call("new_run", value={"factory_id": factory["id"], "task": "slow greeting"})
    run = until(run["id"], {"awaiting_approval", "stopped"})
    call("decision", run_id=run["id"], value={"action": "approve", "digest": run["approval_digest"]})
    for _ in range(100):
        time.sleep(0.2)
        store.invalidate()
        run = store.get("runs", run["id"])
        if run["stage"] == "implement":
            break
    assert run["stage"] == "implement"
    before = run["sha"]
    call("decision", run_id=run["id"], value={"action": "stop"})
    time.sleep(2)
    store.invalidate()
    run = store.get("runs", run["id"])
    assert run["state"] == "stopped" and run["sha"] == before and run["stage"] == "implement"
    print("PASS cancellation during implementation", flush=True)
    run = call("new_run", value={"factory_id": factory["id"], "task": "protected greeting"})
    run = until(run["id"], {"awaiting_approval", "stopped"})
    call("decision", run_id=run["id"], value={"action": "approve", "digest": run["approval_digest"]})
    run = until(run["id"], {"completed", "stopped"})
    assert run["state"] == "stopped" and not run["branch"]
    assert run["stage"] == "implement" and run["failure"]["code"] == "paths", run.get("error")
    assert "write area" in run["error"]
    print("PASS forbidden path fails native job and stops flow", flush=True)
    # GIVEN the same startup without delivery WHEN it completes THEN no result job or branch exists.
    config_path = repo / "factory.yaml"
    from windmill_factory import factory_config, process_files

    config = factory_config.parse(config_path.read_text())
    feature = config["workflows"]["feature"]
    feature["publish"]["mode"] = "none"
    del feature["stations"]["result"]
    feature["stations"]["review"]["on"]["pass"] = "complete"
    config_path.write_text(process_files.dump(config))
    git("commit", "-am", "End with feedback")
    run = call("new_run", value={"factory_id": factory["id"], "task": "Greeting without delivery"})
    run = until(run["id"], {"awaiting_approval", "stopped"})
    call("decision", run_id=run["id"], value={"action": "approve", "digest": run["approval_digest"]})
    run = until(run["id"], {"completed", "stopped"})
    assert run["state"] == "completed" and not run["branch"] and not run["published"]
    assert "result" not in [s["stage"] for s in call("run", run_id=run["id"])["steps"]]
    print("PASS native completion without delivery", flush=True)
    server.shutdown()


if __name__ == "__main__":
    main()

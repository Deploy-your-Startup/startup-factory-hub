"""One real Windmill order with split builders, an independent second review and one repair."""

import subprocess
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import yaml

from smoke import approved_edit, ROOT, Model, call, until

from model_boundary import GREETING_CHECK, GREETING_FIX, GREETING_SCENARIOS

SPLIT = {"plan_review": False, "split_build": True, "review": True, "second_review": True}
STANDARD = {"plan_review": True, "split_build": False, "review": True, "second_review": False}


def project(repo):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()

    git("init", "-b", "main")
    git("config", "user.email", "test@example.invalid")
    git("config", "user.name", "Factory line test")
    (repo / "repair.md").write_text("Preserve the greeting.")
    (repo / "factory.yaml").write_text(
        "version: 1\nextends: hub\nworkflows:\n  feature:\n    stations:\n"
        "      feedback: {}\n      stop: {}\n      rework: {inputs: [repair.rules]}\n"
    )
    (repo / "factory-interface.yaml").write_text(
        "version: 1\nresources: {repair.rules: {path: repair.md}}\nactions:\n  checks.test: {argv: [python3, check.py], report: junit.xml}\n"
    )
    (repo / ".gitignore").write_text("junit.xml\n")
    (repo / "check.py").write_text(GREETING_CHECK)
    from project_workflow import materialize

    materialize(repo / "factory.yaml")
    git("add", ".")
    git("commit", "-m", "Check the page against its backend")
    factory = call("create_factory", value={"name": "Split build"})
    return call(
        "project",
        value={
            "factory_id": factory["id"],
            "name": "Greeting page",
            "source": str(repo),
            "allowed_paths": ["greeting.txt", "index.html"],
        },
    )


def line_content(options, rework):
    from windmill_factory import blueprint, contracts, core, process_files

    feature = {"line": options, "limits": {"rework": rework},
               "stations": {"rework": {"inputs": ["repair.rules"]}}}
    raw = yaml.safe_dump({"version": 1, "extends": "hub", "workflows": {"feature": feature}})
    graph = contracts.overlay(raw, core.FLOW)
    explicit = process_files.dump(blueprint.write(graph, {}))
    return process_files.dump(contracts.overlay(explicit, {}))


def configure(factory_id, other_id, endpoint):
    # GIVEN two halls WHEN previewing and then saving a line THEN only the selected hall changes.
    initial = call("read_factory_config", factory_id=factory_id)
    other = call("read_factory_config", factory_id=other_id)
    value = {"revision": initial["revision"], "content": line_content(SPLIT, 1), "preview": False}

    def edit(**changes):
        return approved_edit("edit_factory_config", factory_id=factory_id, value=value | changes, allow_error=True)

    for invalid in (SPLIT | {"review": False, "second_review": False}, SPLIT | {"approval": False}):
        assert edit(content=None, line=invalid)["error"]["status"] == 400
    preview = edit(preview=True)
    assert preview["line"] == SPLIT
    assert preview["effective"]["stations"]["implement"]["next"]["pass"] == "frontend"
    assert preview["effective"]["stations"]["review"]["next"]["pass"] == "second_review"
    assert call("read_factory_config", factory_id=factory_id) == initial
    saved = edit()
    assert "error" not in saved, saved.get("error")
    persisted = call("read_factory_config", factory_id=factory_id)
    assert persisted["revision"] == saved["revision"] != initial["revision"]
    assert persisted["effective"] == preview["effective"]
    assert edit(content=line_content(STANDARD, 0))["error"]["status"] == 409
    assert call("read_factory_config", factory_id=other_id) == other

    # Both providers point to this test's server. No prior workspace provider can handle a model job.
    default = call(
        "connect_provider",
        value={"name": "Line", "base_url": endpoint, "model": "fixture", "api_key": "line-fixture"},
    )
    alternate = call(
        "register_provider",
        value={
            "name": "Line alternate",
            "base_url": endpoint,
            "model": "fixture-alternative",
            "api_key": "line-alternate",
        },
    )
    # A local text skill selected for one builder must never reach another station.
    from windmill_factory import local_skills

    skill = Path(tempfile.mkdtemp(dir=ROOT / ".local/native-test")) / "ui-guide"
    skill.mkdir()
    (skill / "SKILL.md").write_text("PRIVATE_UI_GUIDE")
    local_skills.sync(ROOT / ".local/native-test", [skill.parent])
    view = call("read_factory_config", factory_id=factory_id, stage="frontend")
    key = view["local_skills"][0]["id"]
    saved = approved_edit("edit_factory_config", factory_id=factory_id,
                 value={"revision": saved["revision"], "stage": "frontend", "selection": {"skills": [key]}})
    assert "PRIVATE_UI_GUIDE" not in str(call("read_factory_config", factory_id=factory_id))
    config = yaml.safe_load(saved["content"])
    config["stations"]["specify"]["draft_action"] = "Draft ticket"
    for name, station in config["stations"].items():
        if station["kind"] == "agent":
            provider = alternate if name in {"frontend", "second_review"} else default
            station.update(model=provider["model"], instructions="PROOF_" + name)
            if provider is alternate:
                station["provider_id"] = alternate["id"]
    return approved_edit(
        "edit_factory_config",
        factory_id=factory_id,
        value={"revision": saved["revision"], "content": yaml.safe_dump(config, sort_keys=False)},
    )


def exercise(factory_id, revision):
    # GIVEN an order waiting for a human WHEN the owner changes the line THEN the order stays pinned.
    run_id = call("new_run", value={"factory_id": factory_id, "task": "split greeting proof"})["id"]
    # A configured draft action authorizes a specification only, never implementation.
    offer = until(run_id, {"needs_input", "stopped"})
    assert offer["previous"]["draft_offer"] and not offer.get("approved_sha")
    assert offer["previous"]["questions"][0]["options"] == ["Draft ticket"]
    call("decision", run_id=run_id, value={"action": "request_draft", "question_id": offer["step"]})
    pending = until(run_id, {"awaiting_approval", "stopped"})
    assert pending["state"] == "awaiting_approval"
    assert [s["stage"] for s in call("run", run_id=run_id)["steps"]] == ["specify", "specify", "approval"]
    changed = approved_edit(
        "edit_factory_config",
        factory_id=factory_id,
        value={"revision": revision, "content": line_content(STANDARD, 0), "preview": False},
    )
    persisted = call("read_factory_config", factory_id=factory_id)
    assert persisted["revision"] == changed["revision"]
    assert persisted["line"] == STANDARD and "frontend" not in persisted["effective"]["stations"]
    call("decision", run_id=run_id, value={"action": "approve", "digest": pending["approval_digest"]})
    # WHEN the second reviewer requests a change THEN both builders, checks and reviews run again.
    final = until(run_id, {"completed", "stopped"}, timeout=180)
    assert final["state"] == "completed" and final["branch"] and final["rework"] == 1
    assert final["flow"]["line"] == SPLIT and final["flow"]["limits"]["rework"] == 1
    steps = call("run", run_id=run_id)["steps"]
    cycle = ["implement", "frontend", "verify", "review", "second_review"]
    assert [s["stage"] for s in steps] == ["specify", "specify", "approval", *cycle, "rework", *cycle, "result"]
    assert [s["result"]["status"] for s in steps if s["stage"] == "second_review"] == ["revise", "pass"]
    verification = [s["result"] for s in steps if s["stage"] == "verify"]
    revisions = []
    for evidence, variant in zip(verification, ("Hello", "Hello!"), strict=True):
        (proof,) = evidence["checks"]
        assert proof["scenario_ids"] == [GREETING_SCENARIOS[variant]]
        assert proof["report"] == {"tests": 1, "skipped": 0}
        assert (proof["exit_code"], proof["outcome"], proof["report_status"]) == (0, "passed", "passed")
        assert proof["revision"] == evidence["delivery"]["sha"]
        assert not {"output", "command"} & proof.keys()
        revisions.append(proof["revision"])
    assert revisions[0] != revisions[1]
    assert revisions[1] == final["delivery"]["sha"] == steps[-1]["result"]["candidate_sha"]
    (repair,) = [s["result"] for s in steps if s["stage"] == "rework"]
    assert repair["source_status"] == "revise" and repair["findings"] == [GREETING_FIX]
    result_id = steps[-1]["id"]
    patch = call("artifact", run_id=run_id, path=f".factory/{run_id}/{result_id}/result.patch")
    assert "+Hello!" in patch and "+<h1>Hello!</h1>" in patch
    # The current configuration has neither optional station, but both remain in monitoring.
    report = call("factory_monitoring")
    hall = next(row for row in report["factories"] if row["id"] == factory_id)
    rows = {row["id"]: row for row in hall["processes"]}
    assert rows["frontend"]["visits"] == rows["second_review"]["visits"] == 2
    assert rows["second_review"]["revisions"] == 1
    totals = {row["id"]: row for row in report["summary"]["processes"]}
    assert totals["frontend"]["visits"] >= 2 and totals["second_review"]["revisions"] >= 1
    print(
        "PASS native line preview, isolation, pinned split build, fresh evidence and two reviews", flush=True
    )


def main():
    with (
        ThreadingHTTPServer(("127.0.0.1", 0), Model) as server,
        tempfile.TemporaryDirectory(prefix="line-", dir=ROOT / ".local/native-test") as directory,
    ):
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            connected = project(Path(directory))
            control = Path(tempfile.mkdtemp(prefix="control-", dir=ROOT / ".local/native-test"))
            other = {"id": project(control)["factory_id"]}
            factory_id = connected["factory_id"]
            saved = configure(factory_id, other["id"], f"http://127.0.0.1:{server.server_port}/v1")
            exercise(factory_id, saved["revision"])
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()

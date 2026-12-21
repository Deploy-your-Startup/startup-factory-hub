"""Provision and inspect a real, local Designer demo using the A search fixture."""

import json
import os
import subprocess
import sys
import tempfile
from http.server import ThreadingHTTPServer
from pathlib import Path

import yaml

from engine_check import ROOT, SearchModel, call, connect, make_repo

DATA = Path(os.environ.get("ENGINE_DEMO_DATA", ROOT / ".local/demo/designer-runtime")).resolve()
WORKSPACE = "engine-d"
MODEL_PORT = 18963
TITLE = "Check empty state with JUnit"
CHECK = {"id": "empty_state", "label": TITLE, "checks": ["checks.empty_state"]}


class DesignerModel(SearchModel):
    def answer(self, messages):
        if not messages[0]["content"].startswith("You are the Startup Factory configuration adviser"):
            return super().answer(messages)
        context = json.loads(messages[1]["content"])
        message = messages[-1]["content"]
        if "Skip approval" in message:
            value = yaml.safe_load(context["current_factory_yaml"])
            value["stations"]["specify"]["next"]["pass"] = "implement"
            answer = {"reply": "I suggest a shortcut.", "configuration": yaml.safe_dump(value)}
        else:
            checks = context["additional_checks"]
            if "Unknown action" in message:
                checks[-1]["checks"] = ["checks.not_registered"]
            else:
                check = next(station for station in checks if "checks.empty_state" in station["checks"])
                check["label"] = "Check named with coach"
            answer = {"reply": "I suggest these check stations.", "additional_checks": checks}
        self.respond({"role": "assistant", "content": json.dumps(answer)}, False, False)


def make_designer_repo(parent):
    repo = make_repo(parent, "designer")
    playbook = repo / "factory.yaml"
    from windmill_factory import factory_config

    value = factory_config.parse(playbook.read_text())
    stations = value["workflows"]["feature"]["stations"]
    del stations["empty_state"]
    stations["implement"]["on"]["pass"] = "verify"
    stations["review"]["on"]["questions"] = "verify"
    playbook.write_text(yaml.safe_dump(value, sort_keys=False))
    interface = repo / "factory-interface.yaml"
    value = yaml.safe_load(interface.read_text())
    value["actions"]["checks.empty_state"].update(report="empty-state.xml", selectable=True)
    interface.write_text(yaml.safe_dump(value, sort_keys=False))
    (repo / ".gitignore").write_text("empty-state.xml\n")
    (repo / "check_empty_state.py").write_text(
        "from pathlib import Path\n"
        "from search import search\n"
        "failure = '' if search('Cherry') == ([], 'No matches') else '<failure/>'\n"
        "Path('empty-state.xml').write_text("
        "'<testsuite><testcase name=\"empty-state\">' + failure + '</testcase></testsuite>')\n"
    )
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "Write a real JUnit report"], check=True)
    return repo


def configure():
    os.environ.update(WM_WORKSPACE=WORKSPACE, WM_TOKEN=(DATA / "native-admin-token").read_text(),
                      FACTORY_DATA=str(DATA))


def seed():
    folder = Path(tempfile.mkdtemp(prefix="engine-d-project-", dir=DATA))
    repo = make_designer_repo(folder)
    api_factory = connect(repo, "Designer · Contract check")
    browser_factory = connect(repo, "Search · Designer and check evidence")
    base = call("read_factory_config", factory_id=api_factory)
    assert base["harness"]["check_catalog"] == ["checks.empty_state", "checks.test"]
    assert base["effective"]["stations"]["verify"]["checks"] == ["checks.test"]

    # GIVEN available actions and an existing final check WHEN trying to
    # bypass or invent an action THEN preview and save both refuse the edit.
    for invalid in (
        [{**CHECK, "next": {"pass": "complete"}}],
        [{**CHECK, "id": "verify"}],
        [{**CHECK, "checks": ["python3 -c print(1)"]}],
        [{**CHECK, "checks": ["checks.unregistered"]}],
    ):
        for preview in (True, False):
            error = call("edit_factory_config", allow_error=True, factory_id=api_factory,
                         value={"revision": base["revision"], "additional_checks": invalid, "preview": preview})
            assert error["error"]["status"] == 400, error
    final_again = {"id": "check_search", "label": "Precheck search", "checks": ["checks.test"]}
    edit = {"revision": base["revision"], "additional_checks": [CHECK, final_again]}
    preview = call("edit_factory_config", factory_id=api_factory, value={**edit, "preview": True})
    assert call("read_factory_config", factory_id=api_factory)["revision"] == base["revision"]
    saved = call("edit_factory_config", factory_id=api_factory, value=edit)
    assert saved["effective"] == preview["effective"]
    stations = saved["effective"]["stations"]
    assert stations["empty_state"]["next"] == {"pass": "check_search", "failed": "rework"}
    assert stations["check_search"]["next"]["pass"] == "verify"
    assert stations["verify"]["checks"] == ["checks.test"]
    stale = call("edit_factory_config", allow_error=True, factory_id=api_factory, value=edit)
    assert stale["error"]["status"] == 409, stale

    inherited = connect(make_repo(folder, "inherited"), "Designer · inherited check station")
    document = call("read_factory_config", factory_id=inherited)
    for edits in ([], [{**CHECK, "checks": ["checks.test"]}]):
        error = call("edit_factory_config", allow_error=True, factory_id=inherited,
                     value={"revision": document["revision"], "additional_checks": edits})
        assert "Project contract" in error["error"]["detail"], error
    call("edit_factory_config", factory_id=inherited,
         value={"revision": document["revision"], "additional_checks": [final_again, CHECK]})
    assert call("read_factory_config", factory_id=inherited)["effective"]["stations"]["empty_state"]["label"] == TITLE

    call("connect_provider", value={
        "name": "Local test model · Designer", "protocol": "openai", "model": "fixture",
        "base_url": f"http://127.0.0.1:{MODEL_PORT}/v1", "api_key": "designer-fixture",
    })
    path = DATA / "designer.json"
    path.write_text(json.dumps({"factory": browser_factory}, indent=2) + "\n")
    print("PASS real preview, save, revision conflict, declared and inherited checks, and rejected bypasses")


def verify(run_id, factory_id):
    detail = call("run", run_id=run_id)
    run = detail["run"]
    assert run["state"] == "completed" and not run.get("published") and not run.get("pr_url")
    graph = run["configuration"]["flow"]
    check_ids = [key for key, station in graph["stations"].items() if station["label"] == TITLE]
    (check_id,) = check_ids
    visits = [visit for visit in detail["steps"] if visit["stage"] == check_id]
    assert [visit["result"]["status"] for visit in visits] == ["failed", "pass"]
    failed, passed = [visit["result"]["checks"][0] for visit in visits]
    assert (failed["outcome"], failed["exit_code"], failed["report_status"]) == ("report_failed", 0, "failed")
    assert (passed["outcome"], passed["exit_code"], passed["report_status"]) == ("passed", 0, "passed")
    assert failed["revision"] != passed["revision"]
    final = next(visit for visit in detail["steps"] if visit["stage"] == "verify")
    assert passed["revision"] == final["result"]["verification_sha"]
    routes = [(t["source"], t["outcome"], t["target"]) for t in run["transitions"]]
    assert (check_id, "failed", "rework") in routes
    assert (check_id, "pass", "verify") in routes
    configuration = call("read_factory_config", factory_id=factory_id)["effective"]
    assert configuration["stations"][check_id]["label"] == "Check named with coach"
    assert graph["stations"][check_id]["label"] == TITLE
    print("PASS real reports, bounded rework, final verification and frozen run graph")


if __name__ == "__main__":
    arguments = sys.argv[1:]
    if arguments == ["model"]:
        with ThreadingHTTPServer(("127.0.0.1", MODEL_PORT), DesignerModel) as server:
            server.calls = []
            server.serve_forever()
    elif arguments == ["seed"]:
        configure()
        seed()
    elif len(arguments) == 3 and arguments[0] == "verify":
        configure()
        verify(*arguments[1:])
    else:
        sys.exit("Usage: engine_designer.py model | seed | verify RUN_ID FACTORY_ID")

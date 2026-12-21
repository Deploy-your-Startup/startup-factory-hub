"""Drive the added check through real Git, Windmill jobs and the Hub API."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
DATA = Path(os.environ.get("ENGINE_DEMO_DATA", ROOT / ".local/demo/runtime")).resolve()

from model_boundary import Model  # noqa: E402
from windmill_factory import store  # noqa: E402

DEMO = DATA / "engine-demo"
FIXTURE = ROOT / "tests/fixtures/engine-check"


def call(name, allow_error=False, **payload):
    job_id = store.request(
        "POST", store.api("/jobs/run/p/f/factory/" + name), {"payload": json.dumps(payload)}
    )
    for _ in range(120):
        job = store.request("GET", store.api("/jobs_u/get/" + job_id))
        if "success" in job:
            assert job["success"], job.get("result")
            result = job["result"]
            if result == "WINDMILL_TOO_BIG":
                result = store.request("GET", store.api("/jobs_u/completed/get_result/" + job_id))
            assert allow_error or "error" not in result, result
            return result.get("data", result)
        time.sleep(0.25)
    raise AssertionError(f"Native job timed out: {name}")


def until(run_id, states, *, cursor=None):
    before = None
    for _ in range(360):
        store.invalidate()
        run = store.get("runs", run_id)
        now = (run["state"], run["stage"])
        if now != before:
            print(run_id, *now, flush=True)
            before = now
        if run["state"] in states and (cursor is None or run["cursor"] == cursor):
            return run
        time.sleep(0.5)
    raise AssertionError(f"Run timed out: {run_id}, {before}")


class SearchModel(Model):
    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.answer(payload["messages"])

    def answer(self, messages):
        answer = {"role": "assistant", "content": "OK"}
        if messages[0]["role"] == "system":
            context = json.loads(messages[1]["content"])
            stage = context["station"]
            self.server.calls.append(stage)
            result = {"status": "pass", "summary": stage + " checked."}
            if stage == "specify":
                result["documents"] = {
                    "proposal.md": "# Search function\n\nA clear notice is missing with zero matches.",
                    "tasks.md": "Check matches and empty state.",
                    "specs/feature/spec.md": "GIVEN null matches WHEN searching THEN show No matches.",
                }
            if stage == "implement" and messages[-1]["role"] != "tool":
                broken = "with rework" in context["task"] and not context["previous"].get("checks")
                message = '""' if broken else '"No matches"'
                entries = '("Apple", "Pear")'
                if getattr(self.server, "public_input", False):
                    entries = 'open("rules.txt", encoding="utf-8").read().splitlines()'
                command = (
                    "cat > search.py <<'PYTHON'\n"
                    "def search(query):\n"
                    f'    matches = [entry for entry in {entries} if query.lower() in entry.lower()]\n'
                    f'    return matches, "" if matches else {message}\n'
                    "PYTHON"
                )
                answer = {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "write-search",
                            "type": "function",
                            "function": {"name": "shell", "arguments": json.dumps({"command": command})},
                        }
                    ],
                }
            else:
                answer["content"] = json.dumps(result)
        self.respond(answer, False, False)


def make_repo(parent, name, problem=None):
    repo = parent / name
    shutil.copytree(FIXTURE, repo)

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()

    git("init", "-b", "main")
    git("config", "user.email", "test@example.invalid")
    git("config", "user.name", "Factory engine fixture")
    (repo / "explicit.yaml").replace(repo / "factory.yaml")
    if problem == "brief":
        file = repo / "factory.yaml"
        file.write_text(file.read_text().replace('draft_action: ""', 'draft_action: Draft ticket'))
    if problem == "missing":
        (repo / "factory-interface.yaml").write_text(
            "version: 1\nactions:\n  checks.test: {argv: [python3, -B, check_search.py]}\n"
        )
    if problem == "shortcut":
        from windmill_factory.factory_config import parse

        file = repo / "factory.yaml"
        playbook = parse(file.read_text())
        playbook["workflows"]["feature"]["stations"]["specify"]["on"] = {"pass": {"to": "implement"}}
        file.write_text(yaml.safe_dump(playbook, sort_keys=False))
    git("add", ".")
    git("commit", "-m", "Declare fixture search and project actions")
    return repo


def connect(repo, name):
    factory = call("create_factory", value={"name": name})
    call(
        "project",
        value={
            "factory_id": factory["id"],
            "name": name,
            "source": str(repo),
            "allowed_paths": ["search.py"],
        },
    )
    return factory["id"]


def read_flow(run):
    job = store.request("GET", store.api("/jobs_u/get/" + run["windmill_job_id"]))
    assert job["script_path"] == run["windmill_flow_path"]
    definition = store.request("GET", store.api("/flows/get/" + run["windmill_flow_path"]))
    value = definition["value"]["modules"][0]["value"]["modules"][1]["value"]
    assert any(branch["summary"] == "Check empty state" for branch in value["branches"])
    return definition


def complete(factory, task, expected, graph=None):
    run = call("new_run", value={"factory_id": factory, "task": task})
    run_id = run["id"]
    pending = until(run_id, {"awaiting_approval", "stopped"})
    assert pending["state"] == "awaiting_approval", pending.get("error")
    if graph is not None:
        assert pending["flow"] == graph
    definition = read_flow(pending)
    call("decision", run_id=run_id, value={"action": "approve", "digest": pending["approval_digest"]})
    final = until(run_id, {"completed", "stopped"})
    assert final["state"] == "completed", final.get("error")
    for _ in range(60):
        store.invalidate()
        final = store.get("runs", run_id)
        if final["cursor"] == "complete":
            break
        time.sleep(0.25)
    assert final["cursor"] == "complete"
    detail = call("run", run_id=run_id)
    visits = [visit for visit in detail["steps"] if visit["stage"] == "empty_state"]
    assert [visit["result"]["status"] for visit in visits] == expected
    for visit in visits:
        (check,) = visit["result"]["checks"]
        assert check["action"] == "checks.empty_state"
        assert (check["exit_code"] == 0) == (visit["result"]["status"] == "pass")
        assert visit["input_sha"] and visit["output_sha"]
    verified = next(visit for visit in reversed(detail["steps"]) if visit["stage"] == "verify")
    sha = final["delivery"]["sha"]
    assert verified["result"]["verification_sha"] == visits[-1]["result"]["verification_sha"] == sha
    if len(visits) > 1:
        assert visits[0]["result"]["verification_sha"] != sha
    assert final["rework"] == (len(expected) - 1)
    assert not final.get("published") and not final.get("pr_url")
    routes = [(t["source"], t["outcome"], t["target"]) for t in final["transitions"]]
    assert ("approval", "approve", "implement") in routes
    assert ("empty_state", "pass", "verify") in routes
    if len(expected) > 1:
        assert ("empty_state", "failed", "rework") in routes
    return run_id, definition


def records_example():
    """The same Windmill compiler runs a script and a decision without a project repository."""
    from windmill_factory import execution

    factory = call("create_factory", value={"name": "Product experiment · Example"})
    graph = {
        "engine": 1,
        "name": "Product experiment",
        "line_label": "Product experiment",
        "start": "observe",
        "limits": {"observations": 2, "rework": 0},
        "stations": {
            "observe": {
                "role": "measurement",
                "kind": "script",
                "number": 1,
                "label": "Evaluate measurement",
                "advance": "pass",
                "outcomes": ["pass", "failed"],
                "next": {"pass": "choose", "failed": "choose"},
                "checks": ["checks.measurement"],
                "display": {"icon": "flask", "work": "scan"},
            },
            "choose": {
                "role": "decision",
                "kind": "human",
                "number": 2,
                "label": "Decide on continuing",
                "advance": "approve",
                "outcomes": ["approve", "revise", "reject"],
                "next": {"approve": "complete", "revise": "observe", "reject": "stop"},
                "retry": {"revise": "observations"},
                "display": {"icon": "stamp", "work": "stamp"},
            },
        },
    }
    script = (
        "import json; d=json.load(open('input.json')); "
        "v=d['values']; n,k=map(int,(d['feedback'] or v['sample']).split()); "
        "print('not enough data' if n<v['minimum'] else ('goal reached' if k>=v['target'] else 'goal missed')); "
        "raise SystemExit(n<v['minimum'])"
    )
    run = execution.start_record_run(
        factory["id"],
        graph,
        {"checks.measurement": {"argv": [sys.executable, "-c", script]}},
        {"minimum": 10, "target": 3, "sample": "2 0"},
        "Measure search result",
        capture_output=("checks.measurement",),
    )
    run_id = run["id"]
    first = until(run_id, {"awaiting_approval", "stopped"})
    assert first["state"] == "awaiting_approval", first.get("error")
    decision = call("run", run_id=run_id)["run"]["human_request"]
    assert decision["kind"] == "decision"
    error = call(
        "decision",
        run_id=run_id,
        allow_error=True,
        value={"action": "revise", "feedback": "10 3", "digest": "stale"},
    )
    assert error["error"]["status"] == 409
    call(
        "decision",
        run_id=run_id,
        value={"action": "revise", "feedback": "10 3", "digest": decision["digest"]},
    )
    for _ in range(360):
        time.sleep(0.25)
        store.invalidate()
        next_gate = store.get("runs", run_id)
        if next_gate["state"] == "awaiting_approval" and next_gate["gate_job_id"] != first["gate_job_id"]:
            break
    else:
        raise AssertionError("The second record decision did not open")
    call("decision", run_id=run_id, value={"action": "approve", "digest": next_gate["gate_digest"]})
    final = until(run_id, {"completed", "stopped"}, cursor="complete")
    steps = call("run", run_id=run_id)["steps"]
    assert [(step["stage"], step["result"]["status"]) for step in steps] == [
        ("observe", "failed"),
        ("choose", "revise"),
        ("observe", "pass"),
        ("choose", "approve"),
    ]
    assert steps[2]["result"]["checks"][0]["output"].strip() == "goal reached"
    assert final["project_id"] is None and final["branch"] is None and not final["published"]
    return run_id


def main():
    os.environ.update(
        WM_WORKSPACE=os.environ.get("ENGINE_DEMO_WORKSPACE", "engine-a"),
        WM_TOKEN=(DATA / "native-admin-token").read_text(),
        FACTORY_DATA=str(DATA),
    )
    demo = Path(tempfile.mkdtemp(prefix="engine-check-", dir=DATA))
    model = ThreadingHTTPServer(("127.0.0.1", 0), SearchModel)
    model.calls = []
    threading.Thread(target=model.serve_forever, daemon=True).start()
    try:
        call(
            "connect_provider",
            value={
                "name": "Local test model · Search",
                "protocol": "openai",
                "model": "fixture",
                "base_url": f"http://127.0.0.1:{model.server_port}/v1",
                "api_key": "synthetic",
            },
        )
        factory = connect(make_repo(demo, "search"), "Search · additional check")
        preview = call("read_factory_config", factory_id=factory)["effective"]
        assert preview["stations"]["empty_state"]["label"] == "Check empty state"
        for problem, message in (("missing", "checks.empty_state"), ("shortcut", "Unreachable")):
            invalid = connect(make_repo(demo, problem, problem), problem)
            before = list(model.calls)
            error = call("new_run", allow_error=True, value={"factory_id": invalid, "task": problem})
            assert error["error"]["status"] == 400 and message in error["error"]["detail"], error
            assert model.calls == before
            # Keep invalid playbooks out of the subsequent browser workspace.
            call("change_factory", value={"id": invalid, "op": "archive", "name": problem})
        success, definition = complete(factory, "Search function with notice", ["pass"], preview)
        repair, _ = complete(factory, "Search function with rework", ["failed", "pass"], preview)
        assert {"empty_state", "verify", "rework"}.isdisjoint(model.calls)
        record_run = records_example()
        DEMO.mkdir(exist_ok=True)
        for path, value in {
            "routes.json": {"factory": factory, "success": success, "repair": repair, "records": record_run},
            "graph.json": preview,
            "windmill.json": definition["value"],
        }.items():
            (DEMO / path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
        print("PASS real preview, Windmill, approval, shell action, rejection and rework")
    finally:
        model.shutdown()


if __name__ == "__main__":
    main()

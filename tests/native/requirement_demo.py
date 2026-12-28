"""Generate and serve a synthetic run through real approval, checks, review and result handlers."""

import argparse
from contextlib import contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
import shlex
import socket
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
import uuid

from windmill_factory import contracts, core, entry, execution, model_registry, store

TOKEN = "fixture-only"
RUN = "demo-search"
PROJECT = "synthetic-search"
FIXTURE_DATE = "2026-01-02T03:04:05Z"
INTERFACE = """version: 1
actions:
  checks.test:
    argv: [python3, -m, pytest, -v, --junitxml=results.xml]
    report: results.xml
"""
WORKFLOW = """version: 1
extends: hub
workflows:
  feature:
    publish: {mode: local, automatic: false}
"""
SPEC = """# Search\n\n### Requirement: Show search results\n\n#### Scenario: SEARCH-MATCH — Matching entry\n- GIVEN the list contains Pear and Apple\n- WHEN I search for Pear\n- THEN only Pear appears\n\n#### Scenario: SEARCH-EMPTY — Clear notice with zero matches\n- GIVEN the list contains Pear and Apple\n- WHEN I search for Plum\n- THEN the notice “No matches” appears
"""
APP = """def search(entries, query):
    return [entry for entry in entries if query.casefold() in entry.casefold()]
"""
TEST = """from search import search


def test_scenario_search_match(record_property):
    record_property("factory.scenario", "SEARCH-MATCH")
    assert search(["Pear", "Apple"], "Pear") == ["Pear"]
"""


def line_reply(server, context, messages):
    stage = context["station"]
    answer = {"status": "pass", "summary": "Local model endpoint reports no finding."}
    if stage == "specify" and context["phase"] == "specify":
        answer["documents"] = {
            "proposal.md": "# Search\n\nShow matches and an empty state.\n",
            "tasks.md": "- [ ] Check search\n",
            "specs/feature/spec.md": server.spec,
        }
    elif stage == "implement":
        if messages[-1]["role"] != "tool":
            command = (
                f"printf %s {shlex.quote(APP)} > search.py && "
                f"printf %s {shlex.quote(server.test)} > test_search.py"
            )
            return {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": "implement-search",
                        "type": "function",
                        "function": {"name": "shell", "arguments": json.dumps({"command": command})},
                    }
                ],
            }
        assert json.loads(messages[-1]["content"])["exit_code"] == 0
    elif stage == "review":
        (check,) = context["previous"]["checks"]
        if context["previous"].get("delivery"):
            assert check["revision"] == context["candidate_sha"]
        assert check["exit_code"] == 0 and check["report_status"] == "passed"
        assert "output" not in check
        if getattr(server, "review_question", None):
            if context["discussion"]:
                assert context["discussion"][-1]["answer"] == "Inspect the supplied images."
            else:
                answer.update(server.review_question)
        if server.rework_once:
            server.rework_once = False
            answer.update(status="revise", summary="Requested another check of this revision.")
    else:
        assert stage in {"specify", "plan_review"}
    return {"role": "assistant", "content": json.dumps(answer)}


def reply(server, model, payload):
    if model == "fixture-error":
        return None
    data = json.loads(payload["messages"][1]["content"])
    if model == "fixture-coach":
        # The external model stand-in cites one real passage and one that does not exist.
        entry = next(e for e in data["conversation"]["dialogue"] if e["from"] == "agent")
        answer = {"reply": "One problem in the planning conversation.", "findings": [
            {"rule": "clear_questions", "verdict": "fail", "explanation": "The report does not name the open choice.",
             "source": entry["id"], "event": None, "quote": entry["text"]},
            {"rule": "honest_state", "verdict": "fail", "explanation": "Invented claim.",
             "source": entry["id"], "event": None, "quote": "This sentence was never recorded."},
        ], "diagnosis": {"cause": "hub", "explanation": "The Hub dropped the owner's answer.",
                         "evidence": [{"run_id": data["run_id"]}]},
            "hub_report": {"title": "Answer is dropped", "observed": "The next visit starts without the answer.",
                           "expected": "The answer arrives.", "steps": "Answer a question twice."}}
        return {"choices": [{"message": {"role": "assistant", "content": json.dumps(answer)}}]}
    if model == "fixture-line":
        return {"choices": [{"message": line_reply(server, data, payload["messages"])}]}
    if model == "fixture-invented":
        answer = {"verdict": "supported", "reason": "Invented evidence.", "evidence": [99]}
    elif model == "fixture-missing":
        answer = {"verdict": "supported", "reason": "Evidence was left out.", "evidence": []}
    else:
        assert model == "fixture-evaluator"
        if data["scenario"] == "SEARCH-MATCH":
            assert "search(" in data["tests"][0]["source"]
            answer = {"verdict": "supported", "reason": "The test checks the list of matches.", "evidence": [1]}
        else:
            assert data["scenario"] == "SEARCH-EMPTY" and not data["tests"]
            answer = {"verdict": "open", "reason": "A test for the notice is missing.", "evidence": []}
    return {"choices": [{"message": {"role": "assistant", "content": json.dumps(answer)}}]}


class Boundary(BaseHTTPRequestHandler):
    """Loopback stand-in for Windmill transport and the external model boundary."""

    def log_message(self, *_):
        pass

    def send_json(self, value, status=200):
        body = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def route(self):
        if self.headers.get("Authorization") != "Bearer " + TOKEN:
            self.send_json({}, 401)
            return None
        url = urlsplit(self.path)
        prefix = "/api/w/" + self.server.workspace
        assert url.path.startswith(prefix + "/"), url.path
        return url.path[len(prefix) :], parse_qs(url.query)

    def do_GET(self):
        if not (route := self.route()):
            return
        path, query = route
        records = self.server.records
        if path.startswith("/resources/get/"):
            value = records.get(path.removeprefix("/resources/get/"))
            self.send_json({"value": value}, 200 if value is not None else 404)
        elif path == "/resources/list":
            prefix = query["path_start"][0]
            self.send_json([{"path": key} for key in sorted(records) if key.startswith(prefix)])
        elif path.startswith("/resources/exists/"):
            self.send_json(path.removeprefix("/resources/exists/") in records)
        elif path.startswith("/jobs_u/get/"):
            result = self.server.jobs.get(path.removeprefix("/jobs_u/get/"))
            self.send_json(result or {}, 200 if result else 404)
        else:
            self.send_json({}, 404)

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/v1/chat/completions":
            result = reply(self.server, payload["model"], payload)
            self.send_json(result or {}, 200 if result else 503)
            return
        if not (route := self.route()):
            return
        path, query = route
        if path == "/demo/search":
            self.server.test, self.server.spec = payload["test"], payload["spec"]
            self.server.rework_once = payload["rework_once"]
            self.send_json(True)
        elif path == "/flows/create":
            self.server.flow_path = payload["path"]
            self.send_json(payload["path"])
        elif path.startswith("/jobs/run/f/"):
            assert path.removeprefix("/jobs/run/f/") == self.server.flow_path
            self.send_json(query["job_id"][0])
        elif path == "/resources/create":
            self.server.records[payload["path"]] = payload["value"]
            self.send_json({})
        elif path.startswith("/resources/update_value/"):
            self.server.records[path.removeprefix("/resources/update_value/")] = payload["value"]
            self.send_json({})
        elif path.startswith("/jobs/run_wait_result/p/f/factory/"):
            action = path.removeprefix("/jobs/run_wait_result/p/f/factory/")
            assert action in {"state", "run"}
            self.send_json(entry.call(action, json.loads(payload["payload"])))
        elif path.startswith("/jobs/run/p/f/factory/"):
            action = path.removeprefix("/jobs/run/p/f/factory/")
            job = str(uuid.uuid4())
            result = entry.call(action, json.loads(payload["payload"]))
            self.server.jobs[job] = {"success": True, "result": result}
            self.send_json(job)
        else:
            self.send_json({}, 404)


@contextmanager
def local_boundary(*, handler=Boundary, workspace="requirement-demo"):
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        server.records, server.jobs = {}, {}
        server.workspace = workspace
        running = threading.Thread(target=server.serve_forever)
        running.start()
        try:
            yield server, f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            running.join()


def environment(data, endpoint):
    return {
        "FACTORY_DATA": str(data),
        "BASE_INTERNAL_URL": endpoint,
        "WM_BASE_URL": endpoint,
        "WM_WORKSPACE": "requirement-demo",
        "WM_TOKEN": TOKEN,
        "PATH": os.pathsep.join((str(Path(sys.executable).parent), os.environ.get("PATH", ""))),
        "GIT_AUTHOR_DATE": FIXTURE_DATE,
        "GIT_COMMITTER_DATE": FIXTURE_DATE,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
    }


def native(operation, job, **payload):
    """Use the same job entry points as the generated Windmill flow."""
    previous = os.environ.get("WM_JOB_ID")
    os.environ["WM_JOB_ID"] = job
    try:
        return entry.call(operation, {"run_id": RUN, **payload})
    finally:
        if previous is None:
            del os.environ["WM_JOB_ID"]
        else:
            os.environ["WM_JOB_ID"] = previous


def station(stage, visit=None, status="pass"):
    key = visit or stage
    result = native("execute_stage", f"fixture-{key}", stage=stage)
    assert result["status"] == status, result
    if status != "questions":
        native("checkpoint", f"fixture-{key}-advance", status="advance", stage=stage)
    return result


def decide(stage, kind, decision):
    gate = native("prepare_gate", f"fixture-{stage}-gate", kind=kind, station=stage)
    if gate["digest"]:
        decision = {**decision, "digest": gate["digest"]}
    native("consume_gate", f"fixture-{stage}-decision", decision=decision, gate_job_id=gate["gate_job_id"])
    native("checkpoint", f"fixture-{stage}-gate-advance", status="advance", stage=stage)


def archive_legacy_output(data, harness):
    """Project a completed receipt into the old format only for compatibility scenarios."""
    visit = core.get("steps", "fixture-verify")
    (check,) = visit["result"]["checks"]
    output = subprocess.check_output(
        harness["actions"]["checks.test"]["argv"],
        cwd=data / "jobs" / visit["id"] / "candidate",
        text=True,
        stderr=subprocess.STDOUT,
    )
    visit["result"]["checks"] = [
        {
            "action": check["action"],
            "exit_code": check["exit_code"],
            "report": check["report"],
            "output": output,
        }
    ]
    core.put("steps", visit["id"], visit)


def seed(data, endpoint, *, test=TEST, verbose=True, spec=SPEC, legacy=False,
         workflow=WORKFLOW, interface=INTERFACE, rework_once=False, clarify=False):
    """Run the resolved feature graph against a real Git project and a loopback model."""
    source = data / "source"
    source.mkdir()
    core.git(source, "init", "-b", "main")
    core.git(source, "config", "user.name", "Factory Fixture")
    core.git(source, "config", "user.email", "fixture@example.invalid")
    (source / "factory-interface.yaml").write_text(interface if verbose else interface.replace("-v,", "-q,"))
    (source / "factory.yaml").write_text(workflow)
    (source / "pytest.ini").write_text("[pytest]\njunit_family = xunit1\n")
    (source / ".gitignore").write_text("results.xml\n__pycache__/\n.pytest_cache/\n")
    core.git(source, "add", ".")
    core.git(source, "commit", "-m", "Establish search project")
    base = core.git(source, "rev-parse", "HEAD")
    project = {
        "id": PROJECT,
        "name": "Sample factory Search",
        "source": str(source),
        "ref": "main",
        "sha": base,
        "allowed_paths": ["search.py", "test_search.py"],
    }
    mirror = core.mirror(project)
    mirror.parent.mkdir()
    core.command(["git", "clone", "--bare", str(source), str(mirror)])
    core.put("projects", PROJECT, project)
    core.put("factories", PROJECT, {"id": PROJECT, "name": project["name"], "project_id": PROJECT})
    flow, harness = contracts.snapshot(project, base, core.FLOW)
    store.request("POST", store.api("/demo/search"), {"test": test, "spec": spec, "rework_once": rework_once})
    run = {
        "example": True,
        "id": RUN,
        "project_id": PROJECT,
        "factory_id": PROJECT,
        "base_sha": base,
        "sha": base,
        "state": "queued",
        "task": "Search with matches and a clear empty state",
        "flow": flow,
        "harness": harness,
        "spec_path": "openspec/changes/factory-" + RUN,
        "rework": 0,
        "revision": 0,
        # The resolved graph derives the delivery commit time from the run.
        "created": datetime.fromisoformat(FIXTURE_DATE).timestamp(),
        "previous": {},
        "feedback": "",
        "step": None,
        "messages": [],
        "history": [],
        "provider": {"base_url": endpoint + "/v1", "protocol": "openai", "model": "fixture-line"},
        "published": False,
    }
    execution.start_flow(run)
    previous = os.environ.get("WM_ROOT_FLOW_JOB_ID")
    os.environ["WM_ROOT_FLOW_JOB_ID"] = run["windmill_job_id"]
    try:
        station("specify", visit="explore", status="questions")
        decide(
            "specify",
            "questions",
            {
                "action": "request_draft",
                "question_id": "fixture-explore",
            },
        )
        station("specify")
        station("plan_review")
        aliases = {definition["role"]: name for name, definition in flow["stations"].items()}
        decide(aliases["approval"], "station", {"action": "approve"})
        for attempt in range(2 if rework_once else 1):
            suffix = "-retry" if attempt else ""
            station("implement", visit="implement" + suffix)
            stage = flow["resume"]["verification"]
            while flow["stations"][stage]["role"] == "check":
                station(stage, visit=stage + suffix)
                stage = flow["stations"][stage]["next"]["pass"]
            station(stage, visit=stage + suffix)
            if clarify:
                station("review", visit="ask", status="questions")
                decide("review", "questions", {"action": "reply", "question_id": "fixture-ask",
                                              "feedback": "Inspect the supplied images."})
                station(stage, visit="verify-after-answer")
            reviewing_again = rework_once and attempt == 0
            station("review", visit="review" + suffix, status="revise" if reviewing_again else "pass")
            if reviewing_again:
                station("rework")
        if "result" in aliases:
            station(aliases["result"])
        assert native("checkpoint", "fixture-complete", status="cursor") == {
            "stage": "complete",
            "finished": True,
        }
    finally:
        if previous is None:
            del os.environ["WM_ROOT_FLOW_JOB_ID"]
        else:
            os.environ["WM_ROOT_FLOW_JOB_ID"] = previous
    if legacy:
        archive_legacy_output(data, harness)
    return core.get("runs", RUN)


def run_cli(endpoint=None, model=None):
    command = [sys.executable, "-m", "windmill_factory.requirement_evaluation", RUN]
    if endpoint:
        command += ["--model-endpoint", endpoint + "/", "--model", model]
    return subprocess.run(command, cwd=core.ROOT, capture_output=True, text=True)


def serve(data, endpoint):
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    env = dict(os.environ, PORT=str(port), HOST="127.0.0.1", WM_BASE_URL=endpoint)
    key = data / "fixture-ui-key"
    key.write_text(TOKEN)
    env["FACTORY_LOCAL_UI_KEY_FILE"] = str(key)
    with subprocess.Popen(["node", "scripts/serve-ui.mjs"], env=env, stdout=subprocess.PIPE, text=True) as ui:
        try:
            line = ui.stdout.readline()
            if "Factory UI ready" not in line:
                raise RuntimeError("The local Factory interface could not start.")
            url = f"http://127.0.0.1:{port}/?run={RUN}"
            print(url, flush=True)
            ui.wait()
        except KeyboardInterrupt:
            pass
        finally:
            ui.terminate()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=core.ROOT / ".local/demo")
    args = parser.parse_args()
    args.data.mkdir(parents=True, exist_ok=True)
    data = args.data.resolve() / ("search-" + uuid.uuid4().hex[:8])
    data.mkdir()

    with local_boundary() as (_, endpoint):
        os.environ.update(environment(data, endpoint))
        core.DATA = data
        core.LOCK = store.FileLock(data / "native-state.lock")
        run = seed(data, endpoint)
        assert run["state"] == "completed" and not run["published"]
        first = run_cli()
        second = run_cli(endpoint, "fixture-evaluator")
        assert first.returncode == second.returncode == 0, (first.stderr, second.stderr)
        print(second.stdout.strip(), flush=True)
        if os.environ.get("TEST_LINE_REVIEW"):
            from project_workflow import materialize

            model_registry.save({"name": "Local model", "protocol": "openai", "base_url": endpoint + "/v1",
                                 "model": "fixture-coach"}, make_default=True)
            source = data / "source"
            materialize(source / "factory.yaml")
            core.git(source, "commit", "-am", "Declare the complete line")
            for n in range(2):
                key = f"planning-{n}"
                core.put("runs", key, dict(run, id=key, example=False, state="stopped", stage="plan_review",
                                         order_id=key, history=[], previous={"status": "revise"}))
        serve(data, endpoint)


if __name__ == "__main__":
    main()

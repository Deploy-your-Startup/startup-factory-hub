"""Real Git, Hub stages and worker; local HTTP stand-ins at the Windmill and model boundaries."""

import json
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from windmill_factory import actions, core, delivery, execution, store

CHECK = """\
import os
from pathlib import Path

mode = Path('case.txt').read_text().strip()
print('DEMO-UNFILTERED-COMMAND-OUTPUT')
if mode == 'exit':
    raise SystemExit(1)
if mode == 'missing':
    raise SystemExit(0)
if mode == 'mutated':
    Path('case.txt').write_text('unexpected change')
outcome = {'failed': '<failure>DEMO-XML-DETAIL</failure>', 'skipped': '<skipped/>'}.get(mode, '')
report = Path('junit.xml')
scenario = '<properties><property name="factory.scenario" value="SEARCH-EMPTY"/></properties>'
report.write_text('<unclosed' if mode == 'invalid' else
    f'<testsuite><testcase name="DEMO-PRIVATE-NAME">{scenario}{outcome}</testcase></testsuite>')
if mode == 'stale':
    os.utime(report, (946684800, 946684800))
"""

CASES = {
    "exit": (1, "exit_nonzero", "not_checked"),
    "failed": (0, "report_failed", "failed"),
    "invalid": (0, "report_invalid", "invalid"),
    "stale": (0, "report_stale", "stale"),
    "skipped": (0, "report_no_tests", "no_tests"),
    "missing": (0, "report_missing", "missing"),
    "mutated": (0, "revision_changed", "not_checked"),
}


class Boundaries(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, payload, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(payload).encode())

    def do_GET(self):
        url = urlsplit(self.path)
        records = self.server.records
        if url.path.endswith("/resources/list"):
            prefix = parse_qs(url.query)["path_start"][0]
            return self.reply([{"path": key} for key in records if key.startswith(prefix)])
        operation, _, key = url.path.partition("/f/factory/")
        key = "f/factory/" + key
        if operation.endswith("/resources/exists"):
            return self.reply(key in records)
        if operation.endswith("/resources/get") and key in records:
            return self.reply({"value": records[key]})
        return self.reply(None, 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/v1/chat/completions":
            return self.reply({"choices": [{"message": self.model(body["messages"])}]})
        if self.path.endswith("/resources/create"):
            self.server.records[body["path"]] = body["value"]
        elif "/resources/update_value/" in self.path:
            self.server.records[self.path.split("/resources/update_value/")[1]] = body["value"]
        elif self.path.endswith("/flows/create"):
            return self.reply(body["path"])
        elif "/jobs/run/f/" in self.path:
            return self.reply(parse_qs(urlsplit(self.path).query)["job_id"][0])
        else:
            return self.reply(None, 404)
        return self.reply(True)

    def model(self, messages):
        context = json.loads(messages[1]["content"])
        result = {"status": "pass", "summary": "Der Agent meldet Erfolg."}
        if context["station"] == "specify":
            result["documents"] = {
                "proposal.md": "# Suche\n\nErkläre einen leeren Suchzustand.",
                "tasks.md": "Leeren Suchzustand prüfen.",
                "specs/feature/spec.md": "SEARCH-EMPTY · Bei null Treffern erscheint ein Hinweis.",
            }
        if context["station"] == "implement" and messages[-1]["role"] != "tool":
            return {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": "edit-demo",
                        "type": "function",
                        "function": {
                            "name": "shell",
                            "arguments": json.dumps(
                                {"command": f"printf '%s' {self.server.mode} > case.txt"}
                            ),
                        },
                    }
                ],
            }
        if context["station"] == "review":
            (check,) = context["previous"]["checks"]
            assert check["revision"] == context["candidate_sha"]
            assert check["scenario_ids"] == ["SEARCH-EMPTY"]
            assert "output" not in check
        return {"role": "assistant", "content": json.dumps(result)}


def project_at(path):
    path.mkdir()
    core.git(path, "init", "-q")
    core.git(path, "config", "user.name", "Factory Demo")
    core.git(path, "config", "user.email", "demo@example.invalid")
    (path / ".gitignore").write_text("junit.xml\n")
    (path / "check.py").write_text(CHECK)
    (path / "startup-interface.yaml").write_text(
        "version: 1\nactions:\n  checks.test: {argv: [python3, check.py], report: junit.xml}\n"
    )
    (path / "factory.yaml").write_text(
        "version: 1\nextends: hub\nworkflows:\n  feature:\n    line: {plan_review: false}\n"
        "    stations: {verify: {on: {failed: {to: stop}}}}\n    publish: {mode: local}\n"
    )
    core.git(path, "add", ".")
    core.git(path, "commit", "-qm", "Synthetic search contract")
    return core.save_project(
        {"name": "Suche · Prüfnachweis", "source": str(path), "allowed_paths": ["case.txt"]}
    )


def run_checks(run, mode, server, env):
    rid = run["id"]
    server.mode = mode
    env.setenv("WM_ROOT_FLOW_JOB_ID", run["windmill_job_id"])

    def station(stage):
        env.setenv("WM_JOB_ID", str(uuid.uuid4()))
        return execution.execute_stage(rid, stage)

    draft = station("specify")
    assert draft["status"] == "questions"
    env.setenv("WM_JOB_ID", str(uuid.uuid4()))
    gate = execution.prepare_gate(rid, "questions")
    execution.consume_gate(
        rid,
        {
            "action": "reply",
            "feedback": draft["questions"][0]["options"][0],
            "question_id": core.get("runs", rid)["step"],
        },
        gate["gate_job_id"],
    )
    assert station("specify")["status"] == "pass"
    env.setenv("WM_JOB_ID", str(uuid.uuid4()))
    gate = execution.prepare_gate(rid, "approval")
    execution.consume_gate(rid, {"action": "approve", "digest": gate["digest"]}, gate["gate_job_id"])
    implementation = station("implement")
    assert implementation["status"] == "pass" and implementation["summary"] == "Der Agent meldet Erfolg."
    proof = station("verify")
    if mode in CASES:
        assert proof["status"] == "failed"
        assert "delivery" not in proof
        # Both review and direct result entry are blocked, even before the flow stops.
        for stage in ("review", "result"):
            with pytest.raises(ValueError, match="Erfolgreicher Schritt|fehlen Prüfungen"):
                station(stage)
        execution.checkpoint(rid, "stopped")
        with pytest.raises(ValueError, match="abgeschlossene"):
            core.publish(rid)
    else:
        assert proof["status"] == "pass"
        assert station("review")["status"] == "pass"
        assert station("result")["status"] == "pass"
    return actions.run(rid)


def check_visit(detail):
    return next(visit for visit in detail["steps"] if visit["stage"] == "verify")


def scenarios(root):
    data = root / "state"
    with pytest.MonkeyPatch.context() as env, ThreadingHTTPServer(("127.0.0.1", 0), Boundaries) as server:
        server.records = {}
        url = f"http://127.0.0.1:{server.server_port}"
        env.setenv("BASE_INTERNAL_URL", url)
        env.setenv("WM_TOKEN", "synthetic-windmill-boundary")
        env.setenv("WM_WORKSPACE", "verification-local")
        env.setattr(core, "DATA", data)
        env.setattr(core, "LOCK", store.FileLock(data / "state.lock"))
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        store.invalidate()
        try:
            core.init()
            core.put(
                "settings", "provider", {"base_url": url + "/v1", "name": "Demo-Modell", "model": "fixture"}
            )
            project = project_at(root / "project")
            mirror = core.mirror(project)
            details = {}
            task = "Leeren Suchzustand verständlich anzeigen"
            for mode, expected in CASES.items():
                # GIVEN an agent pass WHEN a mandatory check fails THEN no delivery ref is created.
                detail = run_checks(
                    core.start_run(project["id"], task, project["factory_id"]), mode, server, env
                )
                visit = check_visit(detail)
                (check,) = visit["result"]["checks"]
                assert (check["exit_code"], check["outcome"], check["report_status"]) == expected
                checkout = data / "jobs" / visit["id"] / "candidate"
                assert check["revision"] == core.git(checkout, "rev-parse", "HEAD")
                assert not core.git(mirror, "for-each-ref", "refs/heads/candidates", "refs/heads/factory")
                assert "scenario_ids" not in check and "DEMO-" not in json.dumps(visit)
                details[mode] = detail
            prior = run_checks(
                core.start_run(project["id"], task, project["factory_id"]), "pass-first", server, env
            )
            # GIVEN a failed run WHEN retrying with a correction THEN only the newly checked revision ships.
            retry = core.retry_run(details["exit"]["run"]["id"])
            second = run_checks(retry, "pass-retry", server, env)
            assert second["run"]["parent_run_id"] == details["exit"]["run"]["id"]
            visit = check_visit(second)
            proof = visit["result"]
            revision = proof["checks"][0]["revision"]
            assert revision != check_visit(details["exit"])["result"]["checks"][0]["revision"]
            assert revision == proof["delivery"]["sha"] == second["run"]["delivery"]["sha"]
            ref = "refs/heads/" + second["run"]["branch"]
            assert core.git(mirror, "rev-parse", ref) == revision
            assert core.git(mirror, "show", f"{revision}:case.txt") == "pass-retry"
            assert core.get("steps", check_visit(details["exit"])["id"])["result"]["status"] == "failed"

            # A green receipt from a different commit cannot register the current candidate.
            old_proof = check_visit(prior)["result"]
            assert old_proof["delivery"]["sha"] != revision
            job = data / "jobs" / visit["id"]
            with pytest.raises(ValueError, match="checks.test"):
                delivery.record(
                    job / "repo",
                    job / "candidate",
                    proof["delivery"],
                    "old-proof",
                    old_proof,
                    core.get("runs", retry["id"])["harness"],
                )
            assert not core.git(mirror, "for-each-ref", "refs/heads/candidates/old-proof-" + revision)
            details["retry"] = second
            state = actions.state()
            for item in state["projects"]:
                item["source"] = "demo/project"
            return {"runs": details, "state": state}
        finally:
            server.shutdown()
            thread.join()
            store.invalidate()


def test_verification_evidence_in_real_worker(tmp_path):
    scenarios(tmp_path)


if __name__ == "__main__":
    import tempfile

    output = Path(sys.argv[1] if len(sys.argv) > 1 else ".local/demo").resolve()
    output.mkdir(parents=True, exist_ok=True)
    workspace = Path(tempfile.mkdtemp(prefix="verification-", dir=output))
    data = scenarios(workspace)
    (output / "verification.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))
    print(output / "verification.json")

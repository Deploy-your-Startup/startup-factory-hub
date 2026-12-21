"""Real Git, Hub stages and worker; local HTTP stand-ins at the Windmill and model boundaries."""

import json
import sys
import threading
import uuid
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import yaml

from tests.model_boundary import GREETING_CHECK, GREETING_FIX, GREETING_SCENARIOS, Model
from windmill_factory import actions, core, delivery, execution, line, model_registry, store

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
case = f'<testcase name="DEMO-PRIVATE-NAME">{scenario}{outcome}</testcase>'
report.write_text({
    'invalid': '<unclosed',
    'inconsistent_count': f'<testsuite tests="0">{case}</testsuite>',
    'nested_count': f'<testsuites tests="1"><testsuite skipped="1"><testsuite>{case}</testsuite></testsuite></testsuites>',
    'malformed_count': f'<testsuites tests="one"><testsuite>{case}</testsuite></testsuites>',
}.get(mode, f'<testsuite>{case}</testsuite>'))
if mode == 'stale':
    os.utime(report, (946684800, 946684800))
"""

CASES = {
    "exit": (1, "exit_nonzero", "not_checked"),
    "failed": (0, "report_failed", "failed"),
    "invalid": (0, "report_invalid", "invalid"),
    "inconsistent_count": (0, "report_invalid", "invalid"),
    "nested_count": (0, "report_invalid", "invalid"),
    "malformed_count": (0, "report_invalid", "invalid"),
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
        if "/jobs_u/get/" in url.path and hasattr(self.server, "cancel_reason"):
            return self.reply({"canceled": True, "canceled_reason": self.server.cancel_reason})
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
        result = {"status": "pass", "summary": "The agent reports success."}
        if context["station"] == "specify":
            result["documents"] = {
                "proposal.md": "# Search\n\nExplain an empty search state.",
                "tasks.md": "Check empty search state.",
                "specs/feature/spec.md": "SEARCH-EMPTY · A notice appears with zero matches.",
            }
        if context["station"] == "implement" and messages[-1]["role"] != "tool":
            mode = self.server.mode
            previous = context["previous"]
            if previous.get("source_status") == "failed":
                (proof,) = previous["checks"]
                assert proof["action"] == "checks.test"
                assert proof["revision"] == self.server.failed_revision
                assert (proof["outcome"], proof["exit_code"]) == ("report_failed", 0)
                assert (proof["report_status"], proof["report_path"]) == ("failed", "junit.xml")
                assert proof["report"] == {"tests": 1, "skipped": 0}
                assert not {"output", "command"} & proof.keys()
                assert "DEMO-" not in json.dumps(previous)
                mode = "pass-repaired"
            return {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": "edit-demo",
                        "type": "function",
                        "function": {
                            "name": "shell",
                            "arguments": json.dumps({"command": f"printf '%s' {mode} > case.txt"}),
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


class SplitBoundaries(Boundaries, Model):
    """Reuse the native model stand-in and the resource boundary on loopback."""

    def do_GET(self):
        path = urlsplit(self.path).path
        if "/variables/exists/" in path:
            return self.reply(path.split("/variables/exists/", 1)[1] in self.server.variables)
        if "/variables/get_value/" in path:
            return self.reply(self.server.variables[path.split("/variables/get_value/", 1)[1]])
        super().do_GET()

    def do_POST(self):
        if self.path == "/v1/chat/completions":
            return Model.do_POST(self)
        if "/variables/" in self.path:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            name = body.get("path") or self.path.split("/variables/update/", 1)[1]
            self.server.variables[name] = body["value"]
            return self.reply(True)
        return super().do_POST()


def connect_project(path, name, files, allowed_paths):
    path.mkdir()
    core.git(path, "init", "-q")
    core.git(path, "config", "user.name", "Factory Demo")
    core.git(path, "config", "user.email", "demo@example.invalid")
    files = {"factory.yaml": "version: 1\nextends: hub\nworkflows: {feature: {}}\n", **files}
    from windmill_factory import blueprint, contracts, process_files

    graph = contracts.overlay(files["factory.yaml"], core.FLOW)
    files["factory.yaml"] = process_files.dump(blueprint.write(graph, {}))
    for filename, body in files.items():
        (path / filename).write_text(body)
    core.git(path, "add", ".")
    core.git(path, "commit", "-qm", "Synthetic project contract")
    return core.save_project({"name": name, "source": str(path), "allowed_paths": allowed_paths})


def project_at(path, *, rework=False, plan_review=False):
    failed_route = "" if rework else "    stations: {verify: {on: {failed: {to: stop}}}}\n"
    return connect_project(
        path,
        "Search · Check evidence",
        {
            ".gitignore": "junit.xml\n",
            "check.py": CHECK,
            "factory-interface.yaml": "version: 1\nactions:\n  checks.test: {argv: [python3, check.py], report: junit.xml}\n",
            "factory.yaml": (
                "version: 1\nextends: hub\nworkflows:\n  feature:\n    line: {plan_review: false}\n".replace("false", str(plan_review).lower())
                + failed_route
                + "    publish: {mode: local}\n"
            ),
        },
        ["case.txt"],
    )


def approve_order(run, env, *, review=False):
    rid = run["id"]
    env.setenv("WM_ROOT_FLOW_JOB_ID", run["windmill_job_id"])

    def advance(stage):
        env.setenv("WM_JOB_ID", str(uuid.uuid4()))
        execution.checkpoint(rid, "advance", stage)

    def station(stage):
        env.setenv("WM_JOB_ID", str(uuid.uuid4()))
        result = execution.execute_stage(rid, stage)
        if result["status"] != "questions":
            advance(stage)
        return result

    draft = station("specify")
    assert draft["status"] == "questions"
    env.setenv("WM_JOB_ID", str(uuid.uuid4()))
    gate = execution.prepare_gate(rid, "questions", "specify")
    execution.consume_gate(
        rid,
        {
            "action": "request_draft",
            "question_id": core.get("runs", rid)["step"],
        },
        gate["gate_job_id"],
    )
    advance("specify")
    assert station("specify")["status"] == "pass"
    env.setenv("WM_JOB_ID", str(uuid.uuid4()))
    if review:
        assert station("plan_review")["status"] == "revise"
        assert station("specify")["status"] == "pass"
        assert station("plan_review")["status"] == "pass"
        env.setenv("WM_JOB_ID", str(uuid.uuid4()))
    gate = execution.prepare_gate(rid, "station", "approval")
    execution.consume_gate(rid, {"action": "approve", "digest": gate["digest"]}, gate["gate_job_id"])
    advance("approval")
    return station


def run_checks(run, mode, server, env):
    rid = run["id"]
    server.mode = mode
    station = approve_order(run, env)
    implementation = station("implement")
    assert implementation["status"] == "pass" and implementation["summary"] == "The agent reports success."
    proof = station("verify")
    if mode in CASES:
        assert proof["status"] == "failed"
        assert "delivery" not in proof
        assert core.get("runs", rid)["state"] == "stopped"
        for stage in ("review", "result"):
            with pytest.raises(ValueError, match="order has stopped"):
                station(stage)
        with pytest.raises(ValueError, match="completed"):
            core.publish(rid)
    else:
        assert proof["status"] == "pass"
        assert station("review")["status"] == "pass"
        assert station("result")["status"] == "pass"
    return actions.run(rid)


def check_visit(detail):
    return next(visit for visit in detail["steps"] if visit["stage"] == "verify")


@contextmanager
def local_workspace(root, handler=Boundaries):
    data = root / "state"
    with pytest.MonkeyPatch.context() as env, ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        server.records = {}
        server.variables = {}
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
            yield env, server, url
        finally:
            server.shutdown()
            thread.join()
            store.invalidate()


class RepeatingModel(Boundaries):
    def model(self, messages):
        result = {"status": "questions", "questions": ["Which view?"], "summary": "Choose a view."}
        return {"role": "assistant", "content": json.dumps(result)}


def test_repeated_clarification(tmp_path):
    # GIVEN an answered question WHEN the same model repeats it THEN there is no second pause.
    with local_workspace(tmp_path, RepeatingModel) as (env, server, url):
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        project = project_at(tmp_path / "repo")
        run = core.start_run(project["id"], "Maintain search", project["factory_id"])
        rid = run["id"]
        env.setenv("WM_ROOT_FLOW_JOB_ID", run["windmill_job_id"])
        step = str(uuid.uuid4())
        env.setenv("WM_JOB_ID", step)
        assert execution.execute_stage(rid, "specify")["status"] == "questions"
        env.setenv("WM_JOB_ID", str(uuid.uuid4()))
        gate = execution.prepare_gate(rid, "questions", "specify")
        execution.consume_gate(rid, {"action": "reply", "feedback": "Home", "question_id": step}, gate["gate_job_id"])
        env.setenv("WM_JOB_ID", str(uuid.uuid4()))
        execution.checkpoint(rid, "advance", "specify")
        env.setenv("WM_JOB_ID", str(uuid.uuid4()))
        with pytest.raises(ValueError, match="Repeated clarification"):
            execution.execute_stage(rid, "specify")
        execution.fail_run(rid)
        assert actions.run(rid)["run"]["failure"]["code"] == "repeat"


def test_draft_retry(tmp_path):
    # GIVEN an accepted brief WHEN drafting times out THEN only an unchanged order resumes drafting.
    with local_workspace(tmp_path) as (env, server, url):
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        project = project_at(tmp_path / "repo")
        run = core.start_run(project["id"], "Maintain search", project["factory_id"])
        rid = run["id"]
        env.setenv("WM_ROOT_FLOW_JOB_ID", run["windmill_job_id"])
        step = str(uuid.uuid4())
        env.setenv("WM_JOB_ID", step)
        assert execution.execute_stage(rid, "specify")["draft_offer"]
        env.setenv("WM_JOB_ID", str(uuid.uuid4()))
        gate = execution.prepare_gate(rid, "questions", "specify")
        execution.consume_gate(rid, {"action": "request_draft", "question_id": step}, gate["gate_job_id"])
        execution.fail_run(rid, "timeout")
        resumed = core.retry_run(rid)
        assert resumed["draft_requested"] and not resumed.get("approved_sha")
        env.setenv("WM_ROOT_FLOW_JOB_ID", resumed["windmill_job_id"])
        execution.fail_run(resumed["id"], "timeout")
        changed = core.retry_run(resumed["id"], revised_task="Change search")
        assert not changed.get("draft_requested") and not changed.get("approved_sha")


def test_timeout_and_maintenance(tmp_path):
    # GIVEN maintenance settings WHEN scope is clear THEN the first visit drafts directly.
    with local_workspace(tmp_path) as (env, server, url):
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        example = Path(__file__).parents[2] / "examples/maintenance/factory.yaml"
        project = connect_project(tmp_path / "repo", "Maintenance", {
            "factory.yaml": example.read_text(),
            "factory-interface.yaml": "version: 1\nactions:\n  checks.test: {argv: [python3, -V]}\n",
        }, ["case.txt"])
        run = core.start_run(project["id"], "Maintain search", project["factory_id"])
        rid = run["id"]
        env.setenv("WM_ROOT_FLOW_JOB_ID", run["windmill_job_id"])
        env.setenv("WM_JOB_ID", str(uuid.uuid4()))
        assert execution.execute_stage(rid, "specify")["status"] == "pass"
        assert not core.get("runs", rid).get("approved_sha")
        # GIVEN a generic failed flow WHEN its child reports a timeout THEN preserve history and redact details.
        run = core.get("runs", rid)
        execution.stop_failed(run, "unknown")
        assert actions.run(rid)["run"]["failure"]["code"] == "flow"
        server.cancel_reason = "private-command exceeded the 900s custom timeout set on the script or flow step"
        detail = actions.run(rid)["run"]
        assert detail["failure"]["code"] == "timeout" and "900" in detail["error"]
        assert "private-command" not in json.dumps(detail)
        assert core.get("runs", rid)["failure"]["code"] == "flow"


def scenarios(root):
    data = root / "state"
    with local_workspace(root) as (env, server, url):
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        project = project_at(root / "project")
        mirror = core.mirror(project)
        details = {}
        task = "Show a clear empty search state"
        for mode, expected in CASES.items():
            # GIVEN an agent pass WHEN a mandatory check fails THEN no delivery ref is created.
            detail = run_checks(core.start_run(project["id"], task, project["factory_id"]), mode, server, env)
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
        # WHEN the owner compares the linked retry THEN both real visits remain accessible.
        report = actions.factory_monitoring(project["factory_id"])
        pair, = report["comparisons"]
        assert pair["before"]["id"] == details["exit"]["run"]["id"]
        assert pair["after"]["id"] == second["run"]["id"]
        assert pair["before"]["duration"] is None
        assert pair["after"]["duration"] is not None
        return {"runs": details, "state": state, "monitoring": report}


def test_verification_evidence_in_real_worker(tmp_path):
    scenarios(tmp_path)


def test_failed_report_gives_builder_a_safe_diagnosis(tmp_path):
    with local_workspace(tmp_path) as (env, server, url):
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        project = project_at(tmp_path / "project", rework=True)
        run = core.start_run(project["id"], "Show a clear empty search state", project["factory_id"])
        station = approve_order(run, env)

        # GIVEN exit zero and a failed report WHEN the worker sends the run to rework
        # THEN the builder can identify the check and repair it using the structured diagnosis.
        server.mode = "failed"
        assert station("implement")["status"] == "pass"
        failed = station("verify")
        assert failed["status"] == "failed"
        server.failed_revision = failed["checks"][0]["revision"]
        assert station("rework")["source_status"] == "failed"
        assert station("implement")["status"] == "pass"
        repaired = station("verify")
        assert repaired["status"] == "pass"
        revision = repaired["checks"][0]["revision"]
        assert revision != server.failed_revision
        assert core.git(core.mirror(project), "show", revision + ":case.txt") == "pass-repaired"
        assert station("review")["status"] == "pass"
        assert station("result")["candidate_sha"] == revision


def test_split_reviews_and_repair_receive_only_current_evidence(tmp_path):
    with local_workspace(tmp_path, SplitBoundaries) as (env, _, url):
        default = model_registry.save(
            {"base_url": url + "/v1", "name": "Split", "model": "fixture", "api_key": "line-fixture"}
        )
        alternate = model_registry.save(
            {
                "base_url": url + "/v1",
                "name": "Split alternate",
                "model": "fixture-alternative",
                "api_key": "line-alternate",
            }
        )
        project = connect_project(
            tmp_path / "split",
            "Split greeting",
            {
                ".gitignore": "junit.xml\n",
                "check.py": GREETING_CHECK,
                "repair.md": "Preserve the greeting.",
                "frontend.md": "PRIVATE_UI_GUIDE",
                "factory-interface.yaml": (
                    "version: 1\nactions:\n  checks.test: {argv: [python3, check.py], report: junit.xml}\n"
                    "resources: {repair.rules: {path: repair.md}, skills.frontend: {path: frontend.md}}\n"
                ),
            },
            ["greeting.txt", "index.html"],
        )
        factory_id = project["factory_id"]
        options = line.choices({"plan_review": False, "split_build": True, "second_review": True})
        flow = line.configure(core.FLOW, options, core.FLOW)
        flow["publish"] = flow["publish"] | {"mode": "local"}
        flow["stations"]["specify"]["draft_action"] = "Draft ticket"
        flow["stations"]["rework"]["inputs"] = ["repair.rules"]
        flow["stations"]["frontend"]["skills"] = ["skills.frontend"]
        for stage, station in flow["stations"].items():
            if station["kind"] == "agent":
                provider = alternate if stage in {"frontend", "second_review"} else default
                station.update(
                    provider_id=provider["id"], model=provider["model"], instructions="PROOF_" + stage
                )
        config = actions.read_factory_config(factory_id=factory_id)
        request = actions.FactoryEdit(revision=config["revision"], content=yaml.safe_dump(flow, sort_keys=False), preview=True)
        preview = actions.edit_factory_config(request, factory_id=factory_id)
        request.process_digest = preview["process_change"]["digest"]
        request.preview = False
        actions.edit_factory_config(request, factory_id=factory_id)

        # GIVEN consistent backend and frontend output WHEN the second review finds a missing
        # exclamation point THEN both builders receive the exact repair and review a fresh candidate.
        run = core.start_run(project["id"], "split greeting proof", factory_id)
        station = approve_order(run, env)
        revisions = []
        for greeting in ("Hello", "Hello!"):
            assert station("implement")["status"] == "pass"
            assert station("frontend")["status"] == "pass"
            evidence = station("verify")
            assert evidence["status"] == "pass"
            (proof,) = evidence["checks"]
            assert proof["scenario_ids"] == [GREETING_SCENARIOS[greeting]]
            assert proof["revision"] == evidence["delivery"]["sha"]
            assert core.git(core.mirror(project), "show", proof["revision"] + ":greeting.txt") == greeting
            assert station("review")["status"] == "pass"
            second = station("second_review")
            if greeting == "Hello":
                assert second["status"] == "revise" and second["findings"] == [GREETING_FIX]
                repair = station("rework")
                assert repair["source_status"] == "revise" and repair["findings"] == [GREETING_FIX]
            else:
                assert second["status"] == "pass"
            revisions.append(proof["revision"])
        delivered = station("result")
        assert revisions[0] != revisions[1]
        assert revisions[1] == delivered["candidate_sha"]


def test_model_recovery_keeps_one_checkout_and_one_tool_result(tmp_path):
    from windmill_factory import codex_client, recovery

    with local_workspace(tmp_path) as (env, server, url):
        core.put("settings", "provider", dict(
            name="Fixture", model="primary", protocol="codex", oauth_id="fixture", base_url=url,
        ))
        project = project_at(tmp_path / "repo")
        policy = {"stations": {"specify": {"primary": {"fallback": "backup", "response_seconds": 60}}}}
        (core.DATA / "model-recovery.json").write_text(json.dumps(policy))
        run = core.start_run(project["id"], "Maintain search", project["factory_id"])
        rid = run["id"]
        env.setenv("WM_ROOT_FLOW_JOB_ID", run["windmill_job_id"])
        step = str(uuid.uuid4())
        env.setenv("WM_JOB_ID", step)
        calls = []

        def request(payload, provider, **kwargs):
            calls.append(provider["model"])
            assert provider["timeout"] <= 60 and provider["oauth_id"] == "fixture"
            if len(calls) == 1:
                message = {"role": "assistant", "tool_calls": [{
                    "id": "probe", "function": {"name": "shell", "arguments": json.dumps({
                        "command": "echo probe >> .git/probes && cat .git/probes"
                    })},
                }]}
            else:
                last = payload["messages"][-1]
                assert last["tool_call_id"] == "probe" and json.loads(last["content"])["output"] == "probe\n"
                if len(calls) == 2:
                    raise recovery.Capacity("private provider details")
                message = {"role": "assistant", "content": json.dumps({"status": "pass", "summary": "Ready"})}
            return {"choices": [{"message": message}]}

        env.setattr(core, "model_request", request)
        env.setattr(codex_client, "models", lambda provider, **kwargs: ["backup"])
        assert execution.execute_stage(rid, "specify")["status"] == "model_retry"
        assert execution.execute_stage(rid, "specify")["status"] == "model_retry"
        detail = actions.run(rid)
        assert detail["run"]["activity"]["reason"] == "capacity"
        assert "private provider details" not in json.dumps(detail)
        folder = core.DATA / "jobs" / step
        assert (folder / "model-resume.json").stat().st_mode & 0o777 == 0o600
        env.setenv("WM_JOB_ID", str(uuid.uuid4()))
        assert execution.execute_stage(rid, "specify")["draft_offer"]
        assert calls == ["primary", "primary", "backup"]
        assert (folder / "repo/.git/probes").read_text() == "probe\n"
        assert not (folder / "model-resume.json").exists()
        assert core.get("runs", rid)["history"] == [step]
        assert not core.get("runs", rid).get("approved_sha")


def test_capacity_is_bounded_and_account_scoped(tmp_path, monkeypatch):
    from windmill_factory import recovery

    monkeypatch.setattr(core, "DATA", tmp_path)
    assert recovery.capacity({"additionalDetails": "The model is at capacity"})
    assert not recovery.capacity({"message": "billing quota exceeded"})
    provider = dict(protocol="codex", model="a", oauth_id="one")
    policy = dict(primary="a", fallback="a", response_seconds=60)
    step = {"id": "step"}

    def full(_):
        raise recovery.Capacity("busy")

    with pytest.raises(recovery.Continue):
        recovery.request(step, provider, policy, lambda: 10, full)
    with pytest.raises(recovery.Capacity):
        recovery.request(step, provider, policy, lambda: 10, full)
    with pytest.raises(recovery.Continue):
        recovery.request({"id": "other"}, provider, policy, lambda: 10, lambda _: pytest.fail())
    other = {**provider, "oauth_id": "two"}
    assert recovery.request({"id": "second"}, other, policy, lambda: 5, lambda p: p["timeout"]) == 5
    def denied(_):
        raise ValueError("auth")

    with pytest.raises(ValueError, match="auth"):
        recovery.request({"id": "third"}, other, policy, lambda: 10, denied)

    expired = {"id": "fourth"}
    with pytest.raises(recovery.Continue):
        recovery.request(expired, other, policy, lambda: 0, lambda _: pytest.fail())
    assert expired["recovery"]["reason"] == "timeout"
    assert not recovery.cooldown(other).exists()


if __name__ == "__main__":
    import tempfile

    output = Path(sys.argv[1] if len(sys.argv) > 1 else ".local/demo").resolve()
    output.mkdir(parents=True, exist_ok=True)
    workspace = Path(tempfile.mkdtemp(prefix="verification-", dir=output))
    data = scenarios(workspace)
    (output / "verification.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))
    print(output / "verification.json")


class PlanReviewer(Boundaries):
    def model(self, messages):
        context = json.loads(messages[1]["content"])
        if context["station"] == "plan_review":
            first = context["plan_revision"] == 1
            result = {
                "status": "revise",
                "blockers": ["Missing empty state"] if first else [],
                "findings": ["Try narrow screens"] if first else ["Check long labels"],
                "summary": "Review of search",
            }
            return {"role": "assistant", "content": json.dumps(result)}
        if context["station"] == "implement":
            self.server.advice = context["plan_advice"]
        return super().model(messages)


def test_plan_advice_reaches_builder_after_approval(tmp_path):
    # GIVEN a blocker and suggestions, WHEN only advice remains after revision,
    # THEN the owner approves the corrected plan and both notes reach implementation.
    with local_workspace(tmp_path, PlanReviewer) as (env, server, url):
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        project = project_at(tmp_path / "project", plan_review=True)
        run = core.start_run(project["id"], "Explain empty results", project["factory_id"])
        station = approve_order(run, env, review=True)
        server.mode = "pass"
        assert station("implement")["status"] == "pass"
        assert server.advice == ["Try narrow screens", "Check long labels"]

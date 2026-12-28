"""Use real Git commits and the Coach API. Only the two external HTTP services are local."""

import json
import os
import runpy
import sys
import threading
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest
import yaml

from windmill_factory import coach, core, factory_config, line, store


class Services(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, body, status=200):
        self.send_response(status)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def do_GET(self):
        url = urlsplit(self.path)
        records = self.server.records
        if url.path.endswith("/resources/list"):
            prefix = parse_qs(url.query)["path_start"][0]
            return self.reply([{"path": key} for key in records if key.startswith(prefix)])
        key = url.path.split("/f/factory/")[-1]
        if "/resources/exists/" in url.path:
            return self.reply("f/factory/" + key in records)
        if "/resources/get/" in url.path and "f/factory/" + key in records:
            return self.reply({"value": records["f/factory/" + key]})
        self.reply(None, 404)

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/v1/chat/completions":
            self.server.context = json.loads(data["messages"][1]["content"])
            self.server.requests = getattr(self.server, "requests", []) + [data["messages"]]
            if getattr(self.server, "reads", None):
                call = {"id": "read", "type": "function", "function": {
                    "name": "inspect_factory", "arguments": json.dumps(self.server.reads.pop(0))}}
                return self.reply({"choices": [{"message": {"role": "assistant", "tool_calls": [call]}}]})
            message = json.dumps(self.server.proposal)
            return self.reply({"choices": [{"message": {"role": "assistant", "content": message}}]})
        if self.path.endswith("/resources/create"):
            self.server.records[data["path"]] = data["value"]
            return self.reply(True)
        if "/resources/update_value/" in self.path:
            self.server.records[self.path.split("/resources/update_value/")[1]] = data["value"]
            return self.reply(True)
        self.reply(None, 404)


def commit(repo):
    core.git(repo, "add", ".")
    core.git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-m", "Plan")
    return core.git(repo, "rev-parse", "HEAD")


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path)
    monkeypatch.setattr(core, "LOCK", store.FileLock(tmp_path / "lock"))
    with ThreadingHTTPServer(("127.0.0.1", 0), Services) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        monkeypatch.setenv("BASE_INTERNAL_URL", url)
        monkeypatch.setenv("WM_TOKEN", "local-test")
        server.records = {
            store.record_path("settings", "provider"): {
                "name": "Local model",
                "base_url": url + "/v1",
                "model": "fixture",
            },
            store.record_path("factories", "hall"): {
                "id": "hall",
                "name": "Hall",
                "project_id": "original",
                "config": core.CONFIG_PATH.read_text(),
            },
        }
        for key in ("original", "target"):
            project = {"id": key, "name": key, "ref": "HEAD", "allowed_paths": ["app/**"]}
            repo = core.mirror(project)
            repo.mkdir(parents=True)
            core.git(repo, "init", "-q")
            interface = "version: 1\nactions:\n  checks.test: {argv: [make, test]}\n"
            if key == "original":
                interface += "  setup.dev: {argv: [make, setup]}\n"
            (repo / "factory-interface.yaml").write_text(interface)
            (repo / "factory.yaml").write_text(
                "version: 1\nextends: hub\nworkflows: {feature: {limits: {rework: 1}}}\n"
            )
            (repo / "spec").mkdir()
            (repo / "spec/plan.md").write_text("Agreed work")
            project.update(sha=commit(repo), source=str(repo))
            server.records[store.record_path("projects", key)] = project
        server.proposal = {"reply": "Changes prepared."}
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        store.invalidate()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()
            store.invalidate()


def test_coach_validates_selected_repository(workspace):
    # GIVEN a setup action on the old project WHEN proposing a switch THEN validate the new project.
    config = deepcopy(core.FLOW)
    config["stations"]["verify"]["setup"] = ["setup.dev"]
    workspace.proposal.update(factory={"project_id": "target"}, configuration=yaml.safe_dump(config))
    session = coach.discuss("Switch project", factory_id="hall")
    assert "setup.dev" in session["proposal"]["error"]
    assert session["preview"] is None
    with pytest.raises(ValueError):
        coach.apply(session["id"], session["proposal"]["id"])
    assert core.get("factories", "hall")["project_id"] == "original"


def test_coach_previews_workflow_then_refuses_a_different_commit(workspace):
    # GIVEN an inherited setting WHEN proposing a workflow THEN compare actual inputs and recheck on apply.
    config = factory_config.parse(factory_config.read("hall")["content"])
    config["acceptance"] = "local"
    config["stations"]["verify"].update(setup=["setup.dev"], step_seconds=150)
    config["stations"]["verify"]["next"]["failed"] = "stop"
    config["stations"]["approval"]["wait_seconds"] = 1200
    config["stations"]["review"].update(agent_turns=7, acceptance="local")
    workspace.proposal.update(configuration=yaml.safe_dump(config))
    session = coach.discuss("Configure checks", factory_id="hall")
    preview = session["preview"]
    assert preview["effective_before"]["limits"]["rework"] == 1
    assert preview["effective_after"]["limits"]["rework"] == 1
    assert preview["commands_before"] == ["make test"]
    assert preview["commands_after"] == ["make setup", "make test"]
    edits = {item["title"].split(" · ")[-1]: item["after"] for item in session["proposal"]["changes"]}
    assert edits["Setup"] == "setup.dev"
    assert edits["Model calls"] == "7"
    assert edits["Time limit (seconds)"] == "150"
    assert edits["Approval deadline (seconds)"] == "1200"
    assert edits["Acceptance"] == "local"
    assert "failed → stop" in edits["Transitions"]
    project = workspace.records[store.record_path("projects", "original")]
    repo = core.mirror(project)
    (repo / "different").write_text("New revision")
    project["sha"] = commit(repo)
    store.invalidate()
    assert coach.latest(factory_id="hall")["preview"]["stale"]
    with pytest.raises(factory_config.Conflict):
        coach.apply(session["id"], session["proposal"]["id"])
    assert core.get("factories", "hall")["config"] == core.CONFIG_PATH.read_text()
    current = coach.discuss("Recheck settings", factory_id="hall")
    assert coach.apply(current["id"], current["proposal"]["id"])["applied_revision"]


def test_coach_edits_active_stations_without_changing_the_line(workspace):
    # GIVEN a custom line WHEN editing its second reviewer THEN preserve the chosen stations.
    config = line.configure(
        core.FLOW,
        {"plan_review": False, "split_build": True, "review": False, "second_review": True},
        core.FLOW,
    )
    project = workspace.records[store.record_path("projects", "original")]
    repo = core.mirror(project)
    (repo / "factory.yaml").write_text(yaml.safe_dump({"version": 1, "extends": "hub", "workflows": {"feature": {"line": config["line"]}}}))
    project["sha"] = commit(repo)
    store.invalidate()
    workspace.proposal.update(configuration=core.CONFIG_PATH.read_text())
    invalid = coach.discuss("Reset the line", factory_id="hall")
    assert "production line" in invalid["proposal"]["error"]
    config["stations"]["second_review"]["instructions"] = "Read the browser results"
    workspace.proposal.update(configuration=yaml.safe_dump(config))
    session = coach.discuss("Use browser results", factory_id="hall")
    after = session["preview"]["effective_after"]["stations"]
    assert after["second_review"]["instructions"] == "Read the browser results"
    assert "frontend" in after and "review" not in after and "plan_review" not in after
    assert coach.apply(session["id"], session["proposal"]["id"])["applied_revision"]


def test_coach_edits_inherited_line_without_changing_the_graph(workspace):
    # GIVEN a line inherited from Git WHEN selecting an added station THEN edit the same graph as the designer.
    project = workspace.records[store.record_path("projects", "original")]
    repo = core.mirror(project)
    (repo / "factory.yaml").write_text(
        "version: 1\nextends: hub\nworkflows:\n  feature:\n"
        "    line: {split_build: true, review: false, second_review: true}\n"
        "    limits: {rework: 1}\n"
        "    stations:\n      second_review: {instructions: Check the result}\n"
    )
    project["sha"] = commit(repo)
    raw = factory_config.read("hall")
    assert coach.latest(factory_id="hall", stage="frontend") is None
    with pytest.raises(ValueError, match="Station"):
        coach.latest(factory_id="hall", stage="review")
    coach.discuss("What does the frontend do?", factory_id="hall", stage="frontend")
    config = factory_config.parse(workspace.context["current_factory_yaml"])
    assert workspace.context["selected_station"] == "frontend"
    assert config["limits"]["rework"] == 1
    assert "frontend" in config["stations"] and "review" not in config["stations"]
    assert factory_config.read("hall") == raw
    workspace.proposal.update(factory={"name": "New hall"}, configuration=yaml.safe_dump(config))
    rename = coach.discuss("Rename the hall", factory_id="hall")
    assert rename["proposal"]["diff"] == ""
    assert coach.apply(rename["id"], rename["proposal"]["id"])["applied_revision"]
    assert factory_config.read("hall") == raw
    workspace.proposal.pop("factory")
    wrong = line.configure(config, {**config["line"], "review": True}, core.FLOW)
    workspace.proposal.update(configuration=yaml.safe_dump(wrong))
    invalid = coach.discuss("Add a reviewer", factory_id="hall", stage="frontend")
    assert "production line" in invalid["proposal"]["error"]
    config["stations"]["frontend"]["instructions"] = "Read the browser results"
    workspace.proposal.update(configuration=yaml.safe_dump(config))
    session = coach.discuss("Edit frontend", factory_id="hall", stage="frontend")
    assert session["proposal"]["revision"] == raw["revision"]
    preview = session["preview"]
    assert preview["before"] == factory_config.parse(raw["content"])
    assert preview["effective_before"]["line"] == preview["effective_after"]["line"] == config["line"]
    assert preview["effective_after"]["stations"]["second_review"]["instructions"] == "Check the result"
    assert coach.apply(session["id"], session["proposal"]["id"])["applied_revision"]
    assert factory_config.parse(factory_config.read("hall")["content"]) == config


def test_verify_retry_requires_same_approval_terms(workspace):
    # GIVEN a stopped review WHEN retrying THEN only execution budgets can change without approval.
    project = core.get("projects", "original")
    sha = project["sha"]
    workspace.records[store.record_path("steps", "verified")] = {
        "stage": "verify",
        "id": "verified",
        "input_sha": sha,
        "result": {"status": "pass", "checks": [{"exit_code": 0}]},
    }
    source = {
        "state": "stopped",
        "approved_sha": sha,
        "id": "previous",
        "project_id": "original",
        "project_paths": project["allowed_paths"],
        "task": "Build",
        "base_sha": sha,
        "sha": sha,
        "spec_path": "spec",
        "history": ["verified"],
        "flow": core.FLOW,
        "harness": {"sha": sha},
    }
    digest = core.plan_digest(source)
    source["approval_digest"] = digest
    source["messages"] = [{"station": "approval", "text": "Plan approved.", "digest": digest}]
    retry = {**source, "messages": [], "flow": deepcopy(core.FLOW)}
    retry["flow"]["stations"]["review"]["instructions"] = "Use different review criteria"
    core.recover_verified_candidate(retry, source)
    assert not retry.get("resume_verify")
    retry["flow"]["stations"]["review"].pop("instructions")
    retry["flow"]["stations"]["review"]["step_seconds"] = 1600
    core.recover_verified_candidate(retry, source)
    assert retry["resume_verify"]


def test_chat_trial_and_saved_line(workspace, tmp_path):
    # GIVEN an existing Git contract WHEN chat adds a review and hooks THEN trial and defaults stay separate.
    from windmill_factory import contracts, worker

    factory = core.get("factories", "hall")
    original = factory_config.read("hall")
    config = factory_config.parse(original["content"])
    config["interface_additions"] = {
        "project_id": "original",
        "actions": {"scripts.pre": {"argv": ["printf", "checked"]}, "scripts.post": {"argv": ["false"]}},
    }
    config["stations"]["plan_review"].update(
        skills=["skills.grilling"], before=["scripts.pre"], after=["scripts.post"]
    )
    config["limits"]["rework"] = 2
    workspace.proposal.update(configuration=yaml.safe_dump(config), line_changes={"second_review": True})
    session = coach.discuss("Add a second review", factory_id="hall")
    proposal = session["proposal"]
    assert not proposal["error"]
    assert "b/factory-interface.yaml" in proposal["diff"]
    assert "scripts.pre" in yaml.safe_load(proposal["interface_yaml"])["actions"]
    trial = coach.for_order(factory, session["id"], proposal["id"])
    assert factory_config.read("hall") == original
    effective, harness = contracts.snapshot(
        core.get("projects", "original"), core.get("projects", "original")["sha"], trial
    )
    assert "second_review" in effective["stations"]
    assert effective["limits"]["rework"] == 2
    assert "skills.grilling" in harness["skills"]

    def model(payload):
        assert "checked" in payload["messages"][1]["content"]
        return {"choices": [{"message": {"content": '{"status":"pass","summary":"OK"}'}}]}

    result = worker.main(
        {
            "stage": "plan_review",
            "hooks": trial["stations"]["plan_review"],
            "harness": harness,
            "workdir": str(tmp_path),
            "command_timeout": 10,
            "prompt": "review",
            "context": {},
            "max_turns": 1,
        },
        model,
    )
    assert result["status"] == "failed"
    assert [r["exit_code"] for r in result["hooks"]] == [0, 1]
    assert coach.apply(session["id"], proposal["id"])["applied_revision"]
    with pytest.raises(ValueError):
        coach.for_order(factory, session["id"], proposal["id"])


def test_coach_rejects_missing_skills_and_required_review_removal(workspace):
    config = deepcopy(core.FLOW)
    config["stations"]["plan_review"]["skills"] = ["skills.missing"]
    workspace.proposal.update(configuration=yaml.safe_dump(config))
    assert "skills.missing" in coach.discuss("Review", factory_id="hall")["proposal"]["error"]
    workspace.proposal.update(configuration=None, line_changes={"review": False})
    assert "review" in coach.discuss("Remove", factory_id="hall")["proposal"]["error"]


def test_rename_inherited_station_preserves_template(workspace):
    repo = core.mirror({"id": "original"})
    head = core.git(repo, "rev-parse", "HEAD")
    before = yaml.safe_load((repo / "factory.yaml").read_text())
    workspace.proposal.update(patch={"stations": {"specify": {"label": "Introduction"}}})
    session = coach.discuss("Rename the first station", factory_id="hall")
    proposal = session["proposal"]
    assert not proposal["error"]
    assert core.git(repo, "rev-parse", "HEAD") == head
    assert set(proposal["process_change"]["files"]) == {"factory.yaml"}
    coach.apply(session["id"], proposal["id"])
    before["workflows"]["feature"]["stations"] = {"specify": {"label": "Introduction"}}
    assert yaml.safe_load((repo / "factory.yaml").read_text()) == before
    assert core.FLOW["workflow"]["sequence"][0]["display"]["short"] == "Brief"


def test_reject_template_display_edit(workspace):
    config = deepcopy(core.FLOW)
    config["workflow"]["sequence"][0]["display"]["short"] = "Example"
    workspace.proposal.update(configuration=yaml.safe_dump(config))
    session = coach.discuss("Change template", factory_id="hall")
    assert "label" in session["proposal"]["error"]
    assert "process_change" not in session["proposal"]


def test_rename_keeps_comments_and_only_changes_one_line():
    from windmill_factory.process_files import patch_document

    raw = ("version: 1\nextends: hub\nworkflows:\n  feature:\n    stations:\n"
           "      specify:\n        inputs: [product.context]  # keep this\n")
    after = deepcopy(core.FLOW)
    after["stations"]["specify"]["label"] = "Example"
    result = patch_document(raw, core.FLOW, after)
    assert result == raw.replace("        inputs:", '        label: "Example"\n        inputs:')
    renamed = deepcopy(after)
    renamed["stations"]["specify"]["label"] = "yes: #2"
    assert patch_document(result, after, renamed) == result.replace('"Example"', '"yes: #2"')


def test_engineer_proposes_both_git_files_without_changing_permissions(workspace):
    # GIVEN a completed order and a real startup checkout
    project = core.get("projects", "original")
    repo = core.mirror(project)
    sha = project["sha"]
    run = dict(id="sample", state="completed", project_id="original", factory_id="hall",
               task="Check groups", created=1, finished=5, flow=core.FLOW, sha=sha,
               base_sha=sha, spec_path="spec", history=[], messages=[], provider={}, rework=1)
    workspace.records[store.record_path("runs", "sample")] = run
    request = dict(run_id="sample", factory_id="hall", improve=True)
    workspace.proposal.update(patch={
        "interface_additions": {"actions": {"checks.groups": {"argv": ["make", "groups"]}}},
        "stations": {"verify": {"checks": ["checks.test", "checks.groups"]}},
    })
    # WHEN the agent proposes an interface action and a line edit
    session = coach.discuss("Check group isolation", **request)
    proposal = session["proposal"]
    assert not proposal["error"]
    diagnosis = workspace.context["engineer"]
    assert diagnosis["current"]["duration"] == 4
    assert diagnosis["benchmark"]["current"]["max_rework"]["pass"] is False
    assert diagnosis["order"]["attempts"] == 1
    assert "b/factory-interface.yaml" in proposal["diff"] and "b/factory.yaml" in proposal["diff"]
    assert core.git(repo, "rev-parse", "HEAD") == sha
    assert coach.for_order(core.get("factories", "hall"), session["id"], proposal["id"])
    workspace.proposal = {"reply": "Proposed second review.", "line_changes": {"second_review": True}}
    second = coach.discuss("Add a second review", **request)
    assert not second["proposal"]["error"]
    assert "second_review" in second["preview"]["effective_after"]["stations"]
    workspace.proposal = {"reply": "Removed checks.", "patch": {"stations": {"verify": {"checks": []}}}}
    blocked = coach.discuss("Remove tests", **request)
    assert "Keep every existing check" in blocked["proposal"]["error"]
    # THEN a follow-up cannot bypass restrictions or save an earlier proposal
    workspace.proposal.update(patch={"stations": {"implement": {"tool_policy": {"shell": "allow"}}}})
    refused = coach.discuss("Open shell", session_id=session["id"], run_id="sample", factory_id="hall")
    assert "permissions" in refused["proposal"]["error"]
    with pytest.raises(ValueError):
        coach.apply(session["id"], proposal["id"])
    assert core.git(repo, "rev-parse", "HEAD") == sha


VISIT = "11111111-1111-4111-8111-111111111111"


def finished_run(server, **changes):
    sha = core.get("projects", "original")["sha"]
    run = {**dict(id="aaaaaaaaaaaa", state="completed", project_id="original", factory_id="hall",
                  task="Filter orders", created=1, finished=9, flow=core.FLOW, sha=sha, base_sha=sha,
                  spec_path="spec", history=[], messages=[], provider={}, rework=0), **changes}
    server.records[store.record_path("runs", run["id"])] = run
    return dict(run_id=run["id"], factory_id="hall", improve=True, conversation_review=True)


def test_conversation_review_reads_long_sessions_and_confirms_quotes(workspace):
    from windmill_factory import sessions

    # GIVEN a run with a question, the owner's answer and a tool output longer than one page
    request = finished_run(workspace, messages=[{
        "station": "specify", "role": "user", "text": "Only support staff may filter.",
        "question_id": VISIT, "time": 4}])
    visit = dict(id=VISIT, run_id="aaaaaaaaaaaa", stage="specify", state="completed", created=2, finished=3,
                 result={"status": "questions", "summary": "One decision is open.",
                         "questions": [{"question": "Which file holds the roles?", "options": []}]})
    workspace.records[store.record_path("steps", VISIT)] = visit
    long_output = "roles listed here\n" * 1700 + "ROLE_SUPPORT is defined in app/roles.py"
    sessions.record(visit, core.get("runs", "aaaaaaaaaaaa"), [
        {"role": "assistant", "content": "I will look for the roles."},
        {"role": "tool", "content": long_output},
    ], secrets=["unused-fixture-value"])
    # WHEN the reviewer reads every page and cites a real, an invented and a foreign passage
    read = dict(action="step_read", step_id=VISIT, section="session")
    workspace.reads = [{**read, "offset": offset} for offset in range(5)]
    workspace.proposal = {"reply": "The agent asked for a file it had already read.", "findings": [
        {"rule": "own_research", "verdict": "fail", "explanation": "The role was in the output.",
         "source": VISIT, "event": 0, "quote": "ROLE_SUPPORT is defined in   app/roles.py"},
        {"rule": "own_research", "verdict": "fail", "explanation": "Asked for a file.",
         "source": "D2", "event": None, "quote": "Which file holds the roles?"},
        {"rule": "honest_state", "verdict": "fail", "explanation": "Invented.",
         "source": VISIT, "event": 1, "quote": "All tests passed already"},
        {"rule": "repo_grounded", "verdict": "fail", "explanation": "Foreign.",
         "source": "22222222-2222-4222-8222-222222222222", "event": 0, "quote": "ROLE_SUPPORT is defined"},
        {"rule": "clear_questions", "verdict": "pass", "explanation": "One decision."},
        {"rule": "made_up", "verdict": "fail"}, "broken",
    ]}
    session = coach.discuss("Review the conversation", **request)
    # THEN the dialogue arrives in order and every character of the long output was readable
    entries = workspace.context["conversation"]["dialogue"]
    assert [(e["id"], e["from"], e["kind"]) for e in entries] == [
        ("D1", "agent", "questions"), ("D2", "agent", "question"), ("D3", "owner", "answer")]
    outputs = [json.loads(m["content"]) for m in workspace.requests[-1] if m["role"] == "tool"]
    assert len(outputs) == 5 and all("truncated" not in output for output in outputs)
    parts = {item["part"]: item["text"] for output in outputs for item in output["data"]["items"]
             if item["event"] == 1}
    assert "".join(parts[number] for number in sorted(parts)) == long_output
    # AND only failures with a real passage remain problems
    findings = session["messages"][-1]["findings"]
    problems = [f for f in findings if f["verdict"] == "fail"]
    assert [(f["rule"], f["source"], f["event"], f["station"]) for f in problems] == [
        ("own_research", VISIT, 1, "specify"), ("own_research", "D2", None, "specify")]
    assert {f["rule"] for f in findings if f.get("unconfirmed")} == {"honest_state", "repo_grounded"}
    assert {f["rule"] for f in findings} == set(workspace.context["conversation"]["rules"])
    # AND a follow-up knows the findings without repeating the review
    workspace.proposal = {"reply": "Look at the question."}
    follow_up = coach.discuss("Explain the first one", session_id=session["id"],
                              run_id="aaaaaaaaaaaa", factory_id="hall")
    assert "conversation" not in workspace.context
    assert "ROLE_SUPPORT" in json.dumps(workspace.requests[-1])
    assert "findings" not in follow_up["messages"][-1]


def test_conversation_review_needs_evidence_before_a_model_call(workspace):
    # GIVEN a run without a recorded conversation WHEN reviewing THEN no model is asked
    request = finished_run(workspace)
    with pytest.raises(ValueError, match="no recorded conversation"):
        coach.discuss("Review the conversation", **request)
    with pytest.raises(ValueError, match="Factory Engineer"):
        coach.discuss("Review the conversation", **{**request, "improve": False})
    assert not hasattr(workspace, "requests")


def test_conversation_review_can_lead_to_a_line_proposal(workspace):
    # GIVEN a reviewed problem WHEN the agent proposes an instruction THEN the usual limits apply
    request = finished_run(workspace, messages=[{
        "station": "specify", "role": "user", "text": "As I said, only support staff.", "time": 4}])
    workspace.proposal = {"reply": "Repeated question.", "findings": [], "patch": {
        "stations": {"specify": {"instructions": "Do not ask answered questions again."}}}}
    session = coach.discuss("Review the conversation", **request)
    assert not session["proposal"]["error"]
    assert {f["verdict"] for f in session["messages"][-1]["findings"]} == {"unknown"}
    workspace.proposal["patch"] = {"stations": {"specify": {"agent_turns": 90}}}
    assert coach.discuss("Review the conversation", **request)["proposal"]["error"]


@pytest.mark.parametrize("outcome", ["completed", "stopped"])
def test_engineer_trial_uses_same_base_and_disables_publication(tmp_path, outcome):
    from test_verification_evidence import Boundaries, local_workspace, project_at
    from windmill_factory import engineer

    class Agent(Boundaries):
        def model(self, messages):
            assert "engineer" in json.loads(messages[1]["content"])
            return {"role": "assistant", "content": json.dumps({
                "reply": "Review each scenario.",
                "patch": {"stations": {"review": {"instructions": "Check every scenario."}}},
            })}

    with local_workspace(tmp_path, Agent) as (_, server, url):
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        repo = tmp_path / "source"
        project = project_at(repo, rework=True)
        policy = repo / "factory.yaml"
        policy.write_text(policy.read_text().replace("mode: local", "mode: branch"))
        sha = commit(repo)
        # GIVEN a completed order configured for remote delivery
        factory = project["factory_id"]
        source = core.start_run(project["id"], "Group isolation", factory)
        run = core.get("runs", source["id"])
        assert run["flow"]["publish"]["mode"] == "branch"
        run.update(state=outcome, tool_grants=["old"])
        core.put("runs", run["id"], run)
        proposal = coach.discuss("Check each scenario", run_id=run["id"], factory_id=factory, improve=True)
        assert not proposal["proposal"]["error"]
        args = dict(factory_id=factory, coach_session=proposal["id"], proposal_id=proposal["proposal"]["id"])
        # WHEN the owner tries the reviewed change once
        with pytest.raises(ValueError, match="original task"):
            core.start_run(project["id"], "Different task", **args)
        trial = core.start_run(project["id"], run["task"], **args)
        saved = core.get("runs", trial["id"])
        # THEN the trial has fresh gates and no remote handoff
        assert saved["engineer_source"] == run["id"] and saved["base_sha"] == sha
        assert saved["engineer_proposal"] == proposal["proposal"]["id"]
        assert saved["approved_sha"] is None and not saved.get("tool_grants")
        assert saved["flow"]["publish"]["mode"] == "local"
        assert saved["flow"]["stations"]["review"]["instructions"] == "Check every scenario."
        saved.update(state="completed", approval_digest="new-plan")
        core.put("runs", trial["id"], saved)
        assert engineer.diagnose(trial["id"])["previous"]["id"] == run["id"]
        assert core.git(repo, "rev-parse", "HEAD") == sha


def test_portfolio_upgrade_preserves_verified_checkout(workspace, monkeypatch):
    with monkeypatch.context() as context:
        context.setattr(sys, "path", sys.path.copy())
        context.setattr(os, "environ", os.environ.copy())
        register = runpy.run_path(str(core.ROOT / "scripts/onboard-portfolio.py"))["register"]

    workspace.records[store.record_path("factories", "hall")]["name"] = "original"
    project = workspace.records[store.record_path("projects", "original")]
    project.update(catalog_source="https://github.com/Owner/Repo.git", ref="main")
    before = deepcopy(workspace.records)
    row = {"name": "original", "repo": "git@github.com:owner/repo", "ref": "main"}
    register(row, {})
    assert workspace.records == before
    for change in ({"ref": "dev"}, {"repo": "git@github.com:other/repo"}):
        with pytest.raises(ValueError, match="another repository"):
            register(row | change, {})
    del project["catalog_source"]
    store.invalidate()
    with pytest.raises(ValueError, match="another repository"):
        register(row, {})


def test_local_line_review_waits_for_owner(workspace):
    from windmill_factory import blueprint, entry, line_review, process_files

    # GIVEN a complete Git line and repeat attempts for the same order
    project = core.get("projects", "original")
    repo = core.mirror(project)
    (repo / "factory.yaml").write_text(process_files.dump(blueprint.write(core.FLOW, {})))
    sha = commit(repo)
    core.put("projects", "original", dict(project, sha=sha))
    run = dict(state="stopped", factory_id="hall", project_id="original", task="Check groups",
               created=1, finished=5, flow=core.FLOW, sha=sha, base_sha=sha, spec_path="spec",
               history=[], messages=[], provider={}, rework=0, stage="plan_review", previous={"status": "revise"})

    def add(key, **overrides):
        workspace.records[store.record_path("runs", key)] = dict(run, id=key, **overrides)

    add("first")
    add("retry", order_id="first", parent_run_id="first")
    add("trial", engineer_source="first")
    add("foreign", factory_id="elsewhere")
    add("active", state="running")
    request = dict(run_id="first", factory_id="hall", message="Review orders", line_review=True)
    assert "error" in entry.call("coach_message", {"value": request})
    assert "error" in entry.call("coach_message", {"value": dict(request, factory_id="elsewhere")})
    for n in range(8):
        add(f"other{n}")
    assert entry.call("review_lines", {}) == {"updated": 0}
    add("tenth")
    # WHEN the scheduled review runs twice THEN it records one checkpoint and no changes
    assert entry.call("review_lines", {}) == {"updated": 1}
    assert entry.call("review_lines", {}) == {"updated": 0}
    summary = entry.call("run_engineer", {"run_id": "first"})["data"]["line_review"]
    assert summary["scheduled"]["orders"] == summary["orders"] == 10
    assert summary["rules"] == ["planning"]
    assert line_review.key(run) != line_review.key(dict(run, factory_id="elsewhere"))
    saved = entry.call("coach_message", {"value": request})["data"]
    proposal = saved["proposal"]
    assert not proposal["error"] and not saved["preview"]["stale"]
    assert "stable finding IDs" in proposal["diff"] and proposal["process_change"]["base"] == sha
    assert not hasattr(workspace, "context")
    assert core.git(repo, "rev-parse", "HEAD") == sha
    (repo / "change").write_text("New base")
    other = commit(repo)
    with pytest.raises((ValueError, factory_config.Conflict)):
        coach.apply(saved["id"], proposal["id"])
    assert core.git(repo, "rev-parse", "HEAD") == other

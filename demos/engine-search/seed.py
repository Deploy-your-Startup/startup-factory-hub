"""Generate real Windmill visits and a requirement report for the synthetic search demos."""

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/native")]

from engine_check import SearchModel, call, connect, make_repo, until  # noqa: E402
from prepare_experiment_demo import SCENARIO  # noqa: E402
from requirement_demo import APP, SPEC, TEST, local_boundary  # noqa: E402
from review_comparison_demo import ComparisonBoundary, compare  # noqa: E402
from windmill_factory import review_comparison, store  # noqa: E402
from windmill_factory.factory_config import parse  # noqa: E402

DATA = Path("/factory-data")
WORKSPACE = "factory-engine-search"
PROOF_TASK = "Search with matches and a clear empty state"
ORIGINAL = "Check empty state"
RENAMED = "Check search hint with zero matches"
VERIFY = "search_release_check"
SPECIFICATION = """# Search\n\n### Requirement: Show matching search results\n\n#### Scenario: SEARCH-MATCH — Matching entry\n- GIVEN the search contains Apple and Pear\n- WHEN I search for Apple\n- THEN the search shows only Apple\n\n#### Scenario: SEARCH-EMPTY — Clear notice with zero matches\n- GIVEN the search contains Apple and Pear\n- WHEN I search for Plum\n- THEN the search shows “No matches”
"""
REPAIR_TEST = """from search import search


def test_scenario_search_match(record_property):
    record_property("factory.scenario", "SEARCH-MATCH")
    assert search("Apple") == (["Apple"], "")


def test_scenario_search_empty(record_property):
    record_property("factory.scenario", "SEARCH-EMPTY")
    assert search("Plum") == ([], "No matches")
"""


class DemoModel(SearchModel):
    def answer(self, messages):
        if messages[0]["role"] != "system":
            return super().answer(messages)
        context = json.loads(messages[1]["content"])
        if context["task"] != PROOF_TASK:
            return super().answer(messages)
        station = context["station"]
        self.server.calls.append(station)
        result = {"status": "pass", "summary": station + " checked."}
        if station == "specify":
            result["documents"] = {
                "proposal.md": "# Search\n\nShow matches and an empty state.\n",
                "tasks.md": "- [ ] Check search\n",
                "specs/feature/spec.md": SPEC,
            }
        if station == "implement" and messages[-1]["role"] != "tool":
            self.respond({
                "role": "assistant", "content": None,
                "tool_calls": [{
                    "id": "write-search",
                    "type": "function",
                    "function": {"name": "shell", "arguments": json.dumps({
                        "command": f"printf %s {shlex.quote(APP)} > search.py",
                    })},
                }],
            }, False, False)
            return
        self.respond({"role": "assistant", "content": json.dumps(result)}, False, False)

    def respond(self, answer, responses, anthropic):
        content = answer.get("content") or ""
        if content.startswith("{"):
            result = json.loads(answer["content"])
            if "documents" in result and result["documents"]["specs/feature/spec.md"] != SPEC:
                result["documents"]["specs/feature/spec.md"] = SPECIFICATION
                answer["content"] = json.dumps(result)
        return super().respond(answer, responses, anthropic)


def project(parent, name, extra_check):
    repo = make_repo(parent, name)
    config_path = repo / "factory.yaml"
    config = parse(config_path.read_text())
    line = config["workflows"]["feature"]
    line["publish"] = {"mode": "local", "automatic": False}
    if extra_check:
        line["stations"][VERIFY] = {"role": "verify", **line["stations"].pop("verify")}
    else:
        line["stations"].pop("empty_state")
        line["stations"].pop("implement")
    config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    interface_path = repo / "factory-interface.yaml"
    interface = yaml.safe_load(interface_path.read_text())
    actions = interface["actions"]
    actions["checks.test"]["report"] = "results.xml"
    if extra_check:
        actions["checks.empty_state"] = {
            "report": "empty-state.xml",
            "selectable": True,
            "argv": [
                "python3", "-B", "check_search.py", "--case", "test_scenario_search_empty",
                "--report", "empty-state.xml", "--report-only",
            ],
        }
        actions["checks.test"]["argv"] += ["--case", "test_scenario_search_match"]
        (repo / "check_empty_state.py").unlink()
    else:
        interface["actions"].pop("checks.empty_state")
    shutil.copyfile(Path(__file__).with_name("check_search_requirements.py"), repo / "check_search.py")
    (repo / "test_search.py").write_text(REPAIR_TEST if extra_check else TEST, encoding="utf-8")
    interface_path.write_text(yaml.safe_dump(interface, sort_keys=False), encoding="utf-8")
    (repo / ".gitignore").write_text("results.xml\nempty-state.xml\n__pycache__/\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "Declare the demo JUnit test"], check=True)
    return repo


def approve_and_complete(run_id):
    pending = until(run_id, {"awaiting_approval", "stopped"})
    assert pending["state"] == "awaiting_approval", pending.get("error")
    call("decision", run_id=run_id, value={"action": "approve", "digest": pending["approval_digest"]})
    final = until(run_id, {"completed", "stopped"})
    assert final["state"] == "completed", final.get("error")
    final = until(run_id, {"completed"}, cursor="complete")
    assert not final.get("published") and not final.get("pr_url")
    assert final["flow"]["publish"]["mode"] == "local"
    assert not final["flow"]["publish"]["automatic"]
    return final


def repair_run(factory):
    initial = call("new_run", value={"factory_id": factory, "task": "Search function with rework"})
    waiting = until(initial["id"], {"awaiting_approval", "stopped"})
    assert waiting["state"] == "awaiting_approval", waiting.get("error")
    assert waiting["flow"]["stations"]["empty_state"]["label"] == ORIGINAL
    current = call("read_factory_config", factory_id=factory)
    rename = {"id": "empty_state", "label": RENAMED, "checks": ["checks.empty_state"]}
    edit = {"revision": current["revision"], "additional_checks": [rename]}
    preview = call("edit_factory_config", factory_id=factory, value={**edit, "preview": True})
    edit["process_digest"] = preview["process_change"]["digest"]
    saved = call("edit_factory_config", factory_id=factory, value=edit)
    assert saved["effective"] == preview["effective"]
    call("decision", run_id=initial["id"], value={"action": "stop"})
    until(initial["id"], {"stopped"})
    retry = call("retry_run", run_id=initial["id"])
    final = approve_and_complete(retry["id"])
    assert final["parent_run_id"] == initial["id"]
    assert final["flow"] == saved["effective"]
    assert final["flow"]["stations"]["empty_state"]["label"] == RENAMED
    assert final["flow"]["stations"]["empty_state"]["next"]["pass"] == VERIFY
    assert "verify" not in final["flow"]["stations"]
    steps = call("run", run_id=retry["id"])["steps"]
    visits = [visit for visit in steps if visit["stage"] == "empty_state"]
    first, second = [visit["result"]["checks"][0] for visit in visits]
    assert (first["exit_code"], first["report_status"]) == (0, "failed")
    assert (second["exit_code"], second["report_status"]) == (0, "passed")
    assert first["revision"] != second["revision"] == final["delivery"]["sha"]
    release_visit = next(visit for visit in steps if visit["stage"] == VERIFY)
    (release_check,) = release_visit["result"]["checks"]
    assert release_check["scenario_ids"] == ["SEARCH-MATCH"]
    assert release_check["revision"] == second["revision"]
    assert final["rework"] == 1
    old_graph = call("run", run_id=initial["id"])["run"]["configuration"]["flow"]
    assert old_graph == waiting["flow"]
    return initial["id"], retry["id"]


def requirements_run(factory, source):
    run = call("new_run", value={"factory_id": factory, "task": PROOF_TASK})
    run_id = run["id"]
    final = approve_and_complete(run_id)
    report_file = subprocess.check_output(
        [sys.executable, "-B", "-m", "windmill_factory.requirement_evaluation", run_id],
        cwd=ROOT,
        text=True,
    ).strip()
    report = json.loads(Path(report_file).read_text())
    rulings = {row["id"]: row["rule"]["verdict"] for row in report["scenarios"]}
    assert rulings == {"SEARCH-MATCH": "linked", "SEARCH-EMPTY": "open"}, report
    match, empty = report["scenarios"]
    assert "SEARCH-MATCH" in {ref.get("scenario_id") for ref in match["rule"]["evidence"]}
    assert not empty["rule"]["evidence"]
    assert report["facts"]["inventory_source"] == "junit-scenario-ids"
    with local_boundary(handler=ComparisonBoundary, workspace=WORKSPACE) as (_, endpoint):
        comparison = compare(source, endpoint, final, 2, native=True)
    assert comparison["rule"] == report["rule"]
    assert comparison["candidate_revision"] == report["revision"]
    review_comparison.save(run_id, comparison)
    stored = call("run_review_comparisons", run_id=run_id)
    assert len(stored) == 1 and stored[0]["candidate_revision"] == report["revision"]
    assert [row["pairs"][0]["result"] for row in stored[0]["tasks"]] == [
        "behavior_improved", "score_only", "score_only", "incomplete",
    ]
    return run_id


def observation_gate(run_id, station, previous=None):
    for _ in range(360):
        store.invalidate()
        run = store.get("runs", run_id)
        if run["state"] == "stopped":
            raise RuntimeError(run.get("error") or "The product experiment was stopped.")
        gate = run.get("gate_job_id")
        if run["state"] == "awaiting_approval" and run["cursor"] == station and gate and gate != previous:
            return gate, call("run", run_id=run_id)
        time.sleep(0.5)
    raise TimeoutError(f"The experiment is not waiting at station {station}: {run_id}")


def prepare_experiment(factory):
    today = datetime.now(timezone.utc).date()
    yesterday = (today - timedelta(days=1)).isoformat()
    plan = {key: value for key, value in SCENARIO.items() if key != "observations"}
    plan.update(start=yesterday, end=yesterday)
    run_id = call("start_experiment", factory_id=factory, value=plan)["id"]
    gate, detail = observation_gate(run_id, "record")
    for action, counts in zip(("approve", "revise"), SCENARIO["observations"], strict=True):
        observation = {**counts, "source": SCENARIO["source"], "recordedAt": today.isoformat()}
        call(
            "decision",
            run_id=run_id,
            value={
                "action": action,
                "digest": detail["run"]["human_request"]["digest"],
                "feedback": json.dumps(observation),
            },
        )
        gate, detail = observation_gate(run_id, "choose", previous=gate)
    experiment = detail["experiment"]
    assert [row["evaluation"]["verdict"] for row in experiment["measurements"]] == [
        "inconclusive", "supported",
    ]
    final = detail["run"]
    assert experiment["decision"] is None
    assert final["project_id"] is None and final["branch"] is None
    assert not final.get("delivery") and not final.get("published")
    print(f"{run_id} is waiting for the owner decision after two measurements.", flush=True)
    return run_id


def main():
    if os.environ.get("WM_BASE_URL") != "http://windmill:8000":
        raise SystemExit("The demo script expects the internal Windmill service.")
    instance = json.loads((DATA / "windmill-native.json").read_text())
    if instance["workspace"] != WORKSPACE or instance["data"] != str(DATA):
        raise SystemExit("Please start the demo with demos/engine-search/run.sh seed.")
    os.environ.update(
        WM_WORKSPACE=WORKSPACE,
        WM_TOKEN=(DATA / "native-admin-token").read_text().strip(),
        FACTORY_DATA=str(DATA),
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
    )
    source = Path(tempfile.mkdtemp(prefix="synthetic-search-", dir=DATA))
    instance_id = source.name.removeprefix("synthetic-search-")
    repair_name = f"Sample factory · Search and rework · {instance_id}"
    proof_name = f"Sample factory · Requirement evidence · {instance_id}"
    with ThreadingHTTPServer(("127.0.0.1", 0), DemoModel) as model:
        model.calls = []
        server_thread = threading.Thread(target=model.serve_forever)
        server_thread.start()
        try:
            call(
                "connect_provider",
                value={
                    "name": "Synthetic test model · Search",
                    "model": "fixture",
                    "base_url": f"http://127.0.0.1:{model.server_port}/v1",
                    "api_key": "synthetic",
                },
            )
            repair = connect(project(source, "repair", True), repair_name)
            prior_run, run_id = repair_run(repair)
            proof = connect(project(source, "proof", False), proof_name)
            proof_run = requirements_run(proof, source)
            experiment_run = prepare_experiment(repair)
        finally:
            model.shutdown()
            server_thread.join()
    assert {"empty_state", "verify", "rework"}.isdisjoint(model.calls)
    experiment_test = DATA / "experiment-test" / "experiment.json"
    experiment_test.parent.mkdir(exist_ok=True)
    experiment_test.write_text(json.dumps({
        "name": repair_name,
        "url": f"/?fabrik={repair}&view=runs",
        "scenario": SCENARIO,
    }, ensure_ascii=False, indent=2) + "\n")
    paths = {
        "Check station in the designer": f"/?fabrik={repair}&view=design",
        "Check station and rework": f"/?run={run_id}",
        "Earlier attempt": f"/?run={prior_run}",
        "Requirement evidence": f"/?run={proof_run}",
        "Compare review variants": f"/?run={proof_run}",
        "Decide product experiment": f"/?run={experiment_run}",
    }
    pending = source / "links.json"
    names = {"repair": repair_name, "proof": proof_name}
    pending.write_text(json.dumps({"paths": paths, "names": names}, ensure_ascii=False, indent=2) + "\n")
    pending.replace(DATA / "links.json")


if __name__ == "__main__":
    main()

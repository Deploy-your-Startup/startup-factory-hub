"""Generate real Windmill visits and a requirement report for the synthetic search demos."""

import json
import os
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

from engine_check import SearchModel, call, complete, connect, make_repo, until  # noqa: E402
from prepare_experiment_demo import SCENARIO  # noqa: E402
from windmill_factory import store  # noqa: E402
from windmill_factory.factory_config import parse  # noqa: E402

DATA = Path("/factory-data")
WORKSPACE = "factory-engine-search"
SPECIFICATION = """# Suche

### Requirement: Passende Suchergebnisse anzeigen

#### Scenario: SEARCH-MATCH — Passender Eintrag
- GIVEN die Suche enthält Apfel und Birne
- WHEN ich nach Apfel suche
- THEN zeigt die Suche nur Apfel

#### Scenario: SEARCH-EMPTY — Verständlicher Hinweis bei null Treffern
- GIVEN die Suche enthält Apfel und Birne
- WHEN ich nach Pflaume suche
- THEN zeigt die Suche „Keine Treffer“
"""
CHECK_SEARCH = """from pathlib import Path

from search import search

assert search("apf") == (["Apfel"], "")
Path("results.xml").write_text(
    '<testsuite tests="1" failures="0" errors="0" skipped="0">'
    '<testcase name="matching entries"><properties>'
    '<property name="factory.scenario" value="SEARCH-MATCH"/>'
    '</properties></testcase></testsuite>',
    encoding="utf-8",
)
"""


class DemoModel(SearchModel):
    def respond(self, answer, responses, anthropic):
        content = answer.get("content") or ""
        if content.startswith("{"):
            result = json.loads(answer["content"])
            if "documents" in result:
                result["documents"]["specs/feature/spec.md"] = SPECIFICATION
                answer["content"] = json.dumps(result)
        return super().respond(answer, responses, anthropic)


def project(parent, name, extra_check):
    repo = make_repo(parent, name)
    config_path = repo / "factory.yaml"
    config = parse(config_path.read_text())
    line = config["workflows"]["feature"]
    line["publish"] = {"mode": "local", "automatic": False}
    if not extra_check:
        line["stations"].pop("empty_state")
        line["stations"].pop("implement")
    config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    interface_path = repo / "startup-interface.yaml"
    interface = yaml.safe_load(interface_path.read_text())
    interface["actions"]["checks.test"]["report"] = "results.xml"
    if not extra_check:
        interface["actions"].pop("checks.empty_state")
    interface_path.write_text(yaml.safe_dump(interface, sort_keys=False), encoding="utf-8")
    (repo / ".gitignore").write_text("results.xml\n__pycache__/\n", encoding="utf-8")
    (repo / "check_search.py").write_text(CHECK_SEARCH, encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "Declare the demo JUnit test"], check=True)
    return repo


def requirements_run(factory):
    run = call("new_run", value={"factory_id": factory, "task": "Suche mit Treffern und leerem Zustand"})
    run_id = run["id"]
    pending = until(run_id, {"awaiting_approval", "stopped"})
    assert pending["state"] == "awaiting_approval", pending.get("error")
    call("decision", run_id=run_id, value={"action": "approve", "digest": pending["approval_digest"]})
    final = until(run_id, {"completed", "stopped"})
    assert final["state"] == "completed", final.get("error")
    final = until(run_id, {"completed"}, cursor="complete")
    assert not final.get("published") and not final.get("pr_url")
    report_file = subprocess.check_output(
        [sys.executable, "-B", "-m", "windmill_factory.requirement_evaluation", run_id],
        cwd=ROOT,
        text=True,
    ).strip()
    report = json.loads(Path(report_file).read_text())
    rulings = {row["id"]: row["rule"]["verdict"] for row in report["scenarios"]}
    assert rulings == {"SEARCH-MATCH": "supported", "SEARCH-EMPTY": "open"}, report
    assert report["facts"]["inventory_source"] == "junit-scenario-ids"
    return run_id


def observation_gate(run_id, station, previous=None):
    for _ in range(360):
        store.invalidate()
        run = store.get("runs", run_id)
        if run["state"] == "stopped":
            raise RuntimeError(run.get("error") or "Das Produktexperiment wurde gestoppt.")
        gate = run.get("gate_job_id")
        if run["state"] == "awaiting_approval" and run["cursor"] == station and gate and gate != previous:
            return gate, call("run", run_id=run_id)
        time.sleep(0.5)
    raise TimeoutError(f"Experiment wartet nicht auf Station {station}: {run_id}")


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
    print(f"{run_id} wartet nach zwei Messungen auf die Owner-Entscheidung.", flush=True)
    return run_id


def main():
    if os.environ.get("WM_BASE_URL") != "http://windmill:8000":
        raise SystemExit("Das Demo-Skript erwartet den internen Windmill-Dienst.")
    instance = json.loads((DATA / "windmill-native.json").read_text())
    if instance["workspace"] != WORKSPACE or instance["data"] != str(DATA):
        raise SystemExit("Bitte die Demo mit demos/engine-search/run.sh seed starten.")
    os.environ.update(
        WM_WORKSPACE=WORKSPACE,
        WM_TOKEN=(DATA / "native-admin-token").read_text().strip(),
        FACTORY_DATA=str(DATA),
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
    )
    source = Path(tempfile.mkdtemp(prefix="synthetic-search-", dir=DATA))
    instance_id = source.name.removeprefix("synthetic-search-")
    repair_name = f"Beispielfabrik · Suche und Nacharbeit · {instance_id}"
    proof_name = f"Beispielfabrik · Anforderungsnachweise · {instance_id}"
    with ThreadingHTTPServer(("127.0.0.1", 0), DemoModel) as model:
        model.calls = []
        server_thread = threading.Thread(target=model.serve_forever)
        server_thread.start()
        try:
            call(
                "connect_provider",
                value={
                    "name": "Synthetisches Testmodell · Suche",
                    "model": "fixture",
                    "base_url": f"http://127.0.0.1:{model.server_port}/v1",
                    "api_key": "synthetic",
                },
            )
            repair = connect(project(source, "repair", True), repair_name)
            run_id, _ = complete(repair, "Suchfunktion mit Nacharbeit", ["failed", "pass"])
            proof = connect(project(source, "proof", False), proof_name)
            proof_run = requirements_run(proof)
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
        "Prüfstation im Designer": f"/?fabrik={repair}&view=design",
        "Prüfstation und Nacharbeit": f"/?run={run_id}",
        "Anforderungsnachweise": f"/?run={proof_run}",
        "Produktexperiment entscheiden": f"/?run={experiment_run}",
    }
    pending = source / "links.json"
    pending.write_text(json.dumps({"paths": paths}, ensure_ascii=False, indent=2) + "\n")
    pending.replace(DATA / "links.json")


if __name__ == "__main__":
    main()

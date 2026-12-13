"""Generate real Windmill visits and a requirement report for the synthetic search demos."""

import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/native")]

from engine_check import SearchModel, call, complete, connect, make_repo, until  # noqa: E402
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
            repair = connect(project(source, "repair", True), "Beispielfabrik · Suche und Nacharbeit")
            run_id, _ = complete(repair, "Suchfunktion mit Nacharbeit", ["failed", "pass"])
            proof = connect(project(source, "proof", False), "Beispielfabrik · Anforderungsnachweise")
            proof_run = requirements_run(proof)
        finally:
            model.shutdown()
            server_thread.join()
    assert {"empty_state", "verify", "rework"}.isdisjoint(model.calls)
    paths = {
        "Prüfstation im Designer": f"/?fabrik={repair}&view=design",
        "Prüfstation und Nacharbeit": f"/?run={run_id}",
        "Anforderungsnachweise": f"/?run={proof_run}",
    }
    pending = source / "links.json"
    pending.write_text(json.dumps({"paths": paths}, ensure_ascii=False, indent=2) + "\n")
    pending.replace(DATA / "links.json")


if __name__ == "__main__":
    main()

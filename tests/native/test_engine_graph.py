"""Contract resolution and graph invariants at immutable project revisions."""

import shutil
import subprocess

import pytest
import yaml

from windmill_factory import contracts, core, factory_config, flow, line


def test_two_checks_and_renamed_stations_resolve_in_execution_order(tmp_path):
    # GIVEN two check IDs and display names declared in a different order than their routes.
    source = core.ROOT / "tests/fixtures/engine-check"
    repo = tmp_path / "search"
    shutil.copytree(source, repo)
    playbook = repo / "factory.yaml"
    document = factory_config.parse(playbook.read_text())
    stations = document["workflows"]["feature"]["stations"]
    stations["empty_state"]["on"]["pass"]["to"] = "hit_state"
    stations["hit_state"] = {
        "kind": "script",
        "role": "check",
        "label": "Treffer prüfen",
        "checks": ["checks.test"],
        "on": {"pass": {"to": "verify"}, "failed": {"to": "stop"}},
    }
    stations["implement"]["label"] = "Code schreiben"
    stations["approval"] = {"label": "Plan bestätigen"}
    playbook.write_text(yaml.safe_dump(document, sort_keys=True))
    for args in (
        ("init", "-b", "main"),
        ("add", "."),
        ("-c", "user.name=Engine", "-c", "user.email=engine@example.invalid", "commit", "-m", "Two checks"),
    ):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)
    sha = core.git(repo, "rev-parse", "HEAD")

    # WHEN resolving the pinned contract and compiling it THEN labels never select a worker or a target.
    graph, interface = contracts.resolve(repo, sha, core.FLOW)
    keys = list(graph["stations"])
    assert keys[keys.index("implement") : keys.index("verify") + 1] == [
        "implement",
        "empty_state",
        "hit_state",
        "verify",
    ]
    assert graph["stations"]["implement"]["display"]["short"] == "Code schreiben"
    assert graph["stations"]["approval"]["role"] == "approval"
    assert interface["station_actions"] == {
        "empty_state": ["checks.empty_state"],
        "hit_state": ["checks.test"],
        "verify": ["checks.test"],
    }
    dispatch = flow.definition({"flow": graph})["value"]["modules"][0]["value"]["modules"][1]["value"]
    by_id = {branch["modules"][0]["id"]: branch for branch in dispatch["branches"]}
    assert by_id["empty_state"]["summary"] == "Leeren Zustand prüfen"
    assert by_id["approval"]["modules"][0]["suspend"]["user_auth_required"]
    assert by_id["hit_state"]["modules"][0]["value"]["path"].endswith("/execute_stage")


def test_second_line_needs_no_feature_ids():
    # GIVEN a human and a script with their own roles WHEN compiling THEN both use the same dispatch.
    graph = {
        "engine": 1,
        "name": "Produktexperiment",
        "start": "observe",
        "limits": {"observations": 2},
        "stations": {
            "observe": {
                "role": "check",
                "kind": "script",
                "number": 1,
                "label": "Messung auswerten",
                "advance": "pass",
                "outcomes": ["pass", "failed"],
                "next": {"pass": "choose", "failed": "choose"},
                "retry": {},
                "checks": ["checks.measurement"],
            },
            "choose": {
                "role": "decision",
                "kind": "human",
                "number": 2,
                "label": "Weiter entscheiden",
                "advance": "approve",
                "outcomes": ["approve", "revise", "reject"],
                "next": {"approve": "complete", "revise": "observe", "reject": "stop"},
                "retry": {"revise": "observations"},
            },
        },
    }
    compiled = flow.definition({"flow": graph})
    branches = compiled["value"]["modules"][0]["value"]["modules"][1]["value"]["branches"]
    assert [branch["modules"][0]["id"] for branch in branches] == ["observe", "choose"]
    del graph["stations"]["choose"]["retry"]["revise"]
    with pytest.raises(ValueError, match="Rückweg"):
        line.validate_graph(graph)
    graph["stations"]["choose"]["next"]["revise"] = "missing"
    with pytest.raises(ValueError, match="Ziele"):
        line.validate_graph(graph)


def test_compile_rejects_bypass_of_required_approval():
    graph = line.resolve_feature(factory_config.parse(core.CONFIG_PATH.read_text()), core.FLOW)
    graph["stations"]["specify"]["next"]["pass"] = "implement"
    with pytest.raises(ValueError, match="Freigabe"):
        flow.definition({"flow": graph})


@pytest.mark.parametrize("source,outcome,target", [
    ("implement", "pass", "review"),
    ("verify", "pass", "result"),
    ("verify", "failed", "review"),
    ("review", "revise", "complete"),
])
def test_compile_rejects_incomplete_handoff(source, outcome, target):
    # GIVEN an approved feature WHEN a route skips evidence THEN no native flow is produced.
    graph = line.resolve_feature(factory_config.parse(core.CONFIG_PATH.read_text()), core.FLOW)
    graph["stations"][source]["next"][outcome] = target
    with pytest.raises(ValueError, match="Pflicht"):
        flow.definition({"flow": graph})

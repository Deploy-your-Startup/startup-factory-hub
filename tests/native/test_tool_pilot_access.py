"""Private pilot network and worker contracts."""

import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "access", Path(__file__).resolve().parents[2] / "deploy/runners/access.py"
)
access = importlib.util.module_from_spec(spec)
spec.loader.exec_module(access)


def test_pilot_flows_are_exact_and_symmetric():
    expected = {
        ("ui", "windmill", 8000), ("windmill", "db", 5432), ("windmill", "ui", 8787),
        ("control", "windmill", 8000), ("control", "db", 5432),
        ("worker", "windmill", 8000), ("worker", "db", 5432),
    }
    *rules, deny = access.policies()
    assert deny["metadata"]["name"] == "internal"
    assert deny["spec"] == {"podSelector": {}, "ingress": [], "egress": [], "policyTypes": ["Ingress", "Egress"]}
    for direction, key in [("ingress", "from"), ("egress", "to")]:
        observed = set()
        for policy in rules:
            target = policy["spec"]["podSelector"]["matchLabels"]["app"]
            for entry in policy["spec"][direction]:
                peer = entry[key][0]["podSelector"]["matchLabels"]["app"]
                port = entry["ports"][0]["port"]
                assert entry == {key: [{"podSelector": {"matchLabels": {"app": peer}}}],
                                 "ports": [{"protocol": "TCP", "port": port}]}
                observed.add((peer, target, port) if direction == "ingress" else (target, peer, port))
        assert observed == expected


def test_pilot_workers_use_different_database_accounts_and_immutable_code():
    services = {"db": "192.0.2.1", "windmill": "192.0.2.2"}
    with pytest.raises(KeyError):
        access.patch("windmill", services)
    for app in ("worker", "control"):
        pod = access.patch(app, services)["spec"]["template"]["spec"]
        assert not pod["automountServiceAccountToken"] and not pod["enableServiceLinks"]
        assert pod["dnsPolicy"] == "None" and pod["dnsConfig"] == {"nameservers": ["127.0.0.1"]}
        assert {item["hostnames"][0]: item["ip"] for item in pod["hostAliases"]} == services
        container, = pod["containers"]
        assert container["env"][0]["valueFrom"]["secretKeyRef"]["name"] == "factory-db-" + app
        assert container["securityContext"]["capabilities"] == {"drop": ["ALL"]}
        assert container["securityContext"]["readOnlyRootFilesystem"]
        assert not container["securityContext"]["allowPrivilegeEscalation"]
        assert any(m.get("readOnly") and m["subPath"] == "releases" for m in container["volumeMounts"])
        with pytest.raises(KeyError):
            access.patch(app, {})
        with pytest.raises(ValueError):
            access.patch(app, {**services, "db": "invalid"})



def test_render_only_dedicated_cluster_services():
    items = [
        {"metadata": {"namespace": "factory-hub", "name": app},
         "spec": {"type": "ClusterIP", "selector": {"app": app}, "clusterIP": f"192.0.2.{i}"}}
        for i, app in enumerate(("db", "windmill", "ui"), 1)
    ]
    profile = access.render({"items": items})
    assert set(profile["patches"]) == {"windmill", "ui", "worker", "control"}
    assert profile["policies"][-1]["metadata"]["name"] == "internal"
    for mutation in ({"type": "NodePort"}, {"selector": {"app": "different"}}, {"clusterIP": "None"}):
        with pytest.raises(ValueError):
            access.render({"items": [{**items[0], "spec": {**items[0]["spec"], **mutation}}, *items[1:]]})

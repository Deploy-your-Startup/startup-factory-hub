"""Private synthetic pilot. Render policy objects and strategic patches without reading secrets."""

import ipaddress

NAMESPACE = "factory-hub"
WORKERS = ("control", "worker")
# No generic namespace or DNS access. The controller has a separate API-only rule.
LINKS = {
    "ui": {"windmill": 8000},
    # startup factory remote status verifies the authenticated UI from the server.
    "windmill": {"db": 5432, "ui": 8787},
    "control": {"windmill": 8000, "db": 5432},
    "worker": {"windmill": 8000, "db": 5432},
    "db": {},
}


def selector(app):
    return {"matchLabels": {"app": app}}


def rule(direction, peer, port):
    return {direction: [{"podSelector": selector(peer)}], "ports": [{"protocol": "TCP", "port": port}]}


def policies():
    def policy(name, spec):
        return {
            "apiVersion": "networking.k8s.io/v1",
            "kind": "NetworkPolicy",
            "metadata": {"name": name, "namespace": NAMESPACE},
            "spec": {"policyTypes": ["Ingress", "Egress"], **spec},
        }

    for app, targets in LINKS.items():
        yield policy("access-" + app, {
            "podSelector": selector(app),
            "egress": [rule("to", peer, port) for peer, port in targets.items()],
            "ingress": [rule("from", src, dest[app]) for src, dest in LINKS.items() if app in dest],
        })
    # Replace the earlier broad pilot policy last. Kubernetes allow rules are additive.
    yield policy("internal", {"podSelector": {}, "ingress": [], "egress": []})


def patch(app, services):
    if app not in LINKS or app == "db":
        raise ValueError("Unexpected deployment")
    spec = {
        "automountServiceAccountToken": False,
        "enableServiceLinks": False,
        "dnsPolicy": "None",
        "dnsConfig": {"nameservers": ["127.0.0.1"]},
        "hostAliases": [
            {"ip": str(ipaddress.ip_address(services[peer])), "hostnames": [peer]} for peer in LINKS[app]
        ],
    }
    if app in WORKERS:
        secret = {"name": "factory-db-" + app, "key": "url"}
        spec["containers"] = [{
            "name": app,
            "env": [{"name": "DATABASE_URL", "valueFrom": {"secretKeyRef": secret}}],
            "securityContext": {
                "capabilities": {"drop": ["ALL"]},
                "allowPrivilegeEscalation": False,
                "readOnlyRootFilesystem": True,
                "seccompProfile": {"type": "RuntimeDefault"},
            },
            "volumeMounts": [
                {"name": "worker-temp", "mountPath": "/tmp"},
                {"name": "factory", "mountPath": "/factory-data/releases", "subPath": "releases", "readOnly": True},
            ],
        }]
        spec["volumes"] = [{"name": "worker-temp", "emptyDir": {}}]
    return {"spec": {"template": {"spec": spec}}}



def render(service_list):
    """Render from an explicit Service inventory. No credential material or cluster client."""
    peers = {target for targets in LINKS.values() for target in targets}
    services = {}
    for item in service_list["items"]:
        name = item["metadata"]["name"]
        if name not in peers:
            continue
        service = item["spec"]
        if (item["metadata"]["namespace"] != NAMESPACE or service.get("type") != "ClusterIP"
                or service.get("selector", {}).get("app") != name or name in services):
            raise ValueError("Unexpected pilot Service")
        services[name] = service["clusterIP"]
    return {
        "patches": {app: patch(app, services) for app in LINKS if app != "db"},
        "policies": list(policies()),
    }


if __name__ == "__main__":
    import json
    import sys

    json.dump(render(json.load(sys.stdin)), sys.stdout)

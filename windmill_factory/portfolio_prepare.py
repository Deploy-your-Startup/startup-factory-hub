"""Fixed worker code. Project files and commands are read only as data."""

import hashlib
import json
import sys

import yaml


def prepare(value):
    findings = []
    raw = value["interface"]
    contract = yaml.safe_load(raw) if raw is not None else None
    if not value["brief"].strip():
        findings.append("The order is empty.")
    checks = []
    if not isinstance(contract, dict) or contract.get("version") != 1:
        findings.append("factory-interface.yaml is missing or has no supported version.")
    else:
        actions = contract.get("actions")
        for name, action in actions.items() if isinstance(actions, dict) else []:
            argv = action.get("argv") if isinstance(action, dict) else None
            if isinstance(name, str) and name.startswith("checks."):
                if isinstance(argv, list) and argv and all(isinstance(a, str) and a for a in argv):
                    checks.append(name)
                else:
                    findings.append(f"Invalid argument list for {name}.")
        if not checks:
            findings.append("The interface contains no executable checks.* entry.")
        if "testing.review-policy" not in value["resources"]:
            findings.append("The test policy is missing at the selected Git revision.")
    return {
        "outcome": "failed" if findings else "ready",
        "findings": findings,
        "checks": checks,
        "revision": value["revision"],
        "playbook_sha256": value["playbook_sha256"],
        "brief_sha256": hashlib.sha256(value["brief"].encode()).hexdigest(),
    }


if __name__ == "__main__":
    with open("result.json", "w") as out:
        json.dump(prepare(json.loads(sys.argv[1])), out)

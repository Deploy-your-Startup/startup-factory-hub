"""Generate just the executable entry and resolve its outgoing edge in Windmill."""

import json
from pathlib import Path

from windmill_factory.flow import branch, js


def script(key, title, source, argument):
    return {
        "id": key,
        "summary": title,
        "value": {
            "type": "rawscript",
            "language": "bash",
            "tag": "factory-control",
            "content": 'payload="$1"\n' + source,
            "input_transforms": {"payload": js(argument)},
        },
    }


def preview(line, args):
    entry = line["stations"][line["entry"]]
    if entry["uses"] != "feature.prepare" or set(entry["on"]) != {"ready", "failed"}:
        raise ValueError("Pilot expects feature.prepare with ready and failed exits")
    code = Path(__file__).with_name("portfolio_prepare.py").read_text()
    prepare = script(
        "prepare",
        entry["label"],
        "python - \"$payload\" <<'PYCODE'\n" + code + "\nPYCODE",
        "JSON.stringify(flow_input)",
    )
    routes = {}
    for outcome, edge in entry["on"].items():
        target = line["stations"][edge["to"]]
        receipt = {
            "station": line["entry"],
            "next": edge["to"],
            "uses": target["uses"],
            "artifact": edge.get("artifact"),
        }
        routes[outcome] = script(
            "route_" + outcome,
            target["label"],
            "printf '%s' \"$payload\" > result.json",
            "JSON.stringify({...results.prepare, ..." + json.dumps(receipt) + "})",
        )
    route = branch(
        "route", [("results.prepare.outcome === 'ready'", "ready", [routes["ready"]])], [routes["failed"]]
    )
    return {"value": {"modules": [prepare, route]}, "path": "f/factory/portfolio_preflight", "args": args}

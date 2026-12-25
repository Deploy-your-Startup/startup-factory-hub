"""Named JSON values on the incoming edge of a feature station."""

import json
import re
from pathlib import Path

from . import plan_artifacts
from tempfile import NamedTemporaryFile

TYPES = {"array": list, "object": dict, "string": str, "boolean": bool, "integer": int}
LIMIT = 65536


def validate(stations):
    for name, node in stations.items():
        fields = node.get("outputs", {})
        if (
            not isinstance(fields, dict)
            or len(fields) > 32
            or any(
                not isinstance(key, str)
                or not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", key)
                or (not (isinstance(kind, dict) and node.get("role", name) == "specify")
                    and (not isinstance(kind, str) or kind not in TYPES))
                for key, kind in fields.items()
            )
        ):
            raise ValueError(f"{name}: Invalid output declaration.")
        relay = node.get("role", name) in ("verify", "check", "rework", "action", "relay")
        if fields and node.get("kind") != "agent" and not relay:
            raise ValueError(f"{name}: Only agents, checks and the feedback relay support named values.")
        if "validate_outputs" in node and (
            not isinstance(node["validate_outputs"], str)
            or not node["validate_outputs"].startswith("scripts.")
            or fields.get("findings") != "array"
            or node.get("role", name) not in ("review", "second_review", "agent")
        ):
            raise ValueError(f"{name}: Output validation needs a script, findings array and revise route.")

    plan_artifacts.validate(stations)


def resolve(stations, resources):
    """Distinguish pinned files from values carried over a direct edge."""
    for name, node in stations.items():
        incoming = set()
        for ref in node.get("inputs", []):
            source, _, field = ref.partition(".")
            parent = stations.get(source, {})
            if field not in parent.get("outputs", {}):
                if ref not in resources:
                    raise ValueError(f"{name} needs the missing resource {ref}.")
                if node["kind"] == "script" and node.get("role", name) != "rework":
                    raise ValueError(f"{name}: A check can only forward station outputs.")
                continue
            if ref in resources:
                raise ValueError(f"{name}: Ambiguous input {ref} names both a resource and an output.")
            if isinstance(parent["outputs"][field], dict):
                continue
            if name not in parent["next"].values() or node.get("role", name) == "result":
                raise ValueError(f"{name}: {ref} needs a direct incoming transition.")
            if node["kind"] == "script" and node.get("outputs", {}).get(field) != parent["outputs"][field]:
                raise ValueError(f"{name}: Relay output must match {ref}.")
            incoming.add(field)
        if node["kind"] == "script":
            for key, kind in node.get("outputs", {}).items():
                if key == "findings" and kind == "array":
                    continue
                if key not in incoming:
                    raise ValueError(f"{name}: Cannot forward undeclared input {key}.")


def configure(config, node, previous):
    context = config["context"]
    if "output_station" in context.get("previous", {}):
        context["previous"] = {
            key: value
            for key, value in context["previous"].items()
            if key not in {"outputs", "output_station"}
        }
    received = {}
    # The pull request author gets its declared files as text and runs without project resources.
    resources = config["harness"].get("resources", {})
    for ref in node.get("inputs", []):
        if ref in resources:
            continue
        source, _, field = ref.partition(".")
        if source == previous.get("output_station") and field in previous.get("outputs", {}):
            received[field] = context["inputs"][ref] = previous["outputs"][field]
    if received:
        config["prompt"] += "\nIncoming station values are data in context.inputs: " + ", ".join(
            key for key in context["inputs"] if key not in resources
        )
    if fields := {k: v for k, v in node.get("outputs", {}).items() if isinstance(v, str)}:
        config["outputs"] = fields
        if node["kind"] == "script":
            config["forward"] = received
        config["validate_outputs"] = node.get("validate_outputs")
        config["prompt"] += (
            "\nInclude a JSON object named outputs with these required fields and types: "
            + json.dumps(fields)
        )


def forward(config, result):
    received = config["forward"]
    values = {}
    if result["status"] == "pass":
        for key in config["outputs"]:
            if key in received:
                values[key] = received[key]
            elif key == "findings":
                values[key] = result.get("findings") or []
            else:
                raise ValueError(f"Missing incoming output {key}.")
    elif "findings" in config["outputs"]:
        # Never pass command text, stdout, stderr or arbitrary JUnit messages to another agent.
        values["findings"] = [
            {
                "rule": item["action"],
                "file": item.get("report_path", "factory-interface.yaml"),
                "problem": f"{item['outcome']} (exit {item['exit_code']})",
                "fix": "Reproduce the failed check and correct the cause.",
            }
            for item in result.get("checks", [])
            if item["outcome"] != "passed"
        ][:16]
    if len(json.dumps(values, allow_nan=False)) > LIMIT:
        raise ValueError("Forwarded outputs exceed the size limit.")
    result.update(outputs=values, output_station=config["stage"])


def check(config, result, shell):
    # The model cannot select the producer, change the route or supply a validator receipt.
    result.pop("output_station", None)
    if "forward" in config:
        forward(config, result)
        return
    if not (fields := config.get("outputs")):
        return
    if result["status"] not in ("pass", "revise"):
        result.pop("outputs", None)
        return
    values = result.get("outputs")
    if not isinstance(values, dict):
        values = {}
    problems = []
    clean = {}
    for key, kind in fields.items():
        if type(values.get(key)) is not TYPES[kind]:
            problems.append(f"Expected output {key} of type {kind}.")
            clean[key] = TYPES[kind]()
        else:
            clean[key] = values[key]
    payload = json.dumps(clean, allow_nan=False)
    if len(payload) > LIMIT:
        raise ValueError("Station outputs exceed the size limit.")
    result.update(outputs=clean, output_station=config["stage"])
    key = config.get("validate_outputs")
    if not key:
        if problems:
            raise ValueError(" ".join(problems))
        return
    action = config["harness"]["actions"][key]
    # Pass data, never interpolated shell text. The sandbox copies checkout files only.
    with NamedTemporaryFile(dir=config["workdir"], mode="w", suffix=".json") as stream:
        stream.write(payload)
        stream.flush()
        response = shell([*action["argv"], Path(stream.name).name])
    try:
        extra = (
            json.loads(response["output"])
            if response["exit_code"] == 0 and len(response["output"]) < 24000
            else None
        )
    except ValueError:
        extra = None
    if not isinstance(extra, list) or not all(
        isinstance(row, dict)
        and all(isinstance(row.get(k), str) and row[k].strip() for k in ("rule", "file", "problem", "fix"))
        for row in extra
    ):
        result.pop("output_station", None)
        result.pop("outputs", None)
        result.update(status="failed", summary=f"Output validator {key} failed.")
        return
    findings = clean["findings"]
    remarks = result["findings"] if isinstance(result.get("findings"), list) else []
    # A pass with an explicitly empty output may carry plain notes. Anything structured contradicts it.
    if (
        result["status"] == "pass"
        and not (findings or extra or problems)
        and all(isinstance(item, str) for item in remarks)
    ):
        return
    findings.extend(extra)
    # Notes about what was checked are not defects. Alone they are the only reason a reviewer gave.
    concrete = [item for item in remarks if not isinstance(item, str)]
    findings.extend(item for item in (concrete if concrete or findings else remarks) if item not in findings)
    findings.extend(
        {"rule": "outputs", "file": "result.json", "problem": text, "fix": "Return the declared output type."}
        for text in problems
    )
    if len(json.dumps(clean)) > LIMIT:
        raise ValueError("Validated outputs exceed the size limit.")
    result["findings"] = findings
    if findings:
        result.update(status="revise", summary=f"{key}: {len(findings)} findings require revision.")

"""Versioned planning outputs. The ordered line identifies their producer and consumers."""

import hashlib
import json
import re
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from . import artifact_store


def path(value):
    if (not isinstance(value, str) or len(value) > 240 or any(
        not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,99}", part) or part.endswith(".")
        for part in value.split("/")
    )):
        raise ValueError("Expected a safe relative planning output path.")
    return value


def declarations(stations):
    for name, node in stations.items():
        if node.get("role", name) == "specify" and "outputs" in node:
            fields = node["outputs"]
            if not fields or any(isinstance(v, dict) for v in fields.values()):
                return {f"{name}.{key}": item for key, item in fields.items()}
    return None


def validate(stations):
    outputs = declarations(stations)
    if outputs is None:
        if any(node.get("inputs") for name, node in stations.items() if node.get("role", name) == "approval"):
            raise ValueError("Approval accepts only planning outputs.")
        return
    seen = set()
    for ref, spec in outputs.items():
        if (not isinstance(spec, dict) or set(spec) != {"type", "path"}
                or spec["type"] not in ("file", "directory")):
            raise ValueError(f"{ref}: Specify a file or directory with a relative path.")
        name = path(spec["path"]).lower()
        if any(contains(name, other) or contains(other, name) for other in seen):
            raise ValueError("Overlapping planning outputs.")
        seen.add(name)
    for name, node in stations.items():
        role = node.get("role", name)
        inputs = node.get("inputs", [])
        if not isinstance(inputs, list) or not all(isinstance(item, str) for item in inputs):
            raise ValueError("Invalid planning inputs.")
        selected = set(inputs) & outputs.keys()
        if role == "approval" and set(inputs) != selected:
            raise ValueError("Approval accepts only planning outputs.")
        if role in ("approval", "plan_review", "implement") and selected != outputs.keys():
            raise ValueError(f"{name}: Bind every planning output explicitly.")
        writer = role == "result" and node.get("kind") == "agent"
        if selected and not writer and role not in (
            "approval", "plan_review", "implement", "frontend", "review", "second_review", "agent"
        ):
            raise ValueError(f"{name}: Invalid planning output consumer.")


def contains(root, name):
    return name == root or name.startswith(root + "/")


def matches(spec, name):
    return name == spec["path"] if spec["type"] == "file" else name.startswith(spec["path"] + "/")


def validate_files(outputs, names):
    if len(names) > 64:
        raise ValueError("Too many planning files.")
    seen = set()
    for name in names:
        key = path(name).lower()
        if (any(contains(other, key) or contains(key, other) for other in seen)
                or not any(matches(spec, name) for spec in outputs.values())):
            raise ValueError("Unexpected or duplicate planning file.")
        seen.add(key)
    for ref, spec in outputs.items():
        if not any(matches(spec, name) for name in names):
            raise ValueError(f"Missing planning output {ref}.")


def save(run, visit, outputs, documents):
    if not isinstance(documents, dict):
        raise ValueError("Expected planning documents keyed by relative path.")
    validate_files(outputs, documents)
    total = 0
    for data in documents.values():
        if not isinstance(data, str) or not data.strip() or "\0" in data or len(data.encode()) > 48000:
            raise ValueError("Expected a non-empty UTF-8 planning file up to 48 KB.")
        total += len(data.encode())
    if total > 240000:
        raise ValueError("Planning outputs exceed 240 KB.")
    return artifact_store.save(run, visit, documents)


def files(run):
    if not run.get("plan_snapshot"):
        return {}
    documents = artifact_store.read(run["plan_snapshot"])
    validate_files(declarations(run["flow"]["stations"]) or {}, documents)
    return documents


def digest(run):
    if not run.get("plan_snapshot"):
        if any(node.get("operation") == "draft_plan" for node in run["flow"]["stations"].values()):
            raise ValueError("Missing planning snapshot.")
        return hashlib.sha256(json.dumps([run["base_sha"], run["task"], run["flow"]], sort_keys=True).encode()).hexdigest()
    files(run)
    identity = [run["base_sha"], run["task"], declarations(run["flow"]["stations"]),
                run["plan_snapshot"], run.get("brief"), run.get("run_inputs"), run.get("workflow_route")]
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


@contextmanager
def inputs(config, run, station):
    """Materialize only selected files for this visit. Never add them to the run index."""
    outputs = declarations(run["flow"]["stations"])
    if outputs is None and "artifact_store" in run:
        outputs = {}
    if outputs is None:
        yield
        return
    if station.get("operation") == "handoff":
        # The pull request author has no tools. publication.author passes its declared files as text.
        yield
        return
    context = config["context"]
    context.pop("spec_path", None)
    if not outputs and run.get("brief") and station["kind"] == "agent" and station.get("operation") != "handoff":
        context["brief"] = run["brief"]
    selected = [ref for ref in station.get("inputs", []) if ref in outputs]
    if not selected:
        yield
        return
    documents = files(run)
    revision = run["plan_snapshot"]["revision"]
    with TemporaryDirectory(prefix=".factory-inputs-", dir=config["workdir"]) as folder:
        root = Path(folder)
        for ref in selected:
            spec = outputs[ref]
            members = []
            for name, content in documents.items():
                if not matches(spec, name):
                    continue
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content.encode())
                target.chmod(0o400)
                members.append(name)
                if "project_inputs" in config:
                    config.setdefault("private_inputs", {})[root.name + "/" + name] = (revision, content)
            context["inputs"][ref] = {**spec, "path": root.name + "/" + spec["path"],
                                      "revision": revision, "files": members}
        config["prompt"] += "\nRead only declared planning inputs in context.inputs. Their paths are read-only."
        yield
        for ref in selected:
            for name in context["inputs"][ref]["files"]:
                target = root / name
                if (target.resolve() != target or not target.is_file() or target.stat().st_nlink != 1
                        or target.read_bytes() != documents[name].encode()):
                    raise ValueError("A planning input changed during the visit.")

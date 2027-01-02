"""Connect Windmill review jobs to the owner's local Sprowi sandbox runtime."""

import argparse
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from windmill_factory.portfolio_storage import order_key, read, save  # noqa: E402


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def measured_usage(directory, engine):
    """Use provider totals. Cache reads and reasoning are already included in Codex totals."""
    path = directory / "sandbox-output/review/events.ndjson"
    if not path.exists():
        path = directory / "sandbox-output/round-1-review/events.ndjson"
    if path.resolve() != path or not path.is_file():
        return None
    samples = []
    cumulative = None
    with path.open() as events:
        for line in events:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            message = event.get("msg") or {}
            if engine == "codex" and message.get("type") == "token_count":
                info = message.get("info") or {}
                cumulative = info.get("total_token_usage") or info
            u = event.get("usage")
            if not isinstance(u, dict):
                continue
            if engine == "codex" and event.get("type") == "turn.completed":
                samples.append((u["input_tokens"], u["output_tokens"], u.get("cached_input_tokens", 0), 0))
            if engine == "claude" and event.get("type") == "result" and not event.get("is_error"):
                cached = u.get("cache_read_input_tokens", 0)
                written = u.get("cache_creation_input_tokens", 0)
                samples = [(u["input_tokens"] + cached + written, u["output_tokens"], cached, written)]
    if not samples and cumulative and "input_tokens" in cumulative and "output_tokens" in cumulative:
        samples.append(
            (
                cumulative["input_tokens"],
                cumulative["output_tokens"],
                cumulative.get("cached_input_tokens", 0),
                0,
            )
        )
    if not samples:
        return None
    inputs, outputs, cached, written = map(sum, zip(*samples))
    return dict(input=inputs, output=outputs, cached=cached, cache_write=written, total=inputs + outputs)


def review_usage(directory, report):
    path = directory / "sandbox-output/usage.json"
    raw = read(path) if path.resolve() == path else None
    account(report, raw, measured_usage(directory, report["engine"]))


def account(report, raw, counts=None):
    from windmill_factory.usage import CATALOG, price, summary, tokens

    engine = report["engine"]
    if raw and raw.get("engine") == engine and raw.get("steps"):
        report["model"] = raw["model"]
        counts = counts or tokens(raw, engine)
        reported = raw.get("costUsd")
        if engine == "copilot" and raw.get("credits") is not None:
            report["credits"] = raw["credits"]
            reported = None
    else:
        reported = None
    # Sprowi initializes absent prices to zero.
    prices = price(CATALOG, report.get("model"), counts, reported or None)
    report["usage"] = counts or None
    report["costs"] = summary([{**(counts or {}), **prices}], CATALOG)
    report["pricing"] = {k: v for k, v in CATALOG.items() if k != "rates"}


def execute(command, args, directory, heartbeat):
    with (directory / "worker.log").open("w") as log:
        with subprocess.Popen(command, cwd=args.hub, stdout=log, stderr=log, env=dict(os.environ, SPROWI_PYTHON=sys.executable)) as process:
            while process.poll() is None:
                heartbeat.touch()
                time.sleep(1)
            if process.returncode:
                raise ValueError("Station failed")


def discover(args, request, directory, heartbeat):
    from windmill_factory.ideas import portfolio_ideas

    if "ticket" not in request:
        # The local worker admits only fresh, local research with a known focus.
        project = request["project"]
        admission = {"options": {"fresh": True}, "localBrief": request["brief"]}
        settings = request.get("settings", {})
        admission["budget"] = settings.get("budget", {})
        for key in ("engine", "model"):
            if settings.get(key):
                admission["options"][key] = settings[key]
        if project:
            admission["options"]["for"] = project
    else:
        admission = claim_ticket(args, request)
    if not shutil.which("sbx"):
        return {
            "outcome": "failed",
            "error": "Docker Sandboxes (sbx) is missing from the local worker's PATH. "
                     "Install it and sign in with sbx login.",
        }
    claimed = directory / "admission.json"
    save(claimed, admission)
    execute(["node", str(ROOT / "sprowi/station.mjs"), str(claimed)], args, directory, heartbeat)
    catalog = read(args.data / "portfolio.json") or {}
    names = [hall["name"] for hall in catalog.get("halls", [])]
    result = {"outcome": "passed", "ideas": portfolio_ideas(args.hub, names)}
    result["project"] = admission["options"].get("for", "")
    result["commit"] = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=args.hub, text=True
    ).strip()
    raw = read(directory / "admission.json.usage.json")
    if raw:
        measurement = {"engine": raw["engine"]}
        account(measurement, raw)
        result["measurement"] = measurement
    return result


def claim_ticket(args, request):
    ticket = str(UUID(request["ticket"]))
    source = ROOT / ".local/discovery-requests" / (ticket + ".json")
    admission = read(source)
    if not admission or admission["hub"] != str(args.hub) or time.time() * 1000 >= admission["expires"]:
        raise ValueError("Invalid local discovery request")
    source.unlink()
    return admission


def admit_order(args, request, directory, heartbeat):
    from pilot import playbook

    if not args.line_orders:
        return {"outcome": "failed", "error": "Connect the local worker with --line-orders."}
    project = request["project"]
    names = {row["name"] for row in yaml.safe_load((args.hub / "projects.yaml").read_bytes())["projects"]}
    if project and (not playbook.ID.fullmatch(project) or project not in names):
        raise ValueError("Unknown project")
    if request["kind"] == "discovery":
        return discover(args, request, directory, heartbeat)
    repo = args.hub / "projects/startups" / project
    if not project or repo.resolve() != repo or not (repo / ".git").exists():
        return {"outcome": "failed", "error": "The local Git checkout of the project is missing."}
    if playbook.git(repo, "status", "--porcelain").strip():
        return {"outcome": "failed", "error": "Please back up and commit local project changes first."}
    fallback = ROOT / "pilot/portfolio.yaml"
    line, inputs = playbook.inputs(repo, "HEAD", fallback.read_bytes(), request["brief"])
    if inputs["playbook_sha256"] != request["digest"]:
        return {"outcome": "failed", "error": "The playbook has changed. Please import it again."}
    order = {"title": request["title"], "line": line, "inputs": inputs}
    if request.get("settings"):
        order["settings"] = request["settings"]
    return {"outcome": "passed", "order": order, "key": order_key(order)}


def handle(args, request, directory, heartbeat):
    if time.time() >= request["expires"]:
        raise ValueError("The Windmill order has expired.")
    if request.get("kind") == "discovery" and "ticket" in request:
        return discover(args, request, directory, heartbeat)
    if request.get("kind") in {"portfolio", "discovery"}:
        return admit_order(args, request, directory, heartbeat)
    project, job = request["project"], request["job"]
    if str(UUID(job)) != job or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", project):
        raise ValueError("Invalid order.")
    path = (args.data / "portfolio-job-orders" / (job + ".json") if request.get("direct")
            else args.data / "portfolio-orders" / (project + ".json"))
    order = read(path)
    if (
        not order
        or order_key(order) != request["order_key"]
        or order["inputs"]["revision"] != request["revision"]
    ):
        raise ValueError("The prepared order has changed.")
    # Keep the exact admitted order immutable while the sandbox starts.
    staged = directory / "order.json"
    save(staged, order)
    command = [
        "node",
        str(ROOT / "scripts/sprowi-plan-review.mjs"),
        str(args.hub),
        str(directory),
        str(staged),
        project,
        job,
        args.engine,
        args.model,
    ]
    execute(command, args, directory, heartbeat)
    report = read(directory / "assessment.json")
    if not report:
        raise ValueError("Sprowi could not start the review sandbox or the model.")
    review_usage(directory, report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hub", type=Path, required=True)
    parser.add_argument("--data", type=Path, default=ROOT / ".local/compose")
    parser.add_argument("--line-orders", action="store_true", help="Accept authenticated Hub briefs")
    parser.add_argument("--engine", default="")
    parser.add_argument("--model", default="")
    args = parser.parse_args()
    args.hub, args.data = args.hub.resolve(), args.data.resolve()
    if not (args.hub / ".factory-hub/sprowi/config.default.json").is_file():
        parser.error("Please run scripts/migrate-sprowi.py first.")
    os.umask(0o077)
    queue = args.data / "portfolio-review"
    pending = queue / "requests"
    pending.mkdir(parents=True, exist_ok=True)
    heartbeat = queue / "heartbeat"
    with (queue / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.line_orders:
            from threading import Thread
            from windmill_factory.local_catalog import serve
            Thread(target=serve, args=(args.hub, args.data), daemon=True).start()
        while True:
            heartbeat.touch()
            for path in sorted(pending.glob("*.json")):
                job = str(UUID(path.stem))
                output = queue / "results" / path.name
                if not output.exists():
                    directory = args.hub / ".factory-hub/sprowi/runs/_windmill" / job
                    started = timestamp()
                    try:
                        directory.mkdir(parents=True, exist_ok=False)
                        request = read(path)
                        if request["job"] != job:
                            raise ValueError("The run ID does not match the order.")
                        result = handle(args, request, directory, heartbeat)
                    except FileExistsError:
                        result = {
                            "outcome": "failed",
                            "error": "Interrupted review order. Please check the run.",
                        }
                    except (ValueError, KeyError, OSError, TypeError, subprocess.SubprocessError, yaml.YAMLError):
                        result = {
                            "outcome": "failed",
                            "error": "Sprowi could not execute the pinned order. Check the worker log.",
                        }
                    save(output, dict(result, started=started, finished=timestamp()))
                path.unlink(missing_ok=True)
            time.sleep(1)


if __name__ == "__main__":
    main()

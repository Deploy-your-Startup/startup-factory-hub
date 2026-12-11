"""Windmill plan-review station. Host Sprowi owns the sandbox and model credentials."""

import json
import os
import sys
import tempfile
import time
from pathlib import Path
from uuid import UUID


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as handle:
        json.dump(value, handle, ensure_ascii=False)
    os.replace(handle.name, path)


def review(request, data):
    job = str(UUID(request["job"]))
    queue = data / "portfolio-review"
    worker = queue / "heartbeat"
    if not worker.exists() or time.time() - worker.stat().st_mtime > 45:
        return {"outcome": "failed", "error": "Der lokale Sprowi-Worker ist nicht verbunden."}
    write_json(queue / "requests" / (job + ".json"), {**request, "expires": time.time() + 1800})
    result = queue / "results" / (job + ".json")
    deadline = time.monotonic() + 1800
    while time.monotonic() < deadline:
        if result.exists():
            return json.loads(result.read_text())
        if time.time() - worker.stat().st_mtime > 90:
            break
        time.sleep(1)
    return {"outcome": "failed", "error": "Der Sprowi-Worker hat das Review nicht rechtzeitig zurückgegeben."}


if __name__ == "__main__":
    value = json.loads(sys.argv[1])
    receipt = value["receipt"]
    assessment = review(value["request"], Path(os.environ.get("FACTORY_DATA", "/factory-data")))
    outcome = assessment["outcome"]
    receipt.update(
        station=value["station"],
        outcome=outcome,
        next=value["edges"][outcome],
        next_label=value["labels"][value["edges"][outcome]],
        assessment=assessment,
        findings=[assessment["error"]] if assessment.get("error") else [],
    )
    write_json(Path("result.json"), receipt)

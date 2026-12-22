"""Polled board reads must not fill the Windmill database, also after an update of an existing Hub."""

import json
import os
import subprocess
import uuid
from pathlib import Path

import httpx

DATA = Path("/factory-data")
API = "http://windmill:8000/api/w/gate-test"


def request(method, path, token="native-ui-token", **options):
    response = httpx.request(
        method, API + path, headers={"Authorization": "Bearer " + (DATA / token).read_text().strip()},
        trust_env=False, timeout=60, **options,
    )
    response.raise_for_status()
    return response


def saved_answer(operation, payload):
    """Read like the local board. Return the answer that Windmill keeps afterwards."""
    job = str(uuid.uuid4())
    answer = request(
        "POST", f"/jobs/run_wait_result/p/f/factory/{operation}?job_id={job}", json={"payload": json.dumps(payload)}
    ).json()
    assert "data" in answer or "error" in answer, answer
    completed = request("GET", "/jobs_u/get/" + job).json()
    assert completed["success"] is True
    return completed["result"]


def main():
    reads = {"state": {"compact": True, "initial": True}, "run": {"run_id": "0" * 12}}
    for operation in reads:
        # GIVEN a Hub that was installed before answers were discarded
        path = "f/factory/" + operation
        script = request("GET", "/scripts/get/p/" + path, "native-admin-token").json()
        old = {key: script[key] for key in ("path", "summary", "description", "language", "content", "schema", "kind", "tag")}
        request("POST", "/scripts/create", "native-admin-token", json={**old, "parent_hash": script["hash"]})
        assert saved_answer(operation, reads[operation]), "The old version should keep its answer"
    # WHEN the same release is installed again
    subprocess.run(
        [".venv/bin/python", "scripts/install-windmill-native.py", "--workspace", "gate-test", "--data", str(DATA),
         "--base-url", "http://windmill:8000", "--password-file", str(DATA / "admin-password")],
        check=True, env={k: v for k, v in os.environ.items() if k != "WM_TOKEN"},
    )
    # THEN the reader still gets the answer, but Windmill keeps nothing
    for operation, payload in reads.items():
        assert saved_answer(operation, payload) == {}, operation
    print("Polled answers are discarded after delivery.")


if __name__ == "__main__":
    main()

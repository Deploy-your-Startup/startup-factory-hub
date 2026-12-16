"""Bind human decisions to the recorded visit and revision."""

import hashlib
import json


def decision_digest(run):
    subject = [run["id"], run["stage"], run["gate_job_id"], run["sha"]]
    return hashlib.sha256(json.dumps(subject).encode()).hexdigest()


def open_gate(run, station):
    run["stage"] = station
    run["gate_digest"] = decision_digest(run)


def recorded_digest(run):
    return run.get("gate_digest")


def stale_decision_message(run):
    return "This decision is outdated. Please reload."


def apply_decision(run, action, feedback):
    return {
        "approve": "Accepted.",
        "revise": "Revision requested: " + feedback,
        "reject": "Rejected.",
    }[action]

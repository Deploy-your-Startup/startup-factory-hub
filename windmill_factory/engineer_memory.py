"""What earlier improvements of one line found, proposed and achieved."""

import time

from . import core, line_review, store

TABLE = "engineer_memory"
LIMIT = 40


def load(key):
    return (store.get(TABLE, key) or {}).get("entries", [])


def save(key, entries):
    if entries:
        store.put(TABLE, key, {"entries": entries[-LIMIT:]})
    elif store.get(TABLE, key) is not None:
        store.delete(TABLE, key)


def remember(run, session, reply, diagnosis):
    """Record one answer. Call this while holding core.LOCK, before saving the session."""
    key = session["memory"] = line_review.key(run)
    proposal = session.get("proposal") or {}
    entries = load(key)
    own = [e for e in entries if e["session"] == session["id"]]
    earlier = own[-1] if own else None
    if earlier and not proposal and not diagnosis:
        return  # A question about the answer adds no new finding.
    entry = {
        "session": session["id"],
        "run_id": run["id"],
        "time": time.time(),
        "cause": (diagnosis or earlier or {}).get("cause"),  # The local review names none.
        "finding": ((diagnosis or {}).get("explanation") or reply)[:800],
        "changes": [c["title"][:160] for c in proposal.get("changes", [])][:12],
        "proposal_id": proposal.get("id"),
        "status": "rejected" if proposal.get("error") else "proposed" if proposal else "advice",
        "commit": None,
    }
    tried = {t.get("engineer_proposal") for t in trials()} if earlier else set()
    # A follow-up refines the open entry. Adopted and tried proposals stay on record.
    # The local review can prepare the same proposal again.
    entries = [
        e for e in entries
        if e["status"] == "adopted" or e["proposal_id"] and e["proposal_id"] in tried
        or e is not earlier and not (e["proposal_id"] and e["proposal_id"] == entry["proposal_id"])
    ]
    save(key, [*entries, entry])


def adopt(session, proposal_id):
    key = session.get("memory")
    entries = load(key) if key else []
    for entry in entries:
        if entry["session"] == session["id"] and entry["proposal_id"] == proposal_id:
            entry.update(status="adopted", commit=session.get("process_commit"))
            save(key, entries)
            return


def forget(session):
    """Deleting a conversation also removes what the line remembers from it."""
    key = session.get("memory")
    entries = load(key) if key else []
    kept = [e for e in entries if e["session"] != session["id"]]
    if len(kept) != len(entries):
        save(key, kept)


def trials():
    return [r for r in core.all_items("runs") if r.get("engineer_proposal")]


def outcome(run):
    return {"run_id": run["id"], "state": run["state"], "rework": run.get("rework"),
            "stopped_at": run.get("stage") if run["state"] == "stopped" else None}


def recall(run):
    """Newest first. Trial results come from the runs, so they are never older than the evidence."""
    entries = load(line_review.key(run))
    if not entries:
        return []
    results = {}
    for trial in sorted(trials(), key=lambda r: r["created"]):
        results.setdefault(trial["engineer_proposal"], []).append(outcome(trial))
    recalled = []
    for entry in reversed(entries):
        source = core.get("runs", entry["run_id"])
        recalled.append({
            **entry,
            "source": outcome(source) if source else None,
            "trials": results.get(entry["proposal_id"], [])[-5:] if entry["proposal_id"] else [],
        })
    return recalled

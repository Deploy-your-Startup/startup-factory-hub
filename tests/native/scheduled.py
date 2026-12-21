"""One real calendar tick with the same local Git and model boundary as native smoke."""
import time
from datetime import datetime, timedelta, timezone

from smoke import call, connected_factory, store, until


def main():
    # The internal checkpoint uses a separate native timer and never starts a model job.
    timer = store.request("GET", store.api("/schedules/get/f/factory/line_review_timer"))
    assert timer["enabled"] and timer["script_path"] == "f/factory/review_lines"
    assert call("review_lines")["updated"] >= 0
    assert call("review_lines")["updated"] == 0
    server, factory, project, _, _ = connected_factory("Timed fixture")
    # GIVEN a connected factory WHEN an invalid plan is submitted THEN no timer exists.
    slot = datetime.now(timezone.utc) + timedelta(seconds=76)
    plan = dict(line="standard", target=factory["id"], name="Weekly check", brief="Add a greeting",
                enabled=True, days=[slot.weekday()], timezone="UTC", time=slot.strftime("%H:%M"),
                model="fixture-timed", budget={"max_tokens": 1})
    operation = "line_schedules"
    invalid = call(operation, value={"op": "save", "plan": dict(plan, days=[7])}, allow_error=True)
    assert invalid["error"]["status"] == 400
    rows = call(operation, value={"op": "save", "plan": plan})
    row = next(item for item in rows if item["plan"]["target"] == factory["id"])
    key = row["id"]
    print("Timer created", row["next"], flush=True)
    assert row["next"][:16] == slot.isoformat()[:16]
    # WHEN the minute arrives without an open browser THEN a real flow reaches its own budget.
    for _ in range(50):
        time.sleep(2)
        row = next(r for r in call(operation, value={"op":"list"}) if r["id"] == key)
        if row["last"] and row["last"]["status"] != "starting":
            break
    assert row["last"] and row["last"]["status"] == "started", row
    run = until(row["last"]["run"], {"budget_paused"})
    assert run["station_providers"]["specify"]["model"] == plan["model"]
    assert run["task"] == plan["brief"] and run["project_id"] == project["id"]
    assert run["budgets"]["run"] == plan["budget"]
    payload = dict(key=key, revision=row["revision"])
    assert call("scheduled_start", **payload)["status"] == "duplicate"
    edit = dict(op="save", id=key, revision=row["revision"], plan=dict(plan, enabled=False))
    result = call(operation, value=edit)
    updated = next(r for r in result if r["id"] == key)
    assert updated["next"] is None
    assert call("scheduled_start", **payload)["status"] == "inactive"
    assert "error" in call(operation, value=edit, allow_error=True)
    assert not store.request("GET",store.api("/schedules/get/f/factory/plan_"+row["revision"]),missing=True)
    assert all(r["id"] != key for r in call(operation, value=dict(op="delete", id=key, revision=updated["revision"])))
    server.shutdown()
    print("PASS Windmill clock, model, parameters, budget, replay, pause and deletion")


if __name__ == "__main__":
    main()

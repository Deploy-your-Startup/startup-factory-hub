"""Two Git results trigger one approved integration in the native Windmill engine."""

import time

from smoke import call, connected_factory, until


def finish(run_id):
    run = until(run_id, {"awaiting_approval", "stopped", "needs_input"})
    assert run["state"] == "awaiting_approval", run.get("error")
    call("decision", run_id=run_id, value={"action": "approve", "digest": run["approval_digest"]})
    run = until(run_id, {"completed", "stopped", "needs_input"})
    assert run["state"] == "completed", run.get("error")
    return run


def main():
    server, factory, project, _, _ = connected_factory("Integration")
    scope = {"factory_id": factory["id"]}
    try:
        initial = call("read_linked_line", **scope)
        assert not initial["enabled"]
        call("edit_linked_line", **scope, value={
            "revision": initial["revision"], "enabled": True, "automatic": True,
        })
        ids = []
        for task in ("first greeting", "second greeting"):
            source = finish(call("new_run", value={**scope, "task": task})["id"])
            ids.append(source["id"])
        for _ in range(20):
            links = call("read_linked_line", **scope)
            if links["last_run_id"] or links["error"]:
                break
            time.sleep(0.5)
        assert links["last_run_id"], links
        run = finish(links["last_run_id"])
        assert [item["run_id"] for item in run["run_inputs"]] == ids
        steps = call("run", run_id=run["id"])["steps"]
        merges = [step for step in steps if step["stage"] == "merge_candidates"]
        assert len(merges) == 1 and merges[0]["result"]["conflicts"] == ["app.py"]
        assert run["delivery"]["sha"] != run["sha"]
        duplicate = call("start_linked_line", **scope, value={"run_ids": ids[::-1]})
        assert duplicate["id"] == run["id"]
        assert len(call("read_linked_line", **scope)["eligible"]) == 2
        print("PASS linked Git results, automatic trigger, approval, conflict resolution and deduplication")
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()

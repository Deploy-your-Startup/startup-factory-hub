"""Exercise both destinations of one YAML policy in real Windmill jobs."""

import time

from linked import finish
from smoke import call, connected_factory, store


OPTIONS = """    release_check:
      check: git_merge
      on:
        clean: {to: complete}
        conflict: {to: integration}
        failed: {to: stop}
"""


def route(task, scope):
    run_id = call("new_run", value={**scope, "task": task})["id"]
    finish(run_id)
    for _ in range(60):
        store.invalidate()
        run = store.get("runs", run_id)
        if decision := run.get("release_decision"):
            print(task, run_id, decision["outcome"], decision["target"], flush=True)
            return run_id, decision
        time.sleep(0.5)
    raise AssertionError("Missing release decision")


def example(conflict):
    server, factory, _, _, _ = connected_factory("Delivery check", feature_options=OPTIONS)
    scope = {"factory_id": factory["id"]}
    try:
        initial = call("read_linked_line", **scope)
        assert initial["enabled"] and initial["release_check"]["check"] == "git_merge"
        first, decision = route("first greeting", scope)
        assert decision["outcome"] == "clean" and decision["target"] == "complete", decision
        second, decision = route("second greeting" if conflict else "compatible greeting", scope)
        if not conflict:
            assert decision["outcome"] == "clean" and decision["target"] == "complete", decision
            assert not call("read_linked_line", **scope)["last_run_id"]
            print("PASS compatible results finish independently", flush=True)
            return
        assert decision["outcome"] == "conflict" and decision["target"] == "integration", decision
        assert decision["conflicts"] == ["app.py"]
        run = finish(decision["run_id"])
        assert {item["run_id"] for item in run["run_inputs"]} == {first, second}
        assert "release_check" not in run["flow"] and not run.get("release_decision")
        assert call("read_linked_line", **scope)["last_run_id"] == run["id"]
        print("PASS conflict starts one approved integration with a verified delivery", flush=True)
    finally:
        server.shutdown()


if __name__ == "__main__":
    example(False)
    example(True)

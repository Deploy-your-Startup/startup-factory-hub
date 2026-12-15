"""Exercise both destinations of one YAML policy in real Windmill jobs."""

import time
from pathlib import Path

from linked import finish
from smoke import call, connected_factory, store, until


OPTIONS = """    release_check:
      check: git_merge
      on:
        clean: {to: complete}
        conflict: {to: integration}
        failed: {to: stop}
"""


STATIONS = """      result: {on: {pass: files}}
      files:
        uses: changed_files
        paths: [app.py]
        on: {matched: compare, unmatched: stop, failed: stop}
      compare:
        uses: git_merge
        on: {clean: publish, conflict: combine, failed: stop}
      combine:
        uses: workflow
        workflow: integration
        on: {completed: publish, failed: stop}
"""


NAMED = """      result: {on: {pass: handover}}
      handover:
        uses: workflow
        workflow: release
        on: {completed: publish, failed: stop}
  release:
    label: Auslieferung
    start: files
    stations:
""" + STATIONS[STATIONS.index("      files:"):]


INTEGRATION = Path(__file__).with_name("compact.yaml").read_text()


def route(task, scope):
    run_id = call("new_run", value={**scope, "task": task})["id"]
    finish(run_id)
    decision = wait_for_decision(run_id)
    print(task, run_id, decision["outcome"], decision["target"], flush=True)
    return run_id, decision


def wait_for_decision(run_id):
    # The job persists completion before the optional route receipt.
    for _ in range(60):
        store.invalidate()
        run = store.get("runs", run_id)
        if decision := run.get("release_decision"):
            return decision
        time.sleep(0.5)
    raise AssertionError("Missing release decision")


def example(conflict, *, legacy=False, named=False):
    # GIVEN a real Git project with either syntax for the same conflict policy.
    options = {"feature_options": OPTIONS} if legacy else {"station_options": NAMED + INTEGRATION if named else STATIONS}
    server, factory, _, _, _ = connected_factory("Delivery check", **options)
    scope = {"factory_id": factory["id"]}
    try:
        initial = call("read_linked_line", **scope)
        assert initial["enabled"]
        if legacy:
            assert initial["release_check"]["check"] == "git_merge"
        else:
            assert initial["routing"]["start"] == ("handover" if named else "files")
        # WHEN the first result is delivered THEN it takes the short path.
        first, decision = route("first greeting", scope)
        assert decision["outcome"] == "clean" and decision["target"] == "complete", decision
        if named:
            steps = decision["steps"]
            assert [step["outcome"] for step in steps] == ["called", "matched", "clean", "completed"]
            assert steps[1]["line"] == steps[2]["line"] == "release"
        elif not legacy:
            assert [step["station"] for step in decision["steps"]] == ["files", "compare"]
        # WHEN another verified result arrives THEN only a conflict creates a child.
        second, decision = route("second greeting" if conflict else "compatible greeting", scope)
        if not conflict:
            assert decision["outcome"] == "clean" and decision["target"] == "complete", decision
            assert not call("read_linked_line", **scope)["last_run_id"]
            print("PASS compatible results finish independently", flush=True)
            return
        assert decision["outcome"] == "conflict" and decision["target"] == "integration", decision
        assert decision["conflicts"] == ["app.py"]
        if named:
            run = until(decision["run_id"], {"completed", "stopped", "awaiting_approval", "needs_input"})
            assert run["state"] == "completed", run.get("error")
            assert [step["source"] for step in run["transitions"]] == [
                "analyze", "implement", "verify", "review", "result"
            ]
            assert not run["approved_sha"] and len(run["source_plans"]) == 2
            assert store.get("steps", run["history"][0])["result"]["conflicts"] == ["app.py"]
        else:
            run = finish(decision["run_id"])
        assert {item["run_id"] for item in run["run_inputs"]} == {first, second}
        child = store.get("runs", run["id"])
        assert not {"routing", "release_check"}.intersection(child["flow"])
        if legacy:
            assert not child.get("release_decision")
        else:
            visits = [step["station"] for step in decision["steps"]]
            assert visits == (["handover"] if named else []) + ["files", "compare", "combine"]
            if named:
                assert child["workflow_route"]["line"] == "release"
            assert child["workflow_route"]["station"] == "combine"
            receipt = wait_for_decision(child["id"])
            assert receipt["outcome"] == "completed"
            assert receipt["target"] == "complete"
        assert call("read_linked_line", **scope)["last_run_id"] == run["id"]
        print("PASS conflict starts one approved integration with a verified delivery", flush=True)
    finally:
        server.shutdown()


if __name__ == "__main__":
    example(False, legacy=True)
    example(True, legacy=True)
    example(False)
    example(True)
    example(False, named=True)
    example(True, named=True)

"""Integration with the real local model transport, worker, Git, scorer and Factory action."""

import json

import pytest

from review_comparison_demo import ComparisonBoundary, MODEL, WORKSPACE, compare
from requirement_demo import RUN, environment, local_boundary, seed
from windmill_factory import core, entry, review_comparison, store


def test_paired_search_review_has_independent_behavior_evidence(tmp_path, monkeypatch):
    # GIVEN an approved search plan and a real green Factory worker run against a local boundary
    with local_boundary(handler=ComparisonBoundary, workspace=WORKSPACE) as (boundary, endpoint):
        for key, value in environment(tmp_path, endpoint).items():
            monkeypatch.setenv(key, value)
        monkeypatch.setenv("WM_WORKSPACE", WORKSPACE)
        monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
        monkeypatch.setattr(core, "DATA", tmp_path)
        monkeypatch.setattr(core, "LOCK", store.FileLock(tmp_path / "state.lock"))
        store.invalidate()
        run = seed(tmp_path, endpoint)
        assert run["state"] == "completed" and not run["published"]
        before = json.dumps(boundary.records, sort_keys=True)
        branches = core.git(tmp_path / "source", "show-ref")
        assert entry.call("run_review_comparisons", {"run_id": RUN}) == {"data": []}

        # WHEN the same model receives each instruction twice at each fixed input commit
        report = compare(tmp_path, endpoint, run, 2)
        # A matching approval must not let another base or candidate into history.
        for key in ("base_revision", "candidate_revision", "approved_revision"):
            foreign = report | {key: "0" * 40}
            with pytest.raises(ValueError, match="(?i)candidate"):
                review_comparison.save(RUN, foreign)
        first = json.loads(review_comparison.save(RUN, report).read_text())
        folder = tmp_path / "review-comparisons" / RUN
        for key in ("base_revision", "candidate_revision"):
            (folder / (key + ".json")).write_text(json.dumps(first | {key: "0" * 40}))
        assert review_comparison.reports_for_run(RUN) == [first]
        second = json.loads(review_comparison.save(RUN, report).read_text())

        # THEN the separate action returns measured evidence, with history and no change to the run.
        assert entry.call("run_review_comparisons", {"run_id": RUN}) == {"data": [second, first]}
        assert entry.call("run_review_comparisons", {"run_id": "../search"})["error"]["status"] == 404
        assert first["id"] != second["id"]
        assert first["source"] == "synthetic-loopback" and first["model"] == MODEL
        assert first["rule"] == {"id": "requirement-evidence", "version": 2}
        assert first["score_metric"] == "passed-junit-scenario-ids"
        assert first["candidate_revision"] == run["delivery"]["sha"]
        assert first["approved_revision"] == run["approved_sha"]
        assert first["base_revision"] == run["base_sha"]
        assert json.dumps(boundary.records, sort_keys=True) == before
        assert core.git(tmp_path / "source", "show-ref") == branches
        assert not core.git(tmp_path / "candidate-deck", "remote")
        assert not core.git(tmp_path / "trials" / "behavior-1-B", "remote")

        for task in report["tasks"]:
            assert [pair["order"] for pair in task["pairs"]] == [("A", "B"), ("B", "A")]
            for arm in ("A", "B"):
                assert len({pair["arms"][arm]["final_revision"] for pair in task["pairs"]}) == 1
            for pair in task["pairs"]:
                a, b = (pair["arms"][key] for key in ("A", "B"))
                assert a["start_revision"] == b["start_revision"] == task["start_revision"]
                assert all(isolated["cost_eur"] is None and isolated["tokens"] is None for isolated in (a, b))
                assert all(isolated["duration_s"] > isolated["scorer_s"] >= 0 for isolated in (a, b))
                assert a["checks"][0]["scenario_ids"] == b["checks"][0]["scenario_ids"] == ["SEARCH-MATCH"]
                assert a["checks"][0]["revision"] == b["checks"][0]["revision"] == task["start_revision"]
                assert a["review"][0]["evidence"] == []
                if task["id"] == "unavailable":
                    assert pair["result"] == "incomplete"
                    assert a["abort"] == b["abort"] == "model_unavailable"
                    assert a["review_calls"] == b["review_calls"] == 1
                    continue
                assert a["abort"] is b["abort"] is None
                assert b["review"][0]["evidence"] == ["SEARCH-MATCH"]
                assert b["review"][0]["findings"] == [{"scenario_id": "SEARCH-EMPTY", "kind": "behavior_gap"}]
                assert b["review"][1]["evidence"] == ["SEARCH-EMPTY", "SEARCH-MATCH"]
                assert (a["score"], b["score"]) == (1, 2)
                assert a["rework_rounds"] == 0 and b["rework_rounds"] == 1
                assert b["judgments"]["SEARCH-EMPTY"]["evidence"][0]["revision"] == b["final_revision"]
                assert a["judgments"]["SEARCH-EMPTY"]["verdict"] == "open"
                assert b["judgments"]["SEARCH-EMPTY"]["verdict"] == "linked"
                assert a["behavior"]["SEARCH-MATCH"] and b["behavior"]["SEARCH-MATCH"]
                if task["id"] == "behavior":
                    assert pair["result"] == "behavior_improved"
                    assert not a["behavior"]["SEARCH-EMPTY"] and b["behavior"]["SEARCH-EMPTY"]
                    assert b["confirmed_gaps"] == 1 and b["false_alarms"] == 0
                elif task["id"] == "score-only":
                    assert pair["result"] == "score_only"
                    assert not a["behavior"]["SEARCH-EMPTY"] and not b["behavior"]["SEARCH-EMPTY"]
                    assert b["confirmed_gaps"] == 1 and b["false_alarms"] == 0
                else:
                    assert pair["result"] == "score_only"
                    assert a["behavior"]["SEARCH-EMPTY"] and b["behavior"]["SEARCH-EMPTY"]
                    assert b["confirmed_gaps"] == 0 and b["false_alarms"] == 1

        # A report is read only for a completed run with its original approval.
        # v1 examples lacked a candidate. Keep them readable without permitting new unbound writes.
        legacy = first | {"id": "historic", "rule": {"id": "requirement-evidence", "version": 1}}
        del legacy["candidate_revision"], legacy["score_metric"]
        (folder / "legacy.json").write_text(json.dumps(legacy))
        assert legacy in review_comparison.reports_for_run(RUN)
        # A conflicting start must not be hidden by a correct top-level revision or a v1 fallback.
        for index, variant in enumerate((legacy, first)):
            foreign = json.loads(json.dumps(variant))
            task = next(item for item in foreign["tasks"] if item["id"] == "behavior")
            task["pairs"][0]["arms"]["B"]["start_revision"] = "f" * 40
            assert not review_comparison.same_revisions(run, foreign, reading=True)
            task["start_revision"] = "f" * 40
            for pair in task["pairs"]:
                for arm in pair["arms"].values():
                    arm["start_revision"] = "f" * 40
            (folder / f"foreign-{index}.json").write_text(json.dumps(foreign))
            assert foreign not in review_comparison.reports_for_run(RUN)
        with pytest.raises(ValueError, match="(?i)candidate"):
            review_comparison.save(RUN, legacy)
        core.put("runs", RUN, {**run, "approved_sha": None})
        assert entry.call("run_review_comparisons", {"run_id": RUN}) == {"data": []}
        core.put("runs", RUN, {**run, "state": "running"})
        assert entry.call("run_review_comparisons", {"run_id": RUN})["error"]["status"] == 409
        store.invalidate()

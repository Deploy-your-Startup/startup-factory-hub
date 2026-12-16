"""Check the generated Windmill graph, including combinations not exercised by the live smoke run."""

import json

import pytest

from windmill_factory import core, flow


def modules(definition):
    def walk(items):
        for item in items:
            yield item
            value = item["value"]
            yield from walk(value.get("modules", []))
            for branch in value.get("branches", []):
                yield from walk(branch["modules"])
            yield from walk(value.get("default", []))

    jobs = list(walk(definition["value"]["modules"]))
    indexed = {job["id"]: job for job in jobs}
    assert len(indexed) == len(jobs), "Windmill needs unique module IDs in all branches"
    return indexed


def test_standard_run_matches_portable_definition():
    # GIVEN the default stations WHEN installed THEN the portable flow describes the same jobs.
    exported = json.loads((core.ROOT / "windmill/order.flow.json").read_text())
    assert flow.definition({"flow": core.FLOW}) == exported
    jobs = modules(exported)
    assert "feedback" not in jobs and "review_question" not in jobs
    assert "clarify_brief" in jobs and "specification_question" in jobs


@pytest.mark.parametrize("reviewers", [("review",), ("second_review",), ("review", "second_review")])
@pytest.mark.parametrize("split", [False, True])
def test_review_chain_without_plan_review(reviewers, split):
    # GIVEN no plan review WHEN compiling a feature THEN approval and every active review gate delivery.
    stations = {key: {} for key in ("specify", "approval", "implement", "verify", *reviewers)}
    if split:
        stations["frontend"] = {}
    jobs = modules(flow.definition({"flow": {"stations": stations}}))
    assert "plan_review" not in jobs
    assert jobs["after_specify"]["value"]["branches"][1]["modules"][0]["id"] == "approval"
    assert jobs["approval"]["suspend"]["user_auth_required"] is False
    assert jobs["build"]["value"]["branches"][0]["expr"].endswith(".status === 'approve'")
    assert ("frontend" in jobs) == split
    if split:
        backend_pass = jobs["after_backend"]["value"]["branches"][0]
        assert backend_pass["expr"] == "results.implement.status === 'pass'"
        assert backend_pass["modules"][0]["id"] == "frontend"
        assert (
            jobs["after_implement"]["value"]["branches"][0]["expr"]
            == "results.after_backend.status === 'pass'"
        )
    next_module = jobs["after_verify"]["value"]["branches"][0]["modules"][0]
    for reviewer in reviewers:
        assert next_module["id"] == reviewer
        assert next_module["value"]["path"] == "f/factory/execute_stage"
        passed, revise = jobs["after_" + reviewer]["value"]["branches"]
        assert passed["expr"] == f"results.{reviewer}.status === 'pass'"
        assert f"results.{reviewer}.rework < flow_input.rework" in revise["expr"]
        assert revise["modules"][0]["id"] == reviewer + "_rework"
        next_module = passed["modules"][0]
    assert next_module["id"] == "accepted"


def test_resume_rechecks_before_any_split_repair():
    # GIVEN a verified candidate WHEN resuming THEN only a later repair enters the two builders.
    stations = {"frontend": {}, "review": {}, "second_review": {"next": {"revise": "stop"}}}
    jobs = modules(flow.definition({"flow": {"stations": stations}, "resume_verify": True}))
    repair = jobs["implement"]["value"]["branches"][0]
    assert repair["expr"] == "results.iteration.rework > 0"
    assert repair["modules"][0]["id"] == "repair"
    build, skip = jobs["after_backend"]["value"]["branches"]
    assert build["modules"][0]["id"] == "frontend"
    assert skip["expr"] == "results.implement.status === 'recheck'"
    assert skip["modules"][0]["value"]["path"] == "f/factory/checkpoint"
    assert (
        "results.after_backend.status === 'recheck'"
        in jobs["after_implement"]["value"]["branches"][0]["expr"]
    )
    assert jobs["after_review"]["value"]["branches"][1]["expr"] != "false"
    assert jobs["after_second_review"]["value"]["branches"][1]["expr"] == "false"
    assert jobs["after_second_review"]["value"]["default"][0]["id"] == "second_review_failed"


def test_no_review_cannot_generate_an_executable_flow():
    # GIVEN an invalid snapshot WHEN compiling THEN there is no unchecked route to the handoff.
    with pytest.raises(ValueError, match="Review"):
        flow.definition({"flow": {"stations": {"verify": {}, "result": {}}}})

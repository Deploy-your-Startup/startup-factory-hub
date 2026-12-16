"""Flow definitions for the portable v1 example and pre-engine attempts."""

from windmill_factory.flow import branch, gate, outcome, stage, task
from windmill_factory.feature_execution import review_stages


def definition(run=None):
    # The portable example keeps the standard line. Live runs use only the pinned stations.
    stations = run["flow"]["stations"] if run is not None else {"plan_review": {}, "review": {}}
    run = run or {}
    reviews = review_stages(stations)
    deliver = run.get("flow", {}).get("publish", {}).get("mode") != "none"

    def can_retry(stage, outcome):
        return stations.get(stage, {}).get("next", {}).get(outcome) != "stop"

    after_specification = gate("approval", "approval")
    if "plan_review" in stations:
        after_specification = [
            stage("plan_review"),
            branch(
                "after_plan_review",
                [
                    (
                        "results.plan_review.status === 'questions'",
                        "Open product question back to the brief",
                        [outcome("clarify_brief", "revise")],
                    ),
                    (
                        "results.plan_review.status === 'revise'"
                        if can_retry("plan_review", "revise")
                        else "false",
                        "Revise plan",
                        [outcome("revise_plan", "revise")],
                    ),
                    ("results.plan_review.status === 'pass'", "Human approval", after_specification),
                ],
                [outcome("plan_failed", "failed")],
            ),
        ]
    planning_result = task("planning_outcome", "checkpoint", "status:results.after_specify.status")
    planning_result["stop_after_if"] = {
        "skip_if_stopped": False,
        "expr": "result.status !== 'revise' || result.revision >= flow_input.plan_revisions",
    }
    planning = {
        "id": "planning",
        "summary": "Planning, review and approval" if "plan_review" in stations else "Planning and approval",
        "value": {
            "type": "whileloopflow",
            "skip_failures": False,
            "modules": [
                stage("specify"),
                branch(
                    "after_specify",
                    [
                        (
                            "results.specify.status === 'questions'",
                            "Answer question",
                            gate("specification_question", "questions"),
                        ),
                        (
                            "results.specify.status === 'pass'",
                            "Review plan" if "plan_review" in stations else "Human approval",
                            after_specification,
                        ),
                    ],
                    [outcome("specification_failed", "failed")],
                ),
                planning_result,
            ],
        },
    }
    build_result = task("build_outcome", "checkpoint", "status:results.after_implement.status")
    build_result["stop_after_if"] = {
        "skip_if_stopped": False,
        "expr": "result.status !== 'rework' || result.rework > flow_input.rework",
    }

    def rework(id):
        return [
            stage(id, "rework"),
            branch(
                id + "_result",
                [
                    (
                        "results." + id + ".status === 'pass'",
                        "Implement again",
                        [outcome(id + "_again", "rework")],
                    )
                ],
                [outcome(id + "_failed", "failed")],
            ),
        ]

    # A pass advances to the next independent reviewer. A finding always returns to
    # the outer implementation loop, so the entire patch must be checked again.
    after_verify = [outcome("accepted", "pass")]
    for name in reversed(reviews):
        expression = f"results.{name}.status === 'revise' && results.{name}.rework < flow_input.rework"
        after_verify = [
            stage(name),
            branch(
                "after_" + name,
                [
                    (
                        f"results.{name}.status === 'pass'",
                        "Done" if name == reviews[-1] else "Second review",
                        after_verify,
                    ),
                    (
                        expression if can_retry(name, "revise") else "false",
                        "Review rework",
                        rework(name + "_rework"),
                    ),
                ],
                [outcome(name + "_failed", "failed")],
            ),
        ]

    build_start = [stage("implement")]
    if run.get("resume_verify") or run.get("resume_implementation"):
        planning = outcome("planning", "approve")
    if run.get("resume_verify"):
        # The unchanged candidate goes straight to fresh checks. A later rework still builds.
        build_start = [
            outcome("iteration", "recheck"),
            branch(
                "implement",
                [("results.iteration.rework > 0", "Rework", [stage("repair", "implement")])],
                [outcome("resume_candidate", "recheck")],
            ),
        ]
    if "frontend" in stations:
        # A resumed candidate skips both builders once, never a later repair.
        cases = [("results.implement.status === 'pass'", "Implement frontend", [stage("frontend")])]
        if run.get("resume_verify"):
            cases.append(
                (
                    "results.implement.status === 'recheck'",
                    "Check unchanged revision",
                    [outcome("resume_frontend", "recheck")],
                )
            )
        build_start.append(branch("after_backend", cases, [outcome("backend_failed", "failed")]))
    last_build = "after_backend" if "frontend" in stations else "implement"
    ready_to_verify = f"results.{last_build}.status === 'pass'"
    if run.get("resume_verify"):
        ready_to_verify += f" || results.{last_build}.status === 'recheck'"
    build_loop = {
        "id": "implementation",
        "summary": "Implementation and limited rework",
        "value": {
            "type": "whileloopflow",
            "skip_failures": False,
            "modules": [
                *build_start,
                branch(
                    "after_implement",
                    [
                        (
                            ready_to_verify,
                            "Check",
                            [
                                stage("verify"),
                                branch(
                                    "after_verify",
                                    [
                                        (
                                            "results.verify.status === 'pass'",
                                            "Review",
                                            after_verify,
                                        ),
                                        (
                                            "results.verify.error_kind !== 'environment' && results.verify.rework < flow_input.rework"
                                            if can_retry("verify", "failed")
                                            else "false",
                                            "Fix check findings",
                                            rework("verification_rework"),
                                        ),
                                    ],
                                    [outcome("environment_blocked", "failed")],
                                ),
                            ],
                        )
                    ],
                    [outcome("implementation_failed", "failed")],
                ),
                build_result,
            ],
        },
    }
    return {
        "summary": "Factory · Order to result",
        "description": "Native flow control. Direct worker execution, versioned Git handoffs and approvals.",
        "schema": {
            "type": "object",
            "required": ["run_id"],
            "properties": {
                "run_id": {"type": "string"},
                "plan_revisions": {"type": "integer", "default": 3},
                "rework": {"type": "integer", "default": 3},
                "step_seconds": {"type": "integer", "default": 900},
            },
        },
        "value": {
            "modules": [
                planning,
                branch(
                    "build",
                    [
                        (
                            "[results.planning].flat(Infinity).at(-1).status === 'approve'",
                            "Approved",
                            [build_loop],
                        )
                    ],
                    [outcome("not_approved", "failed")],
                ),
                branch(
                    "completion",
                    [
                        (
                            "[results.build].flat(Infinity).at(-1).status === 'pass'",
                            "Create result" if deliver else "Complete",
                            [stage("result")] if deliver else [outcome("finish", "completed")],
                        )
                    ],
                    [outcome("finish_stopped", "stopped")],
                ),
            ],
            "failure_module": task("failure", "fail_run", "error:error"),
        },
    }


def source_station(job_id):
    name = job_id.removesuffix("_part").removesuffix("_budget")
    return {
        "repair": "implement",
        "review_rework": "rework",
        "second_review_rework": "rework",
        "verification_rework": "rework",
        "specification_question": "specify",
    }.get(name, name)

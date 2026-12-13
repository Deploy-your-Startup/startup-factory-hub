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
                        "Offene Produktfrage zurück zum Brief",
                        [outcome("clarify_brief", "revise")],
                    ),
                    (
                        "results.plan_review.status === 'revise'"
                        if can_retry("plan_review", "revise")
                        else "false",
                        "Plan überarbeiten",
                        [outcome("revise_plan", "revise")],
                    ),
                    ("results.plan_review.status === 'pass'", "Menschliche Freigabe", after_specification),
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
        "summary": "Planung, Review und Freigabe" if "plan_review" in stations else "Planung und Freigabe",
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
                            "Rückfrage beantworten",
                            gate("specification_question", "questions"),
                        ),
                        (
                            "results.specify.status === 'pass'",
                            "Plan prüfen" if "plan_review" in stations else "Menschliche Freigabe",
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
                        "Erneut umsetzen",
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
                        "Fertig" if name == reviews[-1] else "Zweites Review",
                        after_verify,
                    ),
                    (
                        expression if can_retry(name, "revise") else "false",
                        "Review-Nacharbeit",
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
                [("results.iteration.rework > 0", "Nacharbeit", [stage("repair", "implement")])],
                [outcome("resume_candidate", "recheck")],
            ),
        ]
    if "frontend" in stations:
        # A resumed candidate skips both builders once, never a later repair.
        cases = [("results.implement.status === 'pass'", "Frontend umsetzen", [stage("frontend")])]
        if run.get("resume_verify"):
            cases.append(
                (
                    "results.implement.status === 'recheck'",
                    "Unveränderten Stand prüfen",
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
        "summary": "Umsetzung und begrenzte Nacharbeit",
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
                            "Prüfen",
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
                                            "Prüfbefunde bearbeiten",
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
        "summary": "Factory · Auftrag bis Ergebnis",
        "description": "Native Flow-Steuerung. Direkte Worker-Ausführung, versionierte Git-Übergaben und Freigaben.",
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
                            "Freigegeben",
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
                            "Ergebnis erzeugen" if deliver else "Abschließen",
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

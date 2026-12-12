"""The native Windmill flow is the only execution graph; workers never route jobs."""

import json


def js(expression):
    return {"type": "javascript", "expr": expression}


def task(id, operation, values=None, summary=None):
    payload = "{run_id:flow_input.run_id" + ("," + values if values else "") + "}"
    return {
        "id": id,
        "summary": summary or id,
        "value": {
            "type": "script",
            "path": "f/factory/" + operation,
            "input_transforms": {"payload": js("JSON.stringify(" + payload + ")")},
        },
        "timeout": js("flow_input.step_seconds || 900"),
    }


def stage(id, name=None):
    return task(id, "execute_stage", "stage:" + json.dumps(name or id))


def outcome(id, status):
    return task(id, "checkpoint", "status:" + json.dumps(status))


def branch(id, cases, default):
    return {
        "id": id,
        "value": {
            "type": "branchone",
            "branches": [
                {"expr": expr, "summary": summary, "modules": modules} for expr, summary, modules in cases
            ],
            "default": default,
        },
    }


def gate(id, kind):
    prepare = task(id, "prepare_gate", "kind:" + json.dumps(kind))
    prepare["suspend"] = {
        "required_events": 1,
        "timeout": 2592000,
        "user_auth_required": True,
        "resume_form": {
            "schema": {
                "type": "object",
                "properties": {
                    "action": {"type": "string"},
                    "digest": {"type": "string"},
                    "feedback": {"type": "string"},
                    "question_id": {"type": "string"},
                },
            }
        },
    }
    consume = task(
        id + "_decision", "consume_gate", "decision:resume,gate_job_id:results." + id + ".gate_job_id"
    )
    return [prepare, consume]


def definition(run=None):
    run = run or {}
    stations = run.get("flow", {}).get("stations", {})

    def can_retry(stage, outcome):
        return stations.get(stage, {}).get("next", {}).get(outcome) != "stop"

    planning_result = task("planning_outcome", "checkpoint", "status:results.after_specify.status")
    planning_result["stop_after_if"] = {
        "skip_if_stopped": False,
        "expr": "result.status !== 'revise' || result.revision >= flow_input.plan_revisions",
    }
    planning = {
        "id": "planning",
        "summary": "Planung, Review und Freigabe",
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
                            "Plan prüfen",
                            [
                                stage("plan_review"),
                                branch(
                                    "after_plan_review",
                                    [
                                        (
                                            "results.plan_review.status === 'questions'",
                                            "Review-Rückfrage",
                                            gate("review_question", "questions"),
                                        ),
                                        (
                                            "results.plan_review.status === 'revise'"
                                            if can_retry("plan_review", "revise")
                                            else "false",
                                            "Plan überarbeiten",
                                            [outcome("revise_plan", "revise")],
                                        ),
                                        (
                                            "results.plan_review.status === 'pass'",
                                            "Menschliche Freigabe",
                                            gate("approval", "approval"),
                                        ),
                                    ],
                                    [outcome("plan_failed", "failed")],
                                ),
                            ],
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

    build_start = [stage("implement")]
    ready_to_verify = "results.implement.status === 'pass'"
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
        ready_to_verify += " || results.implement.status === 'recheck'"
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
                                            [
                                                stage("review"),
                                                branch(
                                                    "after_review",
                                                    [
                                                        (
                                                            "results.review.status === 'pass'",
                                                            "Fertig",
                                                            [outcome("accepted", "pass")],
                                                        ),
                                                        (
                                                            "results.review.status === 'revise' && results.review.rework < flow_input.rework"
                                                            if can_retry("review", "revise")
                                                            else "false",
                                                            "Review-Nacharbeit",
                                                            rework("review_rework"),
                                                        ),
                                                    ],
                                                    [outcome("review_failed", "failed")],
                                                ),
                                            ],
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
                            "Ergebnis erzeugen",
                            [stage("result")],
                        )
                    ],
                    [stage("stop")],
                ),
                stage("feedback"),
            ],
            "failure_module": task("failure", "fail_run", "error:error"),
        },
    }


def for_run(run):
    value = definition(run)
    # Pin every referenced script for reproducible attempts, even if scripts are updated later.
    from windmill_factory import store

    hashes = (store.get("settings", "native_scripts") or {}).get("hashes", {})

    def pin(modules):
        for module in modules:
            v = module["value"]
            if v.get("path") in {"f/factory/execute_stage", "f/factory/prepare_gate"}:
                key = {
                    "repair": "implement",
                    "review_rework": "rework",
                    "verification_rework": "rework",
                    "specification_question": "specify",
                    "review_question": "plan_review",
                }.get(module["id"], module["id"])
                station = run["flow"]["stations"][key]
                if "step_seconds" in station:
                    module["timeout"] = js(str(station["step_seconds"]))
                if key == "approval" and "wait_seconds" in station:
                    module["suspend"]["timeout"] = station["wait_seconds"]
                module["summary"] = station["label"]
            if v["type"] == "script" and v["path"] in hashes:
                v["hash"] = hashes[v["path"]]
            pin(v.get("modules", []))
            pin(v.get("default", []))
            for b in v.get("branches", []):
                pin(b["modules"])

    pin(value["value"]["modules"])
    pin([value["value"]["failure_module"]])
    return value

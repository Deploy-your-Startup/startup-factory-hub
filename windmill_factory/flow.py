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


def gate(id, kind, station=None):
    values = "kind:" + json.dumps(kind)
    if station is not None:
        values += ",station:" + json.dumps(station)
    prepare = task(id, "prepare_gate", values)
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
        ("engine_human_" + id if kind == "station" else id + "_decision"),
        "consume_gate",
        "decision:resume,gate_job_id:results." + id + ".gate_job_id",
    )
    return [prepare, consume]


def review_stages(stations):
    reviews = [name for name in ("review", "second_review") if name in stations]
    if not reviews:
        raise ValueError("Mindestens ein Code-Review ist erforderlich.")
    return reviews


def definition(run=None):
    if not run or not run["flow"].get("engine"):
        from windmill_factory.legacy_flow import definition as legacy_definition

        return legacy_definition(run)
    from windmill_factory.line import validate_graph

    graph = validate_graph(run["flow"])
    cases = []
    for key, station in sorted(graph["stations"].items(), key=lambda item: item[1]["number"]):
        prefix = "engine_" + str(station["number"])
        if station["kind"] == "human":
            modules = gate(key, "station", key)
        else:
            modules = [stage(key)]
            budgets = run.get("budgets", {})
            if station["kind"] == "agent" and ("run" in budgets or key in budgets):
                modules = budget_loop(*modules, prefix=prefix, station=key)
            if "questions" in station["outcomes"] and station.get("ask_human", True):
                modules.append(
                    branch(
                        prefix + "_questions",
                        [
                            (
                                f"results.{key}.status === 'questions'",
                                "Rückfrage beantworten",
                                gate(prefix + "_reply", "questions", key),
                            )
                        ],
                        [],
                    )
                )
        modules.append(task(prefix + "_advance", "checkpoint", "status:'advance',stage:" + json.dumps(key)))
        cases.append(
            (
                "results.engine_cursor.stage === " + json.dumps(key),
                station["label"],
                modules,
            )
        )
    end = outcome("engine_end", "cursor")
    end["stop_after_if"] = {"skip_if_stopped": False, "expr": "result.finished"}
    return {
        "summary": graph["name"],
        "description": "Ausführung der gespeicherten Linie",
        "schema": flow_schema(),
        "value": {
            "modules": [
                {
                    "id": "engine_line",
                    "value": {
                        "type": "whileloopflow",
                        "skip_failures": False,
                        "modules": [
                            outcome("engine_cursor", "cursor"),
                            branch("engine_dispatch", cases, [outcome("engine_invalid", "invalid_stage")]),
                            end,
                        ],
                    },
                }
            ],
            "failure_module": task("failure", "fail_run", "error:error"),
        },
    }


def flow_schema():
    return {
        "type": "object",
        "required": ["run_id"],
        "properties": {
            "run_id": {"type": "string"},
            "plan_revisions": {"type": "integer", "default": 3},
            "rework": {"type": "integer", "default": 3},
            "step_seconds": {"type": "integer", "default": 900},
        },
    }


def budget_loop(module, prefix=None, station=None):
    """Suspend between calls, then expose the normal stage result to the original graph."""
    key = module["id"]
    prefix = prefix or key
    part = prefix + "_part"
    wait = gate(prefix + "_budget", "budget", station)
    wait[0]["suspend"]["resume_form"]["schema"]["properties"]["budgets"] = {"type": "object"}
    check = branch(
        prefix + "_limit",
        [(f"results.{part}.status === 'budget_pause'", "Budget freigeben", wait)],
        [outcome(prefix + "_done", "budget_done")],
    )
    finish = task(prefix + "_progress", "checkpoint", f"status:results.{part}.status")
    finish["stop_after_if"] = {"skip_if_stopped": False, "expr": "result.status !== 'budget_pause'"}
    return [
        {
            "id": prefix + "_metered",
            "value": {
                "type": "whileloopflow",
                "skip_failures": False,
                "modules": [{**module, "id": part}, check, finish],
            },
        },
        outcome(key, "budget_result"),
    ]


def for_run(run):
    value = definition(run)
    # Pin every referenced script for reproducible attempts, even if scripts are updated later.
    from windmill_factory import store

    hashes = (store.get("settings", "native_scripts") or {}).get("hashes", {})

    def pin(modules):
        expanded = []
        for module in modules:
            v = module["value"]
            if (
                not run["flow"].get("engine")
                and v.get("path") == "f/factory/execute_stage"
                and (run.get("budgets") or {})
            ):
                stage_key = {"repair": "implement"}.get(module["id"], module["id"])
                if run["flow"]["stations"].get(stage_key, {}).get("kind") == "agent" and (
                    "run" in run["budgets"] or stage_key in run["budgets"]
                ):
                    expanded.extend(budget_loop(module))
                    continue
            expanded.append(module)
        modules[:] = expanded
        for module in modules:
            v = module["value"]
            if v.get("path") in {"f/factory/execute_stage", "f/factory/prepare_gate"}:
                if run["flow"].get("engine"):
                    payload = v["input_transforms"]["payload"]["expr"]
                    field = "stage" if v["path"].endswith("execute_stage") else "station"
                    key = json.loads(payload.rsplit("," + field + ":", 1)[1][:-2])
                else:
                    name = module["id"].removesuffix("_part").removesuffix("_budget")
                    key = {
                        "repair": "implement",
                        "review_rework": "rework",
                        "second_review_rework": "rework",
                        "verification_rework": "rework",
                        "specification_question": "specify",
                    }.get(name, name)
                station = run["flow"]["stations"][key]
                if "step_seconds" in station:
                    module["timeout"] = js(str(station["step_seconds"]))
                if station["kind"] == "human" and "wait_seconds" in station:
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

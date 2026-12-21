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
        "user_auth_required": False,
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


def publication_steps():
    push = task("engine_push", "checkpoint", "status:'publish_pr'", "Push and open PR")
    poll = task("engine_ci_check", "checkpoint", "status:'github_ci'", "Check GitHub workflows")
    poll["stop_after_if"] = {"skip_if_stopped": False, "expr": "result.finished"}
    poll["sleep"] = {"type": "static", "value": 15}
    return [push, {"id": "engine_ci", "value": {
        "type": "whileloopflow", "skip_failures": False, "modules": [poll],
    }}]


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
            if station["kind"] == "agent" and (
                "run" in budgets or key in budgets or key in run.get("recovery", {}) or station.get("tool_policy")
            ):
                modules = budget_loop(*modules, prefix=prefix, station=key, tools=bool(station.get("tool_policy")))
            if "questions" in station["outcomes"] and station.get("ask_human", True):
                modules.append(
                    branch(
                        prefix + "_questions",
                        [
                            (
                                f"results.{key}.status === 'questions'",
                                "Answer question",
                                gate(prefix + "_reply", "questions", key),
                            )
                        ],
                        [],
                    )
                )
        modules.append(task(prefix + "_advance", "checkpoint", "status:'advance',stage:" + json.dumps(key)))
        if station.get("operation") == "handoff" and graph.get("publish", {}).get("ci"):
            modules.extend(publication_steps())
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
        "description": "Execution of the saved line",
        "schema": flow_schema(graph["limits"]),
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


def flow_schema(limits=None):
    limits = limits if limits is not None else {"plan_revisions": 3, "rework": 3, "step_seconds": 900}
    return {
        "type": "object",
        "required": ["run_id"],
        "properties": {
            "run_id": {"type": "string"},
            **{key: {"type": "integer", "default": value} for key, value in limits.items()
               if type(value) is int},
        },
    }


def budget_loop(module, prefix=None, station=None, *, tools=False):
    """Suspend between calls, then expose the normal stage result to the original graph."""
    key = module["id"]
    prefix = prefix or key
    part = prefix + "_part"
    wait = gate(prefix + "_budget", "budget", station)
    wait[0]["suspend"]["resume_form"]["schema"]["properties"]["budgets"] = {"type": "object"}
    cooldown = outcome(prefix + "_cooldown", "model_retry")
    cooldown["sleep"] = {"type": "static", "value": 10}
    check = branch(
        prefix + "_limit",
        [
            (f"results.{part}.status === 'budget_pause'", "Approve budget", wait),
            (f"results.{part}.status === 'model_retry'", "Wait for model", [cooldown]),
        ],
        [outcome(prefix + "_done", "budget_done")],
    )
    finish = task(prefix + "_progress", "checkpoint", f"status:results.{part}.status")
    finish["stop_after_if"] = {"skip_if_stopped": False, "expr": "result.status !== 'budget_pause' && result.status !== 'model_retry'"}
    if tools:
        check["value"]["branches"].append({
            "expr": f"results.{part}.status === 'tool_pause'",
            "summary": "Decide on tool request",
            "modules": gate(prefix + "_tool", "tool", station),
        })
        finish["stop_after_if"]["expr"] += " && result.status !== 'tool_pause'"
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
                and not module["id"].endswith("_part")
            ):
                from windmill_factory.legacy_flow import source_station

                stage_key = source_station(module["id"])
                candidate = run["flow"]["stations"].get(stage_key, {})
                if candidate.get("kind") == "agent" and (
                    "run" in run.get("budgets", {}) or stage_key in run.get("budgets", {}) or candidate.get("tool_policy")
                ):
                    expanded.extend(budget_loop(module, tools=bool(candidate.get("tool_policy"))))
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
                    from windmill_factory.legacy_flow import source_station

                    key = source_station(module["id"].removesuffix("_tool"))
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

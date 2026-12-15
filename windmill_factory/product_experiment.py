"""The Hub product line for manually measured experiments."""

import json
from datetime import date, datetime, timezone
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator

from windmill_factory import core, execution, factories, line
from windmill_factory.errors import ActionError

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]
Count = Annotated[int, Field(strict=True, ge=0, le=1_000_000_000)]
MEASURE = "checks.experiment_measurement"
DECISION_RULE = "experiment_observation"
GRAPH = line.validate_graph({
    "engine": 1,
    "purpose": "product_experiment",
    "storage": "records",
    "decision_rule": DECISION_RULE,
    "name": "Produktexperiment",
    "line_label": "Produktexperiment",
    "start": "record",
    "publish": {"mode": "none"},
    "limits": {"observations": 5, "rework": 0},
    "stations": {
        "record": {
            "role": "observation", "kind": "human", "number": 1, "label": "Beobachtung erfassen",
            "advance": "approve", "outcomes": ["approve", "reject"],
            "next": {"approve": "measure", "reject": "stop"},
            "display": {"icon": "draft", "short": "Erfassen", "work": "think"},
        },
        "measure": {
            "role": "measurement", "kind": "script", "number": 2, "label": "Messung auswerten",
            "advance": "pass", "outcomes": ["pass", "failed"],
            "next": {"pass": "choose", "failed": "stop"}, "checks": [MEASURE],
            "display": {"icon": "flask", "short": "Auswerten", "work": "scan"},
        },
        "choose": {
            "role": "decision", "kind": "human", "number": 3, "label": "Über Fortsetzung entscheiden",
            "advance": "approve", "outcomes": ["approve", "revise", "reject"],
            "next": {"approve": "complete", "revise": "measure", "reject": "stop"},
            "retry": {"revise": "observations"},
            "display": {"icon": "stamp", "short": "Entscheiden", "work": "stamp"},
        },
    },
})


def today():
    return datetime.now(timezone.utc).date()


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hypothesis: Text
    audience: Text
    distribution: Text
    event: Text
    source: Text
    start: date
    end: date
    minimum: Annotated[int, Field(strict=True, ge=1, le=1_000_000_000)]
    target: Annotated[int, Field(strict=True, ge=1, le=1_000_000_000)]

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.start > self.end:
            raise ValueError("Das Ende des Messzeitraums liegt vor dem Beginn.")
        return self

    def sprowi(self):
        return {
            "hypothesis": self.hypothesis,
            "audience": self.audience,
            "distribution": self.distribution,
            "window": {"start": self.start.isoformat(), "end": self.end.isoformat()},
            "primaryKpi": {
                "name": self.event, "event": self.event, "source": self.source, "unit": "count",
                "minimumSample": self.minimum, "successAtLeast": self.target, "failureBelow": self.target,
            },
        }


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    eventCount: Count
    sampleSize: Count
    source: Text
    recordedAt: date

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.eventCount > self.sampleSize:
            raise ValueError("Pro Versuch zählt höchstens eine Aktion.")
        return self


def start(factory_id, plan):
    script = core.ROOT / "sprowi/measure-experiment.mjs"
    from windmill_factory import contracts, factory_config

    with core.LOCK:
        graph = GRAPH
        factory = factories.require(factory_id)
        project = core.get("projects", factory["project_id"]) if factory.get("project_id") else None
        if project and core.mirror(project).is_dir():
            base = factory_config.validate(factory_config.read(factory_id)["content"])
            effective = contracts.describe(project, base).get("effective", {})
            if effective.get("experiment_handoff") == {"workflow": "feature"}:
                graph = GRAPH | {"experiment_handoff": {"workflow": "feature", "project_id": project["id"]}}
        return execution.start_record_run(
            factory_id, graph, {MEASURE: {"argv": ["node", str(script)]}},
            {"spec": plan.sprowi()}, plan.hypothesis, capture_output=(MEASURE,),
        )


def matches(run):
    return run and run["flow"].get("purpose") == GRAPH["purpose"]


def measurements(steps):
    results = []
    for step in steps:
        for check in (step.get("result") or {}).get("checks", []):
            if check["action"] != MEASURE or check["exit_code"] != 0:
                continue
            result = json.loads(check["output"])
            results.append({"visit_id": step["id"], **result})
    return results


def view(run, steps):
    results = measurements(steps)
    quota = GRAPH["stations"]["choose"]["retry"]["revise"]
    return {
        "spec": run["record_input"]["spec"],
        "feature_digest": approved_digest(run, steps),
        "measurements": results,
        "remaining": run["flow"]["limits"][quota] - run.get("transition_limits", {}).get(quota, 0),
        "decision": next(
            ((step["result"] or {}).get("status") for step in reversed(steps)
             if (step["result"] or {}).get("status") == "reject"
             or (step["stage"] == "choose" and (step["result"] or {}).get("status") == "approve")),
            None,
        ),
        "today": today().isoformat(),
    }


def decision_feedback(run, action, digest, feedback):
    # The engine validates the digest again when Windmill consumes the decision.
    request = core.human_request(run)
    if not request or action not in request["outcomes"] or digest != request["digest"]:
        raise ActionError(409, "Diese Experimententscheidung ist veraltet oder hier nicht möglich.")
    details = view(run, core.run_steps(run["id"]))
    first = request["station"] == "record"
    if action == "approve" and not first:
        last = details["measurements"][-1] if details["measurements"] else {}
        if last.get("evaluation", {}).get("verdict") not in {"supported", "rejected"}:
            raise ActionError(409, "Für eine Fortsetzung ist eine auswertbare Beobachtung nötig.")
    if action == "reject" or (action == "approve" and not first):
        return ""
    if details["remaining"] <= 0:
        raise ActionError(409, "Das Limit für weitere Beobachtungen ist erreicht.")
    try:
        if len(feedback) > 4000:
            raise ValueError
        observation = Observation.model_validate_json(feedback)
    except (ValidationError, ValueError):
        raise ActionError(400, "Gib Anzahl, Quelle und Datum an. Pro Versuch zählt höchstens eine Aktion.") from None
    if not date.fromisoformat(details["spec"]["window"]["end"]) <= observation.recordedAt <= today():
        raise ActionError(400, "Das Beobachtungsdatum muss zwischen Messende und heute liegen.")
    return observation.model_dump_json()


def approved_digest(run, steps):
    """Only the final supported measurement and the owner's matching approval can feed a feature."""
    from windmill_factory import human_decisions, record_execution

    if (
        run.get("state") != "completed" or run.get("cursor") != "complete"
        or run["flow"].get("experiment_handoff", {}).get("workflow") != "feature"
        or len(run["history"]) < 2
    ):
        return None
    visits = {step["id"]: step for step in steps}
    measure_id, choice_id = run["history"][-2:]
    measure, choice = visits.get(measure_id), visits.get(choice_id)
    if not measure or not choice:
        return None
    digest = human_decisions.decision_digest(run | {"stage": "choose", "gate_job_id": choice_id})
    result = measure.get("result") or {}
    approval = choice.get("result") or {}
    if (
        any(step["run_id"] != run["id"] or step["state"] != "completed" for step in (measure, choice))
        or measure["stage"] != "measure" or choice["stage"] != "choose"
        or result.get("status") != "pass" or approval.get("status") != "approve"
        or record_execution.result_digest(measure, result) != run["sha"]
        or measure["output_sha"] != run["sha"] or choice["input_sha"] != run["sha"]
        or choice["output_sha"] != run["sha"] or approval.get("digest") != digest
    ):
        return None
    evidence = measurements([measure])
    if len(evidence) == 1 and evidence[0]["evaluation"]["verdict"] == "supported":
        return digest
    return None


def start_feature(run_id, digest):
    """The owner explicitly starts one independent feature order for a successful experiment."""
    with core.LOCK:
        run = core.get("runs", run_id)
        if not matches(run) or approved_digest(run, core.run_steps(run_id)) != digest:
            raise ActionError(409, "Für diesen Stand fehlt eine erfolgreiche Messung mit bestätigter Fortsetzung.")
        factory = factories.require(run["factory_id"])
        project_id = run["flow"]["experiment_handoff"]["project_id"]
        if factory.get("project_id") != project_id:
            raise ActionError(409, "Das zugehörige Repository hat sich geändert.")
        source = {"run_id": run_id, "digest": digest}
        # Recover an interrupted response between persisting the child and linking its parent.
        child = next((item for item in core.all_items("runs") if item.get("experiment_source") == source
                      and item["factory_id"] == factory["id"] and not item.get("parent_run_id")), None)
        if child:
            feature = core.public_run(child)
        else:
            feature = core.start_run(
                project_id, run["record_input"]["spec"]["hypothesis"], factory["id"], experiment_source=source,
            )
        if run.get("feature_run_id") != feature["id"]:
            run["feature_run_id"] = feature["id"]
            core.put("runs", run_id, run)
        return feature

"""The Hub product line for manually measured experiments."""

import json
from datetime import date, datetime, timezone
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator

from windmill_factory import core, execution, line
from windmill_factory.errors import ActionError

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]
Count = Annotated[int, Field(strict=True, ge=0, le=1_000_000_000)]
MEASURE = "checks.experiment_measurement"
GRAPH = line.validate_graph({
    "engine": 1,
    "purpose": "product_experiment",
    "storage": "records",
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
        if self.target > self.minimum:
            raise ValueError("Das Ziel darf die vereinbarte Mindestzahl der Versuche nicht überschreiten.")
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
    return execution.start_record_run(
        factory_id, GRAPH, {MEASURE: {"argv": ["node", str(script)]}},
        {"spec": plan.sprowi()}, plan.hypothesis,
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

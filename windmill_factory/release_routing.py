"""Decide where a verified Git result goes before publication."""

import subprocess

from windmill_factory import core, delivery as deliveries, factories, linked_lines, publication, release_check, result_routes


MISSING_PROOF = "Valid check evidence is missing for this result."
FAILED = "The Git check could not be run for the saved delivery commits."


def retryable(run, *, scheduled=False):
    decision = run.get("release_decision") or {}
    policy = run.get("flow", {}).get("publish", {})
    return (
        decision.get("outcome") == "failed" and decision.get("target") == "stop"
        and decision.get("summary") == MISSING_PROOF
        and bool(run.get("publication_job_id")) == scheduled
        and run.get("state") == "completed" and not run.get("published") and not run.get("pr_url")
        and not run.get("engineer_source") and not run.get("workflow_route") and not run.get("run_inputs")
        and not run.get("product_review") and bool(run["flow"].get("routing"))
        and policy.get("mode") == "pull_request" and policy.get("draft") is True
        and policy.get("automatic") is True and bool(policy.get("ci"))
    )


def receipt(outcome, target, summary, **evidence):
    return {"outcome": outcome, "target": target, "summary": summary, **evidence}


def target_head(repo, target):
    ref = "refs/heads/" + target
    for row in core.git(repo, "for-each-ref", "--format=%(refname) %(objectname)", ref).splitlines():
        name, _, sha = row.partition(" ")
        if name == ref:
            return sha
    return None


def landed(repo, sha, head):
    if not head:
        return False
    result = subprocess.run(
        [
            "git",
            "--no-replace-objects",
            "-c",
            f"safe.directory={repo}",
            "-C",
            str(repo),
            "merge-base",
            "--is-ancestor",
            sha,
            head,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=30,
        check=False,
    )
    if result.returncode not in {0, 1}:
        raise ValueError(FAILED)
    return result.returncode == 0


def attempts(runs):
    latest = {}
    for item in sorted(runs, key=lambda run: (run["created"], run["id"]), reverse=True):
        latest.setdefault(factories.order_id(item), item)
    return latest


def compare_results(repo, source, latest, scope, head, consumed):
    """Check each current, unconsumed result once per distinct delivery commit."""
    factory, project, target = scope
    consumed_ids = {item["run_id"] for item in consumed}
    seen = {deliveries.proof(item) for item in (source, *consumed)}
    checked, conflicts = [], []
    for other in latest:
        delivery = other.get("delivery")
        if (
            other.get("state") != "completed"
            or other.get("run_inputs")
            or not delivery
            or other.get("base_sha") != source["base_sha"]
            or other["flow"].get("publish", {}).get("target") != target
            or other["id"] in consumed_ids
        ):
            continue
        sha = delivery.get("sha") if isinstance(delivery, dict) else None
        if not isinstance(sha, str) or not linked_lines.COMMIT.fullmatch(sha):
            raise ValueError("A delivery commit for the same target revision is invalid.")
        checked_sha = deliveries.proof(delivery)
        if checked_sha in seen:
            continue
        if landed(repo, sha, head):
            seen.add(checked_sha)
            continue
        snapshot = linked_lines.source_input(other, factory, project)
        if snapshot is None:
            raise ValueError(
                "Valid check evidence is missing for another result on the same target revision."
            )
        paths = release_check.compare(repo, source["base_sha"], source, snapshot)
        # Only a conflict justifies asking GitHub. A closed PR no longer competes for delivery.
        if paths and publication.withdrawn(other):
            continue
        checked.append(snapshot["run_id"])
        if paths:
            conflicts.append((snapshot, paths))
        seen.add(checked_sha)
    return checked, conflicts


class Delivery:
    """One validated source and the pinned inputs available under the completion lock."""

    def __init__(self, run):
        factory, project = linked_lines.target(factories.for_run(run))
        source = linked_lines.source_input(run, factory, project) if project else None
        if not source:
            raise ValueError(MISSING_PROOF)
        runs = [
            item
            for item in core.all_items("runs")
            if item.get("project_id") == project["id"] and factories.for_run(item) == factory["id"]
        ]
        latest = attempts(runs)
        if latest.pop(factories.order_id(run), {}).get("id") != run["id"]:
            raise ValueError("A newer attempt already exists for this order.")
        consumed = [item for linked in runs for item in linked.get("run_inputs", [])]
        self.existing = max(
            (item for item in runs if source in item.get("run_inputs", [])),
            key=lambda item: (item["created"], item["id"]),
            default=None,
        )
        if not self.existing and any(
            source["run_id"] == item["run_id"] or deliveries.proof(source) == deliveries.proof(item) for item in consumed
        ):
            raise ValueError("This result is already used in an integration run.")
        self.factory, self.project = factory, project
        self.repo, self.source = core.mirror(project), source
        self.target = run["flow"]["publish"]["target"]
        # A duplicate branch must not turn a held result into an eligible delivery.
        held = {
            deliveries.proof(item["delivery"]) for item in latest.values()
            if item.get("state") == "completed" and item.get("delivery")
            and item.get("base_sha") == source["base_sha"]
            and item["flow"].get("publish", {}).get("target") == self.target
            and item["flow"].get("routing") and item.get("release_decision", {}).get("target") != "complete"
        }
        if not self.existing and deliveries.proof(source) in held:
            raise ValueError("Delivery has already been held for this delivery commit.")
        self.latest = [
            item for item in latest.values()
            if not isinstance(item.get("delivery"), dict) or deliveries.proof(item["delivery"]) not in held
        ]
        self.consumed = consumed
        self.conflicts = []

    def changed_files(self, station):
        paths = release_check.changed_files(self.repo, self.source, station["paths"])
        if paths:
            return "matched", f"Changed files matching the rule: {len(paths)}.", {"matches": paths}
        return "unmatched", "No changed file matches the rule.", {"matches": []}

    def git_merge(self, station):
        if self.existing:
            # Recover a linked start when the completion was replayed before its receipt was saved.
            linked = self.existing
            partners = [item for item in linked["run_inputs"] if item != self.source]
            if len(partners) != 1 or linked["state"] == "stopped" or not linked.get("windmill_job_id"):
                raise ValueError("This result is already used in an integration run.")
            (other,) = partners
            paths = release_check.compare(self.repo, self.source["base_sha"], self.source, other)
            if not paths or station["next"]["conflict"] == "stop":
                raise ValueError("The result is already used in an integration line.")
            self.conflicts = [(other, paths)]
        else:
            checked, self.conflicts = compare_results(
                self.repo, self.source, self.latest, (self.factory, self.project, self.target),
                target_head(self.repo, self.target), self.consumed,
            )
            if not self.conflicts:
                summary = (
                    "Git found no conflicts when merging with the matching results."
                    if checked
                    else "There is no other current result to check on the same target revision."
                )
                return "clean", summary, {"partners": checked}
        evidence = {
            "conflicts": sorted({path for _, paths in self.conflicts for path in paths}),
            "partners": [other["run_id"] for other, _ in self.conflicts],
        }
        return "conflict", "Git found conflicts.", evidence

    def launch(self, workflow_route):
        ((other, _),) = self.conflicts
        if self.existing:
            if self.existing.get("workflow_route") != workflow_route:
                raise ValueError("The integration that was already started has a different handoff rule.")
            return self.existing["id"], "The integration line for these delivery commits has already been started."
        try:
            linked = linked_lines.launch(
                self.factory, self.project, linked_lines.definition(self.factory), [self.source, other],
                workflow_route=workflow_route,
            )
        except (ValueError, RuntimeError, OSError):
            raise ValueError("The integration line could not be started.") from None
        return linked["id"], "Git found conflicts and the integration line was started."


def continuation(run):
    """The child owns its terminal receipt. Its parent only records dispatch."""
    route = run["workflow_route"]
    if run["state"] == "completed" and run.get("run_inputs") and run.get("delivery"):
        outcome, target = "completed", route["next"]["completed"]
        if target not in ("stop", "complete"):
            raise ValueError("Invalid handoff rule for the integration run.")
        summary = (
            "The integration line completed successfully."
            if target == "complete" else "Delivery stays on hold after the integration, as the rule requires."
        )
    else:
        outcome, target = "failed", "stop"
        summary = "The integration line was stopped. Nothing is delivered."
    step = receipt(outcome, target, summary, station=route["station"], uses="workflow")
    if "line" in route:
        step.update(line=route["line"], workflow="integration")
    return receipt(outcome, target, summary, steps=[step])


def decide(run):
    """Visit named stations until a terminal edge, or dispatch a workflow exactly once."""
    steps = []
    generic = bool(run["flow"].get("routing"))
    evidence = {"steps": steps} if generic else {}
    current = {}
    outcome, summary = "failed", FAILED
    try:
        if "workflow_route" in run:
            return continuation(run)
        root = result_routes.graph(run["flow"])
        lines = root.get("workflows", {})
        graph, line, name = root, None, root["start"]
        current = {"station": name, "uses": graph["stations"][name]["uses"]}
        delivery = Delivery(run)
        operations = {"git_merge": delivery.git_merge, "changed_files": delivery.changed_files}
        # Named lines share this verified result. A local completion returns to
        # its caller. Only the outermost completion can authorize publication.
        callers = []
        while True:
            if name == "complete" and callers:
                graph, line, current, name = callers.pop()
                message = f"Line {current['workflow']} completed."
                if name == "stop":
                    summary = message = message + " Delivery stays on hold."
                steps.append(receipt("completed", name, message, **current))
                continue
            if name in result_routes.TERMINALS:
                if name == "complete" and delivery.existing:
                    raise ValueError("The result is already used in an integration line.")
                return receipt(outcome, name, summary, **evidence)
            station = graph["stations"][name]
            uses = station["uses"]
            current = {"station": name, "uses": uses}
            if line is not None:
                current["line"] = line
            if uses == "workflow":
                target = station["workflow"]
                if target != "integration":
                    current["workflow"] = target
                    callers.append((graph, line, current, station["next"]["completed"]))
                    steps.append(receipt("called", target, f"Line {target} called.", **current))
                    graph, line = lines[target], target
                    name = graph["start"]
                    continue
                route = result_routes.integration_route(root) if generic else None
                if line is not None:
                    current["workflow"] = target
                if len(delivery.conflicts) > 1:
                    summary = "Several results conflict. Choose the inputs for the integration manually."
                    if generic:
                        evidence.update(selection_required=True, workflow_route=route)
                    steps.append(receipt("selection_required", "stop", summary, **current))
                    return receipt("conflict", "stop", summary, **evidence)
                run_id, summary = delivery.launch(route)
                steps.append(receipt("started", "integration", summary, **current))
                return receipt("conflict", "integration", summary, run_id=run_id, **evidence)
            if uses == "action":
                from . import release_actions

                if delivery.existing:
                    raise ValueError("This delivery is already used in an integration line.")
                outcome, summary, _ = release_actions.submit(run, delivery.repo, station)
                steps.append(receipt(outcome, "pending", summary, action=station["action"], **current))
                return receipt(outcome, "pending", summary, **evidence)
            outcome, summary, details = operations[uses](station)
            name = station["next"][outcome]
            if name == "stop":
                summary += " Delivery stays on hold, as the production line requires."
            if uses == "changed_files":
                current.update(details)
            else:
                evidence.update(details)
            steps.append(receipt(outcome, name, summary, **current))
    except (KeyError, OSError, RuntimeError, TypeError, subprocess.SubprocessError):
        summary = FAILED
    except ValueError as error:
        summary = str(error)
    if current:
        steps.append(receipt("failed", "stop", summary, **current))
    return receipt("failed", "stop", summary, **evidence)

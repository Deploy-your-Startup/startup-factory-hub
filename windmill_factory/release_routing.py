"""Decide where a verified Git result goes before publication."""

import subprocess

from windmill_factory import core, factories, linked_lines, release_check


FAILED = "Die Git-Prüfung konnte für die gespeicherten Liefercommits nicht ausgeführt werden."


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


def existing_route(repo, source, runs, routes):
    """Recover a linked start when the completion was replayed before its receipt was saved."""
    incoming = [run for run in runs if any(item == source for item in run.get("run_inputs", []))]
    if not incoming:
        return None
    newest = max(incoming, key=lambda run: (run["created"], run["id"]))
    partners = [item for item in newest["run_inputs"] if item != source]
    evidence = {"run_id": newest["id"], "partners": [item["run_id"] for item in partners]}
    if len(partners) != 1 or routes["conflict"] != "integration":
        return receipt(
            "failed", "stop", "Das Ergebnis wird bereits in einer Integrationslinie verwendet.", **evidence
        )
    (other,) = partners
    paths = release_check.compare(repo, source["base_sha"], source, other)
    if paths and newest["state"] != "stopped" and newest.get("windmill_job_id"):
        return receipt(
            "conflict",
            "integration",
            "Die Integrationslinie für diese Liefercommits wurde bereits gestartet.",
            conflicts=paths,
            **evidence,
        )
    return receipt(
        "failed",
        "stop",
        "Das Ergebnis wird bereits in einem Integrationslauf verwendet. Prüfe den verknüpften Lauf.",
        **evidence,
    )


def compare_results(repo, source, latest, scope, head, consumed):
    """Check each current, unconsumed result once per distinct delivery commit."""
    factory, project, target = scope
    consumed_ids = {item["run_id"] for item in consumed}
    seen = {source["sha"], *(item["sha"] for item in consumed)}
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
            raise ValueError("Ein Liefercommit für denselben Zielstand ist ungültig.")
        if sha in seen:
            continue
        if landed(repo, sha, head):
            seen.add(sha)
            continue
        snapshot = linked_lines.source_input(other, factory, project)
        if snapshot is None:
            raise ValueError(
                "Für ein weiteres Ergebnis auf demselben Zielstand fehlt ein gültiger Prüfnachweis."
            )
        paths = release_check.compare(repo, source["base_sha"], source, snapshot)
        checked.append(snapshot["run_id"])
        if paths:
            conflicts.append((snapshot, paths))
        seen.add(sha)
    return checked, conflicts


def decide(run):
    """Compare delivery commits and optionally start an integration under the completion lock."""
    routes = run["flow"]["release_check"]["next"]
    try:
        factory, project = linked_lines.target(factories.for_run(run))
        source = linked_lines.source_input(run, factory, project) if project else None
        if not source:
            return receipt("failed", "stop", "Für dieses Ergebnis fehlt ein gültiger Prüfnachweis.")
        repo = core.mirror(project)
        runs = [
            item
            for item in core.all_items("runs")
            if item.get("project_id") == project["id"] and factories.for_run(item) == factory["id"]
        ]
        latest = attempts(runs)
        order_id = factories.order_id(run)
        if latest.pop(order_id, {}).get("id") != run["id"]:
            return receipt("failed", "stop", "Für diesen Auftrag gibt es bereits einen neueren Versuch.")
        if existing := existing_route(repo, source, runs, routes):
            return existing
        consumed = [item for linked in runs for item in linked.get("run_inputs", [])]
        if any(source["run_id"] == item["run_id"] or source["sha"] == item["sha"] for item in consumed):
            return receipt(
                "failed", "stop", "Dieses Ergebnis wird bereits in einem Integrationslauf verwendet."
            )
        target = run["flow"]["publish"]["target"]
        checked, conflicts = compare_results(
            repo, source, latest.values(), (factory, project, target), target_head(repo, target), consumed
        )
    except (KeyError, OSError, RuntimeError, TypeError, subprocess.SubprocessError):
        return receipt("failed", "stop", FAILED)
    except ValueError as error:
        return receipt("failed", "stop", str(error))
    if not conflicts:
        summary = (
            "Git hat beim Zusammenführen mit den passenden Ergebnissen keine Konflikte gefunden."
            if checked
            else "Auf demselben Zielstand liegt kein weiteres aktuelles Ergebnis zur Prüfung vor."
        )
        if routes["clean"] == "stop":
            summary += " Die Auslieferung bleibt gemäß Produktionslinie angehalten."
        return receipt("clean", routes["clean"], summary, partners=checked)
    evidence = {
        "conflicts": sorted({path for _, paths in conflicts for path in paths}),
        "partners": [other["run_id"] for other, _ in conflicts],
    }
    if routes["conflict"] == "stop" or len(conflicts) != 1:
        summary = (
            "Mehrere Ergebnisse stehen in Konflikt. Wähle die Eingaben zur Integration manuell."
            if len(conflicts) > 1
            else "Git hat Konflikte gefunden. Die Auslieferung wurde angehalten."
        )
        return receipt("conflict", "stop", summary, **evidence)
    ((other, _),) = conflicts
    try:
        linked = linked_lines.launch(factory, project, linked_lines.definition(factory), [source, other])
    except (ValueError, RuntimeError, OSError):
        return receipt("failed", "stop", "Die Integrationslinie konnte nicht gestartet werden.", **evidence)
    return receipt(
        "conflict",
        "integration",
        "Git hat Konflikte gefunden und die Integrationslinie wurde gestartet.",
        run_id=linked["id"],
        **evidence,
    )

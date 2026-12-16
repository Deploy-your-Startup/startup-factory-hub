"""Validated edits of the supported Factory configuration; existing runs retain their snapshot."""

import hashlib
import json
import re
from copy import deepcopy

import yaml

from windmill_factory import core, feature_layout as layout, result_routes, write_policy


class Conflict(ValueError):
    pass


class UniqueLoader(yaml.SafeLoader):
    pass


# YAML 1.2 boolean spelling keeps "on" and "off" as literal strings.
UniqueLoader.yaml_implicit_resolvers = {
    key: [rule for rule in rules if rule[0] != "tag:yaml.org,2002:bool"]
    for key, rules in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
UniqueLoader.add_implicit_resolver("tag:yaml.org,2002:bool", re.compile(r"^(true|false)$"), list("tf"))


def unique_mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if not isinstance(key, str) or key in result:
            raise ValueError("YAML-Schlüssel müssen eindeutig sein.")
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, unique_mapping)


def read(factory_id=None, *, mirrored=False):
    factory = core.get("factories", factory_id) if factory_id else None
    if factory_id and not factory:
        raise ValueError("Fabrik nicht gefunden.")
    content = (
        factory["config"]
        if factory and factory.get("config") is not None
        else (core.get("settings", "factory_configuration") or {}).get(
            "content", core.CONFIG_PATH.read_text()
        )
    )
    from . import process_files

    versioned = process_files.read(factory_id, mirrored=mirrored)
    if versioned:
        content = versioned["content"]
    content = upgrade_document(content)
    # The same editor draft must never follow a reconnect to a different project or commit.
    scope = [content, versioned and versioned["sources"]]
    if factory:
        project = core.get("projects", factory.get("project_id")) or {}
        scope.extend(
            [
                factory_id,
                factory.get("project_id"),
                project.get("sha"),
                project.get("contract_preview"),
            ]
        )
    revision = hashlib.sha256(json.dumps(scope).encode()).hexdigest()
    return {**(versioned or {}), "content": content, "revision": revision}


def upgrade_document(content):
    """Upgrade older editor documents for future attempts only."""
    document = parse(content)
    stations = document.get("stations", {})
    if stations.pop("stop", None) is not None:
        content = yaml.safe_dump(document, allow_unicode=True, sort_keys=False)
    if "feedback" in stations:
        template = parse(core.CONFIG_PATH.read_text())
        stations.pop("feedback")
        for key in ("specify", "plan_review", "result", "rework"):
            for group in (stations, document.get("inactive_stations", {})):
                if key not in group:
                    continue
                old = group[key]
                default = template["stations"][key]
                if key == "rework":
                    group[key] = {**default, "number": old["number"], "label": old["label"]}
                    if "inputs" in old:
                        group[key]["inputs"] = old["inputs"]
                    continue
                for event, target in list(old["next"].items()):
                    if target == "feedback":
                        del old["next"][event]
                        if event in default["next"]:
                            old["next"][event] = default["next"][event]
                if key == "specify":
                    for field in ("crew", "refinement", "draft_action"):
                        old.setdefault(field, default[field])
                if old["label"] in ("Ergebnisbranch", "Stopp im Thread"):
                    old["label"] = default["label"]
        content = yaml.safe_dump(document, allow_unicode=True, sort_keys=False)
    return content


def parse(content):
    try:
        if any(isinstance(event, yaml.AliasEvent) for event in yaml.parse(content)):
            raise ValueError("Die Konfiguration der Fabrik unterstützt keine YAML-Aliase.")
        return yaml.load(content, Loader=UniqueLoader)
    except yaml.YAMLError:
        raise ValueError("Ungültiges YAML. Bitte Einrückung und Werte prüfen.") from None


def editable_flow(document, project, stage=None):
    """Expose the active graph without copying unrelated project overrides into Hub settings."""
    from windmill_factory import contracts

    base = parse(document["content"])
    details = contracts.describe(project, base) if project else {}
    effective = details.get("effective", base)
    if stage is not None and stage not in effective["stations"]:
        raise ValueError("Die Station ist in dieser Linie nicht aktiv.")
    if effective.get("line") != base.get("line"):
        base = layout.configure(base, effective["line"], parse(core.CONFIG_PATH.read_text()))
        base["limits"]["rework"] = effective["limits"]["rework"]
    if stage is not None:
        template = parse(core.CONFIG_PATH.read_text())
        expected = layout.topology(template, layout.choices(base.get("line", {})))
        checks = layout.feature_checks(layout.canonical(base["stations"]), expected)
        resolved = effective["stations"][stage]
        if resolved.get("role") == "check" and stage not in checks:
            inherited = (details.get("harness") or {}).get("inherited_checks", [])
            canonical = layout.canonical(effective["stations"])[stage]
            checks[stage] = editable_station(canonical, inherited=stage in inherited)
            if stage in inherited:
                checks[stage]["inherit_position"] = True
            layout.install_checks(base["stations"], checks)
        base_names = layout.aliases(base["stations"])
        aliases = layout.aliases(effective["stations"])
        if handoff := effective.get("inactive_handoff"):
            aliases[layout.BUILTIN["handoff"]] = handoff
        layout.replace_aliases(base, {
            role: key for role, key in aliases.items()
            if role in base_names and key != base_names[role]
        })
    return base



def remove_missing_inherited_checks(base, missing):
    """Prepare an explicit repair without changing the saved configuration."""
    result = deepcopy(base)
    stations = result["stations"]
    expected = layout.topology(parse(core.CONFIG_PATH.read_text()), layout.choices(result.get("line", {})))
    checks = layout.feature_checks(layout.canonical(stations), expected)
    for key in missing:
        if checks[key].get("inherit_checks") is not True:
            raise ValueError(f"{key}: Keine geerbte Prüfstation.")
        del checks[key]
    layout.install_checks(stations, checks)
    return result


def edit_checks(base, project, edits):
    """Update the check chain from ordered station IDs and project-declared actions."""
    from windmill_factory import contracts

    if not isinstance(edits, list) or len(edits) > 64:
        raise ValueError("Die zusätzlichen Prüfungen müssen als geordnete Liste vorliegen.")
    try:
        effective, harness = contracts.validate_target(project, base)
    except contracts.MissingInheritedChecks as error:
        base = remove_missing_inherited_checks(base, error.checks)
        effective, harness = contracts.validate_target(project, base)
    if harness is None:
        raise ValueError("Verbinde ein Repository mit freigegebenen Prüfaktionen.")
    existing = {
        key: editable_station(station) for key, station in layout.canonical(effective["stations"]).items()
        if station.get("role") == "check"
    }
    inherited = set(harness["inherited_checks"])
    reserved = layout.RESERVED | set(base["stations"]) - existing.keys()
    base = deepcopy(base)
    stations = {}
    for entry in edits:
        if not isinstance(entry, dict) or set(entry) != {"id", "label", "checks"}:
            raise ValueError("Eine zusätzliche Prüfung braucht ID, Bezeichnung und Prüfaktionen.")
        key, label, checks = (entry[field] for field in ("id", "label", "checks"))
        if (
            not isinstance(key, str)
            or not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", key)
            or key.startswith("engine_")
            or key in reserved or key in stations
        ):
            raise ValueError(f"Ungültige oder doppelte Prüfstation: {key}")
        if not isinstance(label, str) or not 1 <= len(label.strip()) <= 100:
            raise ValueError(f"{key}: Eine kurze Bezeichnung ist erforderlich.")
        if not isinstance(checks, list) or not checks or not all(isinstance(item, str) for item in checks):
            raise ValueError(f"{key}: Wähle eine freigegebene Prüfaktion aus.")
        prior = existing.get(key, {})
        if checks != prior.get("checks"):
            if key in inherited:
                raise ValueError(f"{key}: Die Prüfaktionen aus dem Projektvertrag bleiben erforderlich.")
            for action in checks:
                if action not in harness["check_catalog"]:
                    raise ValueError(f"{key}: {action} ist keine freigegebene Prüfaktion aus dem Projektvertrag.")
        station = prior or {"role": "check", "kind": "script", "next": {"failed": layout.BUILTIN["rework"]}}
        stations[key] = {**station, "label": label.strip(), "checks": list(checks)}
        if key in inherited:
            stations[key] = editable_station(stations[key], inherited=True)
    if inherited - stations.keys():
        raise ValueError("Prüfstationen aus dem Projektvertrag bleiben erforderlich.")
    # Keep only the overrides and the ordered prefix needed to reproduce the editor's route.
    # The rest still belongs to the project, even when it appeared in the submitted list.
    project_order = {key: position for position, key in enumerate(harness["inherited_checks"])}
    suffix_position = len(project_order)
    for key in reversed(list(stations)):
        if (
            key not in inherited or key in base["stations"] or stations[key]["label"] != existing[key]["label"]
            or project_order[key] >= suffix_position
        ):
            break
        suffix_position = project_order[key]
        del stations[key]
    layout.install_checks(base["stations"], stations)
    return validate_flow(base)

def editable_station(station, key=None, graph=None, *, inherited=False):
    result = {
        key: value for key, value in deepcopy(station).items()
        if key not in {"display", "advance", "requires_approval", "grants_approval", "operation", "retry", "outcomes", "ask_human"}
    }
    if inherited:
        result.pop("setup", None)
        result.pop("checks", None)
        result["inherit_checks"] = True
    if result.get("role") != "check" and key in (None, result.get("role")):
        result.pop("role", None)
    if result["next"].get("pass") == "complete":
        if station.get("role") == "result":
            del result["next"]["pass"]
        else:
            result["next"]["pass"] = (graph or {}).get("inactive_handoff", layout.BUILTIN["handoff"])
    return result


OPTIONS = {
    "provider_id",
    "model",
    "effort",
    "budget",
    "skills",
    "available_skills",
    "tools",
    "before",
    "after",
    "crew",
    "refinement",
    "draft_action",
    "wait_seconds",
    "label",
    "instructions",
    "agent_turns",
    "step_seconds",
    "inputs",
    "checks",
    "setup",
    "acceptance",
}


def validate(content):
    return validate_flow(parse(content))


def validate_flow(value):
    baseline = parse(core.CONFIG_PATH.read_text())
    if (
        not isinstance(value, dict)
        or set(value)
        - {
            "version",
            "name",
            "start",
            "limits",
            "stations",
            "project_access",
            "resources",
            "acceptance",
            "publish",
            "line",
            "inactive_stations",
            "interface_additions",
            "workflow",
            "workflows",
            "experiment_handoff",
            "integration_workflow",
            *result_routes.KEYS,
        }
        or not {"version", "name", "start", "limits", "stations"} <= set(value)
    ):
        raise ValueError("version, name, start, limits und stations müssen erhalten bleiben.")
    if type(value["version"]) is not int or value["version"] != 1:
        raise ValueError("Die Linie benötigt Version 1 und beginnt mit der Spezifikation.")
    # Designer serialization must retain explicit opt-outs from portfolio routing.
    result_routes.merge(value, value, hub=True, keep_opt_out=True)
    if result_routes.configured(value) and isinstance(value.get("publish"), dict) and value["publish"].get("mode") == "none":
        raise ValueError("routing oder release_check benötigt eine aktive Übergabe.")
    if "workflow" in value and value["workflow"] != layout.BUILTIN:
        raise ValueError("Die verbindliche Feature-Vorlage kann hier nicht geändert werden. Ändere den Stationsnamen über das Feld label der Station im Startup.")
    if not isinstance(value["name"], str) or not 1 <= len(value["name"].strip()) <= 100:
        raise ValueError("Der Name muss zwischen 1 und 100 Zeichen haben.")
    if "resources" in value:
        if value["resources"] is None:
            raise ValueError("resources muss memory_mb und tmp_mb enthalten.")
        core.runner_resources(value["resources"])
    write_policy.validate(value.get("project_access", {}))
    for project_id in value.get("project_access", {}):
        if not core.get("projects", project_id):
            raise ValueError("Unbekanntes Projekt in project_access: " + project_id)
    if value.get("acceptance", "plan") not in ("plan", "local"):
        raise ValueError("acceptance muss plan oder local sein.")
    if "publish" in value:
        from windmill_factory import publication

        publication.validate(value["publish"])
    if "interface_additions" in value:
        from windmill_factory import contracts

        contracts.additions(value)
    limits = value["limits"]
    ranges = {
        "plan_revisions": (1, 10),
        "rework": (0, 10),
        "agent_turns": (1, 100),
        "step_seconds": (30, 3600),
    }
    from windmill_factory import budgets

    if not isinstance(limits, dict) or set(limits) - {"budget"} != set(ranges):
        raise ValueError("Die vier Ausführungslimits müssen erhalten bleiben.")
    budgets.validate(limits.get("budget", {}))
    for key, (low, high) in ranges.items():
        if type(limits[key]) is not int or not low <= limits[key] <= high:
            raise ValueError(f"{key} muss eine ganze Zahl zwischen {low} und {high} sein.")
    options = layout.choices(value.get("line", {}))
    expected = layout.topology(baseline, options)
    inactive = value.get("inactive_stations", {})
    if not isinstance(inactive, dict):
        raise ValueError("Nur deaktivierte Stationen können vorgemerkt werden.")
    stations = value["stations"]
    if not isinstance(stations, dict) or len(stations) > 64 or any(
        not isinstance(station, dict) or not isinstance(station.get("next"), dict)
        for station in stations.values()
    ):
        raise ValueError("Die Linie braucht gültige Stationen und Übergänge.")
    names = layout.aliases(stations)
    if value.get("routing") and value["routing"]["stations"].keys() & (layout.RESERVED | stations.keys()):
        raise ValueError("routing: Stations-IDs müssen in der gesamten Linie eindeutig sein.")
    if value["start"] != names.get(baseline["start"]):
        raise ValueError("Die Linie beginnt mit der Spezifikation.")
    if any(not isinstance(item, dict) for item in inactive.values()) or (
        layout.aliases(inactive).keys() - (layout.OPTIONAL - expected.keys())
    ) or inactive.keys() & stations.keys():
        raise ValueError("Nur deaktivierte Stationen können vorgemerkt werden.")
    stations = layout.canonical(stations)
    extra = layout.feature_checks(stations, expected)
    for key in value["stations"] | inactive:
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", key) or key.startswith("engine_"):
            raise ValueError(f"Ungültige ID für eine zusätzliche Station: {key}")
    layout.install_checks(expected, extra)
    for key, station in stations.items():
        old = expected[key]
        if not isinstance(station, dict) or set(station) - OPTIONS - {
            "number",
            "inherit_checks",
            "inherit_position",
            "role",
            "kind",
            "next",
            "label",
            "instructions",
            "effort",
            "provider_id",
            "model",
            "resources",
        }:
            raise ValueError(
                f"{key}: Unterstützt sind label, instructions, resources und Modellwahl sowie die vorhandenen Ablaufangaben."
            )
        if "inherit_checks" in station and (
            key not in extra or station["inherit_checks"] is not True or {"checks", "setup"} & station.keys()
        ):
            raise ValueError(f"{key}: Eine geerbte Prüfung übernimmt die Aktionen aus dem Projektvertrag.")
        if "inherit_position" in station and (station["inherit_position"] is not True or not station.get("inherit_checks")):
            raise ValueError(f"{key}: Nur eine geerbte Prüfung kann ihre Position aus dem Projektvertrag übernehmen.")
        allowed_routes = [old["next"]]
        allowed_routes.extend(
            {**old["next"], outcome: "stop"} for outcome, target in old["next"].items()
            if layout.retryable(outcome, target, old)
        )
        if station.get("role") != ("check" if key in extra else None):
            raise ValueError(f"{key}: Ungültige Stationsrolle.")
        if station.get("next") not in allowed_routes or any(
            type(station.get(field)) is not type(old[field]) or station.get(field) != old[field]
            for field in ("number", "kind")
        ):
            raise ValueError(
                f"{key}: Nummer, Jobtyp oder Übergang passt nicht zur Linie. Freigabe und Reviews dürfen nicht umgangen werden."
            )
        if not isinstance(station.get("label"), str) or not 1 <= len(station["label"].strip()) <= 100:
            raise ValueError(f"{key}: Eine kurze Bezeichnung ist erforderlich.")
        if "wait_seconds" in station and (
            station["kind"] != "human"
            or type(station["wait_seconds"]) is not int
            or not 60 <= station["wait_seconds"] <= 2592000
        ):
            raise ValueError(f"{key}: wait_seconds ist nur für die Freigabe von 60 bis 2592000 erlaubt.")
        if "budget" in station:
            if station["kind"] != "agent":
                raise ValueError("Stationsbudgets gelten nur für KI-Stationen.")
            budgets.validate(station["budget"])
        for field in ("step_seconds", "agent_turns"):
            if field in station:
                low, high = ranges[field]
                if (field == "agent_turns" and station["kind"] != "agent") or (
                    type(station[field]) is not int or not low <= station[field] <= high
                ):
                    raise ValueError(f"{key}: Ungültiges Limit {field}.")
        if "acceptance" in station and (
            station["kind"] != "agent" or station["acceptance"] not in ("plan", "local")
        ):
            raise ValueError(f"{key}: Ungültige Abnahmeregel.")
        for field in ("skills", "available_skills", "tools", "before", "after"):
            prefixes = {"skills": "skills.", "available_skills": "skills.", "tools": ("scripts.", "checks.")}
            if field not in station:
                continue
            items = station[field]
            if (
                station["kind"] != "agent"
                or not isinstance(items, list)
                or len(items) > 12
                or not all(
                    isinstance(item, str) and item.startswith(prefixes.get(field, "scripts."))
                    for item in items
                )
                or len(set(items)) != len(items)
            ):
                raise ValueError(f"{key}: {field} benötigt eindeutige IDs an einer Agentenstation.")
            if "skills.grilling" in items and key not in ("specify", "plan_review"):
                raise ValueError("Grill me braucht eine Planungsstation mit Rückfragen.")
        for field in ("setup", "checks", "inputs"):
            if field not in station:
                continue
            ids = station[field]
            if (
                (field != "inputs" and key != layout.BUILTIN["primary_check"] and key not in extra)
                or (field == "inputs" and station["kind"] != "agent" and key != "rework")
                or not isinstance(ids, list)
                or (field == "checks" and not ids)
                or not all(
                    isinstance(item, str) and item and (field == "inputs" or item.startswith(field + "."))
                    for item in ids
                )
                or len(set(ids)) != len(ids)
            ):
                raise ValueError(f"{key}: Ungültige Zuordnung für {field}.")
        if "effort" in station:
            from windmill_factory import model_registry

            if station["kind"] != "agent":
                raise ValueError("Thinking gibt es nur für KI-Stationen.")
            model_registry.validate_effort(station["effort"])
        if "provider_id" in station or "model" in station:
            from windmill_factory import model_registry

            if (
                station["kind"] != "agent"
                or ("provider_id" in station and not isinstance(station["provider_id"], str))
                or not isinstance(station.get("model"), str)
                or not 1 <= len(station["model"].strip()) <= 200
            ):
                raise ValueError(f"{key}: Nur KI-Stationen dürfen ein Modell mit optionalem Anbieter wählen.")
            if "provider_id" in station:
                model_registry.require(station["provider_id"])
        if "resources" in station:
            if station["kind"] == "human" or station["resources"] is None:
                raise ValueError(f"{key}: Ressourcen sind nur für KI- und Skript-Jobs erlaubt.")
            core.runner_resources(station["resources"])
        if "draft_action" in station:
            action = station["draft_action"]
            if (
                key != "specify"
                or not isinstance(action, str)
                or len(action) > 80
                or action != action.strip()
            ):
                raise ValueError("draft_action ist ein kurzer Text für den Brief.")
        if "crew" in station or "refinement" in station:
            refinement = station.get("refinement")
            if (
                key != "specify"
                or station.get("crew") not in ("ai", "pair")
                or not isinstance(refinement, str)
                or not 1 <= len(refinement.strip()) <= 8000
            ):
                raise ValueError("Nur der Brief unterstützt crew (pair oder ai) und refinement als Text.")
        instructions = station.get("instructions", "")
        if not isinstance(instructions, str) or len(instructions) > 8000:
            raise ValueError(f"{key}: instructions muss Text mit höchstens 8000 Zeichen sein.")
        if instructions and station["kind"] != "agent":
            raise ValueError(f"{key}: Zusätzliche Agenten-Anweisungen sind nur an KI-Stationen möglich.")
    if inactive:
        # Validate parked settings too. Their edges are regenerated on reactivation.
        for key, prior in inactive.items():
            if not isinstance(prior, dict) or not isinstance(prior.get("next"), dict):
                raise ValueError(f"{key}: Ungültige gespeicherte Station.")
        check = layout.configure(value, dict.fromkeys(layout.DEFAULTS, True), baseline)
        validate_flow(check)
    return value


def save(content, revision, factory_id=None, process_scope="startup", process_digest=None):
    from . import process_files

    with core.LOCK:
        current = read(factory_id)
        if current["revision"] != revision:
            raise Conflict("Die Fabrik wurde inzwischen geändert. Bitte den Vorschlag erneut prüfen.")
        proposal = process_files.prepare(factory_id, content, process_scope)
        if proposal["digest"] != process_digest:
            raise Conflict("Die Dateiänderung hat sich geändert. Bitte erneut prüfen und genehmigen.")
        sha = process_files.apply(factory_id, proposal)
        return {**read(factory_id), "commit": sha, "process_change": proposal}

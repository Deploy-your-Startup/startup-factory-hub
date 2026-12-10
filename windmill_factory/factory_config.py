"""Validated edits of the supported Factory configuration; existing runs retain their snapshot."""

import hashlib

import yaml

from windmill_factory import core, write_policy


class Conflict(ValueError):
    pass


class UniqueLoader(yaml.SafeLoader):
    pass


def unique_mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if not isinstance(key, str) or key in result:
            raise ValueError("YAML-Schlüssel müssen eindeutig sein.")
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, unique_mapping)


def read(factory_id=None):
    factory = core.get("factories", factory_id) if factory_id else None
    if factory_id and not factory:
        raise ValueError("Factory nicht gefunden.")
    content = (
        factory["config"]
        if factory and factory.get("config") is not None
        else (core.get("settings", "factory_configuration") or {}).get(
            "content", core.CONFIG_PATH.read_text()
        )
    )
    return {"content": content, "revision": hashlib.sha256(content.encode()).hexdigest()}


def validate(content):
    try:
        if any(isinstance(event, yaml.AliasEvent) for event in yaml.parse(content)):
            raise ValueError("YAML-Aliase sind in der Factory-Konfiguration nicht unterstützt.")
        value = yaml.load(content, Loader=UniqueLoader)
    except yaml.YAMLError:
        raise ValueError("Ungültiges YAML. Bitte Einrückung und Werte prüfen.") from None
    baseline = core.FLOW
    if (
        not isinstance(value, dict)
        or set(value) - {"version", "name", "start", "limits", "stations", "project_access", "resources"}
        or not {"version", "name", "start", "limits", "stations"} <= set(value)
    ):
        raise ValueError("version, name, start, limits und stations müssen erhalten bleiben.")
    if type(value["version"]) is not int or value["version"] != 1 or value["start"] != baseline["start"]:
        raise ValueError("Version und Einstieg sind im PoC fest vorgegeben.")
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
    limits = value["limits"]
    ranges = {
        "plan_revisions": (1, 10),
        "rework": (0, 10),
        "agent_turns": (1, 100),
        "step_seconds": (30, 3600),
    }
    if not isinstance(limits, dict) or set(limits) != set(ranges):
        raise ValueError("Die vier Ausführungslimits müssen erhalten bleiben.")
    for key, (low, high) in ranges.items():
        if type(limits[key]) is not int or not low <= limits[key] <= high:
            raise ValueError(f"{key} muss eine ganze Zahl zwischen {low} und {high} sein.")
    stations = value["stations"]
    if not isinstance(stations, dict) or set(stations) != set(baseline["stations"]):
        raise ValueError(
            "Dieser PoC benötigt alle zehn Stationen. Neue Jobtypen sind noch nicht unterstützt."
        )
    for key, station in stations.items():
        old = baseline["stations"][key]
        if not isinstance(station, dict) or set(station) - {
            "number",
            "kind",
            "next",
            "label",
            "instructions",
            "provider_id",
            "model",
            "resources",
        }:
            raise ValueError(
                f"{key}: Unterstützt sind label, instructions, resources und Modellwahl sowie die vorhandenen Ablaufangaben."
            )
        if any(
            type(station.get(field)) is not type(old[field]) or station.get(field) != old[field]
            for field in ("number", "kind", "next")
        ):
            raise ValueError(
                f"{key}: Nummer, Jobtyp und Übergänge sind im PoC fest. Freigabe und Reviews dürfen nicht umgangen werden."
            )
        if not isinstance(station.get("label"), str) or not 1 <= len(station["label"].strip()) <= 100:
            raise ValueError(f"{key}: Eine kurze Bezeichnung ist erforderlich.")
        if "provider_id" in station or "model" in station:
            from windmill_factory import model_registry

            if (
                station["kind"] != "agent"
                or not isinstance(station.get("provider_id"), str)
                or not isinstance(station.get("model"), str)
                or not 1 <= len(station["model"].strip()) <= 200
            ):
                raise ValueError(f"{key}: Anbieter und Modell sind gemeinsam nur für KI-Stationen erlaubt.")
            model_registry.require(station["provider_id"])
        if "resources" in station:
            if station["kind"] == "human" or station["resources"] is None:
                raise ValueError(f"{key}: Ressourcen sind nur für KI- und Skript-Jobs erlaubt.")
            core.runner_resources(station["resources"])
        instructions = station.get("instructions", "")
        if not isinstance(instructions, str) or len(instructions) > 8000:
            raise ValueError(f"{key}: instructions muss Text mit höchstens 8000 Zeichen sein.")
        if instructions and station["kind"] != "agent":
            raise ValueError(f"{key}: Zusätzliche Agenten-Anweisungen sind nur an KI-Stationen möglich.")
    return value


def save(content, revision, factory_id=None):
    with core.LOCK:
        current = read(factory_id)
        if current["revision"] != revision:
            raise Conflict(
                "Die Factory wurde inzwischen geändert. Deinen Entwurf behalten und die aktuelle Version neu laden."
            )
        value = validate(content)
        if factory_id:
            factory = core.get("factories", factory_id)
            factory["config"] = content
            core.put("factories", factory_id, factory)
            return read(factory_id)
        core.put("settings", "factory_configuration", {"content": content})
        core.FLOW = value
        return read()

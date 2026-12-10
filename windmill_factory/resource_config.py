"""Scoped resource edits with revision checks; existing run snapshots stay unchanged."""

import yaml

from windmill_factory import core, factory_config


def target(flow, stage):
    if stage is None:
        return flow
    station = flow["stations"].get(stage)
    if not station or station["kind"] == "human":
        raise ValueError("Ressourcen sind nur für KI- und Skriptprozesse einstellbar.")
    return station


def read(factory_id, stage=None):
    with core.LOCK:
        current = factory_config.read(factory_id)
        flow = yaml.safe_load(current["content"])
        selected = target(flow, stage)
        inherited = core.runner_resources(flow.get("resources") if stage else None)
        own = selected.get("resources")
        return {
            "revision": current["revision"],
            "resources": own,
            "effective": core.runner_resources(own or inherited),
            "inherited": inherited,
            "label": selected["label"] if stage else "Gemeinsame Factory-Vorgabe",
        }


def save(factory_id, stage, resources, revision):
    raise ValueError("Ressourcen werden am dauerhaften Windmill-Worker eingestellt, nicht pro Job.")

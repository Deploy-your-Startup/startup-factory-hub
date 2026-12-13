"""Saved provider connections and immutable per-station execution settings."""

import uuid

from windmill_factory import core, connections


def all_providers():
    return core.get("settings", "model_providers") or {}


def save(value, *, provider_id=None, make_default=False):
    core.validate_url(value["base_url"])
    if not value.get("model", "").strip():
        raise ValueError("Bitte ein Standardmodell auswählen.")
    with core.LOCK:
        providers = all_providers()
        if provider_id and provider_id not in providers:
            raise ValueError("Modellanbieter nicht gefunden.")
        if not provider_id:
            provider_id = (
                next(
                    (
                        p["id"]
                        for p in providers.values()
                        if all(
                            p.get(k) == value.get(k) for k in ("base_url", "protocol", "api_key", "oauth_id")
                        )
                    ),
                    None,
                )
                or uuid.uuid4().hex[:12]
            )
        saved = {**value, "id": provider_id}
        providers[provider_id] = saved
        core.put("settings", "model_providers", providers)
        default = core.get("settings", "provider")
        if make_default or not default or default.get("id") == provider_id:
            core.put("settings", "provider", saved)
        return core.public_provider(saved)


def migrate():
    current = core.get("settings", "provider")
    if current:
        save(
            current,
            provider_id=current.get("id") if current.get("id") in all_providers() else None,
            make_default=True,
        )


def require(provider_id):
    value = all_providers().get(provider_id)
    if not value:
        raise ValueError("Modellanbieter nicht gefunden. Bitte in der Konfiguration verbinden.")
    return value


def select_default(provider_id):
    with core.LOCK:
        value = require(provider_id)
        core.put("settings", "provider", value)
        return core.public_provider(value)


def catalog(provider_id):
    value = require(provider_id)
    efforts = {}
    try:
        models, warning = connections.models(value, efforts=efforts), ""
    except ValueError:
        models, warning = [], "Modellliste gerade nicht erreichbar. Das Standardmodell bleibt verfügbar."
    if value["model"] not in models:
        models.insert(0, value["model"])
    return {
        "models": models,
        "efforts": efforts,
        "model": value["model"],
        "provider_id": provider_id,
        "provider_name": value["name"],
        "warning": warning,
    }


EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh")


def validate_effort(effort):
    if effort is not None and effort not in EFFORTS:
        raise ValueError("Ungültige Thinking-Stufe.")


def public_model(provider):
    return {k: provider.get(k) for k in ("id", "name", "model", "protocol", "effort")}


def snapshot(flow, default):
    result = {}
    for key, station in flow["stations"].items():
        if station["kind"] != "agent":
            continue
        provider = require(station["provider_id"]) if station.get("provider_id") else default
        result[key] = {
            **provider,
            "model": station.get("model") or provider["model"],
            "effort": station.get("effort", "medium"),
        }
    return result

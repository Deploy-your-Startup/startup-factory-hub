"""Discover explicitly configured model connections without returning credentials to the browser."""

import json
import os
import re
import shutil
import subprocess
import tomllib
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import httpx


def candidates():
    found = []
    for key, name, url, protocol in [
        ("OPENAI_API_KEY", "OpenAI", "https://api.openai.com/v1", "responses"),
        ("ANTHROPIC_API_KEY", "Claude / Anthropic", "https://api.anthropic.com/v1", "anthropic"),
        ("OPENROUTER_API_KEY", "OpenRouter", "https://openrouter.ai/api/v1", "openai"),
    ]:
        if os.environ.get(key):
            base = (
                os.environ.get("OPENAI_BASE_URL" if name == "OpenAI" else "ANTHROPIC_BASE_URL", url)
                if protocol != "openai"
                else url
            )
            found.append(
                {
                    "id": key.lower(),
                    "name": name,
                    "detail": "Zugang in der Serverumgebung vorhanden.",
                    "available": True,
                    "provider": {
                        "name": name,
                        "base_url": base,
                        "protocol": protocol,
                        "model": "",
                        "api_key": os.environ[key],
                    },
                }
            )
    home = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex")))
    try:
        config = tomllib.loads((home / "config.toml").read_text()) if (home / "config.toml").exists() else {}
        auth = json.loads((home / "auth.json").read_text()) if (home / "auth.json").exists() else {}
        selected = config.get("model_provider", "openai")
        provider = config.get("model_providers", {}).get(selected, {})
        key = provider.get("experimental_bearer_token") or os.environ.get(provider.get("env_key", ""))
        if not key and selected == "openai":
            key = auth.get("OPENAI_API_KEY") or os.environ.get("OPENAI_API_KEY")
        if key:
            found.append(
                {
                    "id": "codex",
                    "name": "Codex",
                    "detail": "Vorhandene Modellverbindung · " + config.get("model", "Modell auswählen"),
                    "available": True,
                    "provider": {
                        "name": "Codex",
                        "base_url": provider.get("base_url", "https://api.openai.com/v1"),
                        "protocol": "responses"
                        if provider.get("wire_api", "responses") == "responses"
                        else "openai",
                        "model": config.get("model", ""),
                        "api_key": key,
                    },
                }
            )
        elif shutil.which("codex") or auth:
            found.append(
                {
                    "id": "codex",
                    "name": "Codex",
                    "detail": "Installiert. Der vorhandene CLI-/ChatGPT-Login ist kein übernehmbarer API-Zugang. Nutze unten einen API-Schlüssel.",
                    "available": False,
                }
            )
    except (OSError, ValueError, TypeError, AttributeError):
        found.append(
            {
                "id": "codex",
                "name": "Codex",
                "detail": "Konfiguration konnte nicht gelesen werden.",
                "available": False,
            }
        )
    if shutil.which("claude") and not os.environ.get("ANTHROPIC_API_KEY"):
        found.append(
            {
                "id": "claude-cli",
                "name": "Claude Code",
                "detail": "Installiert. Für diese Verbindung wird ein Anthropic-API-Schlüssel benötigt; ein CLI-Login wird nicht als API-Schlüssel übernommen.",
                "available": False,
            }
        )
    try:
        response = httpx.get("http://127.0.0.1:11434/api/tags", timeout=0.4, trust_env=False)
        response.raise_for_status()
        models = [m["name"] for m in response.json().get("models", [])]
        if models:
            found.append(
                {
                    "id": "ollama",
                    "name": "Ollama",
                    "detail": "Lokale Instanz erreichbar · " + str(len(models)) + " Modelle",
                    "available": True,
                    "provider": {
                        "name": "Ollama",
                        "base_url": "http://127.0.0.1:11434/v1",
                        "protocol": "openai",
                        "model": models[0],
                        "api_key": "",
                    },
                }
            )
    except (httpx.HTTPError, ValueError, KeyError):
        pass
    return found


def discover():
    return [
        {k: v for k, v in item.items() if k != "provider"}
        | {"model": item.get("provider", {}).get("model", "")}
        for item in candidates()
    ]


def resolve(connection_id):
    for item in candidates():
        if item["id"] == connection_id and item["available"]:
            return item["provider"]
    raise ValueError(
        "Dieser Zugang ist nicht mehr verfügbar. Bitte erneut suchen oder einen API-Schlüssel verwenden."
    )


@lru_cache(maxsize=1)
def codex_client_version():
    try:
        result = subprocess.run(["codex", "--version"], capture_output=True, text=True, timeout=3)
        match = re.search(r"\b\d+\.\d+\.\d+\b", result.stdout)
        if result.returncode == 0 and match:
            return match.group()
    except (OSError, subprocess.SubprocessError):
        pass
    # Catalog protocol baseline when the CLI isn't installed on the Factory server.
    return "0.159.0"


def models(provider, *, efforts=None):
    from windmill_factory.browser_login import authorized

    provider = authorized(provider)
    if provider.get("protocol") == "codex":
        from windmill_factory.codex_client import models as codex_models

        return codex_models(provider, efforts=efforts)
    headers = {}
    if provider.get("protocol") == "anthropic":
        headers = {"x-api-key": provider.get("api_key", ""), "anthropic-version": "2023-06-01"}
    elif provider.get("api_key"):
        headers = {"Authorization": "Bearer " + provider["api_key"]}
    params = {}
    if urlsplit(provider["base_url"]).path.rstrip("/").endswith("/backend-api/codex"):
        params["client_version"] = codex_client_version()
    try:
        response = httpx.get(
            provider["base_url"].rstrip("/") + "/models", headers=headers, params=params, timeout=20
        )
        response.raise_for_status()
        catalog = response.json()
        if "models" in catalog:
            # Codex and Sign in with ChatGPT publish slugs with picker visibility.
            items = catalog["models"]
            result = [
                m["slug"]
                for m in items
                if m.get("visibility", "list") == "list" and isinstance(m.get("slug"), str)
            ]
        else:
            result = sorted({m["id"] for m in catalog["data"] if isinstance(m.get("id"), str)})
        if not result:
            raise ValueError("Empty model catalog")
        return list(dict.fromkeys(result))
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        if provider.get("oauth_id"):
            raise ValueError(
                "Modellliste nicht verfügbar. Versuche es erneut oder melde dich erneut mit ChatGPT an."
            ) from None
        raise ValueError(
            "Modellliste nicht verfügbar. Prüfe den Schlüssel oder trage den Modellnamen selbst ein."
        ) from None

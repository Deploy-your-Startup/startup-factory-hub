"""Run only in the synthetic pilot with both loopback fixtures installed."""

import os
import secrets

import engine_check as engine


def main():
    if os.environ.get("SYNTHETIC_ORDERS") != "1":
        raise RuntimeError("Explicit synthetic workspace required.")
    endpoint = "http://127.0.0.1:9460/v1"
    old = engine.store.get("settings", "provider") or {}
    if old.get("model") != "fixture" or old.get("base_url") not in (endpoint, "http://127.0.0.1:9457/v1"):
        raise RuntimeError("Expected the synthetic pilot.")
    engine.call(
        "connect_provider",
        value=dict(name="Managed test model", protocol="openai", base_url=endpoint, model="fixture", api_key=""),
    )
    engine.store.invalidate()
    current = engine.store.get("settings", "provider")
    assert current["base_url"] == endpoint and not current.get("api_key")
    factory = engine.connect("https://github.com/example/search.git", "Managed search " + secrets.token_hex(4))
    run_id, _ = engine.complete(factory, "Search with rework", ["failed", "pass"])
    run = engine.store.get("runs", run_id)
    assert not run.get("provider", {}).get("api_key")
    assert not engine.store.get("projects", run["project_id"]).get("git_token")
    print("Delivered", run_id, run["delivery"]["sha"], run["rework"], flush=True)


if __name__ == "__main__":
    main()

"""Device login across separate native jobs with a strict local Codex subprocess fixture."""

import importlib
import json
import shlex
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
smoke = importlib.import_module("smoke")
store, call, ROOT = smoke.store, smoke.call, smoke.ROOT


def main():
    data = ROOT / ".local/native-test"
    control = data / "codex-fixture.json"

    def control_state(value):
        temporary = control.with_suffix(".tmp")
        temporary.write_text(json.dumps(value))
        temporary.replace(control)

    control_state({"login": "waiting"})
    folder = data / "fixture-bin"
    folder.mkdir(exist_ok=True)
    binary = folder / "codex"
    binary.write_text(
        "#!/bin/sh\nexec "
        + shlex.quote(str(ROOT / ".venv/bin/python"))
        + " "
        + shlex.quote(str(ROOT / "tests/codex_boundary.py"))
        + ' "$@"\n'
    )
    binary.chmod(0o700)
    operations = ["device_login_wait", "browser_login_models", "connect_browser_login"]
    previous = []
    try:
        for operation in operations:
            path = "f/factory/" + operation
            script = store.request("GET", store.api("/scripts/get/p/" + path))
            previous.append(script)
            content = script["content"].replace(
                "exec ",
                "export FACTORY_CODEX_FIXTURE="
                + shlex.quote(str(control))
                + "\nexport PATH="
                + shlex.quote(str(folder))
                + ':"$PATH"\nexec ',
                1,
            )
            store.request(
                "POST",
                store.api("/scripts/create"),
                {k: script[k] for k in ("path", "summary", "description", "language", "schema", "tag")}
                | {"content": content, "parent_hash": script["hash"]},
            )

        def wait_for(attempt, status):
            for _ in range(60):
                result = call("browser_login_status", attempt_id=attempt["id"])
                if result["status"] == status:
                    return result
                assert result["status"] != "failed", result
                time.sleep(0.2)
            raise AssertionError("Login did not reach " + status)

        attempt = call("start_browser_login", value={})
        ready = wait_for(attempt, "waiting")
        assert ready["user_code"] == "ABCD-1234"
        assert ready["authorization_url"] == "https://auth.openai.com/codex/device"
        control_state({"login": "success"})
        authorized = wait_for(attempt, "authorized")
        models = call("browser_login_models", attempt_id=attempt["id"])
        assert models["models"]
        result = call("connect_browser_login", attempt_id=attempt["id"], value={"model": models["models"][0]})
        assert result["oauth_id"] == authorized["account_id"] and result["verified"]
        assert "fixture-access-secret" not in json.dumps(result)
        print("PASS native device-code login, model catalog and account connection", flush=True)
        control_state({"login": "waiting"})
        other = call("start_browser_login", value={})
        wait_for(other, "waiting")
        store.invalidate()
        record = store.get("logins", other["id"])
        pid = int((data / "codex" / record["account_id"] / "fixture.pid").read_text())
        cancelled = call("cancel_browser_login", attempt_id=other["id"])
        assert cancelled["status"] == "cancelled"
        for _ in range(40):
            if not Path("/proc/" + str(pid)).exists():
                break
            time.sleep(0.2)
        else:
            raise AssertionError("Codex process survived cancellation")
        assert (data / "codex" / authorized["account_id"] / "auth.json").exists()
        print("PASS cancellation closes Codex and preserves connected account", flush=True)
    finally:
        for script in previous:
            current = store.request("GET", store.api("/scripts/get/p/" + script["path"]))
            store.request(
                "POST",
                store.api("/scripts/create"),
                {
                    k: script[k]
                    for k in ("path", "summary", "description", "language", "schema", "tag", "content")
                }
                | {"parent_hash": current["hash"]},
            )


if __name__ == "__main__":
    main()

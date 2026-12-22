"""Device login across separate native jobs with a strict local Codex subprocess fixture."""

import importlib
import json
import os
import tempfile
import shlex
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
smoke = importlib.import_module("smoke")
store, call, ROOT = smoke.store, smoke.call, smoke.ROOT


def main():
    data = (ROOT / ".local/native-test").resolve()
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
    operations = ["device_login_wait", "browser_login_models", "connect_browser_login", "execute_stage"]
    previous = []
    server, _, project, _, _ = smoke.connected_factory("Recovery probe")
    server.shutdown()
    pinned = store.get("settings", "native_scripts")
    policy = data / "model-recovery.json"
    assert not policy.exists()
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

        latest = store.request("GET", store.api("/scripts/get/p/f/factory/execute_stage"))
        store.put("settings", "native_scripts", {
            "hashes": {**pinned["hashes"], "f/factory/execute_stage": latest["hash"]}
        })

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
        from windmill_factory import browser_login, core, execution, sessions, worker
        from unittest.mock import patch

        call("default_provider", provider_id=result["id"])
        control_state({"login": "success", "recovery": True})
        policy.write_text(json.dumps({
            "stations": {"specify": {"fixture-one": {"fallback": "fixture-two"}}}
        }))
        recovered = call("new_run", value={"project_id": project["id"], "task": "Check continuation"})
        rid = recovered["id"]
        final = smoke.until(rid, {"needs_input", "stopped"})
        assert final["state"] == "needs_input", final.get("error")
        detail = call("run", run_id=rid)
        assert [c["model"] for c in detail["usage"]["calls"]] == ["fixture-one", "fixture-two"]
        first, second = detail["usage"]["calls"]
        assert first["failure"] == second["retry_reason"] == "capacity"
        assert second["requested_model"] == second["reported_model"] == "fixture-two"
        week = next(row for row in detail["usage"]["limits"] if row["scope"] == "codex-week")
        assert week["spent"] == 12 and not week["reached"]
        assert len(detail["steps"]) == 1 and not final.get("approved_sha")
        retry = detail["steps"][0]["recovery"]
        assert retry["started"] - retry["queued"] >= 9
        assert "fixture-access-secret" not in json.dumps(detail)
        call("decision", run_id=rid, value={"action": "stop"})
        print("PASS native model cooldown, bounded continuation and human gate", flush=True)
        saved_run = core.get("runs", rid)
        provider = browser_login.provider_for(authorized["account_id"], models["models"][0])
        with (
            tempfile.TemporaryDirectory(dir=data / "jobs") as scratch,
            patch.dict(
                os.environ,
                {"PATH": str(folder) + ":" + os.environ["PATH"], "FACTORY_CODEX_FIXTURE": str(control)},
            ),
        ):
            work = Path(scratch) / "repo"
            work.mkdir()
            for station, role in (
                ("specify", "specify"), ("implement", "implement"), ("review", "review"),
                ("brief", "specify"), ("build_it", "implement"), ("inspect", "review"),
            ):
                # A renamed station inherits the same write scope from the trusted snapshot.
                saved_run["flow"]["stations"][station] = {
                    **saved_run["flow"]["stations"][role], "role": role,
                }
                can_write = role != "review"
                if can_write:
                    (work / "probe.txt").unlink(missing_ok=True)
                control_state({"station_probe": True, "write_workspace": str(work) if can_write else None})
                step = {"stage": station, "id": Path(scratch).name}
                saved_run["station_providers"][station] = {**provider, "effort": "high"}
                result = worker.main(
                    {
                        "stage": station,
                        "workdir": str(work),
                        "max_turns": 2,
                        "command_timeout": 10,
                        "prompt": "Check the probe",
                        "context": {"task": "Check the probe"},
                    },
                    lambda payload: sessions.request(
                        step, saved_run, payload,
                        write_workspace=execution.backend_for(saved_run["flow"]).model_write_workspace(saved_run, station, work),
                    ),
                )
                assert result["status"] == "pass" and (work / "probe.txt").read_text() == "probe\n"
                calls = [json.loads(f.read_text()) for f in (Path(scratch) / "usage").glob("*.json")]
                assert calls and all(c["total"] == 100 and c["reasoning"] == 5 for c in calls)
        print(
            "PASS Codex specification and implementation write to their assigned checkout; review reads",
            flush=True,
        )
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
        policy.unlink(missing_ok=True)
        store.put("settings", "native_scripts", pinned)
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

"""Real Git and Windmill persistence, including encrypted credentials and repeated synchronization."""

import json
import subprocess
import tempfile
from pathlib import Path

import yaml

from smoke import ROOT, call, store


def main():
    with tempfile.TemporaryDirectory(prefix="registry-", dir=ROOT / ".local/native-test") as directory:
        source = Path(directory)

        def git(*args):
            return subprocess.check_output(
                ["git", "-C", str(source), *args], text=True, stderr=subprocess.DEVNULL
            ).strip()

        git("init", "-b", "main")
        git("config", "user.name", "Registry test")
        git("config", "user.email", "test@example.invalid")
        first = {"name": "GeldSpur catalog", "repo": str(source), "ref": "main"}
        second = {"name": "panda-puff", "repo": f"https://example.invalid/{source.name}/panda-puff.git"}

        def commit(entries):
            (source / "projects.yaml").write_text(
                yaml.safe_dump(
                    {
                        "projects": entries,
                        "tooling": [{"name": "ignored-cli", "repo": "https://example.invalid/cli.git"}],
                    }
                )
            )
            git("add", "projects.yaml")
            git("commit", "-m", "Update catalog")

        commit([first, second])
        manual = call("create_factory", value={"name": "Existing GeldSpur"})
        call(
            "project",
            value={
                "factory_id": manual["id"],
                "name": "Existing GeldSpur",
                "source": str(source),
                "ref": "main",
            },
        )
        # GIVEN a fresh template WHEN registered THEN its application code is editable.
        before = call("state")
        project = next(p for p in before["projects"] if p["source"] == str(source))
        assert {"frontend/**", "shared/**", "assets/**"} <= set(project["allowed_paths"])
        assert "deployment/**" not in project["allowed_paths"]
        connected = call(
            "save_project_registry",
            value={"source": str(source), "ref": "main", "git_token": "registry-test-secret"},
        )
        assert connected["project_count"] == 2 and connected["has_git_token"]
        state = call("state")
        assert len(state["factories"]) == len(before["factories"]) + 1
        entries = [f for f in state["factories"] if f.get("registry", {}).get("catalog") == str(source)]
        assert len(entries) == 2
        assert next(f for f in entries if f["id"] == manual["id"])["name"] == "Existing GeldSpur"
        panda = next(f for f in entries if f["name"] == "panda-puff")
        assert panda["project_id"] is None
        assert "registry-test-secret" not in json.dumps(state)
        raw = store.request("GET", store.api("/resources/get/f/factory/state_settings_project_registry"))[
            "value"
        ]
        assert raw["git_token"].startswith("$var:")
        variable = store.request("GET", store.api("/variables/get/" + raw["git_token"][5:]))
        assert variable["is_secret"]
        for _ in range(2):
            call("sync_project_registry", value={"force": True})
        assert len(call("state")["factories"]) == len(state["factories"])
        assert call("save_project_registry", value={"source": str(source), "ref": "main"})["has_git_token"]
        call("update_factory", factory_id=panda["id"], value={"name": "My Panda"})
        commit([first, {**second, "name": "Panda renamed"}])
        call("sync_project_registry", value={"force": True})
        assert next(f for f in call("state")["factories"] if f["id"] == panda["id"])["name"] == "My Panda"
        commit([first])
        call("sync_project_registry", value={"force": True})
        assert not next(f for f in call("state")["factories"] if f["id"] == panda["id"])["registry"]["active"]
        commit(
            [first, second, {"name": "New project", "repo": f"https://example.invalid/{source.name}/new.git"}]
        )
        call("sync_project_registry", value={"force": True})
        state = call("state")
        assert next(f for f in state["factories"] if f["id"] == panda["id"])["registry"]["active"]
        assert len(state["factories"]) == len(before["factories"]) + 2
        (source / "projects.yaml").write_text("projects: [invalid yaml")
        git("add", "projects.yaml")
        git("commit", "-m", "Invalid catalog")
        failed = call("sync_project_registry", value={"force": True})
        assert failed["error"] and failed["project_count"] == 3
        assert call("state")["factories"] == state["factories"]
        rejected = call(
            "save_project_registry",
            allow_error=True,
            value={"source": str(source), "ref": "main", "git_token": "rejected-secret"},
        )
        assert "error" in rejected
        assert call("read_project_registry")["sha"] == failed["sha"]
        commit([first, second])
        cleared = call(
            "save_project_registry", value={"source": str(source), "ref": "main", "clear_git_token": True}
        )
        assert not cleared["has_git_token"]
        print(
            "PASS registry: real Git updates, deduplication, preserved factories, removal/reappearance, failed reads, secret storage"
        )


if __name__ == "__main__":
    main()

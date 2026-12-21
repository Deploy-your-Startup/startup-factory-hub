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
        # A catalog commit must not change the connected startup's process revision.
        startup = source / "startup"
        (source / ".git/info/exclude").write_text("/startup/\n")
        first = {"name": "GeldSpur catalog", "repo": str(startup), "ref": "main"}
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

        from project_workflow import materialize

        playbook = source / "factory.yaml"
        playbook.write_text("version: 1\nextends: hub\nworkflows: {feature: {}}\n")
        materialize(playbook)
        git("add", "factory.yaml")
        commit([first, second])
        subprocess.run(["git", "clone", "-q", str(source), str(startup)], check=True)
        manual = call("create_factory", value={"name": "Existing GeldSpur"})
        call(
            "project",
            value={
                "factory_id": manual["id"],
                "name": "Existing GeldSpur",
                "source": str(startup),
                "ref": "main",
            },
        )
        # GIVEN a fresh template WHEN registered THEN its application code is editable.
        before = call("state")
        project = next(p for p in before["projects"] if p["source"] == str(startup))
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
        # GIVEN a connected catalog WHEN a draft gets a repository THEN the YAML gains one record.
        draft = call("create_factory", value={"name": "Fresh"})
        linked = call("project", value={"factory_id": draft["id"], "name": "Fresh", "source": str(source)})
        assert linked["factory_id"] == draft["id"]

        def names():
            return [r["name"] for r in yaml.safe_load((source / "projects.yaml").read_text())["projects"]]

        def change(op, name="Fresh", **kwargs):
            return call("change_factory", value={"op": op, "id": draft["id"], "name": name}, **kwargs)

        assert names()[-1] == "Fresh"
        call("sync_project_registry", value={"force": True})
        assert names().count("Fresh") == 1
        assert "error" in change("delete", "wrong", allow_error=True)
        assert names()[-1] == "Fresh"
        change("archive")
        assert "Fresh" not in names()
        assert draft["id"] in [a["id"] for a in call("state")["archives"]]
        change("restore")
        assert names()[-1] == "Fresh"
        # GIVEN a concurrently updated branch WHEN deleting THEN neither record disappears.
        git("commit", "--allow-empty", "-m", "Concurrent writer")
        assert "error" in change("delete", allow_error=True)
        assert names()[-1] == "Fresh"
        call("sync_project_registry", value={"force": True})
        change("delete")
        call("sync_project_registry", value={"force": True})
        assert "Fresh" not in names()
        assert draft["id"] not in [f["id"] for f in call("state")["factories"]]
        assert git("status", "--porcelain") == ""
        # The temporary catalog expires here. Do not retain it across isolated suite runs.
        store.delete("settings", "project_registry")
        print(
            "PASS registry: real Git updates, deduplication, preserved factories, removal/reappearance, failed reads, secret storage"
        )


if __name__ == "__main__":
    main()

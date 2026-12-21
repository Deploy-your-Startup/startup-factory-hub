"""Two lines of one startup in a real Windmill workspace: choose, run, reject and list."""

import yaml

from smoke import call, connected_factory, until


def main():
    server, factory, project, repo, git = connected_factory("Two lines")
    try:
        document = yaml.safe_load((repo / "factory.yaml").read_text())
        document["workflows"]["bugfix"] = {
            "label": "Quick repair",
            "start": "implement",
            "limits": {"rework": 1},
            "publish": {"mode": "local", "automatic": False, "draft": True, "target": "main"},
            "stations": {
                "implement": {"kind": "agent", "on": {"pass": "verify", "failed": "stop"}},
                "verify": {"kind": "script", "checks": ["checks.greeting"], "on": {"pass": "complete", "failed": "implement"}},
            },
        }
        (repo / "factory.yaml").write_text(yaml.safe_dump(document, sort_keys=False))
        git("add", ".")
        git("commit", "-m", "Add a repair line")

        # GIVEN two lines WHEN loading the Hub THEN both are offered and feature stays the default
        view = next(f for f in call("state")["factories"] if f["id"] == factory["id"])
        assert view["workflow"] == "feature", view["workflow"]
        assert [line["workflow"] for line in view["lines"]] == ["feature", "bugfix"]
        order = {"factory_id": factory["id"], "project_id": project["id"], "task": "Change the greeting to Hello"}
        error = call("new_run", allow_error=True, value={**order, "workflow": "absent"})
        assert "no line named absent" in error["error"]["detail"], error

        # WHEN an order names the repair line THEN Windmill runs only its two stations, without an approval
        run = call("new_run", value={**order, "workflow": "bugfix"})
        saved = until(run["id"], {"completed", "stopped", "awaiting_approval", "needs_input"})
        assert saved["state"] == "completed", saved
        assert saved["flow"]["workflow_id"] == "bugfix"
        visits = [step["stage"] for step in call("run", run_id=run["id"])["steps"]]
        assert visits == ["implement", "verify"], visits
        assert saved["delivery"]["sha"]
        print("PASS two project lines in Windmill: default, choice, unknown name and independent stations")
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()

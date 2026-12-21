"""Real Git and project commands, model responses only at the external boundary."""
import json
import subprocess
import sys

import pytest

from windmill_factory import budgets, contracts, core, harness, worker
from test_contracts import commit


@pytest.fixture
def project(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    package = tmp_path / "harness" / "sample"
    package.mkdir(parents=True)
    (package / "SKILL.md").write_text("Use read_skill_file for guide.md")
    (package / "guide.md").write_text("Version one")
    (package / "count.py").write_text("open('count','a').write('x'); print('counted')")
    (tmp_path / "factory-interface.yaml").write_text("""version: 1
resources:
  skills.sample: {path: harness/sample}
actions:
  scripts.count: {argv: [python3, harness/sample/count.py]}
  scripts.other: {argv: [false-do-not-run]}
  checks.test: {argv: [true-command]}
""")
    (tmp_path / "factory.yaml").write_text("""version: 1
extends: hub
workflows:
  feature:
    stations:
      plan_review:
        skills: [skills.sample]
        tools: [scripts.count]
""")
    from project_workflow import materialize

    materialize(tmp_path / "factory.yaml")
    commit(tmp_path)
    return tmp_path


def config(repo):
    flow, data = contracts.resolve(repo, core.git(repo, "rev-parse", "HEAD"), core.FLOW)
    conf = dict(harness=data, workdir=str(repo), command_timeout=5, prompt="Review", context={}, max_turns=8)
    harness.configure(conf, flow["stations"]["plan_review"])
    return conf


def call(name, key="skills.sample", **args):
    return {"role": "assistant", "tool_calls": [{"id": name, "type": "function", "function": {
        "name": name, "arguments": json.dumps({"id": key, **args})}}]}


def answer(message, pause=False):
    return {"choices": [{"message": message}], "_factory_pause": pause}


def test_both_modes_and_resume(project):
    # GIVEN a required package WHEN the agent reads a file and pauses after a command
    # THEN both modes use the same snapshot and resuming never repeats the command.
    conf = config(project)
    history = iter([call("read_skill_file", path="guide.md"),
                    call("run_action", "scripts.count")])

    def model(payload):
        names = {t["function"]["name"] for t in payload["tools"]}
        assert "shell" not in names
        last = payload["messages"][-1]
        if last["role"] == "user":
            assert names == {"read_skill_file", "run_action"}
            active, = json.loads(last["content"])["active_packages"]
            assert active["id"] == "skills.sample" and active["ok"]
            assert "Version one" not in last["content"]
        elif "counted" in last["content"]:
            return answer({"role": "assistant", "content": '{"status":"pass","harness_events":["fake"]}'}, True)
        return answer(next(history))

    with pytest.raises(budgets.Pause):
        worker.main(conf, model)
    result = worker.main(conf, model)
    assert (project / "count").read_text() == "x"
    assert [r["tool"] for r in result["harness_events"]] == ["activate_skill", "read_skill_file", "run_action"]
    cli = [sys.executable, "-m", "windmill_factory.harness", "--repo", str(project), "--station", "plan_review"]
    local = json.loads(subprocess.check_output(cli + ["read", "skills.sample", "guide.md"]))
    assert local["result"]["content"] == "Version one"
    assert local["result"]["tree"] == result["harness_events"][0]["tree"]
    assert json.loads(subprocess.check_output(cli + ["run", "scripts.count"]))["result"]["exit_code"] == 0
    assert (project / "count").read_text() == "xx"


@pytest.mark.parametrize("message", [
    call("activate_skill"),
    call("shell"), call("activate_skill", "skills.other"), call("run_action", "scripts.other"),
    call("read_skill_file", path="../SKILL.md"), call("run_action", "scripts.count", command="echo no"),
])
def test_fail_closed(project, message):
    # GIVEN restricted access WHEN the model requests an invalid tool THEN no project action runs.
    with pytest.raises(ValueError):
        worker.main(config(project), lambda _: answer(message))
    assert not (project / "count").exists()


def test_optional_pinned_and_invalid(project):
    # GIVEN a changed reference WHEN replaying THEN read the pinned version, reject links and traversal.
    line = project / "factory.yaml"
    line.write_text(line.read_text().replace("skills:", "available_skills:"))
    commit(project)
    conf = config(project)
    runtime = harness.Runtime(conf, worker.shell)
    assert not runtime.missing()
    assert "Version one" not in json.dumps(runtime.catalog())
    package = project / "harness" / "sample"
    (package / "guide.md").write_text("Version two")
    commit(project)
    assert runtime.catalog() != harness.Runtime(config(project), worker.shell).catalog()
    runtime.invoke("activate_skill", {"id": "skills.sample"})
    assert runtime.invoke("read_skill_file", {"id": "skills.sample", "path": "guide.md"})["content"] == "Version one"
    with pytest.raises(ValueError):
        runtime.invoke("read_skill_file", {"id": "skills.sample", "path": "../factory.yaml"})
    with pytest.raises(ValueError):
        runtime.invoke("run_action", {"id": "scripts.other"})
    (package / "link").symlink_to("guide.md")
    commit(project)
    with pytest.raises(ValueError, match="regular"):
        config(project)


def test_optional_model_call_and_missing_entry(project):
    # GIVEN an optional package WHEN a model explicitly loads it THEN the activation has a receipt.
    path = project / "factory.yaml"
    path.write_text(path.read_text().replace("skills:", "available_skills:"))
    commit(project)
    conf = config(project)

    def model(payload):
        if len(payload["messages"]) == 2:
            assert "Use read_skill_file for guide.md" not in str(payload)
            assert "activate_skill" in [t["function"]["name"] for t in payload["tools"]]
            return answer(call("activate_skill"))
        assert "Use read_skill_file for guide.md" in payload["messages"][-1]["content"]
        return answer({"role": "assistant", "content": '{"status":"pass"}'})

    result = worker.main(conf, model)
    assert result["harness_events"][0]["tool"] == "activate_skill"
    (project / "harness" / "sample" / "SKILL.md").unlink()
    commit(project)
    with pytest.raises(ValueError, match="SKILL.md"):
        config(project)

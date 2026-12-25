"""The delivery form edits a commented project file through the reviewed Git path."""

import pytest
import yaml

from test_process_files import connected as connected_fixture, commit
from windmill_factory import actions, core, factory_config, publication, store, yaml_patch

connected = connected_fixture

LINE = """# Owned by the print shop team.
version: 1
workflows:
  feature:
    start: implement   # no planning needed
    publish:
      # Reviewers merge on GitHub.
      mode: pull_request
      automatic: true
      draft: true # until someone looked at it
      target: main
      body: |
        $summary

        Thanks!
    limits: {rework: 2}

    stations:
      implement:
        kind: agent
        'on': {pass: verify, failed: stop}
      # The only gate.
      verify: {kind: script, checks: [checks.test], on: {pass: review, failed: implement}}
      review:
        kind: agent
        on: {pass: publish, revise: implement, questions: implement, failed: stop}
      publish:
        role: result
        kind: script
        on:
          pass: complete
          failed: stop  # tell the owner
# End of file.
"""
FULL = {"title_types": ["feat", "fix"], "ci": ["Tests", "Browser, slow"], "ci_failed": "implement", "kind": "agent",
        "instructions": "Name the ticket.\nKeep it short.", "draft": False, "target": "develop"}


@pytest.fixture
def alpha(connected, monkeypatch):
    repo = connected[1] / "alpha"
    (repo / "factory.yaml").write_text(LINE)
    commit(repo)
    store.invalidate()
    # The fixture repository is local. Only its connection type is replaced.
    monkeypatch.setattr(publication, "github_repo", lambda project: "acme/print-shop")
    return repo


def read():
    return actions.read_factory_config("alpha")


def save(delivery, revision=None):
    request = actions.FactoryEdit(delivery=delivery, revision=revision or read()["revision"], preview=True)
    change = actions.edit_factory_config(request, "alpha")["process_change"]
    actions.edit_factory_config(request.model_copy(update={"preview": False, "process_digest": change["digest"]}), "alpha")
    return change


def test_saving_changes_only_the_edited_lines(alpha):
    head = core.git(alpha, "rev-parse", "HEAD")
    revision = read()["revision"]
    # GIVEN a preview THEN nothing is written before the approval
    actions.edit_factory_config(actions.FactoryEdit(delivery=FULL, revision=revision, preview=True), "alpha")
    assert core.git(alpha, "rev-parse", "HEAD") == head
    save(FULL)
    assert (alpha / "factory.yaml").read_text() == LINE.replace("draft: true #", "draft: false #").replace(
        "target: main", "target: develop").replace(
        "        Thanks!\n", "        Thanks!\n      ci: [Tests, 'Browser, slow']\n      title_types: [feat, fix]\n").replace(
        "        role: result\n        kind: script\n", "        role: result\n        kind: agent\n").replace(
        "failed: stop  # tell the owner\n", "failed: stop  # tell the owner\n          ci_failed: implement\n"
        "        instructions: |-\n          Name the ticket.\n          Keep it short.\n")
    current = read()["delivery"]
    assert {key: current[key] for key in FULL} == FULL
    # WHEN the owner reverts every choice THEN the original file is back
    save({"title_types": [], "ci": [], "ci_failed": None, "kind": "script", "draft": True, "target": "main"})
    assert (alpha / "factory.yaml").read_text() == LINE


def test_budget_save_keeps_comments_too(alpha):
    request = actions.FactoryEdit(budget={"max_tokens": 5000}, revision=read()["revision"], preview=True)
    diff = actions.edit_factory_config(request, "alpha")["process_change"]["diff"]
    assert [line for line in diff.splitlines()[2:] if line[0] in "+-"] == [
        "-    limits: {rework: 2}", "+    limits: {rework: 2, budget: {max_tokens: 5000}}"]


@pytest.mark.parametrize("delivery,message", [
    ({"ci": ["Tests"], "automatic": False}, "automatic PR publication"),
    ({"ci_failed": "implement"}, "ci_failed needs the delivery station and publish.ci"),
    ({"ci": ["Tests"], "ci_failed": "absent"}, "Unknown station target"),
    ({"ci": ["Tests"], "ci_failed": "review"}, "skipped"),
    ({"mode": "none"}, "Remove the handoff"),
    ({"mode": "branch", "kind": "agent"}, "Choose the script"),
    ({"title_types": ["Feat"]}, "lowercase commit types"),
    ({"target": "../main"}, "Invalid target branch"),
    ({"instructions": "Be nice"}, "AI stations only"),
    ({"require_scenarios": True}, "approved plan with declared files"),
    ({"token": "x"}, "Invalid delivery settings"),
    ({}, "Invalid delivery settings"),
])
def test_invalid_combinations_are_explained_and_never_written(alpha, delivery, message):
    head = core.git(alpha, "rev-parse", "HEAD")
    with pytest.raises(ValueError, match=message):
        save(delivery)
    assert core.git(alpha, "rev-parse", "HEAD") == head


def test_stale_revision_and_foreign_commit_are_rejected(alpha):
    revision = read()["revision"]
    request = actions.FactoryEdit(delivery={"draft": False}, revision=revision, preview=True)
    digest = actions.edit_factory_config(request, "alpha")["process_change"]["digest"]
    (alpha / "README.md").write_text("Someone else was faster")
    head = commit(alpha)
    store.invalidate()
    for change in ({}, {"preview": False, "process_digest": digest}):
        with pytest.raises(actions.HTTPException) as error:
            actions.edit_factory_config(request.model_copy(update=change), "alpha")
        assert error.value.status_code == 409
    assert core.git(alpha, "rev-parse", "HEAD") == head and (alpha / "factory.yaml").read_text() == LINE


def test_only_choices_the_line_accepts_are_offered(alpha, monkeypatch):
    options = read()["delivery"]["options"]
    assert options["mode"] == ["pull_request", "branch", "local"]  # A declared handoff excludes none.
    assert options["kind"] == ["agent", "script"] and options["draft"] == [True, False]
    # A return to the review would skip the checks of the new revision.
    assert [item["id"] for item in options["ci_failed"]] == ["implement", "verify"]
    assert options["github"] and "approved plan" in options["scenarios_blocked"]
    # GIVEN a product review that merges on acceptance THEN a draft is not offered
    (alpha / "factory.yaml").write_text(LINE.replace("draft: true", "draft: false\n      on_accept: merge"))
    commit(alpha)
    store.invalidate()
    options = read()["delivery"]["options"]
    assert options["draft"] == [False] and options["mode"] == ["pull_request"]
    # GIVEN no GitHub connection THEN waiting for its workflows is refused before the approval
    monkeypatch.setattr(publication, "github_repo", lambda project: None)
    assert not read()["delivery"]["options"]["github"]
    with pytest.raises(ValueError, match="needs a GitHub connection"):
        save({"ci": ["Tests"]})


def test_named_operations_and_agent_settings_follow_the_writer(alpha):
    raw = LINE.replace("        role: result\n        kind: script\n",
                       "        uses: author_pr\n        model: fixture\n        instructions: Be brief.\n        retry_limits: {ci_failed: 1}\n"
                       ).replace("target: main", "target: main\n      ci: [Tests]").replace("# tell the owner", "# tell\n          ci_failed: implement")
    (alpha / "factory.yaml").write_text(raw)
    commit(alpha)
    store.invalidate()
    assert read()["delivery"]["kind"] == "agent"
    save({"mode": "branch", "kind": "script", "ci": [], "ci_failed": None})
    text = (alpha / "factory.yaml").read_text()
    assert yaml.load(text, factory_config.UniqueLoader)["workflows"]["feature"]["stations"]["publish"] == {
        "uses": "deliver", "on": {"pass": "complete", "failed": "stop"}}
    assert "# The only gate." in text and "# Reviewers merge on GitHub." in text


def test_scenarios_are_offered_for_an_approved_plan_with_files(alpha):
    (alpha / "factory-interface.yaml").write_text(
        "version: 1\nactions:\n  checks.test: {argv: [python3, check.py], report: junit.xml}\n")
    plan = """      specify:
        kind: agent
        outputs: {scenarios: {type: file, path: spec.md}}
        on: {pass: approval, questions: specify, failed: stop}
      approval: {kind: human, inputs: [specify.scenarios], on: {approve: implement, revise: specify, reject: stop}}
"""
    (alpha / "factory.yaml").write_text(LINE.replace("start: implement", "start: specify").replace(
        "    stations:\n", "    stations:\n" + plan).replace(
        "      implement:\n        kind: agent\n", "      implement:\n        kind: agent\n        inputs: [specify.scenarios]\n"))
    commit(alpha)
    store.invalidate()
    current = read()
    assert "contract_error" not in current and current["delivery"]["options"]["scenarios_blocked"] is None
    save({"require_scenarios": True})
    assert read()["delivery"]["require_scenarios"] is True
    save({"require_scenarios": False})
    assert "require_scenarios" not in (alpha / "factory.yaml").read_text()


def test_inherited_line_keeps_its_comments_and_its_fixed_writer(connected, monkeypatch):
    monkeypatch.setattr(publication, "github_repo", lambda project: "acme/print-shop")
    repo = connected[1] / "alpha"
    raw = "version: 1\nextends: hub # migrate later\nworkflows: {feature: {limits: {rework: 3}}}\n"
    (repo / "factory.yaml").write_text(raw)
    commit(repo)
    store.invalidate()
    options = read()["delivery"]["options"]
    assert options["kind"] == options["ci_failed"] == [] and "none" in options["mode"]
    save({"mode": "local", "title_types": ["feat"]})
    assert (repo / "factory.yaml").read_text() == raw.replace(
        "{rework: 3}}", "{rework: 3}, publish: {mode: local, title_types: [feat]}}")
    with pytest.raises(ValueError, match="complete line"):
        save({"kind": "agent"})


@pytest.mark.parametrize("raw,document,expected", [
    ("a: 1", {"a": 1, "b": "x: y"}, "a: 1\nb: 'x: y'\n"),
    ("a:\n  b: 1\n  # note\nc: 2\n", {"a": {"b": [1]}, "c": 2}, "a:\n  b: [1]\n  # note\nc: 2\n"),
    ("a:\n- 1\n- 2 # two\n# note\nb: 2\n", {"a": [3], "b": 2}, "a: [3] # two\n# note\nb: 2\n"),
    ("a: {b: 1, c: 2}\n", {"a": {"c": 2}}, "a: {c: 2}\n"),
    ("a: {b: 1}\r\nc: 2\r\n", {"a": {"b": 1}, "c": "x\ny"}, "a: {b: 1}\r\nc: |-\r\n  x\r\n  y\r\n"),
    ("a: old # why\n", {"a": "x\ny"}, 'a: "x\\ny" # why\n'),
    ("a:\nb: 2\n", {"a": True, "b": 2}, "a: true\nb: 2\n"),
    ("a:\n  b: 1\nc: 2\n", {"a": {}, "c": 2}, None),
])
def test_patch_touches_only_the_changed_value(raw, document, expected):
    text = yaml_patch.patch(raw, document)
    assert factory_config.parse(text) == document
    assert expected is None or text == expected

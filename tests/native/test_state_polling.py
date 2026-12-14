"""Windmill stores the return envelope of every poll, including idle tabs."""

from tests.native.test_verification_evidence import local_workspace, project_at
from windmill_factory import entry, store


def test_polls_return_the_full_workspace_only_on_change(tmp_path):
    with local_workspace(tmp_path):
        # GIVEN a fresh browser without a revision
        initial = entry.call("state", {})
        known = {"state_revision": initial["state_revision"]}
        assert not initial["data"]["projects"]

        # WHEN the browser polls unchanged data THEN no snapshot is persisted.
        store.invalidate()
        assert entry.call("state", known) == {"state_unchanged": known["state_revision"]}

        # WHEN a real repository appears THEN even an older tab gets the full new data.
        project = project_at(tmp_path / "project")
        store.invalidate()
        changed = entry.call("state", known)
        assert changed["state_revision"] != known["state_revision"]
        assert project["id"] in {item["id"] for item in changed["data"]["projects"]}
        assert entry.call("state", {}) == changed
        assert entry.call("state", {"state_revision": "invalid"}) == changed

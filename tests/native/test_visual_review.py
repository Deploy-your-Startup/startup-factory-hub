"""Contract → verification → delivery → GitHub requests without sending any user data."""

import json
import struct
import zlib
from pathlib import Path

import httpx
import pytest
import yaml

from windmill_factory import contracts, core, verification, visual_review


def png(color):
    def chunk(kind, raw):
        return struct.pack(">I", len(raw)) + kind + raw + struct.pack(">I", zlib.crc32(kind + raw))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes([0, color]))) + chunk(b"IEND", b""))


@pytest.fixture
def case(tmp_path, monkeypatch):
    root = tmp_path / "app"
    root.mkdir()
    monkeypatch.setattr(core, "DATA", tmp_path)
    (tmp_path / "review-evidence.json").write_text(json.dumps({"evidence_repo": "team/private-reviews"}))
    spec = {"screenshots": [{"id": "search-tablet", "title": "Search results", "before": "old.png", "after": "new.png"}]}
    action = {"argv": ["not-executed"], "evidence": spec}
    harness = contracts.interface(yaml.safe_dump({"version": 1, "actions": {"checks.search": action}}))
    harness["selected"] = ["checks.search"]
    core.git(root, "init", "-q")
    core.git(root, "-c", "user.name=Demo", "-c", "user.email=demo@example.com", "-c", "commit.gpgsign=false",
             "commit", "-qm", "Base", "--allow-empty")
    sha = core.git(root, "rev-parse", "HEAD")

    def capture(_):
        (root / "old.png").write_bytes(png(0))
        (root / "new.png").write_bytes(png(255))
        return {"exit_code": 0}

    def check(shell=capture):
        return verification.run_action(root, "checks.search", action, shell, sha)

    return root, harness, sha, check


def test_stale_missing_and_changed_images(case):
    root, harness, sha, check = case
    assert check(lambda _: {"exit_code": 0})["outcome"] == "screenshots_invalid"
    record = check()
    assert record["outcome"] == "passed"
    assert check()["outcome"] == "screenshots_stale"
    (root / "old.png").write_bytes(png(5))
    with pytest.raises(ValueError):
        visual_review.retain(root, harness, [record])
    for change in ({"screenshots": {}}, {"revision": "other"}):
        with pytest.raises(ValueError):
            verification.require_passing({"status": "pass", "checks": [record | change]}, harness, sha)


def test_upload_requires_private_destination_and_current_pr(case):
    root, harness, sha, check = case
    record = check()
    digests = visual_review.retain(root, harness, [record])
    run = {"harness": harness, "delivery": {"sha": sha, "screenshots": digests}}
    pr = {"head": {"repo": {"full_name": "team/app"}, "sha": sha}, "number": 7, "state": "open", "body": "Summary"}
    metadata = {"visibility": "public", "full_name": "team/private-reviews", "default_branch": "main"}
    writes = []

    def github(request):
        path = request.url.path
        if request.method != "GET":
            writes.append(path)
        if path == "/repos/team/app/pulls/7":
            if request.method == "PATCH":
                pr.update(json.loads(request.content))
            return httpx.Response(200, json=pr)
        assert path.startswith("/repos/team/private-reviews")
        if path.endswith("private-reviews"):
            return httpx.Response(200, json=metadata)
        return httpx.Response(200, json={"sha": "a" * 40, "object": {"sha": "ref"}, "tree": {"sha": "base"}})

    with httpx.Client(transport=httpx.MockTransport(github)) as client:
        def publish():
            visual_review.attach(client, {}, "team/app", pr, run)

        with pytest.raises(ValueError):
            publish()
        metadata["visibility"] = "private"
        pr["head"]["sha"] = "stale"
        with pytest.raises(ValueError):
            publish()
        assert not writes
        pr["head"]["sha"] = sha
        publish()
        count = len(writes)
        publish()
        assert len(writes) == count
        assert pr["body"].startswith("Summary\n\n")
        assert pr["body"].count("## Visual review") == 1
        assert pr["body"].count("![") == 2
        assert f"team/app/7/{sha}/search-tablet-before.png" in pr["body"]
        assert not list(Path(root).glob("**/review-images"))


def dynamic(guide="Write browser scenarios in tests/review.ts"):
    action = {"argv": ["browser"], "evidence": {"ai": {"directory": "shots", "guide": guide}}}
    harness = contracts.interface(yaml.safe_dump({"version": 1, "actions": {"checks.ui": action}}))
    return harness | {"selected": ["checks.ui"]}


def test_model_guidance_only_for_selected_action():
    from windmill_factory import visual_scenes

    for selected in ([], ["checks.ui"]):
        config = {"prompt": "Deliver", "context": {}, "harness": dynamic() | {"selected": selected}}
        visual_scenes.configure(config)
        assert ("visual_review" in config["context"]) == bool(selected)
        assert ("select 1" in config["prompt"]) == bool(selected)


@pytest.mark.parametrize("scenes", [
    [], {"no_ui": ""}, [{"id": "../outside", "title": "Bad"}],
    [{"id": "ok", "title": "Bad", "before": "other.png"}],
    [{"id": "ok", "title": "Same"}] * 2,
    [{"id": str(i), "title": "Many"} for i in range(7)],
    [{"id": "ok", "title": "Invalid\nTitle"}],
])
def test_bad_scenes(case, scenes):
    root, _, sha, _ = case
    action = dynamic()["actions"]["checks.ui"]

    def capture(_):
        (root / "shots").mkdir()
        (root / "shots/scenes.json").write_text(json.dumps(scenes))
        return {"exit_code": 0}

    assert verification.run_action(root, "checks.ui", action, capture, sha)["outcome"] == "screenshots_invalid"


@pytest.mark.parametrize("scenes", [
    {"no_ui": "Index change with no visible effects"},
    [{"id": "cart", "title": "Empty cart"}, {"id": "checkout", "title": "Checkout on tablet"}],
])
def test_model_scenes_pinned_to_check_and_delivery(case, scenes):
    root, _, sha, _ = case
    harness = dynamic()
    action = harness["actions"]["checks.ui"]
    folder = root / "shots"

    def capture(_):
        folder.mkdir()
        (folder / "scenes.json").write_text(json.dumps(scenes))
        if isinstance(scenes, list):
            for scene in scenes:
                for side in ("before", "after"):
                    (folder / (scene["id"] + "-" + side + ".png")).write_bytes(png(int(side == "after")))
        return {"exit_code": 0}

    check = verification.run_action(root, "checks.ui", action, capture, sha)
    assert verification.run_action(root, "checks.ui", action, capture, sha)["outcome"] == "screenshots_stale"
    checks = verification.require_passing({"status": "pass", "checks": [check]}, harness, sha)
    digests = visual_review.retain(root, harness, checks)
    delivery = {"scenes": check["scenes"], "screenshots": digests}
    _, images = visual_review.images_for({"harness": harness, "delivery": delivery})
    assert len(images) == (4 if isinstance(scenes, list) else 0)
    (folder / "scenes.json").write_text(json.dumps({"no_ui": "Changed later"}))
    with pytest.raises(ValueError):
        visual_review.retain(root, harness, checks)


def test_generated_gallery_uses_only_validated_ids(case):
    root, _, sha, _ = case
    harness = dynamic()
    scenes = [{"id": "map", "title": "Wide map"}, {"id": "pin", "title": "Open pin"}]

    def render(_):
        folder = root / "shots"
        folder.mkdir()
        (folder / "scenes.json").write_text(json.dumps(scenes))
        for scene in scenes:
            for side in ("before", "after"):
                (folder / (scene["id"] + "-" + side + ".png")).write_bytes(png(int(side == "after")))
        return {"exit_code": 0}

    check = verification.run_action(root, "checks.ui", harness["actions"]["checks.ui"], render, sha)
    delivery = {"sha": sha, "screenshots": visual_review.retain(root, harness, [check]), "scenes": check["scenes"]}
    pr = {"head": {"repo": {"full_name": "team/app"}, "sha": sha}, "number": 8, "state": "open", "body": "Maps"}

    def github(request):
        path = request.url.path
        if path == "/repos/team/app/pulls/8":
            if request.method == "PATCH":
                pr.update(json.loads(request.content))
            return httpx.Response(200, json=pr)
        assert path.startswith("/repos/team/private-reviews")
        if path.endswith("private-reviews"):
            return httpx.Response(200, json={
                "visibility": "private", "full_name": "team/private-reviews", "default_branch": "main",
            })
        return httpx.Response(200, json={"sha": "a" * 40, "object": {"sha": "ref"}, "tree": {"sha": "base"}})

    with httpx.Client(transport=httpx.MockTransport(github)) as client:
        for _ in range(2):
            visual_review.attach(client, {}, "team/app", pr, {"harness": harness, "delivery": delivery})
    assert pr["body"].count("![") == 4
    for scene in scenes:
        assert scene["title"] in pr["body"]
        assert f"team/app/8/{sha}/{scene['id']}-after.png" in pr["body"]


def test_bad_guide_and_linked_manifest(case):
    root, _, sha, _ = case
    with pytest.raises(ValueError):
        dynamic(" ")
    action = dynamic()["actions"]["checks.ui"]

    def capture(_):
        (root / "shots").mkdir()
        (root / "other.json").write_text(json.dumps({"no_ui": "skip"}))
        (root / "shots/scenes.json").symlink_to(root / "other.json")
        return {"exit_code": 0}

    assert verification.run_action(root, "checks.ui", action, capture, sha)["outcome"] == "screenshots_invalid"


def test_review_only_sees_opted_in_verified_images(case):
    from windmill_factory.providers import image_blocks
    root, harness, sha, check = case
    record = check()
    digests = visual_review.retain(root, harness, [record])
    evidence = {"status": "pass", "checks": [record], "delivery": {"sha": sha, "screenshots": digests}}
    assert not visual_review.review_input(harness, evidence)
    harness["actions"]["checks.search"]["review_images"] = True
    images = visual_review.review_input(harness, evidence)
    assert images == {"search-tablet-before.png": png(0), "search-tablet-after.png": png(255)}
    for protocol, kind in [("responses", "input_image"), ("openai", "image_url"),
                           ("anthropic", "image"), ("codex", "image")]:
        blocks = image_blocks(images, protocol)
        assert [b["type"] for b in blocks[1::2]] == [kind, kind]
        assert [b["text"] for b in blocks[::2]] == list(images)
    with pytest.raises(ValueError):
        visual_review.review_input(harness, evidence | {"delivery": {"sha": sha, "screenshots": {}}})
    with pytest.raises(ValueError):
        visual_review.review_input(harness, evidence | {"delivery": evidence["delivery"] | {"sha": "a" * 40}})


def test_a_project_can_use_its_own_image_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path)
    target = tmp_path / "review-evidence.json"
    target.write_text(json.dumps({"evidence_repo": "team/private-reviews", "projects": {"client/app": "client/images"}}))
    assert visual_review.evidence_repo("Client/App") == "client/images"
    assert visual_review.evidence_repo("team/app") == "team/private-reviews"
    target.write_text(json.dumps({"evidence_repo": None, "projects": {"client/app": "client/images"}}))
    with pytest.raises(ValueError):
        visual_review.evidence_repo("team/app")

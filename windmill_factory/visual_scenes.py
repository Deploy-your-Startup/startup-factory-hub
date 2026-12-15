"""Model-directed scenes within a startup-owned capture action."""

import json

from . import visual_evidence


def configure(config):
    for name in config["harness"].get("selected", []):
        action = config["harness"]["actions"][name]
        policy = action.get("evidence", {}).get("ai")
        if policy:
            config["context"]["visual_review"] = {"check": name, **policy}
            config["prompt"] += """
For each UI change, select 1–6 useful before/after scenes yourself based on the actual
diff and user journey. Prioritize changed states and layouts, including narrow screens
where relevant. Follow context.visual_review.guide to implement the captures with
synthetic data. Use the same seed and viewport on both revisions. For a new flow
show its real entry point on the base. Never invent images, include private data,
change the interface or grant new permissions. Verification runs the configured check
and collects the images. Do not try to inspect binary images via shell. For a purely
nonvisual change follow the guide's explicit no-UI procedure. Explain your choices."""
            return


def validate(policy):
    from .contracts import file_path

    if not isinstance(policy, dict) or set(policy) != {"directory", "guide"}:
        raise ValueError("Expected ai.directory and ai.guide")
    file_path(policy["directory"])
    guide = policy["guide"]
    if not isinstance(guide, str) or not guide.strip() or len(guide) > 4000:
        raise ValueError("Invalid visual guide")


def require_clean(root, policy):
    import os

    validate(policy)
    with visual_evidence._checkout(root) as (fd, flags):
        with visual_evidence._parent(fd, flags, policy["directory"], allow_missing=True) as (parent, name):
            if parent is None:
                return
            try:
                os.stat(name, dir_fd=parent, follow_symlinks=False)
            except FileNotFoundError:
                return
            raise ValueError("Scene output directory already exists")


def resolve(policy, scenes):
    validate(policy)
    if isinstance(scenes, dict) and set(scenes) == {"no_ui"}:
        reason = scenes["no_ui"]
        if isinstance(reason, str) and reason.isprintable() and 1 <= len(reason.strip()) <= 500:
            return None
    if not isinstance(scenes, list) or not 1 <= len(scenes) <= 6:
        raise ValueError("Expected one to six scenes or explicit no_ui reason")
    pairs = []
    for scene in scenes:
        if not isinstance(scene, dict) or set(scene) != {"id", "title"}:
            raise ValueError("Expected scene id and title")
        prefix = f"{policy['directory']}/{scene['id']}"
        pairs.append(dict(scene, before=prefix + "-before.png", after=prefix + "-after.png"))
    spec = {"screenshots": pairs}
    visual_evidence.validate(spec)
    return spec


def read(root, policy):
    validate(policy)
    with visual_evidence._checkout(root) as (fd, flags):
        data = visual_evidence._read_file(fd, flags, policy["directory"] + "/scenes.json", 16384)
    try:
        scenes = json.loads(data)
    except RecursionError as exc:
        raise ValueError("Invalid scene manifest") from exc
    return scenes, resolve(policy, scenes)

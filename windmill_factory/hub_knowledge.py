"""What the installed Hub supports. Read from the shipped code and guides, never from a copied prompt."""

import os
import re
import subprocess
from pathlib import PurePosixPath

from . import core, factory_config

# One line per station setting. A test fails when a new setting has no entry here.
SETTINGS = {
    "sandbox": "Network and write limits for the station's commands.",
    "require_scenarios": "Final check only. Every approved scenario needs a passing linked test.",
    "harness": "Runs an agent station in a native Claude Code or Codex session with its own tools and browser.",
    "runner": "Selects where the station runs.",
    "provider_id": "Model account of an agent station.",
    "model": "Model of an agent station.",
    "effort": "Thinking effort of an agent station.",
    "budget": "Spending limits of an agent station.",
    "skills": "Skill packages that are active from the first request.",
    "available_skills": "Skill packages the agent can activate itself.",
    "tools": "Named project actions the agent may call. Replaces its free shell.",
    "tool_policy": "Allow, ask or deny per tool call.",
    "before": "Project scripts that run before the agent.",
    "after": "Project scripts that run after the agent.",
    "crew": "Planning alone or together with the owner.",
    "refinement": "How the planning station works out the brief with the owner.",
    "draft_action": "Button text that requests the draft plan.",
    "wait_seconds": "Deadline of an approval.",
    "label": "Visible station name.",
    "instructions": "Additional instructions for an agent station.",
    "agent_turns": "Model call limit of an agent station.",
    "step_seconds": "Time limit of a station.",
    "inputs": "Project resources and values from earlier stations.",
    "outputs": "Typed values the station hands on.",
    "validate_outputs": "Checks the declared outputs of a station.",
    "checks": "Project checks of a check station, in order.",
    "setup": "Project setup actions before the checks.",
    "acceptance": "Whether the plan or local evidence is the acceptance reference.",
}
FOLDERS = {"docs": {".md"}, "windmill_factory": {".py"}}


def revision():
    """The commit of this Hub, or None when the image was built without one."""
    value = os.environ.get("HUB_REVISION", "").strip()
    if not value and (core.ROOT / ".git").exists():
        try:
            value = subprocess.check_output(
                ["git", "-C", str(core.ROOT), "rev-parse", "HEAD"], stderr=subprocess.DEVNULL, timeout=10, text=True
            ).strip()
        except (OSError, subprocess.SubprocessError):
            return None
    return value if re.fullmatch(r"[A-Za-z0-9._-]{1,64}", value) else None


def paths():
    """Shipped guides and Hub code. Runtime data and credentials live outside these folders."""
    result = []
    for folder, suffixes in FOLDERS.items():
        for path in (core.ROOT / folder).rglob("*"):
            if path.suffix in suffixes and path.is_file() and not path.is_symlink():
                result.append(path.relative_to(core.ROOT).as_posix())
    return sorted(result)


def read(path):
    if PurePosixPath(path).as_posix() != path or path not in paths():
        raise ValueError("This is not a guide or source file of the Hub. Use hub_list to find one.")
    return (core.ROOT / path).read_text(encoding="utf-8")


def describe(editable):
    """The current settings, and which of them the Factory Engineer may propose."""
    return {
        "revision": revision() or "Unknown. State this in a Hub report.",
        "station_settings": {
            key: {"meaning": SETTINGS.get(key, "See the Hub guides."), "engineer_may_propose": key in editable}
            for key in sorted(factory_config.OPTIONS)
        },
        "guides": [path for path in paths() if path.startswith("docs/")],
    }

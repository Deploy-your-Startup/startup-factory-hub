"""Install native scripts/flow and import legacy records. Does not stop the old application."""

import argparse
import importlib
import hashlib
import secrets
import shutil
import json
import os
import re
import shlex
import sqlite3
import sys
import time
from pathlib import Path
import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

parser = argparse.ArgumentParser()
parser.add_argument("--workspace", default="factory")
parser.add_argument("--data", type=Path, default=ROOT / ".local")
parser.add_argument("--private-credentials", action="store_true", help="Require loopback model and Git brokers.")
parser.add_argument("--kubernetes-runners", action="store_true", help="Require the offline order controller.")
parser.add_argument("--import-legacy", action="store_true")
parser.add_argument("--base-url", default=os.environ.get("WM_BASE_URL", "http://127.0.0.1:8800"))
parser.add_argument("--password-file", type=Path, default=ROOT / ".local/windmill-admin-password")
args = parser.parse_args()
if args.private_credentials and not args.kubernetes_runners:
    parser.error("Private credentials require isolated project commands.")
min_free_gb = float(os.environ.get("FACTORY_MIN_FREE_GB") or 0)
if not 0 <= min_free_gb < 10000:
    parser.error("FACTORY_MIN_FREE_GB must be a number of gigabytes.")
local_admin = not os.environ.get("WM_TOKEN")
if local_admin:
    password = args.password_file.read_text().strip() if args.password_file.exists() else "changeme"
    for attempt in range(60):
        try:
            response = httpx.post(
                args.base_url.rstrip("/") + "/api/auth/login",
                json={"email": "admin@windmill.dev", "password": password},
                trust_env=False,
                timeout=30,
            )
            if response.status_code < 500:
                break
        except httpx.ConnectError:
            pass
        time.sleep(1)
    else:
        raise RuntimeError("Windmill is unreachable.")
    response.raise_for_status()
    os.environ.update(WM_TOKEN=response.text.strip('"'), WM_BASE_URL=args.base_url)
    if not args.password_file.exists():
        password = secrets.token_urlsafe(32)
        changed = httpx.post(
            args.base_url.rstrip("/") + "/api/users/setpassword",
            headers={"Authorization": "Bearer " + os.environ["WM_TOKEN"]},
            json={"password": password},
            trust_env=False,
            timeout=30,
        )
        changed.raise_for_status()
        args.password_file.parent.mkdir(parents=True, exist_ok=True)
        args.password_file.write_text(password)
        args.password_file.chmod(0o600)
os.environ.update(WM_WORKSPACE=args.workspace, FACTORY_DATA=str(args.data.resolve()))
store = importlib.import_module("windmill_factory.store")
flow = importlib.import_module("windmill_factory.flow")
runtime_environment = importlib.import_module("windmill_factory.runtime_environment")
certificate_exports = runtime_environment.certificate_exports()

if not store.request("POST", "/workspaces/exists", {"id": args.workspace}):
    store.request("POST", "/workspaces/create", {"id": args.workspace, "name": "Factory"})
# Windmill v1.910 prioritizes stored tags over CUSTOM_TAGS and checks scoped UI tokens.
# An external token must never implicitly change its instance's global settings.
if local_admin:
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", args.workspace):
        raise ValueError("Invalid workspace ID for Factory worker tags")
    endpoint = "/settings/global/custom_tags"
    tags = store.request("GET", endpoint)
    if tags is not None:
        if not isinstance(tags, list) or not all(isinstance(item, str) for item in tags):
            raise ValueError("Invalid Windmill custom_tags setting")
        updated = tags.copy()
        for tag in ("factory-control", "factory-work"):
            if tag in tags:
                continue
            scoped = [item for item in tags if item.startswith(tag + "(")]
            if not scoped:
                updated.append(f"{tag}({args.workspace})")
                continue
            if len(scoped) != 1 or not re.fullmatch(r"[a-z-]+\([a-zA-Z0-9_*+-]+\)", scoped[0]):
                raise ValueError(f"Check the existing Windmill workspace policy for {tag}")
            previous = scoped[0]
            allowed = previous[len(tag) + 1:-1].split("+")
            if args.workspace not in [item.rstrip("*") for item in allowed]:
                updated[updated.index(previous)] = previous[:-1] + f"+{args.workspace})"
        if updated != tags:
            store.request("POST", endpoint, {"value": updated})
if not store.request("GET", store.api("/folders/exists/factory")):
    store.request("POST", store.api("/folders/create"), {"name": "factory", "owners": [], "extra_perms": {}})
if not store.request("GET", store.api("/resources/type/exists/factory_record")):
    store.request(
        "POST",
        store.api("/resources/type/create"),
        {"name": "factory_record", "schema": {"type": "object"}, "description": "Factory metadata"},
    )
actions = json.loads((ROOT / "windmill/actions.json").read_text())
operations = sorted(
    {item["action"] for item in actions}
    | {"review_lines", "scheduled_start", "execute_stage", "checkpoint", "prepare_gate", "consume_gate", "fail_run", "device_login_wait"}
)
# The board polls these reads and waits for the answer. Windmill would keep every answer, up to 1 MB each.
# Only delete_after_use works here: the source build never processes delete_after_secs.
discarded = {"state", "run"}
hashes = {}
args.data.mkdir(parents=True, exist_ok=True, mode=0o700)
identity = args.data / "identity-key"
if not identity.exists():
    previous = args.data / "ui-token"
    identity.write_text(previous.read_text() if previous.exists() else secrets.token_urlsafe(32))
    identity.chmod(0o600)
# Script hashes point at immutable domain code as well as immutable wrapper source.
source_files = sorted((ROOT / "windmill_factory").glob("*.py")) + [
    ROOT / "windmill_factory/legacy-v1.yaml",
    ROOT / "windmill/actions.json",
    ROOT / "scripts/git-askpass.py",
    ROOT / "sprowi/experiment-metrics.mjs",
    ROOT / "sprowi/measure-experiment.mjs",
]
digest = hashlib.sha256()
for file in source_files:
    digest.update(str(file.relative_to(ROOT)).encode())
    digest.update(file.read_bytes())
release = args.data.resolve() / "releases" / digest.hexdigest()[:20]
for file in source_files:
    target = release / file.relative_to(ROOT)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        shutil.copy2(file, target)

admin_token = args.data / "native-admin-token"
admin_token.write_text(os.environ["WM_TOKEN"])
admin_token.chmod(0o600)
home = args.data.resolve() / "worker-home"
home.mkdir(exist_ok=True)
for operation in operations:
    path = "f/factory/" + operation
    python = ROOT / ".venv/bin/python"
    content = "\n".join(
        [
            'payload="$1"',
            *certificate_exports,
            *(["export FACTORY_PRIVATE_CREDENTIALS=1"] if args.private_credentials else []),
            *(["export FACTORY_KUBERNETES_RUNNERS=1"] if args.kubernetes_runners else []),
            # Compose sets this limit on the worker that runs the installer.
            *([f"export FACTORY_MIN_FREE_GB={min_free_gb}"] if min_free_gb else []),
            "export PYTHONPATH=" + shlex.quote(str(release)),
            "export FACTORY_DATA=" + shlex.quote(str(args.data.resolve())),
            "export HOME=" + shlex.quote(str(home)),
            "export PATH=" + shlex.quote(str(Path.home() / ".local/bin")) + ':"$PATH"',
            "exec "
            + shlex.quote(str(python))
            + " -m windmill_factory.entry "
            + shlex.quote(operation)
            + ' "$payload"',
            "",
        ]
    )
    old = store.request("GET", store.api("/scripts/get/p/" + path), missing=True)
    body = {
        "path": path,
        "summary": "Factory · " + operation,
        "description": "Native worker operation. No Factory HTTP server.",
        "language": "bash",
        "content": content,
        "schema": {"type": "object", "properties": {"payload": {"type": "string", "default": "{}"}}},
        "kind": "script",
        "tag": "factory-work"
        if operation
        in {
            "inspect_product",
            "scheduled_start",
            "line_order",
            "discovery",
            "execute_stage",
            "device_login_wait",
            "coach_message",
            "connect_provider",
            "register_provider",
            "provider_test",
            "connect_browser_login",
            "use_existing",
            "save_project_registry",
            "sync_project_registry",
        }
        else "factory-control",
        "timeout": 3600 if operation in {"scheduled_start", "line_order", "discovery", "execute_stage", "device_login_wait", "coach_message"} else 300,
        "delete_after_use": operation in discarded,
    }
    if old:
        body["parent_hash"] = old["hash"]
        if (
            old.get("content") == content
            and old.get("tag") == body["tag"]
            and bool(old.get("delete_after_use")) == body["delete_after_use"]
        ):
            hashes[path] = old["hash"]
            continue
    store.request("POST", store.api("/scripts/create"), body)
    # The create endpoint returns unquoted hex, which may resemble a JSON number.
    saved = store.request("GET", store.api("/scripts/get/p/" + path))
    if saved["content"] != content:
        raise RuntimeError("Windmill script changed during installation: " + path)
    hashes[path] = saved["hash"]
store.put("settings", "native_scripts", {"hashes": hashes})
path = "f/factory/order"
old = store.request("GET", store.api("/flows/get/" + path), missing=True)
store.request(
    "POST",
    store.api("/flows/update/" + path if old else "/flows/create"),
    {"path": path, **flow.definition()},
)
if args.import_legacy:
    with sqlite3.connect("file:" + str(ROOT / ".local/factory.sqlite") + "?mode=ro", uri=True) as db:
        # Resources are imported once. Existing native edits must never be overwritten by a rerun.
        for table in ("settings", "projects", "factories", "runs", "steps"):
            for key, value in db.execute(
                "SELECT " + ("key" if table == "settings" else "id") + ", value FROM " + table
            ):
                if table == "settings" and key in {"windmill", "tool_mounts", "native_scripts"}:
                    continue
                if store.get(table, key) is None:
                    record = json.loads(value)
                    if table in {"runs", "steps"}:
                        record["execution"] = "legacy"
                        if table == "runs" and record["state"] not in {"completed", "stopped"}:
                            record.update(
                                legacy_state=record["state"],
                                state="stopped",
                                stopped=True,
                                error="Historical run archived. Answers are kept; a new attempt runs in Windmill.",
                            )
                    store.put(table, key, record)
timer = "f/factory/line_review_timer"
if not store.request("GET", store.api("/schedules/get/" + timer), missing=True):
    store.request("POST", store.api("/schedules/create"), {
        "path": timer, "schedule": "0 17 * * * *", "timezone": "UTC", "enabled": True,
        "script_path": "f/factory/review_lines", "is_flow": False, "args": {"payload": "{}"},
    })
ui_token = args.data / "native-ui-token"
ui_scopes = ["jobs:read"] + sorted({"jobs:run:scripts:f/factory/" + a["action"] for a in actions})
scope_file = args.data / "native-ui-scopes.json"
saved_scopes = json.loads(scope_file.read_text()) if scope_file.exists() else []
if not ui_token.exists() or saved_scopes != ui_scopes:
    token = store.request(
        "POST",
        "/users/tokens/create",
        {
            "label": "Factory surface",
            "workspace_id": args.workspace,
            "scopes": ui_scopes,
        },
    )
    ui_token.write_text(token)
    ui_token.chmod(0o600)
    scope_file.write_text(json.dumps(ui_scopes) + "\n")
config = {
    "release": release.name,
    "workspace": args.workspace,
    "base_url": store.connection()[0],
    "data": str(args.data.resolve()),
    "flow_path": path,
}
(args.data / "windmill-native.json").write_text(json.dumps(config, indent=2) + "\n")
print(
    "Native Windmill scripts and flow installed in workspace",
    args.workspace,
    "(" + str(len(hashes)) + " scripts).",
)

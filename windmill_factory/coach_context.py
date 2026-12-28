"""Read-only evidence for a Factory adviser and its repository browser."""

import json
import re
import subprocess

import yaml
from pathlib import PurePosixPath

from windmill_factory import core, factories, hub_knowledge, sessions, write_policy

ACTIONS = (
    "repository_list",
    "repository_read",
    "repository_search",
    "repository_refresh",
    "runs_list",
    "run_read",
    "run_diff",
    "step_read",
    "hub_list",
    "hub_read",
    "hub_search",
)
TOOL = {
    "type": "function",
    "function": {
        "name": "inspect_factory",
        "description": (
            "Read this Factory's connected repository and all its historical orders/attempts. "
            "repository_refresh fetches the configured source branch, never runs jobs or changes source files. "
            "repository_list filters filenames by query; repository_read reads path; repository_search searches "
            "literal text. Optional run_id selects that attempt's committed repository instead of the source. "
            "runs_list lists attempts newest first; run_read includes configuration, human answers and steps; "
            "run_diff shows changes for path (list changed_files via run_read first). "
            "run_read section=configuration reads the frozen factory YAML; summary returns paged attempts details. "
            "step_read sections: summary, log, session. A long session event spans several parts. offset is a zero-based file/line/event/attempt offset. "
            "hub_list, hub_read and hub_search read the guides and Python code of the installed Factory Hub. "
            "Use next_offset to continue. Secrets, binary files and symlink targets are not readable."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": list(ACTIONS)},
                "path": {"type": "string"},
                "query": {"type": "string"},
                "run_id": {"type": "string"},
                "step_id": {"type": "string"},
                "section": {"type": "string", "enum": ["summary", "log", "session", "configuration"]},
                "offset": {"type": "integer", "minimum": 0},
            },
            "required": ["action"],
            "additionalProperties": False,
        },
    },
}


def clean(value):
    from windmill_factory.coach import scrub

    return json.loads(scrub(json.dumps(value, ensure_ascii=False)))


def secret_path(path):
    name = PurePosixPath(path).name.lower()
    return (
        name == ".env"
        or (name.startswith(".env.") and not name.endswith(("example", "sample", "template", "dist")))
        or name in ("auth.json", "credentials.json", "id_rsa", "id_ed25519")
        or name.endswith((".pem", ".key", ".p12", ".pfx", ".kdbx"))
        or ".git" in PurePosixPath(path).parts
    )


def page(items, offset, count=60):
    selected, size = [], 0
    for item in items[offset : offset + count]:
        length = len(json.dumps(item, ensure_ascii=False))
        if selected and size + length > 16000:
            break
        selected.append(item)
        size += length
    end = offset + len(selected)
    return {"items": selected, "next_offset": end if end < len(items) else None, "total": len(items)}


def event_parts(events, size=8000):
    """Split long events so that every recorded character stays readable page by page."""
    result = []
    for number, event in enumerate(events):
        text = event["text"]
        parts = [text[i : i + size] for i in range(0, len(text), size)] or [""]
        for index, part in enumerate(parts, 1):
            row = {**event, "event": number, "text": part}
            if len(parts) > 1:
                row.update(part=index, parts=len(parts))
            if len(text) >= sessions.LIMIT and index == len(parts):
                row["note"] = "The recording stops here. The original output was longer."
            result.append(row)
    return result


class Reader:
    def __init__(self, factory_id):
        self.factory = factories.require(factory_id)
        self.project = (
            core.get("projects", self.factory["project_id"]) if self.factory["project_id"] else None
        )
        self.snapshots = {}
        self.trees = {}
        if self.project:
            try:
                sha = core.git(
                    core.mirror(self.project), "rev-parse", "--verify", "refs/factory/inspection^{commit}"
                )
            except RuntimeError:
                sha = self.project["sha"]
            self.snapshots[""] = (self.project, sha)

    def run(self, run_id):
        if not isinstance(run_id, str) or not re.fullmatch(r"[a-f0-9]{12}", run_id):
            raise ValueError("Please choose a valid run.")
        run = core.get("runs", run_id)
        if not run or factories.for_run(run) != self.factory["id"]:
            raise ValueError("The run does not belong to this factory.")
        return run

    def snapshot(self, run_id=""):
        if run_id and run_id not in self.snapshots:
            run = self.run(run_id)
            self.snapshots[run_id] = (core.get("projects", run["project_id"]), run["sha"])
        if run_id not in self.snapshots:
            raise ValueError("This factory has no connected repository yet.")
        return self.snapshots[run_id]

    def repository_info(self):
        if not self.project:
            return None
        return {
            "name": self.project["name"],
            "ref": self.project["ref"],
            "sha": self.snapshot()[1],
            "note": "Saved source revision. repository_refresh fetches the current branch revision.",
        }

    def tree(self, project, sha):
        key = (project["id"], sha)
        if key not in self.trees:
            raw = subprocess.check_output(
                ["git", "-C", str(core.mirror(project)), "ls-tree", "-r", "-z", sha], timeout=30
            ).decode("utf-8", errors="replace")
            entries = {}
            for record in raw.split("\0"):
                if not record:
                    continue
                meta, path = record.split("\t", 1)
                mode, kind, oid = meta.split()
                entries[path] = {"mode": mode, "kind": kind, "oid": oid}
            self.trees[key] = entries
        return self.trees[key]

    def blob(self, project, sha, path):
        if not path or path.startswith("/") or ".." in PurePosixPath(path).parts or secret_path(path):
            raise ValueError("This file path is not readable; credentials stay hidden.")
        entry = self.tree(project, sha).get(path)
        if not entry or entry["mode"] not in ("100644", "100755") or entry["kind"] != "blob":
            raise ValueError("Not a regular file in this commit. Links are not followed.")
        size = int(core.git(core.mirror(project), "cat-file", "-s", entry["oid"]))
        if size > 1_000_000:
            raise ValueError("The file is larger than 1 MB. Please choose a smaller text file.")
        raw = subprocess.check_output(
            ["git", "-C", str(core.mirror(project)), "cat-file", "blob", entry["oid"]], timeout=30
        )
        if b"\0" in raw:
            raise ValueError("Binary files cannot be read as text here.")
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            raise ValueError("The file is not UTF-8 text.") from None

    def hub(self, action, path, query, offset):
        if action == "hub_read":
            return {"path": path, "offset": offset, **page(hub_knowledge.read(path).splitlines(), offset, 120)}
        names = hub_knowledge.paths()
        if action == "hub_list":
            return page([name for name in names if query.casefold() in name.casefold()], offset, 100)
        if not query.strip():
            raise ValueError("Please enter a search text.")
        hits = [
            {"path": name, "line": number, "text": line[:300]}
            for name in names
            for number, line in enumerate(hub_knowledge.read(name).splitlines(), 1)
            if query.casefold() in line.casefold()
        ]
        return page(hits, offset, 40)

    def inspect(self, action, path="", query="", run_id="", step_id="", section="summary", offset=0):
        if action not in ACTIONS or type(offset) is not int or not 0 <= offset <= 10_000_000:
            raise ValueError("Invalid research request.")
        if not all(isinstance(v, str) and len(v) <= 1000 for v in (path, query, run_id, step_id, section)):
            raise ValueError("Invalid research parameters.")
        if action.startswith("hub_"):
            return clean({"hub_revision": hub_knowledge.revision(), **self.hub(action, path, query, offset)})
        if action.startswith("repository_"):
            project, sha = self.snapshot(run_id)
            if action == "repository_refresh":
                if run_id:
                    raise ValueError("A run keeps its saved commit.")
                with core.LOCK:
                    core.command(
                        [
                            "git",
                            "-C",
                            str(core.mirror(project)),
                            "fetch",
                            "--no-tags",
                            "origin",
                            project["ref"],
                        ],
                        env=core.git_auth_env(project),
                        timeout=45,
                    )
                    sha = core.git(core.mirror(project), "rev-parse", "FETCH_HEAD^{commit}")
                    core.git(core.mirror(project), "update-ref", "refs/factory/inspection", sha)
                self.snapshots[""] = (project, sha)
                return {"sha": sha, "ref": project["ref"], "refreshed": True}
            evidence = {"sha": sha, "run_id": run_id or None, "project": project["name"]}
            if action == "repository_read":
                lines = self.blob(project, sha, path).splitlines()
                return clean({**evidence, "path": path, "offset": offset, **page(lines, offset, 120)})
            entries = self.tree(project, sha)
            if action == "repository_list":
                files = [
                    {"path": p, "readable": e["mode"] in ("100644", "100755") and not secret_path(p)}
                    for p, e in entries.items()
                    if query.casefold() in p.casefold()
                ]
                return clean({**evidence, **page(files, offset, 100)})
            if not query.strip():
                raise ValueError("Please enter a search text.")
            paths = [
                p for p, e in entries.items() if e["mode"] in ("100644", "100755") and not secret_path(p)
            ]
            matches = []
            end = min(offset + 100, len(paths))
            skipped = []
            for p in paths[offset:end]:
                try:
                    lines = self.blob(project, sha, p).splitlines()
                except ValueError:
                    skipped.append(p)
                    continue
                hits = [
                    {"line": i + 1, "text": line[:300]}
                    for i, line in enumerate(lines)
                    if query.casefold() in line.casefold()
                ]
                if hits:
                    matches.append({"path": p, "matches": hits[:5], "more_matches": len(hits) > 5})
                if len(matches) >= 8:
                    end = paths.index(p) + 1
                    break
            return clean(
                {
                    **evidence,
                    "matches": matches,
                    "skipped": skipped,
                    "next_offset": end if end < len(paths) else None,
                    "total_files": len(paths),
                }
            )
        if action == "runs_list":
            runs = sorted(
                (r for r in core.all_items("runs") if factories.for_run(r) == self.factory["id"]),
                key=lambda r: (r["created"], r["id"]),
                reverse=True,
            )
            return clean(
                page(
                    [
                        {
                            k: r.get(k)
                            for k in (
                                "id",
                                "order_id",
                                "task",
                                "state",
                                "stage",
                                "created",
                                "sha",
                                "parent_run_id",
                            )
                        }
                        for r in runs
                    ],
                    offset,
                    30,
                )
            )
        if action == "step_read":
            if not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", step_id):
                raise ValueError("Invalid process visit.")
            step = core.get("steps", step_id)
            if not step:
                raise ValueError("Process visit not found.")
            self.run(step["run_id"])
            if section == "log":
                log = core.DATA / "jobs" / step_id / "container.log"
                if step.get("execution") == "windmill":
                    from windmill_factory import actions

                    # Command output is for the owner. ADR 0010 keeps it away from other agents.
                    result = page(actions.native_log(step_id).splitlines(), offset, 120)
                elif log.exists():
                    with log.open(errors="replace") as handle:
                        import itertools

                        lines = list(itertools.islice(handle, offset, offset + 121))
                    selected = page([line[:2000].rstrip() for line in lines[:120]], 0, 120)
                    result = {
                        "items": selected["items"],
                        "next_offset": offset + len(selected["items"])
                        if selected["next_offset"] is not None or len(lines) > 120
                        else None,
                    }
                else:
                    result = {"items": [], "next_offset": None, "note": "No log available."}
            elif section == "session":
                result = page(event_parts(sessions.events(step) or []), offset, 30)
            elif section == "summary":
                result = core.public_step(step)
            else:
                raise ValueError("Unknown process view.")
            return clean({"step_id": step_id, "run_id": step["run_id"], "section": section, "data": result})
        run = self.run(run_id)
        project = core.get("projects", run["project_id"])
        if action == "run_diff":
            self.blob(
                project, run["base_sha"] if path not in self.tree(project, run["sha"]) else run["sha"], path
            )
            diff = core.git(
                core.mirror(project),
                "diff",
                "--no-ext-diff",
                "--no-textconv",
                run["base_sha"],
                run["sha"],
                "--",
                ":(literal)" + path,
            )
            return clean({"run_id": run_id, "path": path, **page(diff.splitlines(), offset, 120)})
        if section == "configuration":
            lines = yaml.safe_dump(run["flow"], allow_unicode=True, sort_keys=False).splitlines()
            return clean({"run_id": run_id, "section": section, **page(lines, offset, 120)})
        if section != "summary":
            raise ValueError("Unknown run view.")
        changed = core.git(core.mirror(project), "diff", "--name-only", run["base_sha"], run["sha"])
        public_run = core.public_run(run)
        public_run.pop("history", None)
        answers = page(public_run.pop("messages", []), offset, 30)
        public_run["configuration"].pop("flow", None)
        steps = page([core.public_step(s) for s in core.run_steps(run_id)], offset, 30)
        files = page(changed.splitlines(), offset, 100)
        return clean(
            {
                "run": public_run,
                "steps": steps["items"],
                "human_answers": answers["items"],
                "changed_files": files["items"],
                "next_offsets": {
                    "steps": steps["next_offset"],
                    "human_answers": answers["next_offset"],
                    "changed_files": files["next_offset"],
                },
                "effective_write_paths": write_policy.allowed_paths(run, project),
                "note": "run_read section=configuration shows the saved Factory configuration.",
            }
        )


def initialization_context(reader, missing):
    """Give the adviser pinned setup evidence without executing repository code."""
    project = reader.project
    reader.snapshots[""] = (project, project["sha"])
    listing = reader.inspect("repository_list")
    sources = [{"action": "repository_list", "sha": project["sha"]}]
    names = {"readme.md", "agents.md", "package.json", "pyproject.toml", "mise.toml",
             "makefile", "justfile", "factory.yaml", "factory-interface.yaml"}
    paths = sorted(reader.tree(project, project["sha"]), key=lambda path: (path.count("/"), path))
    documents = {}
    for path in paths:
        if PurePosixPath(path).name.lower() not in names or path.count("/") > 2:
            continue
        try:
            documents[path] = reader.inspect("repository_read", path=path)
            sources.append({"action": "repository_read", "path": path, "sha": project["sha"]})
        except ValueError:
            continue
        if len(documents) == 12:
            break
    return {"missing_files": missing, "files": listing, "documents": documents}, sources

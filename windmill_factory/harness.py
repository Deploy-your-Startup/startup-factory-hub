"""One project skill runtime for the local CLI and Windmill feature workers."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess

from . import core


def tree(repo, sha, root):
    """Treat directory resources as packages. Never traverse the working copy."""
    from .contracts import file_path, read_blob

    entry = core.git(repo, "ls-tree", sha, "--", ":(literal)" + root)
    if not entry.startswith("040000 tree "):
        return None
    oid = entry.split()[2]
    raw = subprocess.check_output(["git", "-C", str(repo), "ls-tree", "-rlz", oid])
    files = []
    for row in raw.decode().split("\0")[:-1]:
        meta, name = row.split("\t", 1)
        mode, kind, _, size = meta.split()
        if mode not in ("100644", "100755") or kind != "blob" or int(size) > 4 * 1024 * 1024:
            raise ValueError(f"{root}/{name}: a regular file of up to 4 MiB is required.")
        if len(files) >= 128 or len(name) > 256 or not name.isprintable():
            raise ValueError(f"{root}: too many files or invalid file name.")
        files.append(file_path(name))
    text = read_blob(repo, sha, root + "/SKILL.md")
    if not text.strip() or len(text) > 48000:
        raise ValueError(f"{root}/SKILL.md: 1 to 48000 characters required.")
    description = next((s.partition(":")[2].strip() for s in text.splitlines()
                        if s.startswith("description:")), "")
    return {"path": root, "tree": oid, "files": files, "description": description[:240]}


def configure(config, station):
    packages = config["harness"].get("packages", {})
    required = [key for key in station.get("skills", []) if key in packages]
    optional = station.get("available_skills", [])
    if required or optional or "tools" in station:
        config["access"] = {"required": required, "optional": optional, "tools": station.get("tools")}


def function(name, description, **fields):
    properties = {k: {"type": "string", **({"enum": ids} if ids else {})} for k, ids in fields.items()}
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties,
                           "required": list(fields), "additionalProperties": False}}}


class Runtime:
    def __init__(self, config, execute):
        self.repo = config["workdir"]
        self.harness = config.get("harness", {})
        self.access = config.get("access", {})
        self.execute = execute
        self.events = list(config.get("resume", {}).get("harness_events", []))
        self.packages = {k: self.harness["packages"][k] for mode in ("required", "optional")
                         for k in self.access.get(mode, [])}
        self.active = {e["id"] for e in self.events if e["tool"] == "activate_skill" and e["ok"]}
        self.actions = self.access.get("tools") or []
        self.private = config.get("private_inputs", {})
        self.inputs = config.get("project_inputs", {}) | self.private

    def missing(self):
        return [k for k in self.access.get("required", []) if k not in self.active]

    def catalog(self):
        return {k: {"required": k in self.access["required"], "description": p["description"],
                    "tree": p["tree"]} for k, p in self.packages.items()}

    def tools(self, defaults):
        if not self.access:
            return defaults
        tools = []
        remaining = sorted(self.packages.keys() - self.active)
        if remaining:
            tools.append(function("activate_skill", "Activate an optional project skill before using it.",
                                  id=remaining))
        if self.active:
            tools.append(function("read_skill_file", "Read a UTF-8 reference from an active package.",
                                  id=sorted(self.active), path=None))
        if self.inputs:
            tools.append(function("read_project_input", "Read a declared project file or plan at the input commit.",
                                  id=list(self.inputs)))
        if self.actions:
            tools.append(function("run_action", "Run one approved project action without extra arguments.",
                                  id=self.actions))
        if self.access.get("tools") is None:
            tools.extend(defaults)
        return tools

    def invoke(self, name, args):
        from .contracts import read_blob

        fields = {"id", "path"} if name == "read_skill_file" else {"id"}
        if not isinstance(args, dict) or set(args) != fields or not all(isinstance(v, str) for v in args.values()):
            raise ValueError("Invalid tool arguments.")
        key = args["id"]
        package = self.packages.get(key)
        event = {"tool": name, "id": key, "ok": False}
        self.events.append(event)
        if name == "read_project_input" and key in self.inputs and not self.missing():
            revision, filename = self.inputs[key]
            text = filename if key in self.private else read_blob(self.repo, revision, filename)
            if len(text) > 48000:
                raise ValueError("Project file too large.")
            event.update(ok=True, revision=revision)
            return {**event, "content": text}
        if name == "run_action" and key in self.actions and not self.missing():
            for item in self.packages.values():
                changed = subprocess.check_output([
                    "git", "-C", str(self.repo), "diff", "--name-only", self.harness["base_sha"],
                    "--", ":(literal)" + item["path"],
                ])
                if changed:
                    raise ValueError("The skill directory has changed since the input commit.")
            argv = self.harness["actions"][key]["argv"]
            event["argv_sha256"] = hashlib.sha256(json.dumps(argv).encode()).hexdigest()
            result = self.execute(argv)
            event.update(exit_code=result["exit_code"], ok=result["exit_code"] == 0)
            return result
        if name == "activate_skill" and key in self.active:
            raise ValueError("Package already activated.")
        if not package or name not in ("activate_skill", "read_skill_file"):
            raise ValueError("Tool or ID not approved.")
        event["tree"] = package["tree"]
        path = args.get("path", "SKILL.md")
        if name == "read_skill_file" and (key not in self.active or self.missing()):
            raise ValueError("Activate the package first.")
        if path not in package["files"]:
            raise ValueError("The file does not belong to the package.")
        text = read_blob(self.repo, self.harness["base_sha"], package["path"] + "/" + path)
        if len(text) > 48000:
            raise ValueError("Text reference too large.")
        event.update(path=path, ok=True)
        result = {**event, "content": text}
        if name == "activate_skill":
            self.active.add(key)
            result["files"] = package["files"]
        return result


def main():
    """Local, explicit participant. No Windmill service or model account required."""
    from . import contracts, worker

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--workflow", help="Line in factory.yaml. Default: feature, or the first line")
    parser.add_argument("--station", required=True)
    parser.add_argument("command", choices=["list", "activate", "read", "run"])
    parser.add_argument("id", nargs="?")
    parser.add_argument("path", nargs="?")
    args = parser.parse_args()
    repo = args.repo.resolve()
    sha = core.git(repo, "rev-parse", "HEAD")
    flow, harness = contracts.resolve(repo, sha, core.FLOW, workflow=args.workflow)
    if not flow.get("explicit"):
        parser.error("Provide the complete project workflow in factory.yaml.")
    stage = flow["stations"].get(args.station)
    if not stage or stage["kind"] != "agent":
        parser.error("Unknown agent station.")
    config = {"workdir": repo, "harness": harness}
    configure(config, stage)
    worker.WORKDIR, worker.TIMEOUT = repo, stage.get("step_seconds", flow["limits"]["step_seconds"])
    runtime = Runtime(config, worker.shell)
    answer = {"commit": sha, "station": args.station, "skills": runtime.catalog(), "actions": runtime.actions}
    if args.command == "list":
        if args.id or args.path:
            parser.error("list expects no ID.")
    else:
        if not args.id or bool(args.path) != (args.command == "read"):
            parser.error("An ID is required, and a relative path for read.")
        if args.command == "activate":
            answer["result"] = runtime.invoke("activate_skill", {"id": args.id})
        else:
            for key in dict.fromkeys(runtime.missing() + ([args.id] if args.command == "read" else [])):
                runtime.invoke("activate_skill", {"id": key})
            answer["result"] = (runtime.invoke("read_skill_file", {"id": args.id, "path": args.path})
                                if args.command == "read" else runtime.invoke("run_action", {"id": args.id}))
        answer["events"] = runtime.events
    print(json.dumps(answer, ensure_ascii=False))
    return answer.get("result", {}).get("exit_code", 0)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, RuntimeError) as error:
        raise SystemExit(str(error))

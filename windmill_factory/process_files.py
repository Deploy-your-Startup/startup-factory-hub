"""Approved process edits are Git commits, never a second executable database config."""

import copy
import difflib
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

import yaml

from . import blueprint, core, contracts, factory_config, feature_layout, local_skills, project_registry, store, yaml_patch


def connection(factory_id, scope):
    if scope != "startup":
        raise ValueError("Process changes belong in the selected startup repository.")
    factory = core.get("factories", factory_id) or {}
    value = core.get("projects", factory.get("project_id")) or {}
    if not value.get("source"):
        raise ValueError("Connect the repository for this process change first.")
    return value


def snapshot(value, *, fresh=False):
    source = project_registry.validate_source(value["source"])
    ref = project_registry.validate_ref(value.get("ref", "HEAD"))
    key = ("process_git", source + "\n" + ref)
    if not fresh and key in store._cache:
        return copy.deepcopy(store._cache[key])
    directory = core.DATA / "process-repositories" / hashlib.sha256(source.encode()).hexdigest()
    directory.parent.mkdir(parents=True, exist_ok=True)
    if not directory.exists():
        core.command(["git", "init", "--bare", str(directory)])
    with store.FileLock(directory.with_suffix(".lock")):
        def git(*args):
            return core.command([
                "git", "-c", "credential.helper=", "-c", "http.followRedirects=false",
                "-c", "core.hooksPath=/dev/null", "-C", str(directory), *args,
            ], env=core.git_auth_env(value))

        try:
            branch = ref
            if branch == "HEAD":
                line = git("ls-remote", "--symref", "--", source, "HEAD").splitlines()[0]
                if not line.startswith("ref: refs/heads/"):
                    raise ValueError("Process changes need a Git branch.")
                branch = line.split()[1]
            if not branch.startswith("refs/heads/"):
                branch = "refs/heads/" + branch
            git("check-ref-format", branch)
            git("fetch", "--no-tags", "--", source, branch)
            sha = git("rev-parse", "FETCH_HEAD^{commit}")
            files = {name: contracts.read_blob(directory, sha, name, optional=True)
                     for name in (contracts.PLAYBOOK, contracts.INTERFACE)}
        except (RuntimeError, subprocess.TimeoutExpired, IndexError):
            raise ValueError("The process files could not be read. Check the repository, branch and access.") from None
    result = {"source": source, "branch": branch, "sha": sha, "files": files, "repo": str(directory)}
    store._cache[key] = result
    return copy.deepcopy(result)


def publication_migration(raw, legacy, defaults, workflow):
    """Require a Git decision before losing an inherited publication restriction."""
    if not raw:
        return []
    explicit = factory_config.parse(raw)["workflows"][workflow].get("publish", {})
    portfolio = (core.get("settings", "portfolio_workflow") or {}).get("content")
    prior = dict(defaults["publish"])
    if portfolio:
        prior.update(factory_config.parse(portfolio)["workflows"]["feature"].get("publish", {}))
    if legacy:
        saved = factory_config.parse(factory_config.upgrade_document(legacy)).get("publish", {})
        prior.update({k: v for k, v in saved.items() if v != defaults["publish"].get(k)})
    if explicit.get("mode") in ("none", "local"):
        return []
    return [key for key in ("mode", "automatic")
            if key not in explicit and prior[key] != defaults["publish"][key]]


def line_names(raw):
    document = factory_config.parse(raw)
    return [blueprint.DEFAULT] if "extends" in document else blueprint.lines(document["workflows"])


class MissingBlueprint(ValueError):
    """The startup has no feature workflow."""


def workflow_names(factory_id, *, mirrored=False):
    """List the lines without resolving them, so one invalid line stays visible beside the others."""
    factory = core.get("factories", factory_id) or {}
    project = core.get("projects", factory.get("project_id"))
    if not project or not project.get("source"):
        return [blueprint.DEFAULT]
    raw = (contracts.read_blob(core.mirror(project), project["sha"], contracts.PLAYBOOK, optional=True)
           if mirrored else snapshot(project)["files"][contracts.PLAYBOOK])
    return line_names(raw) if raw is not None else []


def read(factory_id, workflow=None, *, mirrored=False):
    """Use only the startup's Git files; a missing file is an explicit setup draft."""
    factory = core.get("factories", factory_id) if factory_id else None
    project = core.get("projects", factory.get("project_id")) if factory else None
    if not project or not project.get("source"):
        return None
    defaults = factory_config.parse(core.CONFIG_PATH.read_text())
    if mirrored:
        repo, sha = core.mirror(project), project["sha"]
        files = {name: contracts.read_blob(repo, sha, name, optional=True)
                 for name in (contracts.PLAYBOOK, contracts.INTERFACE)}
        snap = {"sha": sha, "files": files}
    else:
        snap = snapshot(project)
        core.command(["git", "-C", str(core.mirror(project)), "fetch", "--no-tags", snap["repo"], snap["sha"]])
    raw = snap["files"][contracts.PLAYBOOK]
    if raw is None:
        raise MissingBlueprint("Add factory.yaml from the startup template to enable this factory.")
    flow = contracts.overlay(raw, defaults, workflow)
    if project["sha"] != snap["sha"]:
        project["sha"] = snap["sha"]
        core.put("projects", project["id"], project)
    legacy = factory.get("config") or (core.get("settings", "factory_configuration") or {}).get("content")
    pending = publication_migration(raw, legacy, defaults, flow.get("workflow_id", blueprint.DEFAULT))
    if legacy and factory_config.parse(factory_config.upgrade_document(legacy)) in (defaults, flow):
        legacy = None
    missing = [name for name, content in snap["files"].items() if content is None]
    return {"content": dump(flow), "sources": {"startup": snap["sha"]},
            "publication_migration": pending,
            "initialized": not missing and not pending, "missing_files": missing, "legacy_content": legacy,
            "workflows": line_names(raw)}


def dump(value):
    return yaml.safe_dump(value, allow_unicode=True, sort_keys=False)


def label_edit(raw, document, key, label, workflow="feature"):
    """Preserve comments and formatting for one station rename when the source permits it."""
    node = yaml.compose(raw, Loader=factory_config.UniqueLoader)
    for part in ("workflows", workflow, "stations", key):
        if not isinstance(node, yaml.MappingNode):
            return None
        node = next((v for k, v in node.value if k.value == part), None)
    if not isinstance(node, yaml.MappingNode) or not node.value:
        return None
    old = next((v for k, v in node.value if k.value == "label"), None)
    text = json.dumps(label, ensure_ascii=False)
    if old is not None:
        candidate = raw[:old.start_mark.index] + text + raw[old.end_mark.index:]
    elif not node.flow_style:
        mark = node.value[0][0].start_mark
        newline = "\r\n" if "\r\n" in raw else "\n"
        candidate = raw[:mark.index] + "label: " + text + newline + " " * mark.column + raw[mark.index:]
    else:
        return None
    try:
        if yaml.safe_dump(factory_config.parse(candidate)) == yaml.safe_dump(document):
            return candidate
    except ValueError:
        pass
    return None


def patch_document(raw, before, after):
    """Change only edited fields, retaining other workflows and inherited defaults."""
    if raw is None:
        raise MissingBlueprint("Add factory.yaml from the startup template first.")
    document = factory_config.parse(raw)
    workflow = after.get("workflow_id", blueprint.DEFAULT)
    if before.get("workflow_id", blueprint.DEFAULT) != workflow:
        raise ValueError("Edit one line at a time. Rename a line in factory.yaml.")
    contracts.overlay(dump(document), factory_config.parse(core.CONFIG_PATH.read_text()), workflow)
    feature = document["workflows"][workflow]
    for field in ("name", "storage", "project_access", "resources"):
        if before.get(field) != after.get(field):
            raise ValueError("Manage the name, storage, access rights and worker resources separately from process files.")
    workflows = document["workflows"]
    if after.get("explicit") or (raw and "extends" not in document):
        # Preserve other lines and the delivery workflows they share. Replace the rest as a unit.
        shared = set().union(*(blueprint.closure(workflows, name)
                               for name in blueprint.lines(workflows) if name != workflow))
        kept = copy.deepcopy(workflows)
        for key in (before.get("routing") or {}).get("workflows", {}):
            if key not in shared:
                kept.pop(key, None)
        if workflow == blueprint.DEFAULT:
            kept.pop("integration", None)
        updated = blueprint.write(after, copy.deepcopy(kept))
        if before.get("explicit"):
            # Write only the edited values, so comments and formatting of the project file survive.
            defaults = factory_config.parse(core.CONFIG_PATH.read_text())
            edited = yaml_patch.patch(raw, yaml_patch.merge(document, blueprint.write(before, kept), updated))
            if contracts.overlay(edited, defaults, workflow) == contracts.overlay(dump(updated), defaults, workflow):
                return edited
        return dump(updated)
    if before.get("integration_workflow") != after.get("integration_workflow"):
        if after.get("integration_workflow"):
            workflows["integration"] = copy.deepcopy(after["integration_workflow"])
        else:
            workflows.pop("integration", None)
    for field in ("acceptance", "sandbox", "line", "limits", "publish", "routing", "release_check"):
        if before.get(field) == after.get(field):
            continue
        value = copy.deepcopy(after.get(field))
        if field in {"routing", "release_check"}:
            if field == "routing":
                previous = before.get("routing") or {}
                for name in previous.get("workflows", {}):
                    workflows.pop(name, None)
                for name in previous["stations"] if previous else ():
                    feature.get("stations", {}).pop(name, None)
                result = feature.get("stations", {}).get("result", {})
                if previous and "pass" in result.get("on", {}):
                    result["on"].pop("pass")
            if value is None:
                feature.pop(field, None)
            elif value is False:
                feature[field] = False
            elif field == "release_check":
                value["on"] = value.pop("next")
                feature[field] = value
            else:
                named = value.pop("workflows", {})
                for block in [value, *named.values()]:
                    for station in block["stations"].values():
                        station["on"] = station.pop("next")
                workflows.update(named)
                feature[field] = value
        elif isinstance(value, dict):
            target = feature.setdefault(field, {})
            for key in sorted(before.get(field, {}).keys() | value.keys()):
                if before.get(field, {}).get(key) != value.get(key):
                    if key in value:
                        target[key] = value[key]
                    else:
                        target.pop(key, None)
        else:
            feature[field] = value
    baseline = before
    if before.get("line") != after.get("line"):
        baseline = feature_layout.configure(before, after.get("line", {}), factory_config.parse(core.CONFIG_PATH.read_text()))
    patches = feature.setdefault("stations", {})
    if before.get("line") != after.get("line"):
        # Keep project overrides in Git while a builder or review is switched off.
        inactive = feature.setdefault("inactive_stations", {})
        for name in sorted(before["stations"].keys() - baseline["stations"].keys()):
            if name in patches:
                inactive[name] = patches.pop(name)
        for name in sorted(inactive.keys() & after["stations"].keys()):
            patches[name] = inactive.pop(name)
        if not inactive:
            feature.pop("inactive_stations")
    for name in baseline["stations"].keys() - after["stations"].keys():
        patches.pop(name, None)
    for name, station in after["stations"].items():
        prior = baseline["stations"].get(name, {})
        if station.get("inherit_checks"):
            station = {**station, **{key: prior[key] for key in ("checks", "setup") if key in prior}}
        target = copy.deepcopy(patches.get(name, {}))
        for field in sorted(station.keys() | prior.keys()):
            if field in {"number", "inherit_checks", "inherit_position"} or station.get(field) == prior.get(field):
                continue
            dest = "on" if field == "next" else field
            if field in station:
                if field == "next":
                    target.setdefault("on", {}).update({k: {"to": v} for k, v in station[field].items()
                                                        if prior.get(field, {}).get(k) != v})
                else:
                    target[dest] = copy.deepcopy(station[field])
            else:
                target.pop(dest, None)
        if target:
            patches[name] = target
        else:
            patches.pop(name, None)
    if not patches:
        feature.pop("stations", None)
    renamed = [key for key, station in after["stations"].items()
               if key in before["stations"] and station["label"] != before["stations"][key]["label"]]
    if raw and len(renamed) == 1:
        key = renamed[0]
        edited = label_edit(raw, document, key, after["stations"][key]["label"], workflow)
        if edited is not None:
            return edited
    return yaml_patch.patch(raw, document)


def require_intact_lines(raw, updated, workflow, defaults):
    """Editing one line, including a shared delivery workflow, must not break another line."""
    if not raw or not updated:
        return
    names = line_names(raw)
    for name in names:
        if name == (workflow or blueprint.DEFAULT):
            continue
        try:
            contracts.overlay(raw, defaults, name)
        except ValueError:
            continue  # It was already invalid before this edit.
        try:
            contracts.overlay(updated, defaults, name)
        except ValueError as error:
            raise ValueError(f"This change would break the line {name}: {error}") from None
    if set(line_names(updated)) != set(names):
        raise ValueError("This change would add or remove another line. Edit factory.yaml directly.")


def skill_ids(flow):
    return [key for station in flow["stations"].values() for key in station.get("skills", [])
            if key.startswith(local_skills.PREFIX)]


def prepare(factory_id, content, scope="startup", *, baseline=None):
    value = connection(factory_id, scope)
    snap = snapshot(value)
    after = factory_config.validate(content)
    workflow = after.get("workflow_id")
    current = factory_config.read(factory_id, workflow)
    before = factory_config.parse(baseline or current["content"])
    files = {}
    raw = snap["files"][contracts.PLAYBOOK]
    updated = patch_document(raw, before, after)
    if raw is None or factory_config.parse(updated) != factory_config.parse(raw):
        files[contracts.PLAYBOOK] = updated
    if "interface_additions" in after:
        if contracts.interface_name(snap["repo"], snap["sha"]) != contracts.INTERFACE:
            raise ValueError("Before changing the project contract, please run git mv startup-interface.yaml factory-interface.yaml and commit it.")
        harness = contracts.interface(snap["files"][contracts.INTERFACE] or "version: 1\nactions: {}\n")
        for group, items in contracts.additions(after).items():
            for key, item in items.items():
                if key in harness[group] and harness[group][key] != item:
                    raise ValueError("An existing project action must not be silently overwritten.")
                harness[group][key] = item
        files[contracts.INTERFACE] = dump({"version": 1, **harness})
    # Validate exactly the candidate file, using the project's pinned action definitions.
    factory = core.get("factories", factory_id) or {}
    project = core.get("projects", factory.get("project_id"))
    defaults = factory_config.parse(core.CONFIG_PATH.read_text())
    effective = contracts.overlay(files.get(contracts.PLAYBOOK, raw), defaults, workflow)
    require_intact_lines(raw, files.get(contracts.PLAYBOOK), workflow, defaults)
    grants = set(skill_ids(after)) - set(skill_ids(before))
    if raw is None:
        grants.update(skill_ids(after))
    affected = []
    projects = [project] if project else []
    for item in projects:
        if not item.get("source"):
            continue
        ps = snapshot(item)
        interface = files.get(contracts.INTERFACE) or ps["files"][contracts.INTERFACE]
        affected.append({"name": item.get("name", item["id"]), "sha": ps["sha"], "has_interface": bool(interface)})
        if not interface:
            continue
        # Resolve the candidate in real Git without writing to the source repository.
        with tempfile.TemporaryDirectory(dir=core.DATA) as directory:
            core.command(["git", "-c", "core.hooksPath=/dev/null", "clone", "--quiet", "--no-checkout", "--", ps["repo"], directory])
            core.git(directory, "-c", "core.hooksPath=/dev/null", "checkout", "--detach", ps["sha"])
            for name, text in files.items():
                Path(directory, name).write_text(text)
            if files:
                core.git(directory, "add", "--", *files)
            tree = core.git(directory, "write-tree")
            sha = core.git(directory, "-c", "user.name=Factory Hub", "-c", "user.email=hub@factory.invalid", "commit-tree", tree, "-p", ps["sha"], "-m", "Validate process proposal")
            candidate, _ = contracts.resolve(directory, sha, defaults, portfolio=None,
                                             workflow=workflow, local_skill_grants=set(item.get("local_skill_grants", [])) | grants)
            if project and item["id"] == project["id"]:
                effective = candidate
    proposal = {"scope": scope, "source": snap["source"], "branch": snap["branch"], "base": snap["sha"],
                "files": files, "revision": current["revision"], "effective": effective, "affected": affected, "skill_grants": sorted(grants)}
    proposal["diff"] = "".join("".join(difflib.unified_diff((snap["files"].get(name) or "").splitlines(True),
                              content.splitlines(True), fromfile="a/" + name, tofile="b/" + name))
                               for name, content in files.items())
    proposal["digest"] = hashlib.sha256(json.dumps(proposal, sort_keys=True).encode()).hexdigest()
    return proposal


def apply(factory_id, proposal):
    """Approval binds both the exact diff and the source branch; a stale edit cannot overwrite Git."""
    value = connection(factory_id, proposal["scope"])
    snap = snapshot(value, fresh=True)
    if (snap["source"], snap["branch"], snap["sha"]) != (proposal["source"], proposal["branch"], proposal["base"]):
        raise factory_config.Conflict("The Git revision has changed. Please review and approve a new proposal.")
    if not proposal["files"]:
        return snap["sha"]
    if set(proposal["files"]) - {contracts.PLAYBOOK, contracts.INTERFACE}:
        raise ValueError("Only the reviewed process files may be written.")
    with tempfile.TemporaryDirectory(dir=core.DATA) as directory:
        def git(*args):
            return core.command(["git", "-c", "credential.helper=", "-c", "http.followRedirects=false",
                                 "-c", "core.hooksPath=/dev/null", "-C", directory, *args], env=core.git_auth_env(value))
        git("init", "-q")
        git("fetch", "--no-tags", "--", snap["repo"], snap["sha"])
        git("read-tree", snap["sha"])
        for name, content in proposal["files"].items():
            Path(directory, name).write_text(content)
            git("add", "--", name)
        sha = git("-c", "user.name=Factory Hub", "-c", "user.email=hub@factory.invalid", "commit-tree",
                  git("write-tree"), "-p", snap["sha"], "-m", "Approve Factory process configuration")
        options = [] if snap["source"].startswith("https://") else ["--receive-pack=git -c receive.denyCurrentBranch=updateInstead receive-pack"]
        try:
            git("push", *options, "--", snap["source"], sha + ":" + snap["branch"])
        except (RuntimeError, subprocess.TimeoutExpired):
            raise ValueError("Process change not saved. Check Git write access, branch protection and local changes; the proposal is kept.") from None
    store.invalidate()
    factory = core.get("factories", factory_id)
    project = core.get("projects", factory["project_id"])
    project["local_skill_grants"] = sorted(set(project.get("local_skill_grants", [])) | set(proposal.get("skill_grants", [])))
    core.put("projects", project["id"], project)
    return sha

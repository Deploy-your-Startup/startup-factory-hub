"""Read portfolio playbooks and freeze the Git inputs for a native preflight."""

import hashlib
import re
import subprocess
from pathlib import Path, PurePosixPath

import yaml


class Loader(yaml.SafeLoader):
    """Use YAML 1.2 boolean spelling so 'on' remains a station property."""


Loader.yaml_implicit_resolvers = {
    key: [rule for rule in rules if rule[0] != "tag:yaml.org,2002:bool"]
    for key, rules in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
Loader.add_implicit_resolver("tag:yaml.org,2002:bool", re.compile(r"^(true|false)$"), list("tf"))
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")


def mapping(value, name):
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a mapping")
    return value


def playbook(raw):
    value = mapping(yaml.load(raw, Loader=Loader), "factory.yaml")
    if value.get("version") != 1:
        raise ValueError("Expected factory.yaml version 1")
    for name, line in mapping(value.get("workflows"), "workflows").items():
        stations = mapping(line.get("stations"), f"{name}.stations")
        if line.get("entry") not in stations:
            raise ValueError(f"{name}: unknown entry")
        for key, station in stations.items():
            if not isinstance(key, str) or not ID.fullmatch(key):
                raise ValueError("Invalid station ID")
            if station.get("crew") not in {"human", "ai", "machine", "pair"}:
                raise ValueError(f"{key}: invalid crew")
            if not all(isinstance(station.get(k), str) and station[k] for k in ("uses", "label")):
                raise ValueError(f"{key}: expected uses and label")
            for outcome, edge in mapping(station.get("on", {}), "on").items():
                if (
                    not isinstance(outcome, str)
                    or not ID.fullmatch(outcome)
                    or edge.get("to") not in stations
                ):
                    raise ValueError(f"{key}: invalid transition {outcome}")
    return value["workflows"]


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args])


def blob(repo, sha, path):
    path = PurePosixPath(path)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("Expected a repository-relative path")
    name = str(path)
    entry = git(repo, "ls-tree", "-z", sha, "--", ":(literal)" + name)
    if not entry:
        return None
    if not entry.startswith((b"100644 blob ", b"100755 blob ")):
        raise ValueError(f"Expected a regular file: {name}")
    return git(repo, "cat-file", "blob", sha + ":" + name)


def digest(content):
    return hashlib.sha256(content).hexdigest()


def line_view(line):
    spine = []
    node = line["entry"]
    while node and node not in spine:
        spine.append(node)
        edges = line["stations"][node].get("on", {})
        node = next((edge["to"] for edge in edges.values()), None)
    return {
        "spine": spine,
        "entry": line["entry"],
        "stations": {
            key: {k: station[k] for k in ("label", "uses", "crew", "engine", "model") if k in station}
            | {"on": {outcome: {"to": edge["to"]} for outcome, edge in station.get("on", {}).items()}}
            for key, station in line["stations"].items()
        },
    }


def pilot_source(raw, fallback):
    # Native station overlays specialize the Hub. Keep the legacy pilot's own graph intact.
    value = mapping(yaml.load(raw, Loader=Loader), "factory.yaml") if raw else {}
    if not raw or value.get("extends") == "hub" or "start" in value.get("workflows", {}).get("feature", {}):
        return fallback
    return raw


def portfolio(hub, fallback):
    from windmill_factory.ideas import portfolio_ideas, research_settings

    research = research_settings(yaml.load(fallback, Loader=Loader))
    fallback = pilot_source(fallback, Path(__file__).with_name("portfolio.yaml").read_bytes())
    default = playbook(fallback)
    from windmill_factory.local_catalog import fingerprint

    entries = yaml.safe_load((hub / "projects.yaml").read_bytes())["projects"]
    names = [row["name"] for row in entries]
    if not all(isinstance(name, str) and ID.fullmatch(name) for name in names) or len(set(names)) != len(
        names
    ):
        raise ValueError("Expected unique project names")
    halls = []
    for entry in entries:
        name = entry["name"]
        local = hub / "projects" / "startups" / name / "factory.yaml"
        raw = local.read_bytes() if local.is_file() else None
        source = pilot_source(raw, fallback)
        options = research_settings(yaml.load(raw, Loader=Loader) if raw else {}, research)
        halls.append(
            {
                "name": name,
                **({"repo_hash": fingerprint(entry["repo"])} if entry.get("repo") else {}),
                "research": options,
                "source": "Startup" if source != fallback else "Portfolio",
                "digest": digest(source),
                "line": line_view(playbook(source)["feature"]),
            }
        )

    ideas = portfolio_ideas(hub.resolve(), names)
    return {"halls": halls, "ideas": ideas, "research": research, "discovery": line_view(default["discovery"])}




def inputs(repo, revision, fallback, brief):
    sha = git(repo, "rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()
    source = blob(repo, sha, "factory.yaml")
    fallback = pilot_source(fallback, Path(__file__).with_name("portfolio.yaml").read_bytes())
    raw = pilot_source(source, fallback)
    line = playbook(raw)["feature"]
    interface = blob(repo, sha, "factory-interface.yaml")
    resources = {}
    if interface is not None:
        parsed = yaml.load(interface, Loader=Loader)
        if isinstance(parsed, dict) and isinstance(parsed.get("resources"), dict):
            for key, item in parsed["resources"].items():
                if isinstance(item, dict) and isinstance(item.get("path"), str):
                    data = blob(repo, sha, item["path"])
                    if data is not None and data.strip():
                        resources[key] = digest(data)
    return line, {
        "revision": sha,
        "playbook_sha256": digest(raw),
        "brief": brief,
        "interface": interface.decode() if interface is not None else None,
        "resources": resources,
    }


def reviewed_cards(hub, catalog, run, merge):
    """Match only the unchanged result of a normal merge containing this delivery."""
    original = run.get("commit", "")
    if run["outcome"] != "passed" or not all(
        re.fullmatch("[0-9a-f]{40}", sha or "") for sha in (original, merge)
    ):
        raise ValueError("Expected a successful discovery and a merge SHA")
    parents = git(hub, "show", "-s", "--format=%P", merge).decode().split()
    if len(parents) != 2:
        raise ValueError("Expected a two-parent merge")
    git(hub, "merge-base", "--is-ancestor", merge, "HEAD")
    git(hub, "merge-base", "--is-ancestor", original, parents[1])
    if original not in git(hub, "rev-list", parents[0] + ".." + parents[1]).decode().split():
        raise ValueError("Discovery must enter through this merge")
    current = {i["file"]: i for i in catalog["ideas"]}
    outputs = []
    for output in run["outputs"]:
        name = output["file"]
        if name not in current:
            raise ValueError("Missing card")
        path = "ideas/" + name
        before, after = blob(hub, original, path), blob(hub, merge, path)
        if not before or digest(before) != output["digest"] or not after or digest(after) != current[name]["digest"]:
            raise ValueError("Card does not match the recorded discovery or the merged revision")
        outputs.append({"file": name, "digest": digest(after)})
    return {"job": run["job"], "merge": merge, "outputs": outputs}

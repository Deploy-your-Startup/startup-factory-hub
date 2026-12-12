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
    if raw is None or mapping(yaml.load(raw, Loader=Loader), "factory.yaml").get("extends") == "hub":
        return fallback
    return raw


def portfolio(hub, fallback):
    fallback = pilot_source(fallback, Path(__file__).with_name("portfolio.yaml").read_bytes())
    default = playbook(fallback)
    names = [row["name"] for row in yaml.safe_load((hub / "projects.yaml").read_bytes())["projects"]]
    if not all(isinstance(name, str) and ID.fullmatch(name) for name in names) or len(set(names)) != len(
        names
    ):
        raise ValueError("Expected unique project names")
    halls = []
    for name in names:
        local = hub / "projects" / "startups" / name / "factory.yaml"
        source = pilot_source(local.read_bytes() if local.is_file() else None, fallback)
        halls.append(
            {
                "name": name,
                "source": "Startup" if source != fallback else "Portfolio",
                "digest": digest(source),
                "line": line_view(playbook(source)["feature"]),
            }
        )
    ideas = []
    for file in sorted((hub / "ideas").glob("[0-9]*-*.md")):
        markdown = file.read_text()
        title = next((s[2:] for s in markdown.splitlines() if s.startswith("# ")), None)
        target = re.search(r"^## Ziel[ \t]*\n\s*([^#\n]+)", markdown, re.MULTILINE)
        destination = target.group(1).strip() if target else None
        if title:
            ideas.append(
                {
                    "file": file.name,
                    "title": title,
                    "target": destination if destination in [*names, "new-startup"] else None,
                }
            )
    return {"halls": halls, "ideas": ideas, "discovery": line_view(default["discovery"])}


def inputs(repo, revision, fallback, brief):
    sha = git(repo, "rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()
    source = blob(repo, sha, "factory.yaml")
    fallback = pilot_source(fallback, Path(__file__).with_name("portfolio.yaml").read_bytes())
    raw = pilot_source(source, fallback)
    line = playbook(raw)["feature"]
    interface = blob(repo, sha, "startup-interface.yaml")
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

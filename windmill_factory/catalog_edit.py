"""Edit one projects.yaml entry without reserializing the owner's entire file."""

import re
import yaml


def https(source):
    if isinstance(source, str) and re.fullmatch(r"git@github\.com:[\w.-]+/[\w.-]+", source or "", re.ASCII):
        return "https://github.com/" + source.split(":", 1)[1]
    return source


def identity(entry):
    repo = https(entry["repo"]).rstrip("/").removesuffix(".git")
    return repo, entry.get("ref", "HEAD")


def edit(text, entry, remove=False):
    """Return updated text and the full original record (including deployment metadata)."""
    doc = yaml.safe_load(text)
    nodes = [v for k, v in yaml.compose(text).value if k.value == "projects"]
    if len(nodes) != 1 or not isinstance(nodes[0], yaml.SequenceNode):
        raise ValueError("projects.yaml benötigt genau eine Projektliste.")
    node = nodes[0]
    rows = doc["projects"]
    matches = [i for i, row in enumerate(rows) if identity(row) == identity(entry)]
    if len(matches) > 1:
        raise ValueError("Das Repository ist mehrfach eingetragen.")
    if matches:
        i = matches[0]
        old = rows[i]
        if old["name"] != entry["name"]:
            raise ValueError("Repository gehört zu einem anderen Projekt. Verzeichnis aktualisieren.")
        if not remove:
            return text, old
        rows.pop(i)
    elif remove:
        raise ValueError("Projekt wurde geändert. Verzeichnis aktualisieren.")
    else:
        if any(r["name"].casefold() == entry["name"].casefold() for r in rows + doc.get("tooling", [])):
            raise ValueError("Projektname ist bereits vergeben.")
        rows.append(entry)
        old = entry

    if node.flow_style:
        start, end = node.start_mark.index, node.end_mark.index
        replacement = yaml.safe_dump(rows, default_flow_style=True, sort_keys=False, width=10**6).strip()
    else:
        indent = " " * node.start_mark.column
        item = node.value[i if remove else -1]
        end = max(v.end_mark.index for _, v in item.value)
        end = text.find("\n", end)
        end = len(text) if end < 0 else end + 1
        if remove:
            start = text.rfind("\n", 0, item.start_mark.index) + 1
            replacement = "" if rows else (indent or "  ") + "[]\n"
        else:
            start = end
            addition = yaml.safe_dump([entry], sort_keys=False, allow_unicode=True)
            replacement = ("" if text[:end].endswith("\n") else "\n") + "".join(
                indent + line + "\n" for line in addition.splitlines()
            )
    updated = text[:start] + replacement + text[end:]
    if yaml.safe_load(updated) != doc:
        raise ValueError("projects.yaml kann nicht verlustfrei geändert werden.")
    return updated, old

"""Project-scoped exceptions; a run's configuration is its immutable authority."""

import fnmatch
import re


def validate(access):
    if not isinstance(access, dict) or len(access) > 50:
        raise ValueError("project_access muss eine Zuordnung von Projekt-IDs zu Schreibpfaden sein.")
    for project_id, value in access.items():
        if (
            not re.fullmatch(r"[a-f0-9]{12}", project_id)
            or not isinstance(value, dict)
            or set(value) != {"write_paths"}
        ):
            raise ValueError("project_access benötigt Projekt-ID und write_paths.")
        paths = value["write_paths"]
        if not isinstance(paths, list) or len(paths) > 20:
            raise ValueError("Höchstens 20 zusätzliche Schreibpfade pro Projekt angeben.")
        for path in paths:
            if not isinstance(path, str) or not path or len(path) > 300:
                raise ValueError("Ein Schreibpfad muss relativer Text sein.")
            base = path[:-3] if path.endswith("/**") else path
            parts = base.split("/")
            if (
                any(p in ("", ".", "..", ".git", ".github", ".factory") for p in parts)
                or any(c in base for c in "*?[]\\:\n\r\0")
                or base.startswith("-")
                or (parts[0] == "deployment" and len(parts) < 3)
            ):
                raise ValueError(
                    "Nur konkrete relative Dateien oder Verzeichnisse mit /** freigeben. deployment benötigt einen eng begrenzten Unterpfad. Git-, CI- und Fabrik-Dateien bleiben gesperrt."
                )


def grants(run):
    return run["flow"].get("project_access", {}).get(run["project_id"], {}).get("write_paths", [])


def allowed_paths(run, project):
    return list(dict.fromkeys(run.get("project_paths", project["allowed_paths"]) + grants(run)))


def protected(path, run):
    if path.split("/", 1)[0] in (".git", ".github", ".factory", "factory-interface.yaml", "startup-interface.yaml", "factory.yaml"):
        return True
    return path.split("/", 1)[0] == "deployment" and not any(
        fnmatch.fnmatch(path, pat) for pat in grants(run)
    )


def prompt(run):
    return (
        "\nWrite policy: .github/, .git/ and .factory/ plus startup-interface.yaml, factory-interface.yaml and factory.yaml are forbidden. deployment/ is forbidden except for "
        "these explicit project-scoped grants: " + repr(grants(run)) + ". "
        "These are file-edit permissions, never permission to deploy, publish or access credentials. "
        "Repository-specific rules still apply. Only implementation may change application files; "
        "specification may only edit its planning documents.\n"
    )

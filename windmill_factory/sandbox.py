"""Station policy for project commands. The Hub and provider stay outside the checkout."""

import re

DEFAULT = {"enabled": False, "image": None, "network": {"mode": "unrestricted", "allow": [], "deny": []}}
LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
DOMAIN = re.compile(rf"(?:{LABEL}\.)+[a-z]{{2,63}}")
IMAGE = re.compile(r"[a-z0-9][a-z0-9._/-]*(?::[a-zA-Z0-9_.-]+)?(?:@sha256:[0-9a-f]{64})?")


def policy(*layers):
    result = DEFAULT.copy()
    for layer in layers:
        if not isinstance(layer, dict) or layer.keys() - DEFAULT.keys():
            raise ValueError("Invalid sandbox fields.")
        net = layer.get("network", {})
        if not isinstance(net, dict) or net.keys() - DEFAULT["network"].keys():
            raise ValueError("Invalid sandbox network fields.")
        result = result | layer | {"network": result["network"] | net}
        image = result["image"]
        if (
            type(result["enabled"]) is not bool
            or image is not None
            and (not isinstance(image, str) or len(image) > 255 or not IMAGE.fullmatch(image))
        ):
            raise ValueError("Sandbox needs a boolean enabled flag and a valid image reference.")
        network = result["network"]
        if network["mode"] not in ("unrestricted", "disabled", "restricted"):
            raise ValueError("Unknown sandbox network mode.")
        for field in ("allow", "deny"):
            domains = network[field]
            if (
                not isinstance(domains, list)
                or len(domains) > 128
                or any(not isinstance(d, str) or len(d) > 253 or not DOMAIN.fullmatch(d) for d in domains)
            ):
                raise ValueError("Use exact lowercase domain names in sandbox lists.")
    return result


def run(work, command, settings, seconds):
    """Pass only checkout files to the local Docker runner. Never fall back to worker execution."""
    import json
    import os
    import shutil
    import tarfile
    import tempfile
    import time
    from pathlib import Path

    root = Path(os.environ["FACTORY_DATA"]) / "sandbox-queue"
    heartbeat = root / "heartbeat"
    if not heartbeat.exists() or time.time() - heartbeat.stat().st_mtime > 15:
        raise RuntimeError("Sandbox runner unavailable. Start the Hub with a working Docker installation.")
    work = Path(work)
    deadline = time.time() + seconds
    with tempfile.TemporaryDirectory(dir=root, prefix="task-") as directory:
        path = Path(directory)
        with tarfile.open(path / "input.tar", "w") as archive:
            for child in work.iterdir():
                if child.name != ".git":
                    archive.add(child, arcname=child.name)
        request = dict(command=command, settings=settings, deadline=deadline)
        (path / "partial").write_text(json.dumps(request))
        (path / "partial").replace(path / "request")
        while not (path / "result").exists():
            if time.time() >= deadline:
                return {"exit_code": 124, "output": "Sandbox timeout.", "timed_out": True}
            time.sleep(0.1)
        result = json.loads((path / "result").read_text())
        if result.get("timed_out"):
            return result
        if "error" in result:
            raise RuntimeError(result["error"])
        with tempfile.TemporaryDirectory(dir=work.parent) as scratch:
            with tarfile.open(path / "output.tar") as archive:
                archive.extractall(scratch, filter="data")
            # Preserve the worker's own Git metadata and never follow a project link on writeback.
            for child in work.iterdir():
                if child.name == ".git":
                    continue
                if child.is_symlink() or not child.is_dir():
                    child.unlink()
                else:
                    shutil.rmtree(child)
            for child in Path(scratch).iterdir():
                if child.name.casefold() != ".git":
                    child.rename(work / child.name)
        return result

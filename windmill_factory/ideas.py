"""One catalog for portfolio imports, focused discovery and Sprowi handoffs."""
import hashlib
import re
from datetime import datetime, timezone

from .portfolio_storage import read, save


def portfolio_ideas(hub, names):
    ideas = []
    for file in sorted((hub / "ideas").glob("[0-9]*-*.md")):
        if file.is_symlink() or file.resolve().parent != hub / "ideas":
            raise ValueError("Unsafe idea path")
        if file.stat().st_size > 65536:
            raise ValueError("Idea exceeds 64 KiB")
        markdown = file.read_text()
        title = next((s[2:] for s in markdown.splitlines() if s.startswith("# ")), None)
        target = re.search(r"^## (?:Target|Ziel)[ \t]*\n\s*([^#\n]+)", markdown, re.MULTILINE)
        destination = target.group(1).strip() if target else None
        if title:
            ideas.append({
                "file": file.name,
                "title": title,
                "target": destination if destination in [*names, "new-startup"] else None,
                "digest": hashlib.sha256(markdown.encode()).hexdigest(),
                "markdown": markdown,
            })
    return ideas


def run_discovery(request, data, review, lock):
    """Keep receipts outside the replaceable import. Never put prompts in history."""
    job = request["job"]
    path = data / "discovery-runs" / (job + ".json")
    receipt = dict(job=job, project=request.get("project", ""), outcome="running",
                   started=datetime.now(timezone.utc).isoformat())
    save(path, receipt)
    try:
        result = review(request, data)
        if result["outcome"] != "passed":
            receipt["error"] = result.get("error", "Discovery failed.")
            return result
        with lock:
            index = data / "portfolio.json"
            catalog = read(index)
            if catalog is None:
                raise ValueError("Portfolio is missing")
            old = {(item["file"], item.get("digest")) for item in catalog["ideas"]}
            receipt["outputs"] = [
                {"file": item["file"], "digest": item.get("digest")}
                for item in result["ideas"] if (item["file"], item.get("digest")) not in old
            ]
            receipt["commit"] = result.get("commit")
            receipt["project"] = result.get("project", receipt["project"])
            catalog.update(ideas=result["ideas"], discovery_job=job)
            if result.get("measurement"):
                receipt["measurement"] = catalog["last_discovery_usage"] = result["measurement"]
            save(index, catalog)
        receipt["outcome"] = "passed"
        return result
    finally:
        if receipt["outcome"] == "running":
            receipt["outcome"] = "failed"
        receipt["finished"] = datetime.now(timezone.utc).isoformat()
        save(path, receipt)


def research_run(data, job):
    row = read(data / "discovery-runs" / (job + ".json"))
    if not row or row.get("job") != job:
        return None
    review = read(data / "discovery-reviews" / (job + ".json"))
    if review and review["job"] == job:
        row["review"] = review
    if row["outcome"] == "running" and (
        datetime.now(timezone.utc) - datetime.fromisoformat(row["started"])
    ).total_seconds() > 1860:
        row.update(outcome="failed", error="Time limit exceeded. Check the worker log.")
    return row


def history(data):
    files = (data / "discovery-runs").glob("*.json")
    return [
        row for path in sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)[:50]
        if (row := research_run(data, path.stem))
    ]


def owns_lines(value):
    """Distinguish a project's own workflows from the older portfolio pilot format."""
    return value.get("extends") == "hub" or any(
        isinstance(item, dict) and {"start", "stations"} <= item.keys()
        for item in (value.get("workflows") or {}).values()
    )


def research_settings(value, inherited=None):
    """Only allow catalog resources. Workflow data cannot grant Git or provider access."""
    settings = dict(inherited or {"enabled": True, "focus": "", "outputs": {"ideas": "idea"}})
    if not owns_lines(value):
        return settings
    options = value.get("workflows", {}).get("discovery", {})
    if not isinstance(options, dict) or set(options) - set(settings):
        raise ValueError("Unknown setting for idea development.")
    settings.update(options)
    if (type(settings["enabled"]) is not bool or not isinstance(settings["focus"], str)
            or len(settings["focus"]) > 1000 or settings["outputs"] != {"ideas": "idea"}):
        raise ValueError("Invalid settings for idea development.")
    return settings

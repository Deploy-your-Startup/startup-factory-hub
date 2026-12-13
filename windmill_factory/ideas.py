"""Read the same idea cards for imports and new discovery jobs."""

import re


def portfolio_ideas(hub, names):
    ideas = []
    for file in sorted((hub / "ideas").glob("[0-9]*-*.md")):
        if file.is_symlink() or file.resolve().parent != hub / "ideas":
            raise ValueError("Unsafe idea path")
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
    return ideas

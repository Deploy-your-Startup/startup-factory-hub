"""Check pull request text by rule. The author writes prose, the project owns its form."""

import re

LIMITS = {"title": 256, "summary": 32000}
CHECKBOX = re.compile(r"^\s*[-*+] \[[ xX]\] ", re.M)


def sections(text):
    """Ordered (heading, body) pairs. Headings inside code fences are text."""
    found = []
    fenced = False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        match = None if fenced else re.fullmatch(r"(#{1,6})\s+(.+?)\s*#*\s*", line)
        if match:
            found.append((match[1] + " " + match[2], []))
        elif found:
            found[-1][1].append(line)
    return [(heading, "\n".join(body).strip()) for heading, body in found]


def prose(body):
    return re.sub(r"<!--.*?-->", "", body, flags=re.S).strip()


def problems(result, template="", title_types=()):
    found = []
    for field, limit in LIMITS.items():
        value = result.get(field)
        if not isinstance(value, str) or not value.strip() or len(value) > limit or "\0" in value:
            found.append(f"Invalid PR {field}.")
    if found:
        return found
    title = result["title"]
    if len(title.splitlines()) != 1:
        found.append("The PR title must be a single line.")
    elif title_types:
        kinds = "|".join(map(re.escape, title_types))
        if not re.fullmatch(rf"(?:{kinds})(?:\([^()\s]+\))?!?: \S(?:.*[^.\s])?", title):
            found.append("The PR title needs the form 'type: description' or 'type(scope): description' without a final "
                         "period. Types: " + ", ".join(title_types) + ".")
    written = dict(sections(result["summary"]))
    for heading, placeholder in sections(template):
        if CHECKBOX.search(placeholder) or not prose(placeholder) and heading in written:
            continue
        if heading not in written:
            found.append(f"The description needs the template section '{heading}'.")
        elif not prose(written[heading]) or prose(written[heading]) == prose(placeholder):
            found.append(f"Fill in the template section '{heading}'.")
    return found


def with_checklists(text, template):
    """People tick the project's checklist, so it always comes from the template unchanged."""
    lists = {heading: body for heading, body in sections(template) if CHECKBOX.search(body)}
    if not lists:
        return text
    kept, skipping, fenced = [], False, False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        match = None if fenced else re.fullmatch(r"(#{1,6})\s+(.+?)\s*#*\s*", line)
        if match:
            skipping = match[1] + " " + match[2] in lists
        if not skipping:
            kept.append(line)
    blocks = ["\n".join(kept).strip(), *(f"{heading}\n\n{body}" for heading, body in lists.items())]
    return "\n\n".join(block for block in blocks if block)

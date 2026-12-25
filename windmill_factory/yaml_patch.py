"""Edit single values in a project's YAML text. Comments, key order and formatting elsewhere stay as written."""

import copy
import json

import yaml

from . import factory_config

GONE = object()


def merge(document, before, after):
    """Carry only the difference between two versions of a document into a third one."""
    if not all(isinstance(value, dict) for value in (document, before, after)):
        return copy.deepcopy(after)
    result = copy.deepcopy(document)
    for key in [*after, *(key for key in before if key not in after)]:
        if key not in after:
            result.pop(key, None)
        elif key not in before or before[key] != after[key]:
            result[key] = merge(result.get(key), before.get(key), after[key])
    return result


def end(node):
    """Position after the last written character. A block node also claims the comments below it."""
    if isinstance(node, yaml.CollectionNode) and not node.flow_style and node.value:
        last = node.value[-1]
        return end(last[1] if isinstance(last, tuple) else last)
    return node.end_mark.index


def render(value, column, newline, *, inline):
    """Prefer a readable block for longer text. Everything else fits on one line."""
    if (not inline and isinstance(value, str) and "\n" in value.strip("\n")
            and all(line.isprintable() for line in value.split("\n"))
            and value[0] not in " \n" and not value.endswith((" ", "\n\n"))):
        lines = [" " * (column + 2) + line if line else "" for line in value.removesuffix("\n").split("\n")]
        return newline.join(["|" if value.endswith("\n") else "|-", *lines])
    if isinstance(value, str) and "\n" in value:
        return json.dumps(value, ensure_ascii=False)
    # A one-item list makes PyYAML quote characters that are special inside flow collections.
    text = yaml.safe_dump([value], default_flow_style=True, allow_unicode=True, sort_keys=False, width=float("inf"))
    return text.strip()[1:-1]


def replace_key(raw, path, value):
    """Set or remove one key below existing mappings."""
    node = yaml.compose(raw, Loader=factory_config.UniqueLoader)
    for part in path[:-1]:
        node = next(item for key, item in node.value if key.value == part)
    newline = "\r\n" if "\r\n" in raw else "\n"
    pairs, key = node.value, path[-1]
    at = next((i for i, (name, _) in enumerate(pairs) if name.value == key), None)
    column = pairs[0][0].start_mark.column if pairs else 0

    def line_end(position):
        found = raw.find("\n", position)
        return len(raw) if found < 0 else found + 1

    if value is not GONE:
        if at is not None:
            old = pairs[at][1]
            start, stop = old.start_mark.index, len(raw[:end(old)].rstrip())
            commented = raw[stop:line_end(stop)].strip()
            text = render(value, column, newline, inline=node.flow_style or bool(commented))
            if isinstance(old, yaml.CollectionNode) and not old.flow_style:
                # The old value started on its own line. Keep the new one beside its key.
                start = raw.index(":", pairs[at][0].end_mark.index) + 1
                text = " " + text
            elif old.start_mark.index == old.end_mark.index:
                start = stop
                text = " " + text
            return raw[:start] + text + raw[stop:]
        entry = render(key, 0, newline, inline=True) + ": " + render(value, column, newline, inline=node.flow_style)
        if node.flow_style:
            if not pairs:
                return raw[:node.start_mark.index] + "{" + entry + "}" + raw[node.end_mark.index:]
            stop = end(pairs[-1][1])
            return raw[:stop] + ", " + entry + raw[stop:]
        stop = end(node)
        stop = line_end(len(raw[:stop].rstrip()))
        lead = "" if raw[:stop].endswith("\n") else newline
        return raw[:stop] + lead + " " * column + entry + newline + raw[stop:]
    start, stop = pairs[at][0].start_mark.index, end(pairs[at][1])
    if len(pairs) == 1:
        if node.flow_style:
            return raw[:start] + raw[stop:]
        return raw[:start] + "{}" + raw[stop:]
    if not node.flow_style:
        return raw[:raw.rfind("\n", 0, start) + 1] + raw[line_end(len(raw[:stop].rstrip())):]
    if at:
        return raw[:end(pairs[at - 1][1])] + raw[stop:]
    return raw[:start] + raw[pairs[1][0].start_mark.index:]


def changes(before, after, path=()):
    for key in [*after, *(key for key in before if key not in after)]:
        old, new = before.get(key, GONE), after.get(key, GONE)
        if old == new:
            continue
        if isinstance(old, dict) and isinstance(new, dict) and old and new:
            yield from changes(old, new, (*path, key))
        else:
            yield (*path, key), new


def patch(raw, document):
    """Rewrite only what differs. Unusual YAML falls back to a complete rewrite, which the owner sees in the diff."""
    before = factory_config.parse(raw)
    text = raw
    try:
        for path, value in changes(before, document):
            text = replace_key(text, path, value)
        if factory_config.parse(text) == document:
            return text
    except (ValueError, StopIteration, IndexError):
        pass
    return yaml.safe_dump(document, allow_unicode=True, sort_keys=False)

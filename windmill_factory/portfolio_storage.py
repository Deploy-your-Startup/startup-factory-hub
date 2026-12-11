"""Persistent owner-local portfolio records shared with the Sprowi worker."""

import hashlib
import json
import os
import tempfile


def save(path, record):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as f:
        json.dump(record, f, ensure_ascii=False)
    os.replace(f.name, path)


def read(path):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return None


def order_key(order):
    inputs = order["inputs"]
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()

"""Validate and collect declared before/after screenshot evidence."""

import os
import re
import stat
import struct
import unicodedata
import zlib
from contextlib import contextmanager


_FILE_LIMIT = 5 * 1024 * 1024
_TOTAL_LIMIT = 20 * 1024 * 1024
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _valid_path(path):
    return (
        isinstance(path, str)
        and path.endswith(".png")
        and not re.match(r"[a-zA-Z]:", path)
        and "\\" not in path
        and not any(unicodedata.category(char) == "Cc" for char in path)
        and all(part not in ("", ".", "..") for part in path.split("/"))
    )


def validate(evidence):
    """Raise ValueError unless evidence is a valid screenshot declaration."""
    if not isinstance(evidence, dict) or evidence.keys() != {"screenshots"}:
        raise ValueError("Expected an object with only a screenshots field")
    pairs = evidence["screenshots"]
    if not isinstance(pairs, list) or not 1 <= len(pairs) <= 6:
        raise ValueError("Expected one to six screenshot pairs")

    ids, paths = set(), set()
    for pair in pairs:
        if not isinstance(pair, dict) or pair.keys() != {"id", "title", "before", "after"}:
            raise ValueError("Expected id, title, before and after fields in each pair")
        identifier, title = pair["id"], pair["title"]
        if not isinstance(identifier, str) or not re.fullmatch(r"[a-z0-9-]{1,48}", identifier):
            raise ValueError("Invalid screenshot ID")
        if identifier in ids:
            raise ValueError("Duplicate screenshot ID")
        ids.add(identifier)
        if not isinstance(title, str) or not 1 <= len(title) <= 100 or not title.isprintable() or not title.strip():
            raise ValueError("Invalid screenshot title")
        for role in ("before", "after"):
            path = pair[role]
            if not _valid_path(path):
                raise ValueError("Invalid screenshot path")
            if path in paths:
                raise ValueError("Duplicate screenshot path")
            paths.add(path)


@contextmanager
def _checkout(root):
    # Do not fall back to pathname-based traversal on unsupported platforms.
    if not (
        os.open in os.supports_dir_fd
        and os.stat in os.supports_dir_fd
        and os.stat in os.supports_follow_symlinks
        and all(hasattr(os, flag) for flag in ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK"))
    ):
        raise ValueError("Safe screenshot file access is unavailable")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        # A trailing slash can otherwise make open() follow a root symlink.
        root_path = os.fsencode(root)
        fd = os.open((root_path.rstrip(b"/") or b"/") if root_path else root_path, flags)
    except (OSError, TypeError) as exc:
        raise ValueError("Cannot open the screenshot checkout directory") from exc
    try:
        yield fd, flags
    finally:
        os.close(fd)


@contextmanager
def _parent(root_fd, flags, path, *, allow_missing=False):
    """Walk relative to open directory handles, never following symlinks."""
    *parents, name = path.split("/")
    fd = os.dup(root_fd)
    try:
        for part in parents:
            try:
                child = os.open(part, flags, dir_fd=fd)
            except FileNotFoundError:
                if not allow_missing:
                    raise
                yield None, name
                return
            os.close(fd)
            fd = child
        yield fd, name
    finally:
        os.close(fd)


def require_clean(root, evidence):
    """Reject existing outputs or unsafe parents before the caller runs its check."""
    validate(evidence)
    with _checkout(root) as (root_fd, flags):
        for pair in evidence["screenshots"]:
            for role in ("before", "after"):
                path = pair[role]
                try:
                    with _parent(root_fd, flags, path, allow_missing=True) as (fd, name):
                        if fd is None:
                            continue
                        try:
                            os.stat(name, dir_fd=fd, follow_symlinks=False)
                        except FileNotFoundError:
                            continue
                        raise ValueError(f"Screenshot output already exists: {path!r}")
                except (OSError, UnicodeError) as exc:
                    raise ValueError(f"Cannot safely check screenshot path: {path!r}") from exc


def _check_file(info, limit):
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Screenshot is not a singly linked regular file")
    if info.st_size > limit:
        raise ValueError("Screenshot size limit exceeded")


def _read_file(root_fd, flags, path, limit):
    with _parent(root_fd, flags, path) as (parent_fd, name):
        # Avoid opening known special files. Repeat the check on the opened
        # descriptor, since the directory entry may change after stat().
        _check_file(os.stat(name, dir_fd=parent_fd, follow_symlinks=False), limit)
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent_fd)
        try:
            _check_file(os.fstat(fd), limit)
            data = bytearray()
            while len(data) <= limit:
                chunk = os.read(fd, min(64 * 1024, limit + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
            if len(data) > limit:
                raise ValueError("Screenshot size limit exceeded")
            _check_file(os.fstat(fd), limit)
            return bytes(data)
        finally:
            os.close(fd)


def _png_dimensions(data):
    """Read PNG framing and dimensions without decoding image data."""
    if not data.startswith(_PNG_SIGNATURE):
        raise ValueError("Invalid PNG signature")

    view = memoryview(data)
    offset = len(_PNG_SIGNATURE)
    dimensions = None
    idat_seen = False
    idat_has_data = False
    idat_ended = False
    while offset < len(data):
        if len(data) - offset < 12:
            raise ValueError("Truncated PNG chunk")
        length, kind = struct.unpack_from(">I4s", data, offset)
        start = offset + 8
        end = start + length
        if end + 4 > len(data):
            raise ValueError("Invalid PNG chunk length")
        if not re.fullmatch(rb"[A-Za-z]{4}", kind):
            raise ValueError("Invalid PNG chunk type")
        if zlib.crc32(view[offset + 4:end]) != struct.unpack_from(">I", data, end)[0]:
            raise ValueError("Invalid PNG chunk CRC")
        offset = end + 4

        if dimensions is None:
            if kind != b"IHDR" or length != 13:
                raise ValueError("PNG must start with a 13-byte IHDR")
            dimensions = struct.unpack_from(">II", data, start)
            if not all(1 <= dimension <= 8192 for dimension in dimensions):
                raise ValueError("PNG dimensions are outside the allowed range")
        elif kind == b"IHDR":
            raise ValueError("Duplicate PNG IHDR")
        elif kind == b"IDAT":
            if idat_ended:
                raise ValueError("PNG IDAT chunks must be consecutive")
            idat_seen = True
            idat_has_data = idat_has_data or length > 0
        elif kind == b"IEND":
            if length or not idat_has_data or offset != len(data):
                raise ValueError("Invalid PNG ending or missing image data")
            return dimensions
        elif idat_seen:
            idat_ended = True

    raise ValueError("Missing PNG IEND")


def collect(root, evidence):
    """Return original bytes for all declared PNGs, or raise ValueError."""
    validate(evidence)
    result = {}
    remaining = _TOTAL_LIMIT
    with _checkout(root) as (root_fd, flags):
        for pair in evidence["screenshots"]:
            dimensions = []
            for role in ("before", "after"):
                path = pair[role]
                try:
                    data = _read_file(root_fd, flags, path, min(_FILE_LIMIT, remaining))
                    dimensions.append(_png_dimensions(data))
                except (OSError, ValueError) as exc:
                    raise ValueError(f"Invalid screenshot output {path!r}: {exc}") from exc
                remaining -= len(data)
                result[path] = data
            if dimensions[0] != dimensions[1]:
                raise ValueError(f"Screenshot dimensions differ for pair {pair['id']!r}")
    return result

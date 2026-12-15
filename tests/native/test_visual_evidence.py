"""Contract tests for standalone screenshot evidence collection."""

import os
import struct
import unittest
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from windmill_factory.visual_evidence import collect, require_clean, validate


SIGNATURE = b"\x89PNG\r\n\x1a\n"
MIB = 1024 * 1024


def declaration(count=1):
    return {"screenshots": [
        {
            "id": f"view-{i}",
            "title": f"Settings view {i}",
            "before": f"shots/{i}/previous.png",
            "after": f"shots/{i}/current.png",
        }
        for i in range(count)
    ]}


def chunk(kind, payload=b""):
    body = kind + payload
    return struct.pack(">I", len(payload)) + body + struct.pack(">I", zlib.crc32(body))


def header(width=1, height=1):
    return struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)


def png(width=1, height=1, shade=0, size=None):
    rows = (b"\x00" + bytes([shade]) * width) * height
    start = SIGNATURE + chunk(b"IHDR", header(width, height))
    end = chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND")
    if size is None:
        return start + end
    # tEXt allows padding while preserving complete, valid PNG framing.
    keyword = b"Padding\x00"
    padding = size - len(start) - len(end) - 12 - len(keyword)
    assert padding >= 0
    return start + chunk(b"tEXt", keyword + b"x" * padding) + end


class DeclarationTests(unittest.TestCase):
    def test_accepts_configurable_pairs_and_metadata_boundaries(self):
        for count in (1, 6):
            with self.subTest(count=count):
                evidence = declaration(count)
                evidence["screenshots"][0].update(
                    id="7", title="É", before="visuals/a preview.png"
                )
                if count == 6:
                    evidence["screenshots"][-1].update(id="a-" * 24, title="Z" * 100)
                with patch("os.open", side_effect=AssertionError("Unexpected filesystem access")), \
                     patch("os.stat", side_effect=AssertionError("Unexpected filesystem access")):
                    validate(evidence)

    def test_rejects_invalid_shape_and_metadata(self):
        pair = declaration()["screenshots"][0]
        cases = {
            "wrong outer type": [],
            "missing screenshots": {},
            "extra outer key": dict(declaration(), extra=True),
            "wrong screenshots type": {"screenshots": (pair,)},
            "wrong pair type": {"screenshots": [tuple(pair.items())]},
            "missing pair key": {"screenshots": [{k: v for k, v in pair.items() if k != "after"}]},
            "empty list": declaration(0),
            "too many pairs": declaration(7),
            "duplicate ID": {"screenshots": [pair, dict(declaration(2)["screenshots"][1], id=pair["id"])]},
        }
        for field, values in {
            "id": (None, "", "a" * 49, "UPPER", "with_underscore", "é", "view\n"),
            "title": (8, "", "   ", "a" * 101, "line\nbreak", "tab\tinside"),
            "before": ([],),
            "extra": (True,),
        }.items():
            for value in values:
                cases[f"{field}: {value!r}"] = {"screenshots": [dict(pair, **{field: value})]}
        for label, evidence in cases.items():
            with self.subTest(case=label), self.assertRaises(ValueError):
                validate(evidence)

        with TemporaryDirectory() as directory:
            root = Path(directory)
            invalid = cases["extra outer key"]
            with self.assertRaises(ValueError):
                require_clean(root, invalid)

            # Make the outputs valid so a missing declaration check cannot pass
            # this assertion by failing to read an output instead.
            for role in ("before", "after"):
                output = root / pair[role]
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_bytes(png())
            with self.assertRaises(ValueError):
                collect(root, invalid)

    def test_rejects_duplicate_and_unsafe_paths(self):
        for path in (
            "/tmp/shot.png", "C:/shot.png", "d:shot.png", "../shot.png",
            "shots/../shot.png", "shots/./shot.png", "./shot.png", "shots//shot.png",
            "shots\\shot.png", "shot\x00.png", "shot\n.png", "shots/shot\x85.png",
            "shot.PNG", "shot.jpg", "shot.png/",
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                evidence = declaration()
                evidence["screenshots"][0]["after"] = path
                validate(evidence)
        for count in (1, 2):
            with self.subTest(count=count), self.assertRaises(ValueError):
                evidence = declaration(count)
                pairs = evidence["screenshots"]
                pairs[-1]["after"] = pairs[0]["before"]
                validate(evidence)


class FilesystemTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.workspace = Path(directory.name)
        self.root = self.workspace / "checkout"
        self.root.mkdir()
        self.evidence = declaration()
        self.before = self.root / self.evidence["screenshots"][0]["before"]
        self.after = self.root / self.evidence["screenshots"][0]["after"]
        self.before.parent.mkdir(parents=True)

    def test_clean_accepts_absent_outputs_without_writing(self):
        evidence = declaration(2)
        unrelated = self.before.parent / "unrelated.png"
        unrelated.write_bytes(b"untouched")
        before = set(self.root.rglob("*"))

        require_clean(self.root, evidence)

        self.assertEqual(set(self.root.rglob("*")), before)
        self.assertEqual(unrelated.read_bytes(), b"untouched")

    def test_clean_rejects_existing_entries_and_unsafe_parents(self):
        self.after.write_bytes(b"stale")
        with self.assertRaises(ValueError):
            require_clean(self.root, self.evidence)
        self.assertEqual(self.after.read_bytes(), b"stale")
        self.after.unlink()

        self.before.mkdir()
        with self.assertRaises(ValueError):
            require_clean(self.root, self.evidence)
        self.assertTrue(self.before.is_dir())
        self.before.rmdir()

        target = self.root / "unrelated.png"
        for dangling in (False, True):
            with self.subTest(entry="symlink", dangling=dangling):
                if not dangling:
                    target.write_bytes(b"untouched")
                self.before.symlink_to(target)
                with self.assertRaises(ValueError):
                    require_clean(self.root, self.evidence)
                self.assertTrue(self.before.is_symlink())
                if not dangling:
                    self.assertEqual(target.read_bytes(), b"untouched")
                    target.unlink()
                self.before.unlink()

        parent = self.before.parent
        parent.rmdir()
        other = self.root / "other"
        other.mkdir()
        for dangling in (False, True):
            with self.subTest(entry="parent symlink", dangling=dangling):
                parent.symlink_to(other if not dangling else self.root / "missing", target_is_directory=True)
                with self.assertRaises(ValueError):
                    require_clean(self.root, self.evidence)
                parent.unlink()
        parent.write_bytes(b"not a directory")
        with self.assertRaises(ValueError):
            require_clean(self.root, self.evidence)
        self.assertEqual(parent.read_bytes(), b"not a directory")

    def test_collect_returns_exact_declared_bytes_across_pairs(self):
        evidence = declaration(2)
        require_clean(self.root, evidence)
        expected = {}
        for width, pair in enumerate(evidence["screenshots"], 1):
            for role, shade in (("before", 1), ("after", 2)):
                path = self.root / pair[role]
                path.parent.mkdir(parents=True, exist_ok=True)
                expected[pair[role]] = png(width=width, shade=shade)
                path.write_bytes(expected[pair[role]])
        (self.root / "extra.png").write_bytes(b"unrelated")

        result = collect(self.root, evidence)

        self.assertIsInstance(result, dict)
        self.assertEqual(result, expected)
        self.assertTrue(all(type(data) is bytes for data in result.values()))

    def test_collect_rejects_missing_unreadable_linked_and_nonregular_outputs(self):
        data = png()
        self.before.write_bytes(data)
        # A missing last file must fail even when the first is valid.
        with self.assertRaises(ValueError):
            collect(self.root, self.evidence)

        self.after.write_bytes(data)
        with patch("os.read", side_effect=PermissionError("read denied")), self.assertRaises(ValueError):
            collect(self.root, self.evidence)
        self.after.unlink()

        self.after.mkdir()
        with self.assertRaises(ValueError):
            collect(self.root, self.evidence)
        self.after.rmdir()
        if hasattr(os, "mkfifo"):
            os.mkfifo(self.after)
            with self.assertRaises(ValueError):
                collect(self.root, self.evidence)
            self.after.unlink()

        for directory in (self.root, self.workspace):
            with self.subTest(link_target=directory):
                target = directory / "target.png"
                target.write_bytes(data)
                self.after.symlink_to(target)
                with self.assertRaises(ValueError):
                    collect(self.root, self.evidence)
                self.after.unlink()

                os.link(target, self.after)
                with self.assertRaises(ValueError):
                    collect(self.root, self.evidence)
                self.after.unlink()

                target_dir = directory / "snapshots"
                target_dir.mkdir()
                (target_dir / self.after.name).write_bytes(data)
                parent_link = self.root / "redirect"
                parent_link.symlink_to(target_dir, target_is_directory=True)
                evidence = declaration()
                evidence["screenshots"][0]["after"] = f"redirect/{self.after.name}"
                with self.assertRaises(ValueError):
                    collect(self.root, evidence)
                parent_link.unlink()

    def test_collect_enforces_inclusive_file_and_total_limits(self):
        at_file_limit = png(size=5 * MIB)
        self.before.write_bytes(at_file_limit)
        self.after.write_bytes(png())
        key = self.evidence["screenshots"][0]["before"]
        self.assertEqual(collect(self.root, self.evidence)[key], at_file_limit)
        self.before.write_bytes(png(size=5 * MIB + 1))
        with self.assertRaises(ValueError):
            collect(self.root, self.evidence)

        evidence = declaration(3)
        lengths = [5 * MIB, 5 * MIB, 5 * MIB, 3 * MIB, MIB, MIB]
        paths = [pair[role] for pair in evidence["screenshots"] for role in ("before", "after")]
        for path, length in zip(paths, lengths):
            output = self.root / path
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(png(size=length))
        self.assertEqual(sum(map(len, collect(self.root, evidence).values())), 20 * MIB)
        (self.root / paths[-1]).write_bytes(png(size=MIB + 1))
        with self.assertRaises(ValueError):
            collect(self.root, evidence)

    def test_collect_bounds_the_read_when_the_file_grows(self):
        payload = png(size=5 * MIB)
        self.before.write_bytes(payload)
        self.after.write_bytes(png())
        read = os.read
        byte_count = 0

        def grow_then_read(fd, length):
            nonlocal byte_count
            if not byte_count:
                self.before.write_bytes(png(size=5 * MIB + 4096))
            data = read(fd, length)
            byte_count += len(data)
            return data

        with patch("os.read", side_effect=grow_then_read), self.assertRaises(ValueError):
            collect(self.root, self.evidence)
        self.assertLessEqual(byte_count, 5 * MIB + 1)

    def test_collect_validates_png_chunk_framing(self):
        ihdr = chunk(b"IHDR", header())
        compressed = zlib.compress(b"\x00\x00")
        idat = chunk(b"IDAT", compressed)
        iend = chunk(b"IEND")
        text = chunk(b"tEXt", b"Note\x00Testing")
        good = SIGNATURE + ihdr + text + chunk(b"IDAT", compressed[:2]) + chunk(b"IDAT", compressed[2:])
        good += chunk(b"IDAT") + text + iend
        self.before.write_bytes(good)
        self.after.write_bytes(png())
        self.assertEqual(collect(self.root, self.evidence)[self.evidence["screenshots"][0]["before"]], good)

        def bad_crc(data):
            return data[:-1] + bytes([data[-1] ^ 1])

        cases = {
            "signature": b"not a PNG" + ihdr + idat + iend,
            "truncated chunk": SIGNATURE + ihdr + idat + iend[:-1],
            "oversized chunk length": SIGNATURE + ihdr + struct.pack(">I", 65536) + idat[4:] + iend,
            "IHDR CRC": SIGNATURE + bad_crc(ihdr) + idat + iend,
            "IDAT CRC": SIGNATURE + ihdr + bad_crc(idat) + iend,
            "IEND CRC": SIGNATURE + ihdr + idat + bad_crc(iend),
            "ancillary CRC": SIGNATURE + ihdr + bad_crc(text) + idat + iend,
            "missing IHDR": SIGNATURE + idat + iend,
            "repeated IHDR": SIGNATURE + ihdr + ihdr + idat + iend,
            "misplaced IHDR": SIGNATURE + text + ihdr + idat + iend,
            "short IHDR": SIGNATURE + chunk(b"IHDR", header()[:-1]) + idat + iend,
            "missing IDAT": SIGNATURE + ihdr + iend,
            "empty IDAT": SIGNATURE + ihdr + chunk(b"IDAT") + chunk(b"IDAT") + iend,
            "nonconsecutive IDATs": SIGNATURE + ihdr + chunk(b"IDAT", compressed[:2])
            + text + chunk(b"IDAT", compressed[2:]) + iend,
            "empty IDAT separated from data": SIGNATURE + ihdr + chunk(b"IDAT") + text + idat + iend,
            "missing IEND": SIGNATURE + ihdr + idat,
            "nonempty IEND": SIGNATURE + ihdr + idat + chunk(b"IEND", b"x"),
            "trailing bytes": SIGNATURE + ihdr + idat + iend + b"\x00",
        }
        for defect, data in cases.items():
            with self.subTest(defect=defect), self.assertRaises(ValueError):
                self.after.write_bytes(data)
                collect(self.root, self.evidence)

    def test_collect_checks_dimension_boundaries_and_pair_matching(self):
        for axis in (0, 1):
            for boundary in (0, 1, 8192, 8193):
                with self.subTest(axis=axis, dimension=boundary):
                    dimensions = [1, 1]
                    dimensions[axis] = boundary
                    self.before.write_bytes(png(*dimensions, shade=1))
                    self.after.write_bytes(png(*dimensions, shade=2))
                    if boundary in (1, 8192):
                        result = collect(self.root, self.evidence)
                        first, second = self.evidence["screenshots"][0]["before"], self.evidence["screenshots"][0]["after"]
                        self.assertNotEqual(result[first], result[second])
                    else:
                        with self.assertRaises(ValueError):
                            collect(self.root, self.evidence)
        self.before.write_bytes(png())
        for dimensions in ((2, 1), (1, 2)):
            with self.subTest(mismatch=dimensions), self.assertRaises(ValueError):
                self.after.write_bytes(png(*dimensions))
                collect(self.root, self.evidence)

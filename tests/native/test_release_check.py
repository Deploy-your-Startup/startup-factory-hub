import subprocess

import pytest

from windmill_factory import release_check

BASE_TEXT = "start\nfirst gap\nsecond gap\nthird gap\nend\n"


@pytest.fixture
def results(tmp_path):
    work = tmp_path / "work"
    work.mkdir()

    def git(*args):
        return subprocess.check_output(["git", "-C", str(work), *args], text=True).strip()

    def commit(title, changes):
        for path, text in changes.items():
            file = work / path
            if text is None:
                file.unlink()
            else:
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(text)
        git("add", "--all")
        git("commit", "-qm", title)
        return git("rev-parse", "HEAD")

    git("init", "-qb", "main")
    git("config", "user.name", "Release Check Fixture")
    git("config", "user.email", "fixture@example.org")
    base = commit("base", {"app/same.txt": BASE_TEXT, "app/écran\tdata.txt": "base\n"})

    def result(title, changes, starting_at=base):
        git("checkout", "-qb", title, starting_at)
        return {"sha": commit(title, changes), "run_id": title, "base_sha": base, "title": title}

    def mirror():
        # A space in the path also exercises Git's alternate object path handling.
        path = tmp_path / "project mirror.git"
        git("clone", "--quiet", "--no-hardlinks", "--bare", str(work), str(path))
        return path

    return base, result, mirror


def files(repo):
    return {entry.relative_to(repo): entry.read_bytes() for entry in repo.rglob("*") if entry.is_file()}


def test_independent_edits_in_same_file_merge_cleanly_without_mutating_mirror(results):
    # GIVEN two completed commits that modify the same file at different lines.
    base, result, mirror = results
    one = result("one", {"app/same.txt": BASE_TEXT.replace("start", "first")})
    two = result("two", {"app/same.txt": BASE_TEXT.replace("end", "last")})
    repo = mirror()
    before = files(repo)

    # WHEN Git combines the pinned changes, THEN a shared path alone raises no conflict.
    assert release_check.compare(repo, base, one, two) == []
    assert release_check.compare(repo, base, two, one) == []
    assert files(repo) == before


def test_reports_conflicting_edits_and_modify_delete_with_original_paths(results):
    # GIVEN two commits that edit the same line and disagree on whether another file should exist.
    base, result, mirror = results
    one = result("one", {"app/same.txt": "one\n", "app/écran\tdata.txt": "updated\n"})
    two = result("two", {"app/same.txt": "two\n", "app/écran\tdata.txt": None})
    repo = mirror()
    before = files(repo)

    # WHEN Git compares them, THEN both conflict paths retain their original names in sorted order.
    expected = ["app/same.txt", "app/écran\tdata.txt"]
    assert release_check.compare(repo, base, one, two) == expected
    assert release_check.compare(repo, base, two, one) == expected
    assert files(repo) == before


def test_rejects_mismatched_parentage_and_missing_objects(results):
    # GIVEN a commit whose recorded parent disagrees with Git and a nonexistent commit.
    base, result, mirror = results
    one = result("one", {"app/one.txt": "one\n"})
    descendant = result("descendant", {"app/two.txt": "two\n"}, starting_at=one["sha"])
    missing = {**descendant, "sha": "f" * 40}
    repo = mirror()
    before = files(repo)

    # WHEN the comparison is requested, THEN invalid or technically unavailable inputs do not look clean.
    with pytest.raises(ValueError, match="abweichende Git-Basis"):
        release_check.compare(repo, base, one, descendant)
    with pytest.raises(ValueError, match="nicht vergleichen"):
        release_check.compare(repo, base, one, missing)
    with pytest.raises(ValueError, match="derselben Git-Basis"):
        release_check.compare(repo, base, one, {**descendant, "base_sha": one["sha"]})
    assert files(repo) == before

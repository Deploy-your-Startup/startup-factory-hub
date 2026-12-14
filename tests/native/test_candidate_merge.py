import subprocess

import pytest

from windmill_factory import candidate_merge


@pytest.fixture
def checkout(tmp_path):
    work = tmp_path / "work"
    work.mkdir()

    def git(*args):
        return subprocess.check_output(["git", "-C", str(work), *args], text=True).strip()

    def commit(title, **files):
        for path, content in files.items():
            target = work / path
            if content is None:
                target.unlink()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content if isinstance(content, bytes) else content.encode())
        git("add", "--all", "-f")
        git("commit", "-qm", title)
        return git("rev-parse", "HEAD")

    git("init", "-qb", "main")
    git("config", "user.name", "Merge Fixture")
    git("config", "user.email", "merge@example.org")
    base = commit(
        "Shared base",
        **{
            "app/same.txt": "base\nfirst gap\nsecond gap\nthird gap\nlast\n",
            "app/binary.dat": b"\x00base\n",
            ".gitignore": "*.kept\n",
        },
    )

    def candidate(title, **files):
        git("checkout", "-qb", title, base)
        sha = commit(title, **files)
        return {"sha": sha, "base_sha": base, "run_id": title, "title": title}

    def run(*inputs, current=base):
        git("checkout", "-q", "--detach", current)
        head = commit(
            "Internal evidence",
            **{
                ".factory/integration/result.json": "{}\n",
                "plans/integration/proposal.md": "# Merge\n",
            },
        )
        return {
            "run_inputs": list(inputs),
            "base_sha": current,
            "sha": head,
            "spec_path": "plans/integration",
            "flow": {},
            "project_id": "fixture",
            "project_paths": ["app/**"],
        }

    return work, git, commit, base, candidate, run


PROJECT = {"allowed_paths": ["app/**"]}


def test_composes_two_branches_editing_separate_regions_of_a_file_and_third_candidate(checkout):
    # GIVEN three checked commits and a target branch advanced independently after their base.
    work, git, commit, base, candidate, run = checkout
    left = candidate("left", **{"app/same.txt": "left\nfirst gap\nsecond gap\nthird gap\nlast\n"})
    right = candidate("right", **{"app/same.txt": "base\nfirst gap\nsecond gap\nthird gap\nright\n"})
    extra = candidate("extra", **{"app/extra.kept": "Heading\n=======\nretained despite .gitignore\n"})
    git("checkout", "-q", "main")
    current = commit("Advance main", **{"app/advance.txt": "main\n"})
    integration = run(left, right, extra, current=current)
    refs = git("show-ref")

    # WHEN Git composes the pinned commits and the engine stages edits for its normal checkpoint.
    result = candidate_merge.prepare(work, integration, PROJECT)
    candidate_merge.validate_resolution(work, integration)
    git("add", "--all")

    # THEN the composition keeps both edits and target history without moving HEAD or any branch.
    assert result == {"conflicts": [], "files": ["app/extra.kept", "app/same.txt"]}
    assert git("diff", "--cached", "--name-only", "--no-renames").splitlines() == result["files"]
    assert git("rev-parse", "HEAD") == integration["sha"]
    assert git("show-ref") == refs
    assert git("merge-base", "main", "left") == base
    assert (work / "app/same.txt").read_text() == "left\nfirst gap\nsecond gap\nthird gap\nright\n"
    assert (work / "app/advance.txt").read_text() == "main\n"
    assert (work / "plans/integration/proposal.md").read_text() == "# Merge\n"
    assert (work / ".factory/integration/result.json").read_text() == "{}\n"


def test_prepares_repeatable_text_conflicts_and_requires_their_resolution(checkout):
    # GIVEN checked branches that edited the same lines.
    work, git, _, _, candidate, run = checkout
    left = candidate("left", **{"app/same.txt": "left\n", "app/independent-left.txt": "keep left\n"})
    right = candidate("right", **{"app/same.txt": "right\n", "app/independent-right.txt": "keep right\n"})
    integration = run(left, right)

    # WHEN the station composes both commits, the regular file can be edited without Git merge state.
    result = candidate_merge.prepare(work, integration, PROJECT)
    integration["previous"] = result
    conflict = work / "app/same.txt"
    initial = conflict.read_text()
    tree = git("write-tree")
    assert result == {
        "conflicts": ["app/same.txt"],
        "files": ["app/independent-left.txt", "app/independent-right.txt", "app/same.txt"],
    }
    assert "<<<<<<< " in initial and "\nleft\n=======\nright\n>>>>>>> " in initial
    assert not git("ls-files", "--unmerged")
    assert not (work / ".git/MERGE_HEAD").exists()
    with pytest.raises(ValueError, match="Konfliktmarkierungen"):
        candidate_merge.validate_resolution(work, integration)
    conflict.write_text("left\n=======\nright\n")
    with pytest.raises(ValueError, match="Konfliktmarkierungen"):
        candidate_merge.validate_resolution(work, integration)

    # THEN a retry reproduces the tree and a resolved file keeps both independent edits.
    git("reset", "--hard", integration["sha"])
    assert candidate_merge.prepare(work, integration, PROJECT) == result
    assert git("write-tree") == tree
    git("commit", "-qm", "Merge checkpoint")
    integration["sha"] = git("rev-parse", "HEAD")
    with pytest.raises(ValueError, match="Konfliktmarkierungen"):
        candidate_merge.validate_resolution(work, integration)
    conflict.write_text("left + right\n")
    candidate_merge.validate_resolution(work, integration)
    assert (work / "app/independent-left.txt").read_text() == "keep left\n"
    assert (work / "app/independent-right.txt").read_text() == "keep right\n"


@pytest.mark.parametrize("conflict", ["binary", "delete", "intermediate"])
def test_leaves_checkout_unchanged_when_a_conflict_cannot_be_safely_composed(checkout, conflict):
    # GIVEN binary, modify/delete, or multiple inputs with an intermediate conflict.
    work, git, _, _, candidate, run = checkout
    path = "app/binary.dat" if conflict == "binary" else "app/same.txt"
    inputs = [
        candidate("left", **{path: b"\x00left\n" if conflict == "binary" else "left\n"}),
        candidate(
            "right",
            **{path: None if conflict == "delete" else b"\x00right\n" if conflict == "binary" else "right\n"},
        ),
    ]
    if conflict == "intermediate":
        inputs.append(candidate("third", **{path: "third\n"}))
    integration = run(*inputs)

    # WHEN composition fails, THEN the checkout and all input refs are untouched.
    refs = git("show-ref")
    with pytest.raises(ValueError, match="Git-Konflikt"):
        candidate_merge.prepare(work, integration, PROJECT)
    assert not git("status", "--porcelain")
    assert git("rev-parse", "HEAD") == integration["sha"]
    assert git("show-ref") == refs


@pytest.mark.parametrize("invalid", ["duplicate", "private", "plan", "outside", "wrong-base", "unrelated"])
def test_refuses_untrusted_inputs_without_applying_any_files(checkout, invalid):
    # GIVEN an invalid candidate and an otherwise valid second input.
    work, git, commit, base, candidate, run = checkout
    first = candidate("first", **{"app/one.txt": "one\n"})
    path = {
        "private": ".factory/input/secret.txt",
        "plan": "plans/integration/proposal.md",
        "outside": "docs/not-granted.md",
    }.get(invalid, "app/two.txt")
    second = candidate("second", **{path: "two\n"})
    if invalid == "duplicate":
        second = first
    if invalid == "wrong-base":
        second["base_sha"] = first["sha"]
    if invalid == "unrelated":
        git("checkout", "-q", "--orphan", "unrelated")
        root = commit("Independent root", **{"app/unrelated.txt": "base\n"})
        second = second | {
            "base_sha": root,
            "sha": commit("Independent candidate", **{"app/two.txt": "edit\n"}),
        }
    integration = run(first, second, current=base)
    integration["project_paths"].extend([".factory/**", "plans/**"])

    # WHEN validation refuses the input, THEN no file is applied or staged.
    with pytest.raises(ValueError):
        candidate_merge.prepare(work, integration, PROJECT)
    assert not git("status", "--porcelain")
    assert not (work / "app/one.txt").exists()


def test_resolution_refuses_changes_to_internal_evidence(checkout):
    work, git, _, _, candidate, run = checkout
    left = candidate("left", **{"app/same.txt": "left\n"})
    right = candidate("right", **{"app/same.txt": "right\n"})
    integration = run(left, right)
    candidate_merge.prepare(work, integration, PROJECT)
    git("commit", "-qm", "Merge checkpoint")
    integration["sha"] = git("rev-parse", "HEAD")

    (work / "app/same.txt").write_text("resolved\n")
    (work / ".factory/integration/result.json").write_text('{"changed":true}\n')
    with pytest.raises(ValueError, match="Unzulässige Datei"):
        candidate_merge.validate_resolution(work, integration)

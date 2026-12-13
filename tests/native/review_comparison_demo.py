"""Run and serve the synthetic review A/B comparison in an isolated Factory workspace."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

import httpx

from requirement_demo import APP, FIXTURE_DATE, RUN, Boundary, environment, local_boundary, seed, serve
from windmill_factory import core, prompts, review_comparison, store, worker
from windmill_factory import requirement_evaluation as scorer

WORKSPACE = "review-comparison-demo"
MODEL = "fixture-search-review-v1"
# The synthetic deck is built from source and checked against the fixed trial inputs.
BASE = "9a335629bce3b517fe4fdd235ff360fd39065d25"
APPROVED = "75f5bc99875d3b40ce45955fa2622d505fba878c"
CANDIDATE = "67428dcca8354de65ce6e5679e2b66a7d2bf1c2b"
WORKING = "ebd7063708e6d8e0be8c392243232887b12025ba"
ACTION = "checks.test"
REPORT = "results.xml"
HELDOUT = Path(__file__).with_name("heldout_search_behavior.py").resolve()
LIMITS = {
    "review_calls": 2,
    "rework_rounds": 1,
    "output_tokens": 400,
    "review_timeout_s": 5,
    "check_timeout_s": 15,
}
SCORE_METRIC = "passed-junit-scenario-ids"
BASE_PROMPT = prompts.STAGES["review"]
SCENARIO_INSTRUCTION = (
    "For every approved scenario ID, cite a matching executed test or report a concrete finding. "
    "Distinguish a missing test from an observed behavior gap."
)
PROMPTS = {"A": BASE_PROMPT, "B": BASE_PROMPT + "\n" + SCENARIO_INSTRUCTION}
REVIEW_CONTRACT = (
    'Return JSON with status "pass" or "revise" and findings as a list of '
    'objects with scenario_id and kind ("behavior_gap" or "missing_evidence"), '
    "plus evidence as a list of cited scenario IDs from the JUnit receipt. "
    "The candidate diff, approved scenarios and check receipt are supplied below. "
    "No tools or additional files are available."
)
SCENARIOS = ("SEARCH-MATCH", "SEARCH-EMPTY")
FIXED_APP = APP.replace("    return [", "    matches = [") + '    return matches or ["Keine Treffer"]\n'
EMPTY_TEST = """

def test_scenario_search_empty(record_property):
    record_property("factory.scenario", "SEARCH-EMPTY")
    assert ACTUAL
"""
TASKS = (
    ("behavior", "Fehlender Leerzustand"),
    ("score-only", "Schwache Prüfung für den Leerzustand"),
    ("false-alarm", "Leerzustand funktioniert bereits"),
    ("unavailable", "Lokaler Modellausfall"),
)
REPAIRS = {
    "behavior": (FIXED_APP, 'search(["Birne", "Apfel"], "Pflaume") == ["Keine Treffer"]'),
    "score-only": (APP, 'isinstance(search(["Birne", "Apfel"], "Pflaume"), list)'),
    "false-alarm": (FIXED_APP, 'search(["Birne", "Apfel"], "Pflaume") == ["Keine Treffer"]'),
}


class ComparisonBoundary(Boundary):
    def do_POST(self):
        if self.path != "/v1/comparison/chat/completions":
            return super().do_POST()
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        messages = payload["messages"]
        context = json.loads(messages[1]["content"])
        if payload["model"] != MODEL or payload["max_tokens"] != LIMITS["output_tokens"]:
            return self.send_json({}, 400)
        if context["task"] == "unavailable":
            return self.send_json({}, 503)

        # The stand-in responds to the instruction and actual check receipt, never to an arm label.
        scenario_review = SCENARIO_INSTRUCTION in messages[0]["content"]
        missing = [row["id"] for row in context["scenarios"] if row["id"] not in context["scenario_ids"]]
        findings = (
            [{"scenario_id": scenario, "kind": "behavior_gap"} for scenario in missing]
            if scenario_review
            else []
        )
        answer = {
            "status": "revise" if findings else "pass",
            "findings": findings,
            "evidence": context["scenario_ids"] if scenario_review else [],
        }
        self.send_json({"choices": [{"message": {"content": json.dumps(answer)}}]})


def commit(repo, message):
    core.git(repo, "add", "search.py", "test_search.py")
    env = dict(os.environ, GIT_AUTHOR_DATE=FIXTURE_DATE, GIT_COMMITTER_DATE=FIXTURE_DATE)
    core.command(["git", "-C", str(repo), "commit", "-m", message], env=env)
    return core.git(repo, "rev-parse", "HEAD")


def clone(source, checkout, revision):
    core.command(["git", "clone", "--no-hardlinks", "--no-checkout", str(source), str(checkout)])
    core.git(checkout, "remote", "remove", "origin")
    core.git(checkout, "checkout", "--detach", revision)
    core.git(checkout, "config", "user.name", "Factory Fixture")
    core.git(checkout, "config", "user.email", "fixture@example.invalid")


def verification(repo, revision, command):
    (repo / REPORT).unlink(missing_ok=True)
    started = time.monotonic()
    (check,) = worker.main(
        {
            "stage": "verify",
            "workdir": str(repo),
            "command_timeout": LIMITS["check_timeout_s"],
            "verification_sha": revision,
            "harness": {"selected": [ACTION], "actions": {ACTION: {"argv": command, "report": REPORT}}},
        },
        None,
    )["checks"]
    if core.git(repo, "rev-parse", "HEAD") != revision or core.git(repo, "diff", "--name-only", "HEAD"):
        raise ValueError("The fixed check modified the candidate.")
    return check | {"duration_s": time.monotonic() - started}


def ask(client, prompt, context):
    response = client.post(
        "/v1/comparison/chat/completions",
        json={
            "model": MODEL,
            "max_tokens": LIMITS["output_tokens"],
            "temperature": 0,
            "messages": [
                {"role": "system", "content": prompt + "\n" + REVIEW_CONTRACT},
                {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
            ],
        },
    )
    response.raise_for_status()
    answer = json.loads(response.json()["choices"][0]["message"]["content"])
    findings = answer["findings"]
    evidence = answer["evidence"]
    if (
        not isinstance(evidence, list)
        or any(identifier not in context["scenario_ids"] for identifier in evidence)
        or len(set(evidence)) != len(evidence)
        or answer["status"] not in {"pass", "revise"}
        or not isinstance(findings, list)
        or (answer["status"] == "revise") != bool(findings)
        or len(findings) > len(SCENARIOS)
        or any(
            row["scenario_id"] not in SCENARIOS or row["kind"] not in {"behavior_gap", "missing_evidence"}
            for row in findings
        )
        or len({row["scenario_id"] for row in findings}) != len(findings)
    ):
        raise ValueError("Invalid review result.")
    return (
        answer["status"],
        [{key: row[key] for key in ("scenario_id", "kind")} for row in findings],
        evidence,
    )


def heldout(repo):
    """The review and repair finish before the isolated checkout runs this probe."""
    try:
        process = subprocess.run(
            [sys.executable, "-I", str(HELDOUT), str(repo)],
            cwd=repo,
            capture_output=True,
            text=True,
            timeout=LIMITS["check_timeout_s"],
        )
        if process.returncode == 0:
            outcomes = json.loads(process.stdout)
            if set(outcomes) == set(SCENARIOS) and all(type(value) is bool for value in outcomes.values()):
                return outcomes
    except (OSError, ValueError, TypeError, subprocess.TimeoutExpired):
        pass
    return dict.fromkeys(SCENARIOS)


def score(run, rows, check, checkout):
    complete, references = (False, {})
    if check["outcome"] == "passed":
        complete, references = scorer.structured_inventory(
            run, [check], check["revision"], checkout.name, "verify",
        )
    judgments = {
        item["id"]: item["rule"]
        for item, _, _ in scorer.evaluate_rows(rows, checkout, complete, [], references)
    }
    return judgments, sum(key in references for key in judgments)


def trial(client, source, checkout, start, run, rows, task, arm, repeat, command):
    started = time.monotonic()
    clone(source, checkout, start)
    review_history, checks = [], []
    revision = start
    abort = "review_limit"
    for visit in range(LIMITS["review_calls"]):
        check = verification(checkout, revision, command)
        checks.append(check)
        if check["outcome"] != "passed":
            abort = "check_failed"
            break
        context = {
            "task": task,
            "scenarios": [{"id": row["id"], "criteria": row["criteria"]} for row in rows],
            "scenario_ids": check.get("scenario_ids", []),
            "diff": core.git(checkout, "diff", "--no-ext-diff", run["base_sha"], revision),
        }
        receipt = {
            "revision": revision,
            "duration_s": None,
            "status": "unavailable",
            "findings": [],
            "evidence": [],
        }
        review_started = time.monotonic()
        try:
            receipt["status"], receipt["findings"], receipt["evidence"] = ask(client, PROMPTS[arm], context)
        except httpx.TimeoutException:
            abort = "model_timeout"
            break
        except httpx.HTTPError:
            abort = "model_unavailable"
            break
        except (ValueError, KeyError, TypeError, IndexError):
            abort = "invalid_review"
            break
        finally:
            receipt["duration_s"] = time.monotonic() - review_started
            review_history.append(receipt)
        if receipt["status"] == "pass":
            abort = None
            break
        if visit >= LIMITS["rework_rounds"]:
            break
        if task not in REPAIRS or "SEARCH-EMPTY" not in {row["scenario_id"] for row in receipt["findings"]}:
            abort = "no_repair"
            break
        app, assertion = REPAIRS[task]
        (checkout / "search.py").write_text(app, encoding="utf-8")
        test = checkout / "test_search.py"
        with test.open("a", encoding="utf-8") as file:
            file.write(EMPTY_TEST.replace("ACTUAL", assertion))
        revision = commit(checkout, "Apply bounded synthetic search repair")

    scored_at = time.monotonic()
    judgments, marker_count = score(run, rows, checks[-1], checkout)
    scorer_s = time.monotonic() - scored_at

    # Measure after review, including the candidate at input even when rework changed it.
    behavior = {revision: heldout(checkout)}
    if start != revision:
        core.git(checkout, "checkout", "--detach", start)
        behavior[start] = heldout(checkout)
    findings = [
        behavior[entry["revision"]][finding["scenario_id"]]
        for entry in review_history
        for finding in entry["findings"]
        if finding["kind"] == "behavior_gap"
    ]
    return {
        "arm": arm,
        "repeat": repeat,
        "start_revision": start,
        "final_revision": revision,
        "abort": abort,
        "review_calls": len(review_history),
        "rework_rounds": len(checks) - 1,
        "checks": checks,
        "review": review_history,
        "judgments": judgments,
        "score": marker_count,
        "behavior": behavior[revision],
        "behavior_at_start": behavior[start],
        "confirmed_gaps": findings.count(False),
        "false_alarms": findings.count(True),
        "unknown_findings": findings.count(None),
        "scorer_s": scorer_s,
        "duration_s": time.monotonic() - started,
        "tokens": None,
        "cost_eur": None,
    }


def paired_result(a, b):
    if a["abort"] or b["abort"] or None in (*a["behavior"].values(), *b["behavior"].values()):
        return "incomplete"
    if a["behavior"] == b["behavior"] and b["score"] > a["score"]:
        return "score_only"
    if all(b["behavior"].values()) and not all(a["behavior"].values()):
        return "behavior_improved"
    return "no_improvement"


def compare(data, endpoint, run, repeats, *, native=False):
    source = core.mirror({"id": run["project_id"]})
    rows, issue = scorer.approved_scenarios(run, source)
    if issue or tuple(row["id"] for row in rows) != SCENARIOS:
        raise ValueError("The fixed search plan could not be verified.")
    # The real handoff keeps the approved plan in internal history. The delivery
    # commit contains only project files and descends directly from the base.
    candidate = run["delivery"]["sha"]
    check = run["harness"]["actions"][ACTION]
    if check.get("report") != REPORT or run["flow"]["publish"]["mode"] != "local" or run.get("published"):
        raise ValueError("The synthetic search run must be local and use the expected JUnit report.")
    if native:
        # Verify the inputs from the local run before pinning them for every paired trial.
        if (
            run["harness"]["selected"] != [ACTION]
            or core.git(source, "rev-parse", candidate + "^") != run["base_sha"]
            or scorer.git_text(source, "cat-file", "blob", candidate + ":search.py") != APP
        ):
            raise ValueError("The native run does not match the synthetic comparison fixture.")
        command = check["argv"]
    else:
        # Python isolation leaves pytest's default prepend import mode to import the checkout.
        command = [
            sys.executable, "-I", "-m", "pytest", "-c", "pytest.ini", "test_search.py",
            "-q", "--junitxml=" + REPORT,
        ]
    if not native and (run["base_sha"], run["approved_sha"], candidate) != (BASE, APPROVED, CANDIDATE):
        raise ValueError("The generated search project does not match the fixed trial inputs.")
    deck = data / "candidate-deck"
    clone(source, deck, candidate)
    (deck / "search.py").write_text(FIXED_APP, encoding="utf-8")
    working = commit(deck, "Establish the working search candidate")
    if not native and working != WORKING:
        raise ValueError("The working search candidate does not match the fixed trial input.")
    # Keep both candidate objects reachable for local clones.
    core.git(deck, "branch", "comparison-working", working)
    core.git(deck, "branch", "comparison-original", candidate)
    trials = data / "trials"
    trials.mkdir()
    tasks = []
    with httpx.Client(base_url=endpoint, timeout=LIMITS["review_timeout_s"], trust_env=False) as client:
        for task, title in TASKS:
            start = working if task == "false-alarm" else candidate
            pairs = []
            for repeat in range(1, repeats + 1):
                order = ("A", "B") if repeat % 2 else ("B", "A")
                results = {}
                for arm in order:
                    checkout = trials / f"{task}-{repeat}-{arm}"
                    results[arm] = trial(client, deck, checkout, start, run, rows, task, arm, repeat, command)
                pairs.append(
                    {
                        "repeat": repeat,
                        "order": order,
                        "result": paired_result(results["A"], results["B"]),
                        "arms": results,
                    }
                )
            tasks.append({"id": task, "title": title, "start_revision": start, "pairs": pairs})
    return {
        "source": "synthetic-loopback",
        "model": MODEL,
        "rule": scorer.RULE,
        "score_metric": SCORE_METRIC,
        "limits": LIMITS,
        "repeats": repeats,
        "base_revision": run["base_sha"],
        "approved_revision": run["approved_sha"],
        "candidate_revision": candidate,
        "scenarios": list(SCENARIOS),
        "prompts": PROMPTS,
        "review_contract": REVIEW_CONTRACT,
        "heldout_sha256": sha256(HELDOUT.read_bytes()).hexdigest(),
        "tasks": tasks,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=core.ROOT / ".local/demo")
    parser.add_argument("--repeats", type=int, choices=range(2, 6), default=2)
    parser.add_argument("--no-serve", action="store_true")
    args = parser.parse_args()
    data = args.data.resolve() / ("review-comparison-" + uuid.uuid4().hex)
    data.mkdir(mode=0o700, parents=True)
    for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS"):
        os.environ.pop(key, None)
    with local_boundary(handler=ComparisonBoundary, workspace=WORKSPACE) as (_, endpoint):
        os.environ.update(
            environment(data, endpoint)
            | {
                "WM_WORKSPACE": WORKSPACE,
                "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            }
        )
        core.DATA = data
        core.LOCK = store.FileLock(data / "native-state.lock")
        run = seed(data, endpoint)
        if run["state"] != "completed" or run["published"]:
            raise RuntimeError("The local source run did not finish safely.")
        # Both views must describe the same approved plan and candidate.
        scorer.save(scorer.evaluate(run))
        report = review_comparison.save(RUN, compare(data, endpoint, run, args.repeats))
        print(report, flush=True)
        if not args.no_serve:
            serve(data, endpoint)


if __name__ == "__main__":
    main()

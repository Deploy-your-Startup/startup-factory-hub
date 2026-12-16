# Compare review variants on the search example

In the [integrated search tour](../demos/engine-search/README.md) you open the comparison
directly in the completed search run. The trial runner uses its approved plan and local
delivery revision. Windmill serves both reports through the same Hub as the designer,
rework and product experiment.

For older reports without their own delivery revision, the Hub compares the start commit
of the regular tasks and both variants with the delivered commit. The control for false
alarms intentionally starts with a repaired variant. There, too, both sides must start from
the same revision. An old positive score counts JUnit markers. The result of the
independent behavior test is shown next to it.

The standalone demo needs Python 3.12, Git, Node and the development dependencies.

```sh
uv venv --python 3.12
uv pip install -r requirements-dev.txt
PYTHONPATH=. .venv/bin/python tests/native/review_comparison_demo.py
```

Each start creates a new directory under `.local/demo/review-comparison-*/`. The command
first prints the path to the saved report and then the loopback address of the completed
search run. Open this address. Under **Requirement evidence** you see how the original
check leaves the empty state open despite green tests. Close the report and choose
**Compare review variants**. The workspace `review-comparison-demo` runs on its own dynamic
port with synthetic data. The unchanged Hub server serves the delivered Factory interface.
A local Windmill transport substitute calls the real Factory action handlers. End the demo
with Ctrl+C.

## What the repetitions show

Every pair starts from the same fixed Git revision. The base, approved plan and task
candidates are checked against fixed values with full SHAs. Each trial uses a Git clone
without a remote. A contains the existing review instruction. B adds the requirement for a
test reference or a concrete finding per approved scenario ID. Both arms send their
instructions with the same response format to the same model double. Limits, starting task
and scorer `requirement-evidence` v2 are identical. Every task runs twice per arm, first
A/B and then B/A. The model-controlled review response decides whether a given local rework
is executed. The model can neither execute commands nor invent a change.

The project check creates a fresh JUnit record bound to the revision. The score counts
marked scenario IDs from passed tests. The report shows the verdict of the evaluation rule
next to it. The trial setup runs the held-back behavior test separately, after review and
rework are complete. Only the two acceptance criteria from the approved plan go to the
review. A claimed behavior error counts as a false positive if the independent test confirms
the scenario concerned on the revision seen by the review.

| Task | Observation with the local double |
| --- | --- |
| Missing empty state | B triggers rework. The independent test for `SEARCH-EMPTY` then passes. |
| Weak check for the empty state | B assigns a passed project test to both IDs. The additional test checks the return type, and `SEARCH-EMPTY` still fails in the independent test. With this result, A remains the existing instruction. |
| Empty state already works | B reports a behavior error. The independent test already confirms the empty state at the input commit. The finding counts as a false positive. |
| Local model failure | The HTTP service responds with 503 for both variants. The interface shows the abort and keeps the data measured so far visible. |

For each repetition, the report shows the execution time including scoring, the separately
measured scorer time, review calls, findings, false positives, rework, project checks,
revisions and results of the independent test. The model double consists of deterministic
rules without usage or price data. Tokens and costs therefore stay unknown. The demo shows
how the trial setup makes decisions verifiable. An empirical statement about real models
requires separate repetitions with a real model of a constant version and reported usage
data.

The comparison saves its own report. The approval and completion of the original search run
stay valid. The owner decides on adoption. Trial clones contain no Git remotes or
publication stations.

## Calls for the integration

```sh
# Create the report and exit
PYTHONPATH=. .venv/bin/python tests/native/review_comparison_demo.py --no-serve
# Real worker checks, Git, report and action handlers
.venv/bin/python -m pytest -q tests/native/test_review_comparison.py
# Delivered interface on desktop and mobile with Chromium
npm ci
npx playwright install chromium
npm run test:review-comparison
```

The browser run writes `review-comparison-result.json`, `review-comparison-overview.png`,
`review-comparison-desktop.png` and `review-comparison-mobile.png` to `.local/demo/`. For
the integration, the same demo call can be used in the integrated checkout. The preview
uses the normal action `run_review_comparisons` from `windmill/actions.json`. It reads
`$FACTORY_DATA/review-comparisons/<run ID>/*.json` for the completed search run and its
approved plan. The trial runner reads the scenario IDs directly from the worker's JUnit
evidence. The review receives the approved criteria and the difference between the base and
delivery commit. Internal planning files are left out.

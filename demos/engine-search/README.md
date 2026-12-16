# Demonstrate a search with real Windmill runs

Two sample factories show the designer, a custom check station, rework after a failed JUnit report,
requirement evidence, a comparison of review instructions and a product experiment. Git projects, plans and
model responses are synthetic. Windmill executes the production lines and worker jobs. The local trial runner
saves the comparison for the completed search run in the same workspace. The browser uses the normal Hub and
its local sign-in.

## Start

Docker Compose with support for `!override` and Python 3 must be available. Run from the Factory Hub checkout:

```sh
demos/engine-search/run.sh seed
demos/engine-search/run.sh links
```

The first call builds the images with the Hub's Dockerfiles, starts the Compose project
`factory-engine-search` and installs the Windmill workspace of the same name. Both workers and PostgreSQL use
an internal network. The interface is available at [127.0.0.1:18863](http://127.0.0.1:18863/). The Hub reads
the restricted UI key on the server side. The links printed contain local run and factory IDs of the demo.

With every call, `seed` creates a stopped first attempt, its completed second attempt, a search run for the
requirement evidence and an experiment waiting for the owner's decision. It also saves the requirement report
and two comparison pairs per task. The model endpoints run in the project worker only during preparation. The
Git repositories have no remote connection, and the production line is explicitly set to local handoff.

To accept a release tag, `ENGINE_SEARCH_INSTANCE=release` can be set in that tag's checkout. This creates a
separate Compose project and writes to `.local/engine-search-release/`. Use the same settings for `seed`,
`links`, `browser` and `stop`. If the branch demo is running in parallel, set a separate loopback port and two
free subnets for the tag.

`ENGINE_SEARCH_PORT` changes the loopback port. If there is a conflict with Docker subnets already in use,
`ENGINE_SEARCH_WORKER_SUBNET` and `ENGINE_SEARCH_UI_SUBNET` can be set to free IPv4 subnets. For images that are
already available, `ENGINE_SEARCH_PREBUILT=1` can be used with `ENGINE_SEARCH_WINDMILL_IMAGE`,
`ENGINE_SEARCH_WORKER_IMAGE`, `ENGINE_SEARCH_CONTROL_IMAGE` and `ENGINE_SEARCH_UI_IMAGE`.
`demos/engine-search/run.sh stop` stops the demo and keeps its data.

## Tour

1. Open the **Factory Hub** and choose **Sample factory · Search and rework**. Under **Production lines**, open
   the **Standard line**. **Check search hint with zero matches** is between the implementation and the final
   check. The first attempt in the history still shows the original label **Check empty state**.
2. Open the second attempt **Search function with rework**. Choose **Check search hint with zero matches** and then
   **View process**. With **Choose station visit** you can open the first failed check and the passed repetition.
   **Check evidence** shows exit code 0 twice, the failure in the first JUnit report, the rework and the two Git
   revisions checked. Choose **Requirement evidence** and **Evaluate locally now**. The two passed check visits
   under `empty_state` and `search_release_check` show the same approved delivery revision and the assigned tests.
3. In the Factory Hub, open **Sample factory · Requirement evidence** and, in its completed search run,
   **Requirement evidence**. For **SEARCH-MATCH**, the executed JUnit test refers to the test function at the checked
   Git revision. For **SEARCH-EMPTY**, an assigned test is missing. **Run data** shows the check visit, approval and
   delivery revision.
4. In the same search run, open **Compare review variants**. Among other things, the local comparison shows improved
   behavior, a case where only the score increased, a false positive and the abort after a model failure.
   **Experiment setup and review instructions** shows the same delivery revision as the requirement report. The
   [trial setup](../../docs/review-comparison.md) describes the score and the held-back behavior test.
5. In the history of **Sample factory · Search and rework**, open the **Product experiment**. The first observation
   shows **0 of 2** and **Not enough data**, the second **3 of 10** and **Goal reached**. **Continue and complete run**
   stays clickable for the owner. Both station visits are visible through **Evaluate measurement**.

## Browser check

```sh
npm ci
npx playwright install chromium
demos/engine-search/run.sh browser
```

If Chrome is installed, `CHROMIUM_PATH` can be set to its executable. The browser test opens both factories in the
running Hub, follows the designer and the older attempts, checks the two real visits and opens both reports for the
same delivery revision. It saves the views under `.local/engine-search/screenshots/`. Run data and links are under
`.local/engine-search/data/`.

`demos/engine-search/run.sh experiment-test` creates its own runs through the same interface. The test checks invalid
inputs, cancellation, another observation, the owner decision and the saved Windmill visits. It leaves the prepared
demo run open for a decision. The images and evidence are under `.local/engine-search/data/experiment-test/`.

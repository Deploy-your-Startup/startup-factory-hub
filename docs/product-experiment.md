# Run a product experiment in the factory

Open **Product experiment** in the factory overview. Before the start, agree the action,
the measurement period, the minimum number of trials and the target number of trials with
the action. At the first station you can record your aggregated observation from the end of
the measurement. The second evaluates it with Sprowi's measurement rule. At the third
station you can evaluate an updated observation, cancel the experiment or, if the result
can be evaluated, decide to continue with the product. A missed goal can also be evaluated.
The run records the decision and every visit.

## Local demonstration

Start with the Python environment from the [Hub README](../README.md#checks), Node and local
Windmill, worker and Postgres images. The existing Hub images can be used. The variables
`EXPERIMENT_WINDMILL_IMAGE` and `EXPERIMENT_WORKER_IMAGE` select other compatible images
available locally. If there is an overlap in the local Docker network,
`EXPERIMENT_DEMO_SUBNET` can choose a free subnet.

```sh
.venv/bin/python scripts/start-experiment-demo.py
```

In the private local Compose project `factory-engine-e`, the call installs the workspace
`engine-e-demo`. It creates the **Search factory · Experiment** if it is missing and opens a
local Hub proxy on port 18952. Open the address that is printed. The entry point and the
synthetic inputs are in `.local/demo/experiment.json`. The setup can be called again and
keeps runs that have already been recorded.

1. In the search factory, open the production line **Product experiment**.
2. Ask “Does anyone open a match on the next trial after an unsuccessful search?”. The action
   is “Open a match on the next trial”. As participants, use people whose first search had no
   matches, and describe the second trial with a search hint. Set the minimum number and the
   goal to **10** and **3**. Choose yesterday as the start and end of the measurement and
   “Synthetic search log” as the data source.
3. Start the experiment. First record **2 trials and 0 actions** today. The run shows **Not
   enough data**.
4. Then record the updated total of **10 trials and 3 actions**. The run shows **Goal
   reached**. Choose **Continue and complete run**. Both measurements stay visible as station
   visits through the machine **Evaluate measurement**.
5. To try cancelling, start another run and choose **Cancel experiment**.

While the Hub is running, execute the following in a second terminal with Playwright and
Chromium installed.

```sh
node tests/experiment-browser.cjs
WM_BASE_URL=http://127.0.0.1:18951 .venv/bin/python tests/native/verify_experiment_demo.py --data .local/demo/runtime
```

The browser test calls the delivered UI without intercepted requests. The second call reads
the corresponding jobs, transitions and visits directly from Windmill. Images, run IDs and
evidence are stored under `.local/demo/`.

## Integration with the shared preview

The factory overview `?fabrik=<id>&view=runs` contains the standard line with the existing
designer and coach entry points and the tile **Product experiment** with
`?fabrik=<id>&view=experiment`. An existing synthetic project can show both lines in the same
factory. After installing the Windmill scripts from the integrated revision:

```sh
WM_BASE_URL=http://127.0.0.1:<port> .venv/bin/python tests/native/prepare_experiment_demo.py \
  --data <runtime> --factory-id <synthetic-factory-id> --output .local/demo/experiment.json
EXPERIMENT_DEMO_URL=http://127.0.0.1:<ui-port> node tests/experiment-browser.cjs
WM_BASE_URL=http://127.0.0.1:<port> .venv/bin/python tests/native/verify_experiment_demo.py --data <runtime>
```

The browser needs the usual local Hub access. The commands use the key files that belong to
the runtime and do not print them.

## Remaining couplings

- The module `windmill_factory/product_experiment.py` owns the line graph, product types and
  decision requirements. The Hub shares the graph for the preview through
  `state.experiment_line`. The execution uses `execution.start_record_run` and the graph
  saved at the start. The designer and its coach proposals edit the standard line.
- The action uses the worker's `checks.` convention for executable checks. The product handler
  passes typed observations as JSON through the existing feedback field of the human station.
  The evaluation runs with Node as a script action registered on the server. Its JSON output
  is in the output of the station visit. The gate API binds the decision to the specific visit
  with the engine digest.
- The measurement uses the counting rule, the UTC measurement period and the sample limit from
  Sprowi's shared evaluation module. The observations are manual totals with a source.
  Automatic collection, personal events and the import of Sprowi ideas already selected still
  belong to separate processes.
- The experiment run uses records and has the delivery mode `none`. Independently of this, the
  assigned factory can have a repository for the standard line.

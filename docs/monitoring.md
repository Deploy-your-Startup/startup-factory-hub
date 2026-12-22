# Monitoring and line improvement

Open **Monitoring** in the sidebar. Choose a factory and a period. The report reads
recorded runs and local usage receipts. It starts no model call and changes nothing.

## Read it in this order

1. **What to improve next** lists the most frequent known stop and the recurring
   findings from Factory Engineer's own rules. Each entry opens a run.
2. **Why attempts stop** groups stops by cause and station.
3. **Tokens by station** shows where usage goes, how much input came from the cache
   and how often a station passed on its first visit.
4. **Is the factory getting better?** compares weeks. Look for more orders right on
   the first try with fewer tokens per delivery.
5. **Line versions** compares configurations before and after a change.

Then open a run, choose **Factory Engineer** and test one change on the same task.
Adopt it only after reviewing the trial. See [ADR 0009](adr/0009-factory-engineer.md).

## What the figures mean

| Figure | Definition |
| --- | --- |
| Period | Orders whose first attempt started in it, with all their attempts |
| Delivered | Finished orders with at least one completed attempt |
| Right on the first try | Completed in the first attempt without rework |
| Tokens | Input plus output. Cached input is part of the input |
| Tokens per delivered order | All attempts of an order, including failed ones. Fully measured orders only |
| Estimated API price | Price list saved with the run, in US dollars. A subscription can cost less |
| Calls measured | Calls with a usage receipt. The rest is unknown, never zero |

Factory Engineer trials are listed separately. Product experiments are left out.

Orders differ in size and difficulty. A difference between weeks or versions is a
reason to run a trial, not proof. Do not turn one figure into a target. Tokens fall
easily when orders get smaller or checks are removed, so read them next to delivery
and first-try results.

## Not measured yet

The report ends when the line completes. Merge, deployment, rollback and use by real
people are missing. Cost per merged change therefore cannot be stated yet.

## Database size

The board reads `state` and `run` every few seconds. Windmill stores each result with its
job, so the installer marks both scripts with `delete_after_use`. The reader gets the answer
and Windmill then clears it. `delete_after_secs` has no effect in the source build. Readers
that poll a job, such as a Hub with token sign-in, still leave their answers in the database.

## Why these figures

- [Compound engineering](https://every.to/guides/compound-engineering) feeds each
  lesson back into the next plan. Recurring findings and line versions show whether
  that happens.
- [DORA](https://dora.dev/guides/dora-metrics/) pairs speed with stability and warns
  against relying on one metric.
- [Warp](https://www.warp.dev/articles/metrics-that-prove-ai-coding-agents-are-working)
  suggests cost per merged change, interventions and wasted runs. Its own numbers are
  vendor figures and are not used as targets here.
- [A self-measured agent project](https://alexmarquardt.com/ai-tools/agent-fleet-token-efficiency/)
  shows that cache reads distort raw token counts. Cached input is therefore shown.

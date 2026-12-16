# ADR 0002 · Factory Hub, factory and production lines

Accepted on 12 December 2026. This decision defines the vocabulary for the
interface, Sprowi, the navigation and the user guides. It clarifies the terms
from [ADR 0001](0001-portfolio-onboarding.md). Since
[ADR 0008](0008-english-hub.md), the English terms below apply throughout the Hub.

## Decision

There are two places. In the **Factory Hub** I find all projects. In a
**factory** I see how a project works and which orders are open.

| Term | Meaning |
| --- | --- |
| Factory Hub | A zoomable overview with factories that can be placed independently. |
| Factory | The shared entry point to a project's production lines and runs. |
| Production line | A configured process within the factory. In context, “line” is enough. |
| Station | A single step on the line, such as plan review or approval. |
| Order | The goal someone has the factory work on. |
| Run | An attempt to carry out the order with a specific revision of the line. |

“Hall” and “track” are dropped as visible navigation terms. “Startup Factory”
remains the product name. In the interface, individual projects are called
“factory”, in the plural “factories”.

## Why

Until now, depending on the entry point, a project could appear as a building, as
a configuration or as the last order. With several parallel orders it was unclear
which of them would open. The factory is what holds them together. Its lines
describe the work. Its runs show the progress.

## Consequences for use

- The factory shows the lines that are actually available. The **standard line**
  is edited in the designer. The **portfolio line** comes from the imported
  project. The idea workshop's idea line belongs to the cross-project work in the
  Hub. Additional stations do not yet make a new line.
- With several runs, the selection “Your turn”, “In progress” and “History”
  appears. Earlier attempts stay accessible. For each order, only the latest
  attempt counts as open. A single current run keeps its direct entry point.
  Without a run and with two lines, the line selection opens.
- A waiting decision and work running in parallel can show the same factory in
  both filters. It appears only once on the board.
- The board can still be moved freely. Conveyor belts, branches and rework belong
  to the respective production line. There are no connections between factories.
- The campus shows the same factories on one continuous surface. This keeps the
  paths for Sprowi's tour visible even with many projects. Both views use the same
  zoom gestures. On the campus, dragging always moves the view, so that the layout
  on the board is kept. Sprowi follows his position without delay when panning and
  zooming. On the campus and during factory visits on the board, his size stays
  proportional to the factory graphic. Only at the control panel outside the board
  does he keep his fixed size. At the edge he stays on the same side of the factory.
- The [AI Factory page](https://deploy-your-startup.com/ai-factory/) is the design
  reference. The Hub adopts the original drawing and colors of the factory
  (`miniFactory`) and its lines (`renderHallScene`). Roof shape, chimneys and
  facade stay uniform. Additional structures are omitted. The line preview shows
  the actual stations. Status lamps and work signals follow real execution data
  only.

## Addresses and existing links

The Hub is at `/`. The factory has an address with `?fabrik=<id>`. `view=runs`
shows the lines and runs, `view=design` the designer and `view=order` the new
order. Imported lines are available through `?fabrik=<project>&linie=portfolio`.
Existing run and report links remain valid.

Old `?hall=`, `?factory=` and fragment links are replaced when opened. This
creates no additional step in the browser history. Technical data keys, saved
layouts and Windmill interfaces stay compatible.

## Verification

[Board and old bookmarks](../../tests/board-browser.cjs),
[campus, zoom and tour](../../tests/campus-browser.cjs),
[agreement of configuration, floor, line cards and counter](../../tests/factory-floor-browser.cjs),
[line selection and parallel orders](../../tests/factory-runs-browser.cjs)
and [Sprowi](../../tests/sprowi-browser.cjs) check the transitions and terms in
the running interface.

## Workspace controls

The overview, designer and order view use the shared isometric floor renderer.
The overview shows all configured lines; the order view shows its selected line
and, for an existing run, the saved process snapshot and actual activity.
The designer keeps the conversation on the left and switches the right pane
between **Factory** and **Changes**. Tabs preserve the draft and proposal; viewing
or switching never approves a change.

Owners can delete a stopped or completed order from the sidebar after confirmation.
Deletion covers all attempts, step records and process chats. Factory conversations,
repository content, delivered branches, pull requests and Windmill job history remain.
The server rejects active attempts and results referenced by other orders, including
integration inputs and experiment handoffs. Deleting a chat remains a separate action and never deletes its order.

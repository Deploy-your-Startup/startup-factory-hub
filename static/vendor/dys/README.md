# Factory renderer source

Copied for this local Deploy Your Startup PoC from the same organization's website:
https://github.com/Deploy-your-Startup/deploy-your-startup-website/tree/260a5202d42e780a026c09862b074a9f8dee7eb0/frontend/src/factory

- `hall.css`, `rocket.mjs`: unmodified upstream rendering sources.
- Source retrieved 2026-12-07. Upstream headers identify the original Factory renderer in the Startup Factory template.
- Integration with this PoC's real states is in `../../factory-view.js`. No website demo runs or fabricated telemetry are imported.
- No separate LICENSE file was present at the website repository root at this revision; this note records provenance and does not grant a new license.
- In `hall.mjs` the local integration exports the existing `miniFactory` function so
  `../../factory-board.js` can position the same artwork independently for each
  real hall. Keep that export when refreshing the upstream drawing.

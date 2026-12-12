// The same hard hat, sprout, safety vest and clipboard as the skyline guide.
// Separate flat faces pick up the light from the roofs on the Factory floor.
function leg(x, side, fabric, light) {
  return `<g transform="translate(${x} 71)">
    <g class="sg-thigh sg-${side}" fill="${fabric}">
      <path d="M-4-1h8v13h-8Z"/><path fill="${light}" d="M-4 0h3v11h-3Z"/>
      <g transform="translate(0 11)">
        <g class="sg-shin">
          <path d="M-4 0h8v11h-8Z"/><path fill="${light}" d="M-4 0h3v11h-3Z"/>
          <g class="sg-boot">
            <path fill="#34383e" d="M-4 7h8v2l5 2v3H-4Z"/>
            <path fill="#656b74" d="M-4 7h8v2l5 2H1Z"/>
            <path fill="#141619" d="M-4 13H9v2H-4Z"/>
          </g>
        </g>
      </g>
    </g>
  </g>`;
}

export function sprowiFigure() {
  return `<ellipse cx="36" cy="96" rx="18" ry="3.5" fill="#0b0c0d" opacity=".65"/>
  <g class="sg-facing">
    ${leg(43, 'far', '#43484f', '#626872')}
    ${leg(29, 'near', '#565d66', '#777f89')}
    <g class="sg-upper">
      <g class="sg-arm">
        <path fill="#727780" d="M43 47l5-2 8 12-6 4-7-8Z"/>
        <g class="sg-forearm">
          <path fill="#858b94" d="M50 60l6-3 5 10-6 3Z"/>
          <path fill="#b7bdc5" d="M54 68l6-3 1 2-6 3Z"/>
          <path fill="#dfceba" d="M55 70l6-3 2 4-1 3-4 1Z"/>
        </g>
      </g>
      <path fill="#555b63" d="M23 49l10-6 10-1 6 5 1 25-10 3-17-2Z"/>
      <path fill="#8b9098" d="M24 49l9-6h10l6 5-10 4Z"/>
      <path fill="#ac8956" d="M23 49l6-3 1 26-7-1Z"/>
      <path fill="#d0a35e" d="M29 46l5-2 3 6v23l-8-1Zm14-2 6 3 1 24-7 2Z"/>
      <path fill="#eceef0" d="M29 60l8 1v3l-8-1Zm14 1 7-1v3l-7 1Z"/>
      <path fill="#383c42" d="M37 50h6v23h-6Z"/>
      <path fill="#b7bdc5" d="M39 54h1v18h-1Z"/>
      <g class="sg-board">
        <path fill="#8b9098" d="M29 51l-6-2-9 14 6 3Z"/>
        <g transform="rotate(-7 20 64)">
          <path fill="#757b84" d="M11 57l2-1 15 1v20l-2 1-15-1Z"/>
          <path fill="#bac1c9" d="M13 56l15 1v20l-15-1Z"/>
          <path fill="#565b63" d="M17 55h7v4h-7Z"/>
          <path stroke="#656d77" stroke-width="1.3" d="M16 62l9 .5m-9 3.5 9 .5m-9 3.5 6 .4"/>
          <path fill="#dfceba" d="M11 63l5 1v6l-5 1-2-4Z"/>
        </g>
      </g>
      <g class="sg-head">
        <path fill="#b29e88" d="M24 29h25v12l-6 5H33l-9-6Z"/>
        <path fill="#e3d6c3" d="M31 31l19-2v10l-6 6h-8l-5-4Z"/>
        <path fill="#4a4e53" d="M23 31l8 1v6h-3v4l-5-4Z"/>
        <path fill="#cebaa2" d="M26 35h4v5h-3Z"/>
        <g class="sg-eyes" fill="#303338">
          <circle cx="36.5" cy="35.5" r="1.45"/><circle cx="46" cy="35" r="1.45"/>
        </g>
        <path d="M39 40q3 2 6-.6" stroke="#51473f" stroke-width="1.25" fill="none" stroke-linecap="round"/>
        <g class="sg-sprout">
          <path stroke="#92afc8" stroke-width="1.6" d="M36 17V9"/>
          <path fill="#7795af" d="M36 13 29 7 23 8 29 13Z"/>
          <path fill="#a9c5df" d="M36 10 41 3 49 2 44 9Z"/>
        </g>
        <path fill="#b7bdc5" d="M21 28l2-8 7-5 10-1 7 4 4 8-13 5Z"/>
        <path fill="#eceef0" d="M23 20l7-5 10-1 7 4-7 5-12 1Z"/>
        <path fill="#d8dce2" d="M28 24l12-1 7-5 4 8-12 4-11-1Z"/>
        <path fill="#a0a6ae" d="M18 28l16 1 20-3v4l-17 3-19-2Z"/>
        <path fill="#eceef0" d="M18 28l6-2 15 1 11-2 5 2-16 4Z"/>
      </g>
    </g>
  </g>`;
}

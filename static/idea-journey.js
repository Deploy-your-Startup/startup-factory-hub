import {sprowiFigure} from './sprowi-figure.js';

// A short cutaway after a confirmed event. It never advances an order.
export function celebrate(kind, name) {
  const prior = document.querySelector('.idea-journey');
  prior?.remove();
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const scene = document.createElement('aside');
  scene.className = 'idea-journey ' + kind;
  scene.setAttribute('role','status');
  scene.innerHTML = `<button type="button" aria-label="Animation schließen">×</button>
    <svg viewBox="0 0 440 160" aria-hidden="true">
      <path fill="#233439" d="M0 94h26V73h28v21h8V58h36v36h42v-9h27v9h46V62h18v32h29V75h97v19h39V54h22v40h22v47H0Z"/>
      <path fill="#344b4d" d="M0 125 440 106v54H0Z"/>
      <path d="M0 143h440" stroke="#f6db8c" stroke-dasharray="14 12" opacity=".55"/>
      <g class="ij-crane" stroke="#ffc65b" stroke-width="4" fill="none">
        <path d="M405 126V16H255v7h178M395 126V16L306 5l-30 11M395 35l10 12-10 12 10 12-10 12 10 12-10 12"/>
        <path d="M313 23v12l-38 15m38-15 38 15" stroke-width="2"/>
      </g>
      <g class="ij-building">
        <path fill="#945344" d="M258 125V72l43-22v22l44-22v22h28v53Z"/>
        <path fill="#c57950" d="M258 125V77h115v48Z"/>
        <path stroke="#ffd19e" stroke-width="5" fill="none" d="M254 73l48-25v24l44-24v24h30"/>
        <path fill="#263134" d="M267 125V91h33v34Z"/>
        <path class="ij-window" fill="#ffe895" d="M311 90h13v17h-13Zm19 0h13v17h-13Zm19 0h13v17h-13Z"/>
        <path fill="#24333c" d="M343 117h35v10h-35Z"/>
      </g>
      <g class="ij-travel">
        <svg x="0" y="46" width="72" height="100" viewBox="0 0 72 100" class="sprowi-character" data-pose="walking">${sprowiFigure()}</svg>
        <g class="ij-plan" transform="translate(52 93) rotate(-13)">
          <rect width="34" height="23" rx="3" fill="#3784bd" stroke="#bce9ff" stroke-width="2"/>
          <path stroke="white" fill="none" d="M6 17V6h9v7h10V6h4v11Z"/>
        </g>
      </g>
      <g class="ij-bulb" transform="translate(315 47)">
        <path d="M-5 5a12 12 0 1 1 10 0v5H-5Z" fill="#ffda59"/>
        <path d="M-5 13h10M0-24v-7m16 13 6-5m-38 5-6-5M18-4h8m-44 0h-8" stroke="#fff4b1" stroke-width="3"/>
      </g>
    </svg><strong></strong><span></span>`;
  scene.querySelector('strong').textContent = {found:'Sprowi hat neue Ideen',built:'Fabrik angelegt',sent:'Bauplan im Auftragsentwurf'}[kind];
  scene.querySelector('span').textContent = name;
  document.body.append(scene);
  const close = () => scene.remove();
  scene.querySelector('button').onclick = close;
  const motion = scene.querySelector('.ij-travel').animate([
    {transform:'translateX(10px)'},{transform:'translateX(186px)',offset:.8},{transform:'translateX(186px)'}
  ],{duration:2250,fill:'forwards'});
  motion.onfinish = () => {scene.querySelector('.sprowi-character').dataset.pose='wave';};
  setTimeout(close, 3800);
}
